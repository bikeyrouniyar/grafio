"""Tests for graph traversal."""

from __future__ import annotations

import pytest
import pytest_asyncio

from grafio.db.connection import Database
from grafio.retriever.graph_traversal import traverse, traverse_reverse

REPO_ID = "test-repo"


async def _insert_node(
    db, node_id, name, kind="function",
    file_path="a.py", start=1, end=10, is_test=0,
):
    await db.execute(
        """INSERT INTO nodes (id, repo_id, kind, name, fq_name,
           file_path, start_line, end_line, language,
           content_hash, is_test)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'python', 'h', ?)""",
        (node_id, REPO_ID, kind, name, f"mod.{name}",
         file_path, start, end, is_test),
    )


async def _insert_edge(
    db, src, dst, kind="CALLS", confidence="high", weight=1.0,
):
    await db.execute(
        """INSERT INTO edges
           (repo_id, src_node_id, dst_node_id, kind,
            confidence, weight)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (REPO_ID, src, dst, kind, confidence, weight),
    )


@pytest_asyncio.fixture
async def graph_db(db: Database):
    """Create a simple graph: A -> B -> C, A -> D, E tests A."""
    await db.execute(
        "INSERT INTO repositories (id, root_path) VALUES (?, ?)",
        (REPO_ID, "/tmp"),
    )
    await _insert_node(db, 1, "func_a")
    await _insert_node(db, 2, "func_b")
    await _insert_node(db, 3, "func_c")
    await _insert_node(db, 4, "func_d")
    await _insert_node(db, 5, "test_a", kind="function", is_test=1)

    await _insert_edge(db, 1, 2, "CALLS")
    await _insert_edge(db, 2, 3, "CALLS")
    await _insert_edge(db, 1, 4, "USES_TYPE")
    await _insert_edge(db, 5, 1, "TESTS")
    await db.commit()
    return db


@pytest.mark.asyncio
async def test_traverse_depth_1(graph_db):
    """Depth 1 from A should find B and D."""
    candidates = await traverse(graph_db, REPO_ID, [1], max_depth=1)
    names = {c.node["name"] for c in candidates}
    assert "func_b" in names
    assert "func_d" in names
    assert "func_c" not in names  # too deep


@pytest.mark.asyncio
async def test_traverse_depth_2(graph_db):
    """Depth 2 from A should find B, D, and C."""
    candidates = await traverse(graph_db, REPO_ID, [1], max_depth=2)
    names = {c.node["name"] for c in candidates}
    assert "func_b" in names
    assert "func_c" in names
    assert "func_d" in names


@pytest.mark.asyncio
async def test_traverse_excludes_tests_by_default(graph_db):
    """Tests should be excluded unless explicitly included."""
    candidates = await traverse(graph_db, REPO_ID, [1], max_depth=1)
    names = {c.node["name"] for c in candidates}
    assert "test_a" not in names


@pytest.mark.asyncio
async def test_traverse_includes_tests_when_requested(graph_db):
    """Tests should be included when include_tests=True."""
    candidates = await traverse(
        graph_db, REPO_ID, [1], max_depth=1, include_tests=True,
    )
    names = {c.node["name"] for c in candidates}
    assert "test_a" in names


@pytest.mark.asyncio
async def test_traverse_max_candidates(graph_db):
    """Should respect max_candidates limit."""
    candidates = await traverse(
        graph_db, REPO_ID, [1], max_depth=2, max_candidates=1,
    )
    assert len(candidates) <= 1


@pytest.mark.asyncio
async def test_traverse_records_distance(graph_db):
    """Candidates should have correct distance from anchor."""
    candidates = await traverse(graph_db, REPO_ID, [1], max_depth=2)
    by_name = {c.node["name"]: c for c in candidates}
    assert by_name["func_b"].distance == 1
    assert by_name["func_c"].distance == 2


@pytest.mark.asyncio
async def test_traverse_reverse(graph_db):
    """Reverse traversal from B should find A (A calls B)."""
    candidates, _ = await traverse_reverse(
        graph_db, REPO_ID, 2, max_depth=2,
    )
    names = {c.node["name"] for c in candidates}
    assert "func_a" in names


@pytest.mark.asyncio
async def test_traverse_reverse_depth(graph_db):
    """Reverse from C: B at depth 1, A at depth 2."""
    candidates, _ = await traverse_reverse(
        graph_db, REPO_ID, 3, max_depth=2,
    )
    by_name = {c.node["name"]: c for c in candidates}
    assert by_name["func_b"].distance == 1
    assert by_name["func_a"].distance == 2


@pytest.mark.asyncio
async def test_traverse_reverse_caps_and_reports_truncation(db: Database):
    """When more callers exist than max_candidates, the extras are counted as
    truncated rather than silently dropped, and the cap is respected."""
    await db.execute(
        "INSERT INTO repositories (id, root_path) VALUES (?, ?)",
        (REPO_ID, "/tmp"),
    )
    # One target (id=1) with 10 direct callers.
    await _insert_node(db, 1, "hot_target")
    for i in range(2, 12):
        await _insert_node(db, i, f"caller_{i}")
        await _insert_edge(db, i, 1, "CALLS")
    await db.commit()

    candidates, truncated = await traverse_reverse(
        db, REPO_ID, 1, max_depth=1, max_candidates=4
    )
    assert len(candidates) == 4
    assert truncated == 6  # 10 callers - 4 surfaced


@pytest.mark.asyncio
async def test_traverse_reverse_carries_confidence(db: Database):
    """A low-confidence (name-matched) edge must surface as low confidence so
    the formatter can flag it as a verify-me caller."""
    await db.execute(
        "INSERT INTO repositories (id, root_path) VALUES (?, ?)",
        (REPO_ID, "/tmp"),
    )
    await _insert_node(db, 1, "target")
    await _insert_node(db, 2, "guess_caller")
    await _insert_edge(db, 2, 1, "CALLS", confidence="low")
    await db.commit()

    candidates, _ = await traverse_reverse(db, REPO_ID, 1, max_depth=1)
    by_name = {c.node["name"]: c for c in candidates}
    assert by_name["guess_caller"].max_edge_confidence == "low"


@pytest.mark.asyncio
async def test_traverse_no_duplicates(graph_db):
    """Each node should appear at most once."""
    candidates = await traverse(graph_db, REPO_ID, [1], max_depth=3)
    ids = [c.node["id"] for c in candidates]
    assert len(ids) == len(set(ids))
