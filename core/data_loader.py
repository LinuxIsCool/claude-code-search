"""
Data loading and parsing utilities for Claude Code transcripts.

This module handles loading JSONL transcript files and converting them
into structured data objects for processing and analysis.
"""

import json
import os
from pathlib import Path
from typing import List, Dict, Any, Optional, Iterator, Tuple
from datetime import datetime
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm

from .data_models import Message, Conversation, MessageRole
from .database import TranscriptDatabase

logger = logging.getLogger(__name__)


class TranscriptLoader:
    """Handles loading and parsing of transcript files."""
    
    def __init__(self, base_path: str = "/home/ygg/.claude/projects", use_database: bool = True):
        """Initialize the transcript loader.
        
        Args:
            base_path: Base directory containing transcript files
            use_database: Whether to use SQLite database for caching
        """
        self.base_path = Path(base_path)
        self.conversations: Dict[str, Conversation] = {}
        self.messages: List[Message] = []
        self.file_paths: List[Path] = []
        self.loading_errors: List[Tuple[str, str]] = []
        self.use_database = use_database
        
        if use_database:
            self.db = TranscriptDatabase()
        else:
            self.db = None
        
    def discover_transcript_files(self, pattern: str = "*.jsonl") -> List[Path]:
        """Discover all transcript files in the base path.
        
        Args:
            pattern: File pattern to match
            
        Returns:
            List of discovered file paths
        """
        self.file_paths = list(self.base_path.rglob(pattern))
        logger.info(f"Discovered {len(self.file_paths)} transcript files")
        return self.file_paths
    
    def load_file(self, file_path: Path) -> List[Message]:
        """Load a single transcript file.
        
        Args:
            file_path: Path to the transcript file
            
        Returns:
            List of parsed messages
        """
        messages = []
        
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                for line_num, line in enumerate(f, 1):
                    if not line.strip():
                        continue
                    
                    try:
                        message = Message.from_json_line(line)
                        messages.append(message)
                    except (json.JSONDecodeError, KeyError, ValueError) as e:
                        error_msg = f"Line {line_num}: {str(e)}"
                        self.loading_errors.append((str(file_path), error_msg))
                        logger.warning(f"Failed to parse line in {file_path}: {error_msg}")
                        
        except IOError as e:
            error_msg = f"Failed to read file: {str(e)}"
            self.loading_errors.append((str(file_path), error_msg))
            logger.error(f"Failed to read {file_path}: {error_msg}")
            
        return messages
    
    def load_all_files(self, max_workers: int = 8, show_progress: bool = True) -> Tuple[List[Message], Dict[str, Conversation]]:
        """Load all discovered transcript files in parallel.
        
        Args:
            max_workers: Maximum number of parallel workers (increased to 8 for better performance)
            show_progress: Whether to show a progress bar
            
        Returns:
            Tuple of (all messages, conversations by session_id)
        """
        if not self.file_paths:
            self.discover_transcript_files()
        
        # If using database, load with incremental updates
        if self.use_database:
            return self._load_with_database(max_workers, show_progress)
        else:
            return self._load_without_database(max_workers, show_progress)
    
    def _load_with_database(self, max_workers: int = 8, show_progress: bool = True) -> Tuple[List[Message], Dict[str, Conversation]]:
        """Load files using database for caching.
        
        Only loads files that have been modified since last load.
        """
        files_to_load = []
        skipped_count = 0
        
        # Check which files need loading
        for file_path in self.file_paths:
            if self.db.is_file_updated(file_path):
                files_to_load.append(file_path)
            else:
                skipped_count += 1
        
        if skipped_count > 0:
            logger.info(f"Skipping {skipped_count} unchanged files (using cached data)")
        
        # Load only updated files
        if files_to_load:
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_to_file = {
                    executor.submit(self._load_and_store_file, file_path): file_path
                    for file_path in files_to_load
                }
                
                iterator = as_completed(future_to_file)
                if show_progress:
                    iterator = tqdm(iterator, total=len(files_to_load), desc="Loading updated files")
                
                for future in iterator:
                    file_path = future_to_file[future]
                    try:
                        future.result()
                    except Exception as e:
                        self.loading_errors.append((str(file_path), str(e)))
                        logger.error(f"Failed to process {file_path}: {e}")
        
        # Load all messages from database (FAST!)
        self.messages = self.db.get_all_messages()
        
        # Group into conversations
        sessions: Dict[str, List[Message]] = {}
        for message in self.messages:
            if message.session_id not in sessions:
                sessions[message.session_id] = []
            sessions[message.session_id].append(message)
        
        # Create conversation objects
        conversations = {}
        for session_id, messages in sessions.items():
            try:
                conversation = Conversation.from_messages(messages)
                conversations[session_id] = conversation
            except ValueError as e:
                logger.warning(f"Failed to create conversation for session {session_id}: {e}")
        
        self.messages = self.messages
        self.conversations = conversations
        
        logger.info(f"Loaded {len(self.messages)} messages from {len(conversations)} conversations")
        if self.loading_errors:
            logger.warning(f"Encountered {len(self.loading_errors)} loading errors")
        
        return self.messages, conversations
    
    def _load_and_store_file(self, file_path: Path) -> None:
        """Load a file and store in database."""
        messages = self.load_file(file_path)
        if messages:
            self.db.load_messages_from_file(file_path, messages)
    
    def _load_without_database(self, max_workers: int = 8, show_progress: bool = True) -> Tuple[List[Message], Dict[str, Conversation]]:
        """Original loading method without database caching."""
        all_messages = []
        
        # Load files in parallel
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # Submit all file loading tasks
            future_to_file = {
                executor.submit(self.load_file, file_path): file_path
                for file_path in self.file_paths
            }
            
            # Process completed tasks
            iterator = as_completed(future_to_file)
            if show_progress:
                iterator = tqdm(iterator, total=len(self.file_paths), desc="Loading files")
            
            for future in iterator:
                file_path = future_to_file[future]
                try:
                    messages = future.result()
                    all_messages.extend(messages)
                except Exception as e:
                    error_msg = f"Unexpected error: {str(e)}"
                    self.loading_errors.append((str(file_path), error_msg))
                    logger.error(f"Failed to process {file_path}: {error_msg}")
        
        # Group messages by session
        sessions: Dict[str, List[Message]] = {}
        for message in all_messages:
            if message.session_id not in sessions:
                sessions[message.session_id] = []
            sessions[message.session_id].append(message)
        
        # Create conversation objects
        conversations = {}
        for session_id, messages in sessions.items():
            try:
                conversation = Conversation.from_messages(messages)
                conversations[session_id] = conversation
            except ValueError as e:
                logger.warning(f"Failed to create conversation for session {session_id}: {e}")
        
        self.messages = all_messages
        self.conversations = conversations
        
        logger.info(f"Loaded {len(all_messages)} messages from {len(conversations)} conversations")
        if self.loading_errors:
            logger.warning(f"Encountered {len(self.loading_errors)} loading errors")
        
        return all_messages, conversations
    
    def load_specific_files(self, file_paths: List[str]) -> Tuple[List[Message], Dict[str, Conversation]]:
        """Load specific transcript files.
        
        Args:
            file_paths: List of file paths to load
            
        Returns:
            Tuple of (messages, conversations)
        """
        self.file_paths = [Path(fp) for fp in file_paths]
        return self.load_all_files()
    
    def get_statistics(self) -> Dict[str, Any]:
        """Get loading statistics.
        
        Returns:
            Dictionary containing various statistics
        """
        # If using database, get stats from there (much faster!)
        if self.use_database and self.db:
            db_stats = self.db.get_statistics()
            return {
                'total_files': db_stats.get('total_files', 0),
                'total_messages': db_stats.get('total_messages', 0),
                'total_conversations': db_stats.get('total_sessions', 0),
                'total_tool_calls': sum(count for _, count in db_stats.get('top_tools', [])),
                'unique_tools': [tool for tool, _ in db_stats.get('top_tools', [])],
                'user_messages': db_stats.get('messages_by_role', {}).get('user', 0),
                'assistant_messages': db_stats.get('messages_by_role', {}).get('assistant', 0),
                'database_size_mb': round(db_stats.get('database_size_bytes', 0) / (1024 * 1024), 2),
                'loading_errors': len(self.loading_errors),
                'models_used': [],  # TODO: Add models to database
                'date_range': self._get_date_range()
            }
        
        # Original statistics calculation (slower)
        total_tool_calls = sum(len(m.tool_calls) for m in self.messages)
        unique_tools = set()
        for m in self.messages:
            for tc in m.tool_calls:
                unique_tools.add(tc.tool_name)
        
        models_used = set()
        for m in self.messages:
            if m.model:
                models_used.add(m.model)
        
        return {
            'total_files': len(self.file_paths),
            'total_messages': len(self.messages),
            'total_conversations': len(self.conversations),
            'total_tool_calls': total_tool_calls,
            'unique_tools': sorted(list(unique_tools)),
            'models_used': sorted(list(models_used)),
            'loading_errors': len(self.loading_errors),
            'user_messages': sum(1 for m in self.messages if m.role == MessageRole.USER),
            'assistant_messages': sum(1 for m in self.messages if m.role == MessageRole.ASSISTANT),
            'date_range': self._get_date_range()
        }
    
    def _get_date_range(self) -> Optional[Dict[str, str]]:
        """Get the date range of loaded messages."""
        if not self.messages:
            return None
        
        timestamps = [m.timestamp for m in self.messages]
        return {
            'earliest': min(timestamps).isoformat(),
            'latest': max(timestamps).isoformat()
        }
    
    def export_errors(self, output_path: str):
        """Export loading errors to a file.
        
        Args:
            output_path: Path to save the error report
        """
        with open(output_path, 'w') as f:
            f.write("Transcript Loading Errors\n")
            f.write("=" * 50 + "\n\n")
            
            for file_path, error in self.loading_errors:
                f.write(f"File: {file_path}\n")
                f.write(f"Error: {error}\n")
                f.write("-" * 30 + "\n")
            
            f.write(f"\nTotal errors: {len(self.loading_errors)}\n")


