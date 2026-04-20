"""Integration tests for the Phase 2 enrichment pipeline."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from grafio.config import GrafioConfig, IndexingConfig, LspConfig, ServerConfig
from grafio.db.connection import Database
from grafio.indexer.orchestrator import Indexer


def _init_git_repo(repo_dir: Path) -> None:
    """Create a minimal git repo with commits."""
    subprocess.run(["git", "init"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "dev@example.com"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Developer"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )


def _git_commit(repo_dir: Path, msg: str) -> None:
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", msg, "--allow-empty"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )


@pytest.mark.asyncio
async def test_full_enrichment_pipeline(tmp_path):
    """Full pipeline: index then enrich with git data (LSP disabled)."""
    repo_dir = tmp_path / "project"
    repo_dir.mkdir()
    (repo_dir / "src").mkdir()
    (repo_dir / "tests").mkdir()
    _init_git_repo(repo_dir)

    # Write source files
    (repo_dir / "src" / "service.py").write_text(
        "class OrderService:\n"
        "    def create_order(self, data):\n"
        "        return data\n"
    )
    (repo_dir / "src" / "repo.py").write_text(
        "class OrderRepo:\n"
        "    def save(self, order):\n"
        "        return order\n"
    )
    (repo_dir / "tests" / "test_service.py").write_text(
        "def test_create_order():\n" "    assert True\n"
    )
    _git_commit(repo_dir, "initial commit")

    # Make several co-changes
    for i in range(4):
        (repo_dir / "src" / "service.py").write_text(
            f"class OrderService:\n    v = {i}\n"
            f"    def create_order(self, data):\n        return data\n"
        )
        (repo_dir / "src" / "repo.py").write_text(
            f"class OrderRepo:\n    v = {i}\n    def save(self, order):\n        return order\n"
        )
        _git_commit(repo_dir, f"update {i}")

    # Setup DB and config
    db = Database(tmp_path / "test.db")
    await db.connect()

    config = GrafioConfig(
        server=ServerConfig(db_path=tmp_path / "test.db"),
        indexing=IndexingConfig(),
        lsp=LspConfig(enabled=False),  # Disable LSP for test
    )

    try:
        indexer = Indexer(db=db, config=config.indexing)

        # Phase 1: Index
        stats = await indexer.index_repo("test", repo_dir)
        assert stats.files_processed > 0
        assert stats.nodes_created > 0

        # Phase 2: Enrich
        enrich_stats = await indexer.enrich_repo("test", repo_dir, config)

        # Git enrichment should have populated node metadata
        assert enrich_stats["git_nodes"] > 0

        # Check blame data
        node = await db.fetchone(
            """SELECT primary_author, last_modified_at, modification_count
               FROM nodes WHERE repo_id = 'test' AND name = 'OrderService'"""
        )
        assert node is not None
        assert node["primary_author"] == "Developer"
        assert node["last_modified_at"] is not None
        assert node["modification_count"] > 0

        # Co-change edges should exist
        assert enrich_stats["cochange_edges"] > 0
        cochange = await db.fetchone(
            "SELECT * FROM edges WHERE repo_id = 'test' AND kind = 'CO_CHANGES'"
        )
        assert cochange is not None
        assert cochange["source"] == "git"

        # LSP stats should be 0 since disabled
        assert enrich_stats["lsp_resolved"] == 0
        assert enrich_stats["lsp_call_edges"] == 0

    finally:
        await db.close()


@pytest.mark.asyncio
async def test_enrichment_graceful_on_non_git_repo(tmp_path):
    """Enrichment does not crash when run on a non-git directory."""
    repo_dir = tmp_path / "no_git"
    repo_dir.mkdir()
    (repo_dir / "main.py").write_text("def hello():\n    pass\n")

    db = Database(tmp_path / "test.db")
    await db.connect()

    config = GrafioConfig(
        server=ServerConfig(db_path=tmp_path / "test.db"),
        indexing=IndexingConfig(),
        lsp=LspConfig(enabled=False),
    )

    try:
        indexer = Indexer(db=db, config=config.indexing)
        await indexer.index_repo("test", repo_dir)

        # Should not crash
        enrich_stats = await indexer.enrich_repo("test", repo_dir, config)
        assert enrich_stats["git_nodes"] == 0  # No git, so 0
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_incremental_index_after_enrichment(tmp_path):
    """Incremental re-index works after enrichment."""
    repo_dir = tmp_path / "project"
    repo_dir.mkdir()
    _init_git_repo(repo_dir)

    (repo_dir / "main.py").write_text("def hello():\n    return 'hi'\n")
    _git_commit(repo_dir, "initial")

    db = Database(tmp_path / "test.db")
    await db.connect()

    config = GrafioConfig(
        server=ServerConfig(db_path=tmp_path / "test.db"),
        indexing=IndexingConfig(),
        lsp=LspConfig(enabled=False),
    )

    try:
        indexer = Indexer(db=db, config=config.indexing)
        await indexer.index_repo("test", repo_dir)
        await indexer.enrich_repo("test", repo_dir, config)

        # Modify the file
        new_file = repo_dir / "utils.py"
        new_file.write_text("def helper():\n    pass\n")

        # Incremental index
        stats = await indexer.index_files(
            "test", changed=[new_file], deleted=[], root_path=repo_dir
        )
        assert stats.files_processed == 1
        assert stats.nodes_created > 0
    finally:
        await db.close()
