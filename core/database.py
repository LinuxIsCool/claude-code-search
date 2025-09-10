"""SQLite database backend for fast transcript storage and retrieval."""

import sqlite3
import json
import logging
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional, Tuple, Any
from contextlib import contextmanager
import hashlib

from .data_models import Message, Conversation, ToolCall, MessageRole, MessageType

logger = logging.getLogger(__name__)


class TranscriptDatabase:
    """SQLite database for storing and querying transcript data."""
    
    def __init__(self, db_path: str = None):
        """Initialize the database connection.
        
        Args:
            db_path: Path to SQLite database file. Defaults to ~/.claude/transcript_explorer.db
        """
        if db_path is None:
            db_dir = Path.home() / ".claude"
            db_dir.mkdir(exist_ok=True)
            db_path = db_dir / "transcript_explorer.db"
        
        self.db_path = str(db_path)
        self._init_database()
        
    @contextmanager
    def get_connection(self):
        """Context manager for database connections."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        # Enable WAL mode for better concurrency
        conn.execute("PRAGMA journal_mode=WAL")
        # Optimize for speed
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA cache_size=10000")
        conn.execute("PRAGMA temp_store=MEMORY")
        try:
            yield conn
        finally:
            conn.close()
    
    def _init_database(self):
        """Initialize database schema."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Files table - track loaded files and their modification times
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_path TEXT UNIQUE NOT NULL,
                    file_hash TEXT NOT NULL,
                    last_modified TIMESTAMP NOT NULL,
                    loaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    message_count INTEGER DEFAULT 0
                )
            """)
            
            # Messages table - store all messages
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    uuid TEXT NOT NULL,
                    parent_uuid TEXT,
                    session_id TEXT NOT NULL,
                    timestamp TIMESTAMP NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    type TEXT NOT NULL,
                    model TEXT,
                    file_id INTEGER NOT NULL,
                    message_index INTEGER NOT NULL,
                    content_hash TEXT NOT NULL,
                    FOREIGN KEY (file_id) REFERENCES files(id),
                    UNIQUE(file_id, message_index)
                )
            """)
            
            # Tool calls table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS tool_calls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    message_id INTEGER NOT NULL,
                    tool_name TEXT NOT NULL,
                    parameters TEXT,
                    result TEXT,
                    FOREIGN KEY (message_id) REFERENCES messages(id)
                )
            """)
            
            # Create indexes for fast queries
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_messages_session 
                ON messages(session_id)
            """)
            
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_messages_timestamp 
                ON messages(timestamp)
            """)
            
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_messages_role 
                ON messages(role)
            """)
            
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_tool_calls_name 
                ON tool_calls(tool_name)
            """)
            
            # Full-text search table for content
            cursor.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts 
                USING fts5(
                    content, 
                    session_id,
                    tokenize='porter unicode61'
                )
            """)
            
            conn.commit()
    
    def get_file_hash(self, file_path: Path) -> str:
        """Calculate hash of file for change detection.
        
        Args:
            file_path: Path to file
            
        Returns:
            SHA256 hash of file contents
        """
        hasher = hashlib.sha256()
        with open(file_path, 'rb') as f:
            for chunk in iter(lambda: f.read(65536), b''):
                hasher.update(chunk)
        return hasher.hexdigest()
    
    def is_file_updated(self, file_path: Path) -> bool:
        """Check if a file has been updated since last load.
        
        Args:
            file_path: Path to check
            
        Returns:
            True if file needs reloading
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT file_hash, last_modified 
                FROM files 
                WHERE file_path = ?
            """, (str(file_path),))
            
            row = cursor.fetchone()
            if not row:
                return True  # File not in database
            
            # Check if file has been modified
            current_hash = self.get_file_hash(file_path)
            return current_hash != row['file_hash']
    
    def load_messages_from_file(self, file_path: Path, messages: List[Message]) -> int:
        """Load messages from a file into the database.
        
        Args:
            file_path: Path to the source file
            messages: List of Message objects to store
            
        Returns:
            Number of messages inserted
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Calculate file hash
            file_hash = self.get_file_hash(file_path)
            last_modified = datetime.fromtimestamp(file_path.stat().st_mtime)
            
            # Delete existing data for this file
            cursor.execute("SELECT id FROM files WHERE file_path = ?", (str(file_path),))
            row = cursor.fetchone()
            if row:
                file_id = row['id']
                # Delete existing messages and tool calls
                cursor.execute("""
                    DELETE FROM tool_calls 
                    WHERE message_id IN (
                        SELECT id FROM messages WHERE file_id = ?
                    )
                """, (file_id,))
                cursor.execute("DELETE FROM messages WHERE file_id = ?", (file_id,))
                cursor.execute("DELETE FROM messages_fts WHERE rowid IN (SELECT id FROM messages WHERE file_id = ?)", (file_id,))
                cursor.execute("UPDATE files SET file_hash = ?, last_modified = ?, loaded_at = CURRENT_TIMESTAMP, message_count = ? WHERE id = ?",
                             (file_hash, last_modified, len(messages), file_id))
            else:
                # Insert new file record
                cursor.execute("""
                    INSERT INTO files (file_path, file_hash, last_modified, message_count)
                    VALUES (?, ?, ?, ?)
                """, (str(file_path), file_hash, last_modified, len(messages)))
                file_id = cursor.lastrowid
            
            # Insert messages
            inserted_count = 0
            for idx, message in enumerate(messages):
                content_hash = hashlib.sha256(message.content.encode()).hexdigest()
                
                cursor.execute("""
                    INSERT INTO messages (
                        uuid, parent_uuid, session_id, timestamp, role, 
                        content, type, model, file_id, message_index, content_hash
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    message.uuid,
                    message.parent_uuid,
                    message.session_id,
                    message.timestamp,
                    message.role.value,
                    message.content,
                    message.type.value,
                    message.model,
                    file_id,
                    idx,
                    content_hash
                ))
                
                message_id = cursor.lastrowid
                inserted_count += 1
                
                # Insert into FTS table
                cursor.execute("""
                    INSERT INTO messages_fts (rowid, content, session_id)
                    VALUES (?, ?, ?)
                """, (message_id, message.content, message.session_id))
                
                # Insert tool calls
                for tool_call in message.tool_calls:
                    cursor.execute("""
                        INSERT INTO tool_calls (message_id, tool_name, parameters, result)
                        VALUES (?, ?, ?, ?)
                    """, (
                        message_id,
                        tool_call.tool_name,
                        json.dumps(tool_call.parameters) if tool_call.parameters else None,
                        tool_call.result
                    ))
            
            conn.commit()
            logger.info(f"Loaded {inserted_count} messages from {file_path}")
            return inserted_count
    
    def get_all_messages(self) -> List[Message]:
        """Retrieve all messages from the database.
        
        Returns:
            List of Message objects
        """
        messages = []
        
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Get all messages with their tool calls
            cursor.execute("""
                SELECT 
                    m.id, m.uuid, m.parent_uuid, m.session_id, 
                    m.timestamp, m.role, m.content, m.type, m.model
                FROM messages m
                ORDER BY m.timestamp
            """)
            
            for row in cursor.fetchall():
                # Get tool calls for this message
                tool_cursor = conn.cursor()
                tool_cursor.execute("""
                    SELECT tool_name, parameters, result
                    FROM tool_calls
                    WHERE message_id = ?
                """, (row['id'],))
                
                tool_calls = []
                for tool_row in tool_cursor.fetchall():
                    tool_call = ToolCall(
                        tool_name=tool_row['tool_name'],
                        parameters=json.loads(tool_row['parameters']) if tool_row['parameters'] else {},
                        result=tool_row['result']
                    )
                    tool_calls.append(tool_call)
                
                # Create Message object with required fields
                message = Message(
                    uuid=row['uuid'],
                    parent_uuid=row['parent_uuid'],
                    session_id=row['session_id'],
                    timestamp=datetime.fromisoformat(row['timestamp']),
                    role=MessageRole(row['role']),
                    content=row['content'],
                    type=MessageType(row['type']),
                    model=row['model'],
                    tool_calls=tool_calls
                )
                messages.append(message)
        
        return messages
    
    def search_messages(self, 
                       query: str, 
                       role_filter: Optional[str] = None,
                       date_from: Optional[datetime] = None,
                       date_to: Optional[datetime] = None,
                       tool_filter: Optional[List[str]] = None,
                       limit: int = 100) -> List[Dict[str, Any]]:
        """Search messages using FTS and filters.
        
        Args:
            query: Search query string
            role_filter: Filter by role
            date_from: Start date filter
            date_to: End date filter
            tool_filter: Filter by tool names
            limit: Maximum results
            
        Returns:
            List of message dictionaries with search metadata
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Build the query
            sql_parts = []
            params = []
            
            # Base query with FTS
            if query:
                sql_parts.append("""
                    SELECT 
                        m.*, 
                        highlight(messages_fts, 0, '<mark>', '</mark>') as highlighted_content,
                        rank as score
                    FROM messages m
                    JOIN messages_fts ON m.id = messages_fts.rowid
                    WHERE messages_fts MATCH ?
                """)
                params.append(query)
            else:
                sql_parts.append("""
                    SELECT m.*, m.content as highlighted_content, 1.0 as score
                    FROM messages m
                    WHERE 1=1
                """)
            
            # Add filters
            if role_filter:
                sql_parts.append("AND m.role = ?")
                params.append(role_filter)
            
            if date_from:
                sql_parts.append("AND m.timestamp >= ?")
                params.append(date_from.isoformat())
            
            if date_to:
                sql_parts.append("AND m.timestamp <= ?")
                params.append(date_to.isoformat())
            
            if tool_filter:
                placeholders = ','.join(['?' for _ in tool_filter])
                sql_parts.append(f"""
                    AND m.id IN (
                        SELECT message_id FROM tool_calls 
                        WHERE tool_name IN ({placeholders})
                    )
                """)
                params.extend(tool_filter)
            
            # Add ordering and limit
            sql_parts.append("ORDER BY score DESC, m.timestamp DESC")
            sql_parts.append(f"LIMIT {limit}")
            
            # Execute query
            sql = ' '.join(sql_parts)
            cursor.execute(sql, params)
            
            results = []
            for row in cursor.fetchall():
                results.append(dict(row))
            
            return results
    
    def get_statistics(self) -> Dict[str, Any]:
        """Get database statistics.
        
        Returns:
            Dictionary with statistics
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            stats = {}
            
            # Total messages
            cursor.execute("SELECT COUNT(*) as count FROM messages")
            stats['total_messages'] = cursor.fetchone()['count']
            
            # Total sessions
            cursor.execute("SELECT COUNT(DISTINCT session_id) as count FROM messages")
            stats['total_sessions'] = cursor.fetchone()['count']
            
            # Total files
            cursor.execute("SELECT COUNT(*) as count FROM files")
            stats['total_files'] = cursor.fetchone()['count']
            
            # Messages by role
            cursor.execute("""
                SELECT role, COUNT(*) as count 
                FROM messages 
                GROUP BY role
            """)
            stats['messages_by_role'] = {row['role']: row['count'] for row in cursor.fetchall()}
            
            # Top tools
            cursor.execute("""
                SELECT tool_name, COUNT(*) as count 
                FROM tool_calls 
                GROUP BY tool_name 
                ORDER BY count DESC 
                LIMIT 10
            """)
            stats['top_tools'] = [(row['tool_name'], row['count']) for row in cursor.fetchall()]
            
            # Database size
            cursor.execute("SELECT page_count * page_size as size FROM pragma_page_count(), pragma_page_size()")
            stats['database_size_bytes'] = cursor.fetchone()['size']
            
            return stats
    
    def clear_database(self):
        """Clear all data from the database."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM tool_calls")
            cursor.execute("DELETE FROM messages")
            cursor.execute("DELETE FROM messages_fts")
            cursor.execute("DELETE FROM files")
            conn.commit()
            logger.info("Database cleared")