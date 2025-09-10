"""
Data models for Claude Code transcript processing.

This module defines the core data structures used throughout the application
for representing and working with transcript data.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Dict, Any, List
from enum import Enum
import json


class MessageRole(Enum):
    """Enum for message roles in conversations."""
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    COMMAND = "command"


class MessageType(Enum):
    """Enum for message types."""
    USER = "user"
    ASSISTANT = "assistant"
    META = "meta"
    TOOL = "tool"
    COMMAND = "command"


@dataclass
class ToolCall:
    """Represents a tool call within a message."""
    tool_name: str
    parameters: Dict[str, Any]
    result: Optional[str] = None
    error: Optional[str] = None
    timestamp: Optional[datetime] = None
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ToolCall':
        """Create ToolCall from dictionary."""
        return cls(
            tool_name=data.get('tool_name', ''),
            parameters=data.get('parameters', {}),
            result=data.get('result'),
            error=data.get('error'),
            timestamp=datetime.fromisoformat(data['timestamp']) if 'timestamp' in data else None
        )


@dataclass
class Message:
    """Represents a single message in a conversation."""
    uuid: str
    parent_uuid: Optional[str]
    session_id: str
    timestamp: datetime
    role: MessageRole
    content: str
    type: MessageType
    cwd: Optional[str] = None
    version: Optional[str] = None
    git_branch: Optional[str] = None
    is_sidechain: bool = False
    is_meta: bool = False
    tool_calls: List[ToolCall] = field(default_factory=list)
    model: Optional[str] = None
    usage: Optional[Dict[str, Any]] = None
    raw_data: Dict[str, Any] = field(default_factory=dict)
    
    @classmethod
    def from_json_line(cls, json_line: str) -> 'Message':
        """Parse a JSON line into a Message object."""
        data = json.loads(json_line)
        
        # Parse timestamp
        timestamp = datetime.fromisoformat(data['timestamp'].replace('Z', '+00:00'))
        
        # Extract content
        content = ""
        if 'message' in data:
            msg = data['message']
            if isinstance(msg, dict):
                if 'content' in msg:
                    if isinstance(msg['content'], str):
                        content = msg['content']
                    elif isinstance(msg['content'], list):
                        # Handle content array (text, images, etc.)
                        text_parts = []
                        for item in msg['content']:
                            if isinstance(item, dict) and item.get('type') == 'text':
                                text_parts.append(item.get('text', ''))
                        content = '\n'.join(text_parts)
                    elif isinstance(msg['content'], dict) and 'text' in msg['content']:
                        content = msg['content']['text']
                
                # Determine role
                role_str = msg.get('role', 'user')
            else:
                content = str(msg)
                role_str = 'user'
        else:
            role_str = 'user'
        
        # Map role
        role_map = {
            'user': MessageRole.USER,
            'assistant': MessageRole.ASSISTANT,
            'system': MessageRole.SYSTEM,
            'command': MessageRole.COMMAND
        }
        role = role_map.get(role_str, MessageRole.USER)
        
        # Map type
        type_str = data.get('type', 'user')
        type_map = {
            'user': MessageType.USER,
            'assistant': MessageType.ASSISTANT,
            'meta': MessageType.META,
            'tool': MessageType.TOOL,
            'command': MessageType.COMMAND
        }
        msg_type = type_map.get(type_str, MessageType.USER)
        
        # Extract tool calls if present
        tool_calls = []
        
        # First check for tool_calls at root level (old format)
        if 'tool_calls' in data:
            for tc in data['tool_calls']:
                tool_calls.append(ToolCall.from_dict(tc))
        
        # Check for tool uses inside message.content array (current format)
        if 'message' in data and isinstance(data['message'], dict):
            if 'content' in data['message'] and isinstance(data['message']['content'], list):
                for item in data['message']['content']:
                    if isinstance(item, dict) and item.get('type') == 'tool_use':
                        tool_call = ToolCall(
                            tool_name=item.get('name', 'unknown'),
                            parameters=item.get('input', {}),
                            result=None  # Results come in separate messages
                        )
                        tool_calls.append(tool_call)
        
        # Extract model and usage info for assistant messages
        model = None
        usage = None
        if 'message' in data and isinstance(data['message'], dict):
            model = data['message'].get('model')
            usage = data['message'].get('usage')
        
        return cls(
            uuid=data.get('uuid', ''),
            parent_uuid=data.get('parentUuid'),
            session_id=data.get('sessionId', ''),
            timestamp=timestamp,
            role=role,
            content=content,
            type=msg_type,
            cwd=data.get('cwd'),
            version=data.get('version'),
            git_branch=data.get('gitBranch'),
            is_sidechain=data.get('isSidechain', False),
            is_meta=data.get('isMeta', False),
            tool_calls=tool_calls,
            model=model,
            usage=usage,
            raw_data=data
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert Message to dictionary."""
        return {
            'uuid': self.uuid,
            'parent_uuid': self.parent_uuid,
            'session_id': self.session_id,
            'timestamp': self.timestamp.isoformat(),
            'role': self.role.value,
            'content': self.content,
            'type': self.type.value,
            'cwd': self.cwd,
            'version': self.version,
            'git_branch': self.git_branch,
            'is_sidechain': self.is_sidechain,
            'is_meta': self.is_meta,
            'tool_calls': [{'tool_name': tc.tool_name, 'parameters': tc.parameters} for tc in self.tool_calls],
            'model': self.model,
            'usage': self.usage
        }