class IncrementalLoader:
    """Handles incremental loading of transcript files for large datasets."""
    
    def __init__(self, base_path: str = "/home/ygg/.claude/projects"):
        """Initialize the incremental loader.
        
        Args:
            base_path: Base directory containing transcript files
        """
        self.base_path = Path(base_path)
        self.current_file_index = 0
        self.file_paths: List[Path] = []
        
    def discover_files(self, pattern: str = "*.jsonl") -> int:
        """Discover all transcript files.
        
        Args:
            pattern: File pattern to match
            
        Returns:
            Number of files discovered
        """
        self.file_paths = list(self.base_path.rglob(pattern))
        self.current_file_index = 0
        return len(self.file_paths)
    
    def load_next_batch(self, batch_size: int = 10) -> Iterator[Message]:
        """Load the next batch of files.
        
        Args:
            batch_size: Number of files to load in this batch
            
        Yields:
            Messages from the loaded files
        """
        end_index = min(self.current_file_index + batch_size, len(self.file_paths))
        
        for i in range(self.current_file_index, end_index):
            file_path = self.file_paths[i]
            
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    for line in f:
                        if not line.strip():
                            continue
                        
                        try:
                            yield Message.from_json_line(line)
                        except (json.JSONDecodeError, KeyError, ValueError) as e:
                            logger.warning(f"Failed to parse line in {file_path}: {e}")
                            
            except IOError as e:
                logger.error(f"Failed to read {file_path}: {e}")
        
        self.current_file_index = end_index
    
    def has_more_files(self) -> bool:
        """Check if there are more files to load."""
        return self.current_file_index < len(self.file_paths)
    
    def reset(self):
        """Reset the loader to start from the beginning."""
        self.current_file_index = 0