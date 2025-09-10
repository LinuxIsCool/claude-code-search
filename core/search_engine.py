"""
Search engine for Claude Code transcripts.

This module provides comprehensive search functionality including full-text search,
field-specific search, fuzzy matching, and advanced filtering capabilities.
"""

import re
from typing import List, Dict, Any, Optional, Tuple, Set
from datetime import datetime, timedelta
from dataclasses import dataclass
from enum import Enum
import logging
from rapidfuzz import fuzz, process
import hashlib
import pickle
from pathlib import Path

from .data_models import Message, Conversation, SearchResult, MessageRole, MessageType

logger = logging.getLogger(__name__)


class SearchMode(Enum):
    """Search modes available in the engine."""
    EXACT = "exact"
    FUZZY = "fuzzy"
    REGEX = "regex"
    SEMANTIC = "semantic"  # Placeholder for future semantic search


@dataclass
class SearchQuery:
    """Represents a search query with all its parameters."""
    text: str
    mode: SearchMode = SearchMode.FUZZY
    fields: List[str] = None
    role_filter: Optional[MessageRole] = None
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None
    session_filter: Optional[str] = None
    tool_filter: Optional[List[str]] = None
    model_filter: Optional[str] = None
    limit: int = 100
    min_score: float = 0.0
    include_context: bool = True
    context_size: int = 1
    
    def __post_init__(self):
        if self.fields is None:
            self.fields = ['content', 'session_id', 'tool_calls']


class SearchIndex:
    """Manages search indices for fast lookups."""
    
    def __init__(self, cache_dir: Optional[str] = None):
        """Initialize the search index.
        
        Args:
            cache_dir: Directory for caching indices
        """
        self.messages: List[Message] = []
        self.conversations: Dict[str, Conversation] = {}
        
        # Indices
        self.content_index: Dict[str, Set[int]] = {}  # word -> message indices
        self.session_index: Dict[str, List[int]] = {}  # session_id -> message indices
        self.role_index: Dict[MessageRole, List[int]] = {}
        self.tool_index: Dict[str, List[int]] = {}  # tool_name -> message indices
        self.date_index: Dict[str, List[int]] = {}  # date string -> message indices
        self.model_index: Dict[str, List[int]] = {}  # model -> message indices
        
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.index_built = False
        
    def build_index(self, messages: List[Message], conversations: Dict[str, Conversation]):
        """Build search indices from messages.
        
        Args:
            messages: List of messages to index
            conversations: Dictionary of conversations
        """
        logger.info(f"Building index for {len(messages)} messages...")
        
        self.messages = messages
        self.conversations = conversations
        
        # Clear existing indices
        self.content_index.clear()
        self.session_index.clear()
        self.role_index.clear()
        self.tool_index.clear()
        self.date_index.clear()
        self.model_index.clear()
        
        # Build indices
        for idx, message in enumerate(messages):
            # Content index (tokenized)
            words = self._tokenize(message.content.lower())
            for word in words:
                if word not in self.content_index:
                    self.content_index[word] = set()
                self.content_index[word].add(idx)
            
            # Session index
            if message.session_id not in self.session_index:
                self.session_index[message.session_id] = []
            self.session_index[message.session_id].append(idx)
            
            # Role index
            if message.role not in self.role_index:
                self.role_index[message.role] = []
            self.role_index[message.role].append(idx)
            
            # Tool index
            for tool_call in message.tool_calls:
                if tool_call.tool_name not in self.tool_index:
                    self.tool_index[tool_call.tool_name] = []
                self.tool_index[tool_call.tool_name].append(idx)
            
            # Date index (by day)
            date_str = message.timestamp.strftime("%Y-%m-%d")
            if date_str not in self.date_index:
                self.date_index[date_str] = []
            self.date_index[date_str].append(idx)
            
            # Model index
            if message.model:
                if message.model not in self.model_index:
                    self.model_index[message.model] = []
                self.model_index[message.model].append(idx)
        
        self.index_built = True
        logger.info("Index building complete")
        
        # Save index to cache if configured
        if self.cache_dir:
            self._save_index_to_cache()
    
    def _tokenize(self, text: str) -> List[str]:
        """Tokenize text for indexing.
        
        Args:
            text: Text to tokenize
            
        Returns:
            List of tokens
        """
        # Simple tokenization - can be enhanced with NLTK or spaCy
        words = re.findall(r'\b\w+\b', text.lower())
        return [w for w in words if len(w) > 2]  # Filter short words
    
    def _save_index_to_cache(self):
        """Save index to cache file."""
        if not self.cache_dir:
            return
        
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file = self.cache_dir / "search_index.pkl"
        
        try:
            # Also save messages and conversations for complete cache
            with open(cache_file, 'wb') as f:
                pickle.dump({
                    'content_index': self.content_index,
                    'session_index': self.session_index,
                    'role_index': self.role_index,
                    'tool_index': self.tool_index,
                    'date_index': self.date_index,
                    'model_index': self.model_index,
                    'messages': self.messages,
                    'conversations': self.conversations,
                    'index_built': True
                }, f, protocol=pickle.HIGHEST_PROTOCOL)  # Use highest protocol for speed
            logger.info(f"Index saved to cache: {cache_file}")
        except Exception as e:
            logger.error(f"Failed to save index to cache: {e}")
    
    def load_index_from_cache(self) -> bool:
        """Load index from cache file with corruption recovery.
        
        Returns:
            True if successfully loaded, False otherwise
        """
        if not self.cache_dir:
            return False
        
        cache_file = self.cache_dir / "search_index.pkl"
        if not cache_file.exists():
            return False
        
        try:
            import time
            start_time = time.time()
            
            with open(cache_file, 'rb') as f:
                data = pickle.load(f)
                
                # Validate cache integrity
                required_keys = ['content_index', 'session_index', 'role_index', 
                                'tool_index', 'date_index', 'model_index']
                if not all(key in data for key in required_keys):
                    logger.warning("Cache missing required keys, rebuilding")
                    return False
                
                self.content_index = data['content_index']
                self.session_index = data['session_index']
                self.role_index = data['role_index']
                self.tool_index = data['tool_index']
                self.date_index = data['date_index']
                self.model_index = data['model_index']
                
                # Load messages and conversations from cache too
                if 'messages' in data:
                    self.messages = data['messages']
                if 'conversations' in data:
                    self.conversations = data['conversations']
            
            self.index_built = True
            load_time = time.time() - start_time
            logger.info(f"Index loaded from cache in {load_time:.2f}s: {cache_file}")
            return True
        except (pickle.PickleError, EOFError, KeyError) as e:
            logger.error(f"Cache corrupted, removing: {e}")
            try:
                cache_file.unlink()  # Remove corrupted cache
            except:
                pass
            return False
        except Exception as e:
            logger.error(f"Failed to load index from cache: {e}")
            return False


