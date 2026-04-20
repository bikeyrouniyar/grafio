"""Integration tests for API endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Create a test client with a temporary database."""
    monkeypatch.setenv("GRAFIO_SERVER__DB_PATH", str(tmp_path / "test.db"))
    from grafio.server.app import create_app

    app = create_app()
    with TestClient(app) as c:
        yield c


def test_health_endpoint(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["version"] == "0.1.0"


def test_index_start(client):
    resp = client.post(
        "/index/start",
        json={
            "repo_id": "test",
            "root_path": "/tmp/test",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "started"
    assert "job_id" in data


def test_index_status(client):
    resp = client.get("/index/status/nonexistent")
    assert resp.status_code == 200
    data = resp.json()
    assert data["stats"]["node_count"] == 0


def test_index_update_missing_repo(client):
    resp = client.post(
        "/index/update",
        json={
            "repo_id": "nonexistent",
            "changed_files": ["foo.py"],
        },
    )
    assert resp.status_code == 404


def test_graph_search(client):
    resp = client.post(
        "/graph/search",
        json={
            "repo_id": "test",
            "query": "anything",
        },
    )
    assert resp.status_code == 200
    assert resp.json() == []


def test_graph_node_not_found(client):
    resp = client.get("/graph/node/99999")
    assert resp.status_code == 404


def test_feedback_submit_uncached(client):
    """Feedback for unknown request_id returns 404."""
    resp = client.post(
        "/feedback/submit",
        json={
            "repo_id": "test",
            "request_id": "unknown",
            "rating": 2,
        },
    )
    assert resp.status_code == 404


def test_feedback_submit_cached(client):
    """Feedback for a cached request is accepted."""
    import asyncio
    import time

    from grafio.server.request_cache import CachedRequest

    # Ensure the repo exists (FK constraint)
    db = client.app.state.db
    loop = asyncio.new_event_loop()
    loop.run_until_complete(
        db.execute(
            "INSERT OR IGNORE INTO repositories (id, root_path) VALUES (?, ?)",
            ("test", "/tmp/test"),
        )
    )
    loop.run_until_complete(db.commit())
    loop.close()

    # Pre-populate the request cache
    cache = client.app.state.request_cache
    cache.store(
        "test-req-001",
        CachedRequest(
            query_text="explain this",
            anchor_node_id=1,
            context_node_ids=[2, 3],
            tier="local",
            response_time_ms=42,
            created_at=time.monotonic(),
        ),
    )

    resp = client.post(
        "/feedback/submit",
        json={
            "repo_id": "test",
            "request_id": "test-req-001",
            "rating": 2,
        },
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "accepted"


def test_feedback_summary(client):
    """Feedback summary endpoint returns counts."""
    resp = client.get("/feedback/summary/test")
    assert resp.status_code == 200
    data = resp.json()
    assert data["repo_id"] == "test"
    assert "total_feedback" in data


def test_context_query_no_node(client):
    """Context query for nonexistent location returns 404."""
    resp = client.post(
        "/context/query",
        json={
            "repo_id": "test",
            "file_path": "nonexistent.py",
            "cursor_line": 1,
            "query": "explain this",
        },
    )
    assert resp.status_code == 404


def test_impact_no_node(client):
    """Impact analysis for nonexistent node returns 404."""
    resp = client.post(
        "/context/impact",
        json={
            "repo_id": "test",
            "node_id": 9999,
        },
    )
    assert resp.status_code == 404
