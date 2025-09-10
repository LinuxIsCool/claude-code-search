"""
Main Gradio application for Claude Code Transcript Explorer.

This module creates a comprehensive, aesthetic interface for searching and
analyzing Claude Code conversation transcripts.
"""

import gradio as gr
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Tuple
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from pathlib import Path
import json
import logging
import sys
import os
import threading
import time
import hashlib

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.data_loader import TranscriptLoader
from core.search_engine import SearchEngine, SearchIndex, SearchQuery, SearchMode
from core.data_models import MessageRole

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Custom CSS for aesthetic design
CUSTOM_CSS = """
/* Modern, clean aesthetic */
.gradio-container {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important;
    width: 1400px !important;
    min-width: 1200px !important;
    margin: 0 auto !important;
    padding: 0 2rem !important;
    box-sizing: border-box !important;
}

/* Header styling - fixed width */
.header-container {
    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
    padding: 2rem;
    border-radius: 12px;
    margin-bottom: 2rem;
    color: white;
    width: 100% !important;
    box-sizing: border-box !important;
}

/* Tab content wrapper for consistent spacing */
.tab-content-wrapper {
    width: 100% !important;
    padding: 1.5rem !important;
    box-sizing: border-box !important;
    min-height: 400px;
}

/* Ensure all tab content has consistent width and padding */
.gradio-container .tabitem {
    width: 100% !important;
    max-width: 1360px !important;
    margin: 0 auto !important;
    padding: 1.5rem !important;
    box-sizing: border-box !important;
}

/* Card styling */
.card {
    background: white;
    border-radius: 12px;
    padding: 1.5rem;
    box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1);
    margin-bottom: 1.5rem;
}

/* Search result styling */
.search-result {
    background: #f9fafb;
    border-left: 4px solid #667eea;
    padding: 1rem;
    margin-bottom: 1rem;
    border-radius: 0 8px 8px 0;
    transition: all 0.2s;
}

.search-result:hover {
    background: #f3f4f6;
    box-shadow: 0 2px 4px rgba(0, 0, 0, 0.05);
}

/* Code block styling */
.code-block {
    background: #1f2937;
    color: #e5e7eb;
    padding: 1rem;
    border-radius: 8px;
    font-family: 'JetBrains Mono', 'Fira Code', monospace;
    font-size: 0.875rem;
    overflow-x: auto;
}

/* Statistics cards */
.stat-card {
    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
    color: white;
    padding: 1.5rem;
    border-radius: 12px;
    text-align: center;
}

.stat-number {
    font-size: 2.5rem;
    font-weight: bold;
    margin-bottom: 0.5rem;
}

.stat-label {
    font-size: 0.875rem;
    opacity: 0.9;
}

/* Button styling */
.primary-button {
    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%) !important;
    border: none !important;
    color: white !important;
    font-weight: 600 !important;
    padding: 0.75rem 1.5rem !important;
    border-radius: 8px !important;
    transition: transform 0.2s !important;
}

.primary-button:hover {
    transform: translateY(-2px) !important;
    box-shadow: 0 4px 12px rgba(102, 126, 234, 0.4) !important;
}

/* Tab styling */
.tab-nav {
    border-bottom: 2px solid #e5e7eb;
    margin-bottom: 1.5rem;
}

.tab-nav button {
    background: transparent !important;
    border: none !important;
    padding: 0.75rem 1.5rem !important;
    font-weight: 500 !important;
    color: #6b7280 !important;
    border-bottom: 2px solid transparent !important;
    transition: all 0.2s !important;
}

.tab-nav button.selected {
    color: #667eea !important;
    border-bottom-color: #667eea !important;
}

/* Message role badges */
.role-user {
    background: #dbeafe;
    color: #1e40af;
    padding: 0.25rem 0.75rem;
    border-radius: 9999px;
    font-size: 0.75rem;
    font-weight: 600;
}

.role-assistant {
    background: #dcfce7;
    color: #166534;
    padding: 0.25rem 0.75rem;
    border-radius: 9999px;
    font-size: 0.75rem;
    font-weight: 600;
}

/* Tool badge */
.tool-badge {
    background: #fef3c7;
    color: #92400e;
    padding: 0.25rem 0.5rem;
    border-radius: 6px;
    font-size: 0.75rem;
    font-weight: 500;
    display: inline-block;
    margin-right: 0.25rem;
}

/* Highlight styling */
.highlight {
    background: #fef08a;
    padding: 0.125rem 0.25rem;
    border-radius: 4px;
    font-weight: 500;
}


/* Dark mode support */
@media (prefers-color-scheme: dark) {
    .gradio-container {
        background: #0f172a !important;
    }
    
    .card {
        background: #1e293b !important;
        color: #e2e8f0 !important;
    }
    
    .search-result {
        background: #1e293b !important;
        color: #e2e8f0 !important;
    }
    
    .search-result:hover {
        background: #334155 !important;
    }
}

/* Loading animation */
.loading-spinner {
    border: 3px solid #f3f4f6;
    border-top: 3px solid #667eea;
    border-radius: 50%;
    width: 40px;
    height: 40px;
    animation: spin 1s linear infinite;
    margin: 2rem auto;
}

@keyframes spin {
    0% { transform: rotate(0deg); }
    100% { transform: rotate(360deg); }
}

/* Responsive design for width consistency */
@media (max-width: 1450px) {
    .gradio-container {
        width: 100% !important;
        max-width: 1400px !important;
        padding: 0 1rem !important;
    }
}

@media (max-width: 1200px) {
    .gradio-container {
        width: 100% !important;
        min-width: auto !important;
        padding: 0 1rem !important;
    }
    
    .tab-content-wrapper {
        padding: 1rem !important;
    }
}

@media (max-width: 768px) {
    .gradio-container {
        padding: 0 0.5rem !important;
    }
    
    .header-container {
        padding: 1rem;
        margin-bottom: 1rem;
    }
    
    .tab-content-wrapper {
        padding: 0.5rem !important;
    }
    
    .stat-card {
        margin-bottom: 0.75rem;
    }
}
"""


