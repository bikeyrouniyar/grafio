"""Tests for Pydantic request/response schemas."""

from __future__ import annotations

from grafio.server.schemas import (
    ContextQueryRequest,
    FeedbackRequest,
    GraphSearchRequest,
    HealthResponse,
    ImpactAnalysisRequest,
    IndexStartRequest,
    QueryOptions,
)


def test_context_query_request_defaults():
    req = ContextQueryRequest(repo_id="r1", file_path="src/main.py", query="what does this do")
    assert req.options.max_nodes == 25
    assert req.options.tier == "auto"
    assert req.selection is None
    assert req.cursor_line is None


def test_context_query_request_custom_options():
    req = ContextQueryRequest(
        repo_id="r1",
        file_path="src/main.py",
        query="callers",
        options=QueryOptions(max_nodes=10, depth=3, tier="neighborhood"),
    )
    assert req.options.max_nodes == 10
    assert req.options.depth == 3


def test_index_start_request():
    req = IndexStartRequest(repo_id="myrepo", root_path="/home/user/project")
    assert req.force is False
    assert req.languages is None


def test_impact_analysis_request():
    req = ImpactAnalysisRequest(repo_id="r1", symbol="MyClass.method")
    assert req.depth == 3
    assert req.node_id is None


def test_graph_search_request():
    req = GraphSearchRequest(repo_id="r1", query="UserService")
    # Default lowered from 20 → 5 (see GraphSearchRequest): top-5 answers most
    # queries and avoids the ~2-3× downstream cost of 20 candidates.
    assert req.limit == 5
    assert req.kinds is None


def test_feedback_request():
    req = FeedbackRequest(repo_id="r1", request_id="abc-123", rating=2)
    assert req.rating == 2


def test_health_response_serialization():
    resp = HealthResponse(status="ok", version="0.1.0", uptime_seconds=42.5, repos=[])
    data = resp.model_dump()
    assert data["status"] == "ok"
    assert data["repos"] == []
