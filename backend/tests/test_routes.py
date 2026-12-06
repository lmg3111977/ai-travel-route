import json

import pytest
from fastapi.testclient import TestClient

from app import main

BODY = {"duration": "full", "start_point": "namba", "budget": "mid",
        "companion": "solo", "themes": ["sight", "food"], "lesser_known": "mid"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "PLACE_INTERVAL_S", 0)
    return TestClient(main.app)


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if not line.startswith(":"))
        if "data" in fields:
            events.append((fields.get("event"), json.loads(fields["data"])))
    return events


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json() == {"ok": True}


def test_fake_stream_sends_accepted_then_five_places_then_done(client):
    r = client.post("/api/routes", json=BODY)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(r.text)
    names = [e for e, _ in events]
    assert names[0] == "accepted"
    assert names.count("place") == 5
    assert names[-1] == "done"
    assert all(e == d["type"] for e, d in events)  # SSE 이름 = 판별 필드
    rec_id = events[0][1]["rec_id"]
    assert events[-1][1] == {"type": "done", "rec_id": rec_id, "fallback": False}


def test_invalid_request_is_422_before_stream(client):
    r = client.post("/api/routes", json={**BODY, "themes": []})
    assert r.status_code == 422


def test_cors_allows_only_listed_origins(client):
    ok = client.options("/api/routes", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.options("/api/routes", headers={
        "Origin": "https://evil.workers.dev", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers


def test_allowed_origins_parsing():
    assert main.parse_origins(" https://a.dev , http://localhost:5173 ,") == [
        "https://a.dev", "http://localhost:5173"]


def test_route_event_over_sse_uses_from():
    from fastapi import FastAPI
    from fastapi.sse import EventSourceResponse
    from app.contract import Leg, RouteEvent
    probe = FastAPI()

    @probe.get("/s", response_class=EventSourceResponse)
    async def s():
        yield main.sse(RouteEvent(order=["a"], legs=[Leg(**{
            "from": "start", "to": "a", "mode": "walk", "minutes": 1,
            "meters": 1, "estimated": False})], timeline=[]))

    (_, data), = parse_sse(TestClient(probe).get("/s").text)
    assert data["legs"][0]["from"] == "start"


def test_cloud_run_requires_allowed_origins():
    with pytest.raises(RuntimeError):
        main.allowed_origins({"K_SERVICE": "api"})
    assert main.allowed_origins({"K_SERVICE": "api", "ALLOWED_ORIGINS": "https://a.dev"}) == ["https://a.dev"]
    assert main.allowed_origins({}) == ["http://localhost:5173"]