class TranscriptExplorer:
    """Main application class for the Transcript Explorer."""
    
    def __init__(self):
        """Initialize the Transcript Explorer."""
        self.loader = TranscriptLoader()
        # Initialize search engine with cache directory
        cache_dir = "/tmp/transcript_explorer_cache"
        self.search_index = SearchIndex(cache_dir=cache_dir)
        self.search_engine = SearchEngine(index=self.search_index)
        self.messages = []
        self.conversations = {}
        self.is_loaded = False
        self.stats = {}
        self.search_cache = {}  # Cache for search results
        self.indexing_thread = None
        self.indexing_status = "Not started"
        self.cache_hits = 0
        self.cache_misses = 0
        
    def load_transcripts(self, progress=gr.Progress()):
        """Load all transcript files with caching support.
        
        Args:
            progress: Gradio progress tracker
            
        Returns:
            Status message and statistics
        """
        try:
            # First, try to load from cache
            progress(0.05, desc="Checking cache...")
            if self.search_index.load_index_from_cache():
                # Successfully loaded from cache
                self.messages = self.search_index.messages
                self.conversations = self.search_index.conversations
                
                if self.messages and self.conversations:
                    progress(0.9, desc="Calculating statistics...")
                    self.stats = self.loader.get_statistics()
                    self.is_loaded = True
                    progress(1.0, desc="Loaded from cache!")
                    
                    stats_html = self._create_stats_html()
                    summary = f"""
                    ⚡ Loaded from cache in seconds!
                    
                    📊 Summary:
                    • {len(self.messages):,} messages
                    • {len(self.conversations)} conversations
                    • Ready for instant search!
                    """
                    return summary, stats_html, self._create_overview_charts()
            
            # If cache miss or incomplete, load from files
            progress(0.1, desc="Discovering transcript files...")
            files = self.loader.discover_transcript_files()
            
            if not files:
                return "No transcript files found!", None, None
            
            progress(0.3, desc=f"Loading {len(files)} files...")
            self.messages, self.conversations = self.loader.load_all_files(show_progress=False)
            
            # Build index in background thread for non-blocking UI
            progress(0.7, desc="Building search index (background)...")
            self.indexing_status = "Building index..."
            
            def build_index_background():
                try:
                    self.search_engine.index.build_index(self.messages, self.conversations)
                    self.indexing_status = "Index ready!"
                except Exception as e:
                    self.indexing_status = f"Index error: {e}"
                    logger.error(f"Background indexing failed: {e}")
            
            self.indexing_thread = threading.Thread(target=build_index_background)
            self.indexing_thread.daemon = True
            self.indexing_thread.start()
            
            progress(0.9, desc="Calculating statistics...")
            self.stats = self.loader.get_statistics()
            
            self.is_loaded = True
            progress(1.0, desc="Complete!")
            
            # Create statistics display
            stats_html = self._create_stats_html()
            
            # Create summary message
            summary = f"""
            ✅ Successfully loaded transcripts!
            
            📊 Summary:
            • {self.stats['total_files']} files processed
            • {self.stats['total_messages']:,} messages
            • {self.stats['total_conversations']} conversations
            • {self.stats['total_tool_calls']:,} tool calls
            • {len(self.stats['unique_tools'])} unique tools
            
            🔍 Search index: {self.indexing_status}
            """
            
            return summary, stats_html, self._create_overview_charts()
            
        except Exception as e:
            logger.error(f"Failed to load transcripts: {e}")
            return f"❌ Error loading transcripts: {str(e)}", None, None
    
    def search_transcripts(self, 
                          query_text: str,
                          search_mode: str,
                          search_fields: List[str],
                          role_filter: str,
                          date_from: Optional[str],
                          date_to: Optional[str],
                          tool_filter: Optional[str],
                          limit: int,
                          min_score: float,
                          progress=gr.Progress()) -> Tuple[str, str, Any]:
        """Search through transcripts with caching and debouncing.
        
        Returns:
            Tuple of (results_html, stats, export_data)
        """
        if not self.is_loaded:
            return "⚠️ Please load transcripts first!", "", None
        
        if not query_text:
            return "⚠️ Please enter a search query!", "", None
        
        # Wait for index to be ready if still building
        if self.indexing_thread and self.indexing_thread.is_alive():
            progress(0.05, desc="Waiting for index to complete...")
            self.indexing_thread.join(timeout=5.0)  # Wait max 5 seconds
            if self.indexing_thread.is_alive():
                return "⚠️ Search index still building, please try again in a moment.", "", None
        
        try:
            # Create cache key for this query
            cache_key = hashlib.md5(f"{query_text}:{search_mode}:{search_fields}:{role_filter}:{date_from}:{date_to}:{tool_filter}:{limit}:{min_score}".encode()).hexdigest()
            
            # Check cache first
            if cache_key in self.search_cache:
                cached_result, cached_time = self.search_cache[cache_key]
                # Use cache if less than 5 minutes old
                if time.time() - cached_time < 300:
                    self.cache_hits += 1
                    progress(1.0, desc=f"Cache hit! (Total hits: {self.cache_hits})")
                    return cached_result
            
            self.cache_misses += 1
            
            progress(0.1, desc="Preparing search...")
            
            # Create search query
            mode_map = {
                "Fuzzy Match": SearchMode.FUZZY,
                "Exact Match": SearchMode.EXACT,
                "Regex": SearchMode.REGEX
            }
            
            # Parse role filter
            role = None
            if role_filter and role_filter != "All":
                role_map = {
                    "User": MessageRole.USER,
                    "Assistant": MessageRole.ASSISTANT
                }
                role = role_map.get(role_filter)
            
            # Parse dates
            date_from_dt = datetime.fromisoformat(date_from) if date_from else None
            date_to_dt = datetime.fromisoformat(date_to) if date_to else None
            
            # Parse tool filter
            tools = [t.strip() for t in tool_filter.split(",")] if tool_filter else None
            
            query = SearchQuery(
                text=query_text,
                mode=mode_map[search_mode],
                fields=search_fields if search_fields else ['content'],
                role_filter=role,
                date_from=date_from_dt,
                date_to=date_to_dt,
                tool_filter=tools,
                limit=limit,
                min_score=min_score
            )
            
            progress(0.3, desc="Searching...")
            results = self.search_engine.search(query)
            
            progress(0.7, desc="Formatting results...")
            
            if not results:
                return "No results found for your query.", "", None
            
            # Format results
            results_html = self._format_search_results(results)
            
            # Create search statistics
            cache_ratio = self.cache_hits / (self.cache_hits + self.cache_misses) * 100 if (self.cache_hits + self.cache_misses) > 0 else 0
            stats = f"""
            📊 Search Statistics:
            • Found {len(results)} results
            • Search mode: {search_mode}
            • Fields searched: {', '.join(search_fields)}
            • Filters applied: {self._get_active_filters(query)}
            
            💾 Cache Performance:
            • Cache hits: {self.cache_hits}
            • Cache misses: {self.cache_misses}
            • Hit ratio: {cache_ratio:.1f}%
            • Cached queries: {len(self.search_cache)}
            """
            
            # Prepare export data
            export_data = self._prepare_export_data(results)
            
            progress(1.0, desc="Complete!")
            
            # Cache the results
            result_tuple = (results_html, stats, export_data)
            self.search_cache[cache_key] = (result_tuple, time.time())
            
            # Clean old cache entries (keep only last 100)
            if len(self.search_cache) > 100:
                # Remove oldest entries
                sorted_cache = sorted(self.search_cache.items(), key=lambda x: x[1][1])
                for key, _ in sorted_cache[:len(self.search_cache) - 100]:
                    del self.search_cache[key]
            
            return results_html, stats, export_data
            
        except Exception as e:
            logger.error(f"Search failed: {e}")
            return f"❌ Search error: {str(e)}", "", None
    
    def _create_stats_html(self) -> str:
        """Create HTML for statistics display."""
        if not self.stats:
            return ""
        
        # Use a container with explicit grid styling
        html = """
        <div class="stats-grid-container" style="display: grid !important; grid-template-columns: repeat(3, 1fr) !important; gap: 1rem !important; width: 100% !important;">
        """
        
        stat_items = [
            ("Total Messages", self.stats['total_messages'], "📨"),
            ("Conversations", self.stats['total_conversations'], "💬"),
            ("Tool Calls", self.stats['total_tool_calls'], "🔧"),
            ("Unique Tools", len(self.stats['unique_tools']), "🛠️"),
            ("User Messages", self.stats['user_messages'], "👤"),
            ("Assistant Messages", self.stats['assistant_messages'], "🤖")
        ]
        
        for label, value, icon in stat_items:
            html += f"""
            <div class="stat-card" style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 1.5rem; border-radius: 12px; text-align: center; min-height: 150px; display: flex; flex-direction: column; justify-content: center;">
                <div style="font-size: 2rem; margin-bottom: 0.5rem;">{icon}</div>
                <div class="stat-number" style="font-size: 2rem; font-weight: bold; margin-bottom: 0.5rem;">{value:,}</div>
                <div class="stat-label" style="font-size: 0.875rem; opacity: 0.9;">{label}</div>
            </div>
            """
        
        html += "</div>"
        
        # Add responsive CSS for smaller screens
        html += """
        <style>
        @media (max-width: 768px) {
            .stats-grid-container {
                grid-template-columns: repeat(2, 1fr) !important;
            }
        }
        @media (max-width: 480px) {
            .stats-grid-container {
                grid-template-columns: 1fr !important;
            }
        }
        </style>
        """
        
        return html
    
    def _create_overview_charts(self) -> Dict[str, Any]:
        """Create overview charts for the dashboard."""
        if not self.is_loaded:
            return {}
        
        charts = {}
        
        # Tool usage chart
        tool_stats = self.search_engine.get_tool_usage_stats()
        if tool_stats:
            top_tools = dict(list(tool_stats.items())[:10])
            fig_tools = go.Figure(data=[
                go.Bar(
                    x=list(top_tools.values()),
                    y=list(top_tools.keys()),
                    orientation='h',
                    marker=dict(color='#667eea')
                )
            ])
            fig_tools.update_layout(
                title="Top 10 Most Used Tools",
                xaxis_title="Usage Count",
                yaxis_title="Tool Name",
                height=400,
                margin=dict(l=20, r=20, t=40, b=20)
            )
            charts['tools'] = fig_tools
        
        # Messages over time
        dates = {}
        for msg in self.messages:
            date = msg.timestamp.date()
            dates[date] = dates.get(date, 0) + 1
        
        if dates:
            sorted_dates = sorted(dates.items())
            fig_timeline = go.Figure(data=[
                go.Scatter(
                    x=[d[0] for d in sorted_dates],
                    y=[d[1] for d in sorted_dates],
                    mode='lines+markers',
                    line=dict(color='#764ba2', width=2),
                    marker=dict(size=6)
                )
            ])
            fig_timeline.update_layout(
                title="Message Activity Over Time",
                xaxis_title="Date",
                yaxis_title="Number of Messages",
                height=400,
                margin=dict(l=20, r=20, t=40, b=20)
            )
            charts['timeline'] = fig_timeline
        
        # Model usage pie chart
        model_stats = self.search_engine.get_model_usage_stats()
        if model_stats:
            fig_models = go.Figure(data=[
                go.Pie(
                    labels=list(model_stats.keys()),
                    values=list(model_stats.values()),
                    hole=0.3
                )
            ])
            fig_models.update_layout(
                title="Model Usage Distribution",
                height=400,
                margin=dict(l=20, r=20, t=40, b=20)
            )
            charts['models'] = fig_models
        
        return charts
    
    def _format_search_results(self, results: List) -> str:
        """Format search results as HTML with expandable cards using details/summary."""
        if not results:
            return "<p>No results found.</p>"
        
        html = "<div class='search-results'>"
        
        for i, result in enumerate(results, 1):
            msg = result.message
            conv = result.conversation
            
            # Determine role styling with original gradient colors
            if msg.role.value == "user":
                role_style = "background: #4f46e5; color: white;"
                role_text = "USER"
            else:
                role_style = "background: #ec4899; color: white;"
                role_text = "ASSISTANT"
            
            # Format timestamp
            timestamp = msg.timestamp.strftime("%Y-%m-%d %H:%M:%S")
            
            # Get content snippet with highlighting
            content_snippet = result.get_context_snippet(500)
            
            # Escape content for safe HTML display
            import html as html_module
            full_content = html_module.escape(msg.content)
            content_snippet_escaped = html_module.escape(content_snippet)
            
            # Format tool calls with yellow badge styling
            tools_html = ""
            if msg.tool_calls:
                tools = ", ".join([f"<span style='background: #f59e0b; color: white; padding: 0.25rem 0.5rem; border-radius: 0.25rem; font-size: 0.75rem; font-weight: 600; display: inline-block; margin-right: 0.25rem;'>{tc.tool_name}</span>" 
                                 for tc in msg.tool_calls])
                tools_html = f"<div style='margin-top: 0.75rem;'><strong>Tools:</strong> {tools}</div>"
            
            # Session info
            session_info = f"Session: {msg.session_id[:8]}..."
            
            # Score badge
            score_color = "#10b981" if result.score > 0.7 else "#f59e0b" if result.score > 0.4 else "#ef4444"
            score_html = f"<span style='color: {score_color}; font-weight: bold;'>Score: {result.score:.2f}</span>"
            
            # Card with hover glow effect
            html += f"""
            <details style='background: #1f2937; border-left: 4px solid #4f46e5; margin-bottom: 1rem; border-radius: 0.5rem; box-shadow: 0 1px 3px rgba(0,0,0,0.1); transition: all 0.3s ease; cursor: pointer;' 
                     onmouseover="this.style.boxShadow='0 0 20px rgba(79, 70, 229, 0.4)'; this.style.transform='translateY(-2px)'" 
                     onmouseout="this.style.boxShadow='0 1px 3px rgba(0,0,0,0.1)'; this.style.transform='translateY(0)'">
                <summary style='padding: 1.25rem; list-style: none; cursor: pointer;'>
                    <div style='display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.75rem;'>
                        <div>
                            <span style='{role_style} padding: 0.25rem 0.75rem; border-radius: 0.375rem; font-size: 0.75rem; font-weight: 600; display: inline-block;'>{role_text}</span>
                            <span style='color: #9ca3af; margin-left: 1rem; font-weight: 500;'>{timestamp}</span>
                            <span style='color: #6b7280; margin-left: 0.5rem; font-size: 0.875rem;'>{session_info}</span>
                        </div>
                        <div>{score_html}</div>
                    </div>
                    
                    <!-- Snippet always visible -->
                    <div style='margin-top: 0.75rem;'>
                        <pre style='white-space: pre-wrap; font-family: inherit; color: #e5e7eb; line-height: 1.6;'>{content_snippet_escaped}</pre>
                    </div>
                    
                    {tools_html}
                    <div style='margin-top: 0.75rem; color: #9ca3af; font-size: 0.875rem; font-style: italic;'>
                        Matched in: {', '.join(result.matched_fields)}
                    </div>
                </summary>
                
                <!-- Expanded content -->
                <div style='border-top: 2px solid #374151; padding: 1rem 1.25rem; background: #111827;'>
                    <pre style='white-space: pre-wrap; font-family: inherit; background: #0f172a; padding: 1rem; border-radius: 0.375rem; max-height: 600px; overflow-y: auto; color: #e5e7eb; border: 1px solid #374151;'>{full_content}</pre>
                </div>
            </details>
            """
        
        html += "</div>"
        return html
    
    def _get_active_filters(self, query: SearchQuery) -> str:
        """Get a string describing active filters."""
        filters = []
        
        if query.role_filter:
            filters.append(f"Role: {query.role_filter.value}")
        if query.date_from:
            filters.append(f"From: {query.date_from.strftime('%Y-%m-%d')}")
        if query.date_to:
            filters.append(f"To: {query.date_to.strftime('%Y-%m-%d')}")
        if query.tool_filter:
            filters.append(f"Tools: {', '.join(query.tool_filter)}")
        if query.model_filter:
            filters.append(f"Model: {query.model_filter}")
        
        return ", ".join(filters) if filters else "None"
    
    def _prepare_export_data(self, results: List) -> List[Dict]:
        """Prepare search results for export."""
        export_data = []
        
        for result in results:
            msg = result.message
            export_data.append({
                'timestamp': msg.timestamp.isoformat(),
                'session_id': msg.session_id,
                'role': msg.role.value,
                'content': msg.content,
                'score': result.score,
                'matched_fields': ', '.join(result.matched_fields),
                'tools': ', '.join([tc.tool_name for tc in msg.tool_calls]),
                'model': msg.model or ''
            })
        
        return export_data
    
    def export_results(self, results_data: List[Dict], format: str) -> str:
        """Export search results in various formats.
        
        Args:
            results_data: List of result dictionaries
            format: Export format (JSON, CSV, Markdown)
            
        Returns:
            File path of exported data
        """
        if not results_data:
            return "No results to export"
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        export_dir = Path("/tmp/transcript_exports")
        export_dir.mkdir(exist_ok=True)
        
        if format == "JSON":
            file_path = export_dir / f"search_results_{timestamp}.json"
            with open(file_path, 'w') as f:
                json.dump(results_data, f, indent=2, default=str)
        
        elif format == "CSV":
            file_path = export_dir / f"search_results_{timestamp}.csv"
            df = pd.DataFrame(results_data)
            df.to_csv(file_path, index=False)
        
        elif format == "Markdown":
            file_path = export_dir / f"search_results_{timestamp}.md"
            with open(file_path, 'w') as f:
                f.write("# Search Results\n\n")
                for i, result in enumerate(results_data, 1):
                    f.write(f"## Result {i}\n\n")
                    f.write(f"**Timestamp:** {result['timestamp']}\n\n")
                    f.write(f"**Role:** {result['role']}\n\n")
                    f.write(f"**Score:** {result['score']:.2f}\n\n")
                    f.write(f"**Content:**\n```\n{result['content']}\n```\n\n")
                    f.write("---\n\n")
        
        return str(file_path)


