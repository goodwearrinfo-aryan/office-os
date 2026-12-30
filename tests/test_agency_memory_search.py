import pytest
from datetime import datetime, timedelta
from office_os.agency.memory_search import _tokenize, _search_index, ask

def make_doc(content: str, timestamp: int):
    return {"content": content, "timestamp": timestamp}

def test_memory_search_basic():
    # Create test documents with known timestamps
    docs = [
        make_doc("Client meeting scheduled for next week", int((datetime.now() - timedelta(days=0)).timestamp())),
        make_doc("Budget proposal review meeting at 10am", int((datetime.now() - timedelta(days=1)).timestamp())),
        make_doc("Decision: approve budget proposal", int((datetime.now() - timedelta(days=2)).timestamp())),
        make_doc("Private note: sensitive info", int((datetime.now() - timedelta(days=3)).timestamp())),
    ]
    
    # Build index using provided index_callback
    index_map = {}
    def _index_callback(token: str, doc_idx: int):
        timestamp = docs[doc_idx].get('timestamp', 0)
        index_map.setdefault(token, []).append((doc_idx, timestamp))
    
    for idx, doc in enumerate(docs):
        content = doc['content']
        for token in _tokenize(content):
            _index_callback(token, idx)
    
    # Test _search_index with query
    query = "meeting budget"
    results = _search_index(index_map, query, docs, top_n=3)
    
    # Verify results contain expected documents
    assert len(results) <= 3
    # Check that results are from correct documents (by content)
    content_strings = [result[2] for result in results]  # Changed index 0 to 2 to get content
    assert any("meeting" in content for content in content_strings)
    assert any("budget" in content for content in content_strings)
    
    # Verify timestamps are in descending order (newest first)
    timestamps = [result[1] for result in results]
    assert all(timestamps[i] >= timestamps[i+1] for i in range(len(timestamps)-1))

def test_ask_function():
    # Create test documents
    docs = [
        make_doc("Client meeting at 10am", int((datetime.now() - timedelta(days=0)).timestamp())),
        make_doc("Budget proposal details", int((datetime.now() - timedelta(days=1)).timestamp())),
        make_doc("Decision made on budget", int((datetime.now() - timedelta(days=2)).timestamp())),
    ]
    
    # Mock get_content function
    def get_content(index):
        return docs[index]['content']
    
    # Test ask with query
    query = "when is the meeting"
    results = ask(query, docs, get_content)
    
    # Verify results
    assert len(results) <= 3
    # Check that content contains the answer
    content_strings = [result[0] for result in results]
    assert any("10am" in content for content in content_strings)
    
    # Verify timestamps are in descending order
    timestamps = [result[1] for result in results]
    assert all(timestamps[i] >= timestamps[i+1] for i in range(len(timestamps)-1))

def test_empty_query():
    docs = [make_doc("Some content", 1234567890)]
    def get_content(index):
        return docs[index]['content']
    
    results = ask("", docs, get_content)
    assert results == []

def test_no_matches():
    docs = [make_doc("No matching content", 1234567890)]
    def get_content(index):
        return docs[index]['content']
    
    results = ask("nonexistent", docs, get_content)
    assert results == []

def test_private_notes_functions():
    # Test that private note functions exist and are no-ops
    from office_os.agency.memory_search import _load_private_notes, _save_private_notes
    
    # These should not raise exceptions
    _load_private_notes("/tmp/private_notes")
    _save_private_notes("/tmp/private_notes", [])
    
    # Verify they return expected types
    notes = _load_private_notes("/tmp/private_notes")
    assert isinstance(notes, list)
    
    _save_private_notes("/tmp/private_notes", [])
    # Should not raise any exceptions
