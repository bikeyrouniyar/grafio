"""Tests for database connection wrapper."""

from __future__ import annotations

import pytest

from grafio.db.connection import Database


@pytest.mark.asyncio
async def test_database_connect_and_close(tmp_path):
    db = Database(tmp_path / "test.db")
    await db.connect()
    assert db.conn is not None
    await db.close()


@pytest.mark.asyncio
async def test_database_not_connected_raises():
    db = Database(db_path="/tmp/nonexistent.db")
    with pytest.raises(RuntimeError, match="not connected"):
        _ = db.conn


@pytest.mark.asyncio
async def test_execute_and_fetch(db: Database):
    await db.execute(
        "INSERT INTO repositories (id, root_path) VALUES (?, ?)",
        ("test-repo", "/tmp/test"),
    )
    await db.commit()

    result = await db.fetchone("SELECT * FROM repositories WHERE id = ?", ("test-repo",))
    assert result is not None
    assert result["id"] == "test-repo"
    assert result["root_path"] == "/tmp/test"


@pytest.mark.asyncio
async def test_fetchall(db: Database):
    await db.execute("INSERT INTO repositories (id, root_path) VALUES (?, ?)", ("r1", "/a"))
    await db.execute("INSERT INTO repositories (id, root_path) VALUES (?, ?)", ("r2", "/b"))
    await db.commit()

    results = await db.fetchall("SELECT * FROM repositories ORDER BY id")
    assert len(results) == 2
    assert results[0]["id"] == "r1"
    assert results[1]["id"] == "r2"


@pytest.mark.asyncio
async def test_fetchone_returns_none(db: Database):
    result = await db.fetchone("SELECT * FROM repositories WHERE id = ?", ("nope",))
    assert result is None
