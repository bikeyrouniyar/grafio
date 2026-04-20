"""Integration tests for the full context retrieval pipeline."""

from __future__ import annotations

from pathlib import Path

import pytest
import pytest_asyncio

from grafio.config import RetrievalConfig
from grafio.db.connection import Database
from grafio.retriever.retriever import Retriever
from grafio.server.schemas import ContextQueryRequest, ImpactAnalysisRequest, QueryOptions

REPO_ID = "test-repo"


async def _seed_graph(db: Database, root_path: Path):
    """Build a realistic mini-graph: service -> repo -> model, with a test."""
    await db.execute(
        "INSERT INTO repositories (id, root_path) VALUES (?, ?)",
        (REPO_ID, str(root_path)),
    )

    nodes = [
        (1, "class", "UserService", "app.UserService", "app/service.py", 1, 50),
        (2, "method", "get_user", "app.UserService.get_user", "app/service.py", 10, 25),
        (3, "method", "create_user", "app.UserService.create_user", "app/service.py", 30, 48),
        (4, "class", "UserRepo", "app.UserRepo", "app/repo.py", 1, 40),
        (5, "method", "find_by_id", "app.UserRepo.find_by_id", "app/repo.py", 5, 15),
        (6, "class", "User", "app.User", "app/model.py", 1, 20),
        (7, "function", "test_get_user", "tests.test_get_user", "tests/test_service.py", 1, 15),
    ]
    for nid, kind, name, fq, fp, sl, el in nodes:
        await db.execute(
            """INSERT INTO nodes (id, repo_id, kind, name, fq_name, file_path,
               start_line, end_line, language, content_hash, is_test)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'python', 'h', ?)""",
            (nid, REPO_ID, kind, name, fq, fp, sl, el, 1 if "test" in name else 0),
        )

    edges = [
        (1, 4, "CALLS"),      # UserService -> UserRepo
        (2, 5, "CALLS"),      # get_user -> find_by_id
        (3, 5, "CALLS"),      # create_user -> find_by_id
        (5, 6, "USES_TYPE"),  # find_by_id -> User
        (1, 2, "OWNS"),       # UserService owns get_user
        (1, 3, "OWNS"),       # UserService owns create_user
        (7, 2, "TESTS"),      # test_get_user tests get_user
    ]
    for src, dst, kind in edges:
        await db.execute(
            """INSERT INTO edges (repo_id, src_node_id, dst_node_id, kind, confidence, weight)
               VALUES (?, ?, ?, ?, 'high', 1.0)""",
            (REPO_ID, src, dst, kind),
        )
    await db.commit()

    # Create source files
    for fp in ["app/service.py", "app/repo.py", "app/model.py", "tests/test_service.py"]:
        full = root_path / fp
        full.parent.mkdir(parents=True, exist_ok=True)
        lines = [f"# {fp} line {i}" for i in range(1, 60)]
        full.write_text("\n".join(lines))


@pytest_asyncio.fixture
async def retriever(db: Database, tmp_path):
    await _seed_graph(db, tmp_path)
    config = RetrievalConfig()
    return Retriever(db=db, config=config, root_paths={REPO_ID: tmp_path})


@pytest.mark.asyncio
async def test_local_query(retriever):
    """LOCAL tier query should return limited context."""
    req = ContextQueryRequest(
        repo_id=REPO_ID,
        file_path="app/service.py",
        cursor_line=15,
        query="explain this method",
    )
    resp = await retriever.query(req)
    assert resp.tier == "local"
    assert resp.anchor.fq_name == "app.UserService.get_user"
    assert len(resp.nodes) >= 1


@pytest.mark.asyncio
async def test_neighborhood_query(retriever):
    """NEIGHBORHOOD tier should find related symbols."""
    req = ContextQueryRequest(
        repo_id=REPO_ID,
        file_path="app/service.py",
        cursor_line=15,
        query="how does authentication work?",
    )
    resp = await retriever.query(req)
    assert resp.tier == "neighborhood"
    node_names = {n.name for n in resp.nodes}
    # Should include the anchor and some neighbors
    assert "get_user" in node_names


@pytest.mark.asyncio
async def test_cross_cutting_query(retriever):
    """CROSS_CUTTING tier should traverse deeper and in both directions."""
    req = ContextQueryRequest(
        repo_id=REPO_ID,
        file_path="app/repo.py",
        cursor_line=10,
        query="who uses find_by_id? what is the impact?",
    )
    resp = await retriever.query(req)
    assert resp.tier == "cross_cutting"
    assert resp.stats.total_candidates > 0


@pytest.mark.asyncio
async def test_tier_override(retriever):
    """Explicit tier override should be respected."""
    req = ContextQueryRequest(
        repo_id=REPO_ID,
        file_path="app/service.py",
        cursor_line=15,
        query="who uses this?",
        options=QueryOptions(tier="local"),
    )
    resp = await retriever.query(req)
    assert resp.tier == "local"


@pytest.mark.asyncio
async def test_token_budget_limits_candidates(retriever):
    """A tight budget should still include the anchor but limit extra candidates."""
    req = ContextQueryRequest(
        repo_id=REPO_ID,
        file_path="app/service.py",
        cursor_line=15,
        query="explain this",
        options=QueryOptions(max_token_budget=500),
    )
    resp = await retriever.query(req)
    # Budget should cap total context; anchor is always included
    assert resp.stats.nodes_returned >= 1
    assert resp.stats.estimated_tokens <= 600  # some slack for anchor


@pytest.mark.asyncio
async def test_response_has_all_fields(retriever):
    """Verify response matches schema."""
    req = ContextQueryRequest(
        repo_id=REPO_ID,
        file_path="app/service.py",
        cursor_line=15,
        query="explain this",
    )
    resp = await retriever.query(req)
    assert resp.request_id
    assert resp.tier
    assert resp.anchor.node_id > 0
    assert resp.high_level_summary
    assert resp.stats.query_time_ms >= 0


@pytest.mark.asyncio
async def test_no_node_raises(retriever):
    """Query for a location with no node should raise ValueError."""
    req = ContextQueryRequest(
        repo_id=REPO_ID,
        file_path="nonexistent.py",
        cursor_line=1,
        query="explain",
    )
    with pytest.raises(ValueError, match="No node found"):
        await retriever.query(req)


@pytest.mark.asyncio
async def test_impact_analysis_by_node_id(retriever):
    """Impact analysis should find dependents."""
    req = ImpactAnalysisRequest(repo_id=REPO_ID, node_id=5)  # find_by_id
    resp = await retriever.impact_analysis(req)
    assert resp.target_node.fq_name == "app.UserRepo.find_by_id"
    # get_user and create_user both call find_by_id
    impacted_names = {n.fq_name for n in resp.impacted_nodes}
    assert "app.UserService.get_user" in impacted_names
    assert "app.UserService.create_user" in impacted_names


@pytest.mark.asyncio
async def test_impact_analysis_by_symbol(retriever):
    """Impact analysis by symbol name."""
    req = ImpactAnalysisRequest(repo_id=REPO_ID, symbol="app.UserRepo.find_by_id")
    resp = await retriever.impact_analysis(req)
    assert len(resp.impacted_nodes) >= 2


@pytest.mark.asyncio
async def test_impact_analysis_missing_raises(retriever):
    """Impact analysis for nonexistent node should raise."""
    req = ImpactAnalysisRequest(repo_id=REPO_ID, node_id=9999)
    with pytest.raises(ValueError, match="not found"):
        await retriever.impact_analysis(req)
