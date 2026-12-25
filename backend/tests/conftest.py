import pytest


@pytest.fixture(autouse=True)
def no_live_knowledge_graph(monkeypatch, request):
    """Các test API không kết nối Neo4j thật; test riêng của đồ thị dùng FakeDB."""
    if request.module.__name__.endswith('test_knowledge_graph'):
        return
    from backend.app import knowledge_graph
    monkeypatch.setattr(knowledge_graph, 'lookup', lambda question, db=None: None)


LEARNING_TRACE = 'Learning Agent (test: tắt DQN)'


@pytest.fixture(autouse=True)
def no_live_dqn(monkeypatch, request):
    """Test API không nạp chính sách DQN thật (chậm, phụ thuộc file); test riêng của Learning Agent dùng policy giả."""
    if request.module.__name__.endswith('test_agent_tools'):
        return
    from backend.app import learning
    monkeypatch.setattr(learning, 'suggest', lambda covered, path, level='': (None, LEARNING_TRACE))


@pytest.fixture(autouse=True)
def fresh_rate_limit():
    """Các bài kiểm thử dùng chung một địa chỉ; chạy nhanh thì vượt 60 câu mỗi phút và nhận lỗi 429."""
    from backend.app.limiter import limiter
    limiter.requests.clear()
