"""Memory search utilities for Office agency decisions and notes.

This module provides functions to index documents and search for relevant passages.
All operations are performed on in-memory data structures to avoid external dependencies.
"""

import re
from collections import defaultdict
from datetime import datetime
from typing import List, Tuple, Dict, Any, Callable, Optional


def _tokenize(text: str) -> List[str]:
    """Split text into lowercase alphanumeric tokens."""
    return re.findall(r'\w+', text.lower())


def index(docs: List[Dict[str, Any]], index_callback: Callable[[str, int], None]) -> None:
    """Build a word index from document contents.

    Args:
        docs: List of documents, each containing 'content' and 'timestamp' fields.
        index_callback: Function called for each token with (token, doc_index).
    """
    for idx, doc in enumerate(docs):
        content = doc.get('content', '')
        timestamp = doc.get('timestamp', 0)
        for token in _tokenize(content):
            index_callback(token, idx)


def _search_index(
    index: Dict[str, List[Tuple[int, int]]],
    query: str,
    docs: List[Dict[str, Any]],
    top_n: int = 3
) -> List[Tuple[int, int, str]]:
    """Find top N document passages matching query tokens.

    Args:
        index: Word index mapping tokens to (doc_index, timestamp) tuples.
        query: Search query string.
        docs: List of documents to retrieve content from.
        top_n: Maximum number of results to return.

    Returns:
        List of (doc_index, timestamp, content) tuples.
    """
    tokens = _tokenize(query)
    if not tokens:
        return []

    # Collect all matching document passages
    candidates = []
    for token in tokens:
        if token in index:
            candidates.extend(index[token])

    if not candidates:
        return []

    # Sort by timestamp (newest first) and deduplicate by doc_index
    candidates.sort(key=lambda x: (-x[1], x[0]))
    unique_docs = {}
    for doc_idx, ts in candidates:
        if doc_idx not in unique_docs:
            unique_docs[doc_idx] = ts

    # Return top N results with content
    results = []
    for doc_idx, ts in unique_docs.items():
        content = docs[doc_idx].get('content', '')
        results.append((doc_idx, ts, content))
        if len(results) >= top_n:
            break
    return results


def ask(question: str, docs: List[Dict[str, Any]], get_content: Callable[[int], str]) -> List[Tuple[str, int, str]]:
    """Search for best passages answering the question.

    Args:
        question: Query string.
        docs: List of documents with 'content' and 'timestamp' fields.
        get_content: Function to retrieve document content by index.

    Returns:
        List of (content, timestamp, source_description) tuples.
    """
    # Build index
    index_map = defaultdict(list)
    
    def _index_callback(token: str, doc_idx: int):
        timestamp = docs[doc_idx].get('timestamp', 0)
        index_map[token].append((doc_idx, timestamp))
    
    for idx, doc in enumerate(docs):
        content = get_content(idx)
        for token in _tokenize(content):
            _index_callback(token, idx)
    
    # Search and format results
    raw_results = _search_index(index_map, question, docs, top_n=3)
    formatted_results = []
    for doc_idx, ts, content in raw_results:
        source_desc = f"document {doc_idx} at {datetime.fromtimestamp(ts).strftime('%Y-%m-%d')}"
        formatted_results.append((content, ts, source_desc))
    
    return formatted_results


def _load_private_notes(private_path: str) -> List[Dict[str, Any]]:
    """Load private notes from file (not implemented - placeholder for future use)."""
    # This function is intentionally left empty as private notes are managed externally
    return []


def _save_private_notes(private_path: str, notes: List[Dict[str, Any]]) -> None:
    """Save private notes to file (not implemented - placeholder for future use)."""
    # This function is intentionally left empty as private notes are managed externally
    pass
