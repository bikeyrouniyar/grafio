"""Tests for node CRUD operations."""

from __future__ import annotations

import pytest

from grafio.db.connection import Database
from grafio.db.nodes import (
    delete_nodes_for_file,
    get_node_by_fqname,
    get_node_by_id,
    search_nodes,
    upsert_node,
)


async def _setup_repo(db: Database) -> str:
    repo_id = "test-repo"
    await db.execute("INSERT INTO repositories (id, root_path) VALUES (?, ?)", (repo_id, "/tmp"))
    await db.commit()
    return repo_id


@pytest.mark.asyncio
async def test_upsert_node_insert(db: Database):
    repo_id = await _setup_repo(db)
    node_id = await upsert_node(
        db,
        repo_id,
        "function",
        "my_func",
        "mod.my_func",
        "src/main.py",
        1,
        10,
        "python",
        signature="def my_func():",
    )
    await db.commit()
    assert node_id is not None
    assert node_id > 0


@pytest.mark.asyncio
async def test_upsert_node_idempotent(db: Database):
    repo_id = await _setup_repo(db)
    id1 = await upsert_node(db, repo_id, "function", "f", "m.f", "a.py", 1, 5, "python")
    await db.commit()
    id2 = await upsert_node(db, repo_id, "function", "f", "m.f", "a.py", 1, 5, "python")
    await db.commit()
    assert id1 == id2


@pytest.mark.asyncio
async def test_get_node_by_id(db: Database):
    repo_id = await _setup_repo(db)
    node_id = await upsert_node(
        db, repo_id, "class", "MyClass", "pkg.MyClass", "a.py", 1, 20, "python"
    )
    await db.commit()

    node = await get_node_by_id(db, node_id)
    assert node is not None
    assert node["name"] == "MyClass"


@pytest.mark.asyncio
async def test_get_node_by_fqname(db: Database):
    repo_id = await _setup_repo(db)
    await upsert_node(db, repo_id, "function", "foo", "bar.foo", "b.py", 5, 15, "python")
    await db.commit()

    node = await get_node_by_fqname(db, repo_id, "bar.foo")
    assert node is not None
    assert node["fq_name"] == "bar.foo"


@pytest.mark.asyncio
async def test_delete_nodes_for_file(db: Database):
    repo_id = await _setup_repo(db)
    await upsert_node(db, repo_id, "function", "a", "x.a", "f.py", 1, 5, "python")
    await upsert_node(db, repo_id, "function", "b", "x.b", "f.py", 6, 10, "python")
    await db.commit()

    count = await delete_nodes_for_file(db, repo_id, "f.py")
    await db.commit()
    assert count == 2


@pytest.mark.asyncio
async def test_search_nodes(db: Database):
    repo_id = await _setup_repo(db)
    await upsert_node(
        db,
        repo_id,
        "function",
        "handleRequest",
        "srv.handleRequest",
        "s.py",
        1,
        10,
        "python",
    )
    await upsert_node(
        db,
        repo_id,
        "class",
        "RequestHandler",
        "srv.RequestHandler",
        "s.py",
        11,
        30,
        "python",
    )
    await db.commit()

    results = await search_nodes(db, repo_id, "Request")
    assert len(results) == 2


@pytest.mark.asyncio
async def test_search_nodes_with_kind_filter(db: Database):
    repo_id = await _setup_repo(db)
    await upsert_node(db, repo_id, "function", "foo", "m.foo", "a.py", 1, 5, "python")
    await upsert_node(db, repo_id, "class", "Foo", "m.Foo", "a.py", 6, 20, "python")
    await db.commit()

    results = await search_nodes(db, repo_id, "foo", kinds=["class"])
    assert len(results) == 1
    assert results[0]["kind"] == "class"
