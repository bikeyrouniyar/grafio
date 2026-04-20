from __future__ import annotations

import pytest

from grafio.config import IndexingConfig
from grafio.db.connection import Database
from grafio.indexer.orchestrator import Indexer


@pytest.mark.asyncio
async def test_index_typescript_fixture(tmp_path, typescript_fixture):
    db = Database(tmp_path / "test.db")
    await db.connect()
    try:
        indexer = Indexer(db=db, config=IndexingConfig())
        stats = await indexer.index_repo("test-ts", typescript_fixture)

        assert stats.files_processed > 0
        assert stats.nodes_created > 10
        assert stats.edges_created > 0

        # Verify nodes exist
        node_count = await db.fetchone(
            "SELECT COUNT(*) as cnt FROM nodes WHERE repo_id = 'test-ts'",
        )
        assert node_count is not None
        assert node_count["cnt"] > 10

        # Verify edges exist
        edge_count = await db.fetchone(
            "SELECT COUNT(*) as cnt FROM edges WHERE repo_id = 'test-ts'",
        )
        assert edge_count is not None
        assert edge_count["cnt"] > 0

        # Verify OWNS edges exist
        owns = await db.fetchone(
            "SELECT COUNT(*) as cnt FROM edges WHERE repo_id = 'test-ts' AND kind = 'OWNS'",
        )
        assert owns is not None
        assert owns["cnt"] > 0

        # Verify IMPORTS edges exist
        imports = await db.fetchone(
            "SELECT COUNT(*) as cnt FROM edges WHERE repo_id = 'test-ts' AND kind = 'IMPORTS'",
        )
        assert imports is not None
        assert imports["cnt"] > 0
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_index_python_fixture(tmp_path, python_fixture):
    db = Database(tmp_path / "test.db")
    await db.connect()
    try:
        indexer = Indexer(db=db, config=IndexingConfig())
        stats = await indexer.index_repo("test-py", python_fixture)

        assert stats.files_processed > 0
        assert stats.nodes_created > 10
        assert stats.edges_created > 0

        # Verify key node exists
        node_count = await db.fetchone(
            "SELECT COUNT(*) as cnt FROM nodes WHERE repo_id = 'test-py'",
        )
        assert node_count is not None
        assert node_count["cnt"] > 10
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_index_java_fixture(tmp_path, java_fixture):
    db = Database(tmp_path / "test.db")
    await db.connect()
    try:
        indexer = Indexer(db=db, config=IndexingConfig())
        stats = await indexer.index_repo("test-java", java_fixture)

        assert stats.files_processed > 0
        assert stats.nodes_created > 10
        assert stats.edges_created > 0

        # Verify nodes
        node_count = await db.fetchone(
            "SELECT COUNT(*) as cnt FROM nodes WHERE repo_id = 'test-java'",
        )
        assert node_count is not None
        assert node_count["cnt"] > 10
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_reindex_skips_unchanged(tmp_path, typescript_fixture):
    """Re-running index on unchanged repo should skip all files."""
    db = Database(tmp_path / "test.db")
    await db.connect()
    try:
        indexer = Indexer(db=db, config=IndexingConfig())

        # First index
        stats1 = await indexer.index_repo("test-ts", typescript_fixture)
        assert stats1.files_processed > 0

        # Second index — should skip everything
        stats2 = await indexer.index_repo("test-ts", typescript_fixture)
        assert stats2.files_processed == 0
        assert stats2.files_skipped > 0
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_force_reindex(tmp_path, typescript_fixture):
    """Force re-index should re-process all files."""
    db = Database(tmp_path / "test.db")
    await db.connect()
    try:
        indexer = Indexer(db=db, config=IndexingConfig())

        # First index
        stats1 = await indexer.index_repo("test-ts", typescript_fixture)

        # Force re-index
        stats2 = await indexer.index_repo("test-ts", typescript_fixture, force=True)
        assert stats2.files_processed == stats1.files_processed
    finally:
        await db.close()