def create_interface():
    """Create the Gradio interface."""
    explorer = TranscriptExplorer()
    
    # Auto-load transcripts on startup
    print("🔄 Auto-loading transcripts on startup...")
    initial_chart = None
    try:
        result = explorer.load_transcripts()
        if len(result) == 3:
            summary, stats_html, charts = result
            initial_chart = charts.get('timeline') if charts else None
        else:
            summary, stats_html = result[0], result[1]
        print("✅ Transcripts loaded successfully!")
        initial_load_status = summary
        initial_stats = stats_html
    except Exception as e:
        print(f"⚠️ Failed to auto-load transcripts: {e}")
        initial_load_status = "Click 'Load Transcripts' to begin"
        initial_stats = None
    
    with gr.Blocks(title="Claude Code Transcript Explorer", css=CUSTOM_CSS) as app:
        # Header
        gr.HTML("""
        <div class="header-container">
            <h1 style="margin: 0; font-size: 2rem;">🔍 Claude Code Transcript Explorer</h1>
            <p style="margin-top: 0.5rem; opacity: 0.9;">
                Search, analyze, and explore your Claude Code conversation history
            </p>
        </div>
        """)
        
        with gr.Tabs() as tabs:
            # Data Loading Tab
            with gr.Tab("📁 Data Loading"):
                with gr.Row():
                    with gr.Column(scale=2):
                        load_btn = gr.Button("🔄 Reload Transcripts", variant="primary", elem_classes="primary-button")
                        load_status = gr.Markdown(initial_load_status if explorer.is_loaded else "")
                    
                    with gr.Column(scale=3):
                        stats_display = gr.HTML(initial_stats if explorer.is_loaded else "")
                
                # Overview charts placeholder
                charts_container = gr.Plot(label="Activity Overview", value=initial_chart)
            
            # Search Tab
            with gr.Tab("🔍 Search"):
                with gr.Row():
                    with gr.Column(scale=1):
                            # Search controls
                            search_input = gr.Textbox(
                                label="Search Query",
                                placeholder="Enter your search terms...",
                                lines=2
                            )
                            
                            search_mode = gr.Radio(
                                choices=["Fuzzy Match", "Exact Match", "Regex"],
                                value="Exact Match",
                                label="Search Mode"
                            )
                            
                            search_fields = gr.CheckboxGroup(
                                choices=["content", "session_id", "tool_calls"],
                                value=["content"],
                                label="Search In"
                            )
                            
                            # Filters
                            with gr.Accordion("🎯 Advanced Filters", open=False):
                                role_filter = gr.Dropdown(
                                    choices=["All", "User", "Assistant"],
                                    value="All",
                                    label="Message Role"
                                )
                                
                                with gr.Row():
                                    date_from = gr.Textbox(
                                        label="From Date",
                                        placeholder="YYYY-MM-DD"
                                    )
                                    date_to = gr.Textbox(
                                        label="To Date",
                                        placeholder="YYYY-MM-DD"
                                    )
                                
                                tool_filter = gr.Textbox(
                                    label="Tool Filter",
                                    placeholder="Comma-separated tool names"
                                )
                                
                                with gr.Row():
                                    limit = gr.Slider(
                                        minimum=10,
                                        maximum=500,
                                        value=100,
                                        step=10,
                                        label="Max Results"
                                    )
                                    min_score = gr.Slider(
                                        minimum=0.0,
                                        maximum=1.0,
                                        value=0.0,
                                        step=0.1,
                                        label="Min Score"
                                    )
                            
                            search_btn = gr.Button("🔍 Search", variant="primary", elem_classes="primary-button")
                    
                    with gr.Column(scale=3):
                        search_stats = gr.Markdown("")
                        search_results = gr.HTML("")
                        
                        with gr.Row():
                            export_format = gr.Dropdown(
                                choices=["JSON", "CSV", "Markdown"],
                                value="JSON",
                                label="Export Format"
                            )
                            export_btn = gr.Button("📥 Export Results")
                            export_status = gr.Textbox(label="Export Path", interactive=False)
            
            # Analytics Tab
            with gr.Tab("📊 Analytics"):
                with gr.Row():
                    tool_usage_chart = gr.Plot(label="Tool Usage Statistics")
                    model_usage_chart = gr.Plot(label="Model Distribution")
                
                with gr.Row():
                    timeline_chart = gr.Plot(label="Activity Timeline")
                
                analytics_refresh_btn = gr.Button("🔄 Refresh Analytics", variant="primary")
            
            # Help Tab
            with gr.Tab("❓ Help"):
                gr.Markdown("""
                ## 🚀 Getting Started
                
                1. **Load Data**: Go to the Data Loading tab and click "Load All Transcripts"
                2. **Search**: Use the Search tab to find specific conversations
                3. **Analyze**: View statistics and patterns in the Analytics tab
                
                ## 🔍 Search Modes
                
                - **Fuzzy Match**: Finds approximate matches (typo-tolerant)
                - **Exact Match**: Finds exact occurrences of your query
                - **Regex**: Use regular expressions for complex patterns
                
                ## 🎯 Search Tips
                
                - Use quotes for exact phrases: `"exact phrase"`
                - Combine filters for precise results
                - Use regex for pattern matching: `error.*failed`
                - Search in specific fields for targeted results
                
                ## 📊 Analytics
                
                The Analytics tab provides insights into:
                - Most frequently used tools
                - Model usage distribution
                - Conversation patterns over time
                - Session statistics
                
                ## 📥 Exporting Results
                
                Export your search results in multiple formats:
                - **JSON**: Structured data for programmatic use
                - **CSV**: For spreadsheet analysis
                - **Markdown**: Human-readable documentation
                """)
        
        # Event handlers
        results_data_state = gr.State([])
        
        def load_and_display():
            result = explorer.load_transcripts()
            # result already contains (summary, stats_html, charts_dict)
            if len(result) == 3:
                summary, stats_html, charts = result
                # Return the timeline chart for the overview
                overview_chart = charts.get('timeline') if charts else None
                return summary, stats_html, overview_chart
            else:
                return result[0], result[1], None
        
        def search_and_store(query, mode, fields, role, date_from, date_to, tools, limit, min_score):
            results_html, stats, export_data = explorer.search_transcripts(
                query, mode, fields, role, date_from, date_to, tools, limit, min_score
            )
            return results_html, stats, export_data
        
        def export_handler(data, format):
            if not data:
                return "No data to export"
            return explorer.export_results(data, format)
        
        def refresh_analytics():
            if not explorer.is_loaded:
                return None, None, None
            charts = explorer._create_overview_charts()
            return (
                charts.get('tools'),
                charts.get('models'),
                charts.get('timeline')
            )
        
        # Connect events
        load_btn.click(
            load_and_display,
            outputs=[load_status, stats_display, charts_container]
        )
        
        search_btn.click(
            search_and_store,
            inputs=[search_input, search_mode, search_fields, role_filter, 
                   date_from, date_to, tool_filter, limit, min_score],
            outputs=[search_results, search_stats, results_data_state]
        )
        
        export_btn.click(
            export_handler,
            inputs=[results_data_state, export_format],
            outputs=export_status
        )
        
        analytics_refresh_btn.click(
            refresh_analytics,
            outputs=[tool_usage_chart, model_usage_chart, timeline_chart]
        )
        
        # Load analytics charts on app startup
        app.load(
            refresh_analytics,
            outputs=[tool_usage_chart, model_usage_chart, timeline_chart]
        )
    
    return app


if __name__ == "__main__":
    app = create_interface()
    app.launch(
        server_name="0.0.0.0",
        server_port=7861,
        share=False,
        show_error=True
    )