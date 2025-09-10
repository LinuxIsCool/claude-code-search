"""
Claude Code Transcript Explorer

A comprehensive tool for searching, analyzing, and exploring Claude Code conversation transcripts.
"""

__version__ = "1.0.0"
__author__ = "Claude Code Transcript Explorer"

from .core.data_models import Message, Conversation, SearchResult, MessageRole, MessageType
from .core.data_loader import TranscriptLoader, IncrementalLoader
from .core.search_engine import SearchEngine, SearchIndex, SearchQuery, SearchMode

__all__ = [
    'Message',
    'Conversation', 
    'SearchResult',
    'MessageRole',
    'MessageType',
    'TranscriptLoader',
    'IncrementalLoader',
    'SearchEngine',
    'SearchIndex',
    'SearchQuery',
    'SearchMode'
]