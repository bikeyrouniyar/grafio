"""Tests that BFS traversal does not return sibling methods via OWNS."""

from __future__ import annotations

import pytest
import pytest_asyncio

from grafio.db.connection import Database
from grafio.retriever.graph_traversal import traverse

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
async def sibling_graph(db: Database):
    """Create a class with 5 methods, method_a calls external_func.

    Graph:
      ClassA (id=1)
        ├── method_a (id=2) — the anchor
        ├── method_b (id=3) — sibling
        ├── method_c (id=4) — sibling
        ├── method_d (id=5) — sibling
        └── method_e (id=6) — sibling
      ExternalService.doWork (id=7) — method_a calls this
    """
    await db.execute(
        "INSERT INTO repositories (id, root_path) VALUES (?, ?)",
        (REPO_ID, "/tmp"),
    )
    await _insert_node(db, 1, "ClassA", kind="class")
    await _insert_node(db, 2, "method_a", kind="method")
    await _insert_node(db, 3, "method_b", kind="method")
    await _insert_node(db, 4, "method_c", kind="method")
    await _insert_node(db, 5, "method_d", kind="method")
    await _insert_node(db, 6, "method_e", kind="method")
    await _insert_node(db, 7, "doWork", kind="method", file_path="b.py")

    # OWNS edges: ClassA → methods
    await _insert_edge(db, 1, 2, "OWNS")
    await _insert_edge(db, 1, 3, "OWNS")
    await _insert_edge(db, 1, 4, "OWNS")
    await _insert_edge(db, 1, 5, "OWNS")
    await _insert_edge(db, 1, 6, "OWNS")

    # CALLS edge: method_a → doWork
    await _insert_edge(db, 2, 7, "CALLS")

    await db.commit()
    return db


@pytest.mark.asyncio
async def test_does_not_return_sibling_methods(sibling_graph):
    """When querying a method, other methods in the same class should not appear."""
    candidates = await traverse(sibling_graph, REPO_ID, anchor_ids=[2], max_depth=2)

    candidate_ids = {c.node["id"] for c in candidates}

    # ExternalService.doWork SHOULD be found (method_a calls it)
    assert 7 in candidate_ids, "doWork should be in results (method_a calls it)"

    # ClassA MAY be found (as the parent class — that's okay, it's context)
    # But sibling methods should NOT be found
    assert 3 not in candidate_ids, "method_b (sibling) should not be in results"
    assert 4 not in candidate_ids, "method_c (sibling) should not be in results"
    assert 5 not in candidate_ids, "method_d (sibling) should not be in results"
    assert 6 not in candidate_ids, "method_e (sibling) should not be in results"


@pytest.mark.asyncio
async def test_still_finds_called_methods(sibling_graph):
    """Direct CALLS edges should still work fine."""
    candidates = await traverse(sibling_graph, REPO_ID, anchor_ids=[2], max_depth=1)

    candidate_names = {c.node["name"] for c in candidates}
    assert "doWork" in candidate_names


@pytest.mark.asyncio
async def test_parent_class_found_at_depth_0(sibling_graph):
    """From anchor method, we should find the parent class via OWNS (incoming)."""
    candidates = await traverse(sibling_graph, REPO_ID, anchor_ids=[2], max_depth=1)

    candidate_names = {c.node["name"] for c in candidates}
    assert "ClassA" in candidate_names
