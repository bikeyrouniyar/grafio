"""Tests for SQLite schema initialization."""

from __future__ import annotations

import pytest

from grafio.db.connection import Database


@pytest.mark.asyncio
async def test_schema_creates_tables(db: Database):
    """Verify all expected tables are created."""
    tables = await db.fetchall("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    table_names = {t["name"] for t in tables}
    expected = {
        "repositories",
        "nodes",
        "edges",
        "embeddings",
        "feedback",
        "index_state",
        "unresolved_references",
    }
    assert expected.issubset(table_names)


@pytest.mark.asyncio
async def test_schema_creates_indexes(db: Database):
    """Verify performance indexes are created."""
    indexes = await db.fetchall(
        "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'"
    )
    index_names = {i["name"] for i in indexes}
    assert "idx_nodes_repo_kind" in index_names
    assert "idx_nodes_repo_file" in index_names
    assert "idx_edges_repo_src" in index_names
    assert "idx_edges_repo_dst" in index_names


@pytest.mark.asyncio
async def test_schema_idempotent(db: Database):
    """Running schema init twice should not error."""
    from grafio.db.schema import init_database

    # Re-init on the same db should be fine
    await init_database(str(db.db_path))


@pytest.mark.asyncio
async def test_wal_mode_enabled(db: Database):
    """Verify WAL journal mode is active."""
    result = await db.fetchone("PRAGMA journal_mode")
    assert result is not None
    # WAL mode should be set
    values = list(result.values())
    assert "wal" in [str(v).lower() for v in values]


@pytest.mark.asyncio
async def test_foreign_keys_enabled(db: Database):
    """Verify foreign keys are enforced."""
    result = await db.fetchone("PRAGMA foreign_keys")
    assert result is not None
    values = list(result.values())
    assert 1 in values