@dataclass
class Conversation:
    """Represents a complete conversation session."""
    session_id: str
    messages: List[Message]
    start_time: datetime
    end_time: datetime
    total_messages: int
    user_messages: int
    assistant_messages: int
    tool_calls_count: int
    models_used: List[str]
    cwd: Optional[str] = None
    version: Optional[str] = None
    
    @classmethod
    def from_messages(cls, messages: List[Message]) -> 'Conversation':
        """Create a Conversation from a list of messages."""
        if not messages:
            raise ValueError("Cannot create conversation from empty message list")
        
        # Sort messages by timestamp
        sorted_messages = sorted(messages, key=lambda m: m.timestamp)
        
        # Extract statistics
        user_count = sum(1 for m in sorted_messages if m.role == MessageRole.USER)
        assistant_count = sum(1 for m in sorted_messages if m.role == MessageRole.ASSISTANT)
        tool_count = sum(len(m.tool_calls) for m in sorted_messages)
        models = list(set(m.model for m in sorted_messages if m.model))
        
        return cls(
            session_id=sorted_messages[0].session_id,
            messages=sorted_messages,
            start_time=sorted_messages[0].timestamp,
            end_time=sorted_messages[-1].timestamp,
            total_messages=len(sorted_messages),
            user_messages=user_count,
            assistant_messages=assistant_count,
            tool_calls_count=tool_count,
            models_used=models,
            cwd=sorted_messages[0].cwd,
            version=sorted_messages[0].version
        )
    
    def get_duration_minutes(self) -> float:
        """Get conversation duration in minutes."""
        delta = self.end_time - self.start_time
        return delta.total_seconds() / 60
    
    def get_summary(self) -> str:
        """Generate a brief summary of the conversation."""
        duration = self.get_duration_minutes()
        return (
            f"Session {self.session_id[:8]}... | "
            f"{self.total_messages} messages | "
            f"{duration:.1f} min | "
            f"{self.tool_calls_count} tool calls"
        )


@dataclass
class SearchResult:
    """Represents a search result."""
    message: Message
    conversation: Conversation
    score: float
    matched_fields: List[str]
    context_before: Optional[Message] = None
    context_after: Optional[Message] = None
    highlight_ranges: List[tuple] = field(default_factory=list)
    
    def get_context_snippet(self, max_length: int = 500) -> str:
        """Get a contextual snippet of the matched content."""
        content = self.message.content
        if len(content) <= max_length:
            return content
        
        # If we have highlight ranges, center around the first match
        if self.highlight_ranges:
            start, end = self.highlight_ranges[0]
            context_start = max(0, start - max_length // 2)
            context_end = min(len(content), end + max_length // 2)
            
            snippet = content[context_start:context_end]
            if context_start > 0:
                snippet = "..." + snippet
            if context_end < len(content):
                snippet = snippet + "..."
            return snippet
        
        # Otherwise, return the beginning
        return content[:max_length] + "..."