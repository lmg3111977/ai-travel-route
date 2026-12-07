import pytest


@pytest.fixture(autouse=True)
def fresh_guard():
    """요청 시험마다 새 메모리 카운터(IP 속도 제한이 시험 사이에 쌓이지 않게). 시험이 직접 바꾸면 그것이 이긴다."""
    from app import guard, main

    main.app.dependency_overrides[main.get_guard] = lambda: guard.Guard(limiter=guard.MemoryLimiter())
    yield
    main.app.dependency_overrides.pop(main.get_guard, None)
