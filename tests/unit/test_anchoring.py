"""Tests for symbol anchoring."""

from __future__ import annotations

import pytest
import pytest_asyncio

from grafio.db.connection import Database
from grafio.retriever.anchoring import (
    find_anchor_node,
    find_anchor_nodes_in_range,
)

REPO_ID = "test-repo"

SQL_INSERT_NODE = """INSERT INTO nodes
    (repo_id, kind, name, fq_name, file_path,
     start_line, end_line, language, content_hash)
    VALUES (?, ?, ?, ?, ?, ?, ?, 'python', ?)"""


@pytest_asyncio.fixture
async def seeded_db(db: Database):
    """Seed database with test nodes for anchoring tests."""
    await db.execute(
        "INSERT INTO repositories (id, root_path) VALUES (?, ?)",
        (REPO_ID, "/tmp/test"),
    )
    nodes = [
        (REPO_ID, "file", "service.py", "service.py",
         "service.py", 1, 100, "h1"),
        (REPO_ID, "class", "UserService", "service.UserService",
         "service.py", 5, 90, "h2"),
        (REPO_ID, "method", "get_user", "service.UserService.get_user",
         "service.py", 10, 25, "h3"),
        (REPO_ID, "method", "create_user",
         "service.UserService.create_user",
         "service.py", 30, 50, "h4"),
        (REPO_ID, "function", "helper", "utils.helper",
         "utils.py", 1, 10, "h5"),
    ]
    for n in nodes:
        await db.execute(SQL_INSERT_NODE, n)
    await db.commit()
    return db


@pytest.mark.asyncio
async def test_find_anchor_at_method(seeded_db):
    """Cursor inside a method should return the method, not the class."""
    node = await find_anchor_node(seeded_db, REPO_ID, "service.py", 15)
    assert node is not None
    assert node["name"] == "get_user"
    assert node["kind"] == "method"


@pytest.mark.asyncio
async def test_find_anchor_at_class_gap(seeded_db):
    """Cursor between methods should return the class."""
    node = await find_anchor_node(seeded_db, REPO_ID, "service.py", 28)
    assert node is not None
    assert node["name"] == "UserService"
    assert node["kind"] == "class"


@pytest.mark.asyncio
async def test_find_anchor_between_class_and_file_end(seeded_db):
    """Cursor after class end but within file returns the file node."""
    node = await find_anchor_node(seeded_db, REPO_ID, "service.py", 95)
    assert node is not None
    assert node["kind"] == "file"


@pytest.mark.asyncio
async def test_find_anchor_outside_all(seeded_db):
    """Cursor outside file range returns None."""
    node = await find_anchor_node(
        seeded_db, REPO_ID, "nonexistent.py", 5
    )
    assert node is None


@pytest.mark.asyncio
async def test_find_anchor_different_file(seeded_db):
    node = await find_anchor_node(seeded_db, REPO_ID, "utils.py", 5)
    assert node is not None
    assert node["name"] == "helper"


@pytest.mark.asyncio
async def test_find_anchor_nodes_in_range(seeded_db):
    """Selection range overlapping two methods returns both."""
    nodes = await find_anchor_nodes_in_range(
        seeded_db, REPO_ID, "service.py", 10, 35
    )
    names = {n["name"] for n in nodes}
    assert "get_user" in names
    assert "create_user" in names


@pytest.mark.asyncio
async def test_find_anchor_nodes_range_ordered(seeded_db):
    """Results ordered by specificity (smallest span first)."""
    nodes = await find_anchor_nodes_in_range(
        seeded_db, REPO_ID, "service.py", 10, 50
    )
    assert len(nodes) >= 2
    spans = [n["end_line"] - n["start_line"] for n in nodes]
    assert spans == sorted(spans)