class SearchEngine:
    """Main search engine for transcript data."""
    
    def __init__(self, index: Optional[SearchIndex] = None):
        """Initialize the search engine.
        
        Args:
            index: Pre-built search index (optional)
        """
        self.index = index or SearchIndex()
        
    def search(self, query: SearchQuery) -> List[SearchResult]:
        """Execute a search query.
        
        Args:
            query: Search query to execute
            
        Returns:
            List of search results
        """
        if not self.index.index_built:
            raise ValueError("Search index not built. Call build_index first.")
        
        # Get candidate messages based on filters
        candidate_indices = self._get_candidate_indices(query)
        
        # Score and rank candidates
        scored_results = []
        for idx in candidate_indices:
            message = self.index.messages[idx]
            score, matched_fields, highlights = self._score_message(message, query)
            
            if score >= query.min_score:
                # Get conversation
                conversation = self.index.conversations.get(message.session_id)
                if not conversation:
                    continue
                
                # Get context if requested
                context_before = None
                context_after = None
                if query.include_context:
                    context_before, context_after = self._get_message_context(
                        message, conversation, query.context_size
                    )
                
                result = SearchResult(
                    message=message,
                    conversation=conversation,
                    score=score,
                    matched_fields=matched_fields,
                    context_before=context_before,
                    context_after=context_after,
                    highlight_ranges=highlights
                )
                scored_results.append(result)
        
        # Sort by score and apply limit
        scored_results.sort(key=lambda r: r.score, reverse=True)
        return scored_results[:query.limit]
    
    def _get_candidate_indices(self, query: SearchQuery) -> Set[int]:
        """Get candidate message indices based on filters.
        
        Args:
            query: Search query
            
        Returns:
            Set of message indices that match filters
        """
        # Start with all messages
        candidates = set(range(len(self.index.messages)))
        
        # Apply role filter
        if query.role_filter:
            role_messages = set(self.index.role_index.get(query.role_filter, []))
            candidates &= role_messages
        
        # Apply session filter
        if query.session_filter:
            session_messages = set(self.index.session_index.get(query.session_filter, []))
            candidates &= session_messages
        
        # Apply date range filter
        if query.date_from or query.date_to:
            date_messages = set()
            for date_str, indices in self.index.date_index.items():
                date = datetime.strptime(date_str, "%Y-%m-%d")
                if query.date_from and date < query.date_from:
                    continue
                if query.date_to and date > query.date_to:
                    continue
                date_messages.update(indices)
            candidates &= date_messages
        
        # Apply tool filter
        if query.tool_filter:
            tool_messages = set()
            for tool_name in query.tool_filter:
                tool_messages.update(self.index.tool_index.get(tool_name, []))
            candidates &= tool_messages
        
        # Apply model filter
        if query.model_filter:
            model_messages = set(self.index.model_index.get(query.model_filter, []))
            candidates &= model_messages
        
        return candidates
    
    def _score_message(self, message: Message, query: SearchQuery) -> Tuple[float, List[str], List[tuple]]:
        """Score a message against a search query.
        
        Args:
            message: Message to score
            query: Search query
            
        Returns:
            Tuple of (score, matched_fields, highlight_ranges)
        """
        score = 0.0
        matched_fields = []
        highlights = []
        
        # Score based on search mode
        if query.mode == SearchMode.EXACT:
            score, highlights = self._exact_match_score(message, query)
        elif query.mode == SearchMode.FUZZY:
            score, highlights = self._fuzzy_match_score(message, query)
        elif query.mode == SearchMode.REGEX:
            score, highlights = self._regex_match_score(message, query)
        
        # Determine matched fields
        if 'content' in query.fields and query.text.lower() in message.content.lower():
            matched_fields.append('content')
        if 'session_id' in query.fields and query.text in message.session_id:
            matched_fields.append('session_id')
        if 'tool_calls' in query.fields:
            for tc in message.tool_calls:
                if query.text.lower() in tc.tool_name.lower():
                    matched_fields.append('tool_calls')
                    break
        
        return score, matched_fields, highlights
    
    def _exact_match_score(self, message: Message, query: SearchQuery) -> Tuple[float, List[tuple]]:
        """Calculate exact match score.
        
        Args:
            message: Message to score
            query: Search query
            
        Returns:
            Tuple of (score, highlight_ranges)
        """
        highlights = []
        score = 0.0
        
        search_text = query.text.lower()
        content_lower = message.content.lower()
        
        # Find all occurrences
        start = 0
        while True:
            pos = content_lower.find(search_text, start)
            if pos == -1:
                break
            highlights.append((pos, pos + len(search_text)))
            score += 1.0
            start = pos + 1
        
        # Normalize score
        if score > 0:
            score = min(1.0, score / 10.0)  # Cap at 10 matches
        
        return score, highlights
    
    def _fuzzy_match_score(self, message: Message, query: SearchQuery) -> Tuple[float, List[tuple]]:
        """Calculate fuzzy match score.
        
        Args:
            message: Message to score
            query: Search query
            
        Returns:
            Tuple of (score, highlight_ranges)
        """
        # Use rapidfuzz for fuzzy matching
        content = message.content
        search_text = query.text
        
        # Calculate similarity ratio
        ratio = fuzz.partial_ratio(search_text.lower(), content.lower())
        score = ratio / 100.0
        
        # Find best matching substring for highlighting
        highlights = []
        if score > 0.5:  # Only highlight good matches
            # Simple approach - find the best matching window
            window_size = len(search_text) * 2
            best_pos = 0
            best_score = 0
            
            for i in range(0, len(content) - window_size + 1):
                window = content[i:i + window_size]
                window_score = fuzz.ratio(search_text.lower(), window.lower())
                if window_score > best_score:
                    best_score = window_score
                    best_pos = i
            
            if best_score > 50:
                highlights.append((best_pos, min(best_pos + window_size, len(content))))
        
        return score, highlights
    
    def _regex_match_score(self, message: Message, query: SearchQuery) -> Tuple[float, List[tuple]]:
        """Calculate regex match score.
        
        Args:
            message: Message to score
            query: Search query
            
        Returns:
            Tuple of (score, highlight_ranges)
        """
        highlights = []
        score = 0.0
        
        try:
            pattern = re.compile(query.text, re.IGNORECASE | re.MULTILINE)
            matches = list(pattern.finditer(message.content))
            
            for match in matches:
                highlights.append((match.start(), match.end()))
                score += 1.0
            
            # Normalize score
            if score > 0:
                score = min(1.0, score / 10.0)
                
        except re.error as e:
            logger.warning(f"Invalid regex pattern: {e}")
        
        return score, highlights
    
    def _get_message_context(self, message: Message, conversation: Conversation, 
                            context_size: int) -> Tuple[Optional[Message], Optional[Message]]:
        """Get context messages before and after the target message.
        
        Args:
            message: Target message
            conversation: Conversation containing the message
            context_size: Number of messages to include in context
            
        Returns:
            Tuple of (messages_before, messages_after)
        """
        # Find message index in conversation
        msg_index = -1
        for i, msg in enumerate(conversation.messages):
            if msg.uuid == message.uuid:
                msg_index = i
                break
        
        if msg_index == -1:
            return None, None
        
        # Get context
        before = None
        after = None
        
        if msg_index > 0:
            before = conversation.messages[msg_index - 1]
        if msg_index < len(conversation.messages) - 1:
            after = conversation.messages[msg_index + 1]
        
        return before, after
    
    def get_tool_usage_stats(self) -> Dict[str, int]:
        """Get tool usage statistics.
        
        Returns:
            Dictionary of tool names and their usage counts
        """
        stats = {}
        for tool_name, indices in self.index.tool_index.items():
            stats[tool_name] = len(indices)
        return dict(sorted(stats.items(), key=lambda x: x[1], reverse=True))
    
    def get_model_usage_stats(self) -> Dict[str, int]:
        """Get model usage statistics.
        
        Returns:
            Dictionary of model names and their usage counts
        """
        stats = {}
        for model_name, indices in self.index.model_index.items():
            stats[model_name] = len(indices)
        return dict(sorted(stats.items(), key=lambda x: x[1], reverse=True))