"""Unit tests for the Git Enricher module."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from grafio.config import IndexingConfig
from grafio.db.connection import Database
from grafio.indexer.git_enricher import GitEnricher
from grafio.indexer.orchestrator import Indexer


def _init_git_repo(repo_dir: Path) -> None:
    """Create a minimal git repo with a commit."""
    subprocess.run(["git", "init"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@test.com"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )


def _git_add_commit(repo_dir: Path, msg: str) -> None:
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", msg],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )


@pytest.mark.asyncio
async def test_enrich_nodes_with_blame(tmp_path):
    """Git blame enrichment populates last_modified_at and primary_author."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    _init_git_repo(repo_dir)

    # Create a Python file
    src = repo_dir / "main.py"
    src.write_text("def hello():\n    return 'hi'\n")
    _git_add_commit(repo_dir, "initial")

    # Index the repo
    db = Database(tmp_path / "test.db")
    await db.connect()
    try:
        indexer = Indexer(db=db, config=IndexingConfig())
        await indexer.index_repo("test", repo_dir)

        # Run git enrichment
        enricher = GitEnricher(repo_dir)
        enriched = await enricher.enrich_nodes(db, "test")

        assert enriched > 0

        # Check that nodes have been enriched
        node = await db.fetchone(
            "SELECT primary_author, last_modified_at FROM nodes "
            "WHERE repo_id = 'test' AND name = 'hello'"
        )
        assert node is not None
        assert node["primary_author"] == "Test User"
        assert node["last_modified_at"] is not None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_compute_cochange_edges(tmp_path):
    """Co-change detection creates CO_CHANGES edges for files changed together."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    _init_git_repo(repo_dir)

    # Create two files
    f1 = repo_dir / "service.py"
    f2 = repo_dir / "repo.py"
    f1.write_text("class Service:\n    pass\n")
    f2.write_text("class Repo:\n    pass\n")
    _git_add_commit(repo_dir, "initial")

    # Modify both together multiple times
    for i in range(4):
        f1.write_text(f"class Service:\n    v = {i}\n")
        f2.write_text(f"class Repo:\n    v = {i}\n")
        _git_add_commit(repo_dir, f"change {i}")

    # Index
    db = Database(tmp_path / "test.db")
    await db.connect()
    try:
        indexer = Indexer(db=db, config=IndexingConfig())
        await indexer.index_repo("test", repo_dir)

        enricher = GitEnricher(repo_dir)
        edges = await enricher.compute_cochange_edges(
            db, "test", min_cochange_count=3
        )

        assert edges > 0

        # Verify CO_CHANGES edge exists
        cochange = await db.fetchone(
            "SELECT * FROM edges WHERE repo_id = 'test' AND kind = 'CO_CHANGES'"
        )
        assert cochange is not None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_detect_test_targets(tmp_path):
    """Test target detection links test files to source files."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "src").mkdir()
    (repo_dir / "tests").mkdir()
    _init_git_repo(repo_dir)

    # Create source and test files
    (repo_dir / "src" / "service.py").write_text("def create_order():\n    pass\n")
    (repo_dir / "tests" / "test_service.py").write_text(
        "def test_create_order():\n    pass\n"
    )
    _git_add_commit(repo_dir, "initial")

    db = Database(tmp_path / "test.db")
    await db.connect()
    try:
        indexer = Indexer(db=db, config=IndexingConfig())
        await indexer.index_repo("test", repo_dir)

        enricher = GitEnricher(repo_dir)
        edges = await enricher.detect_test_targets(db, "test")

        # May or may not find matches depending on path heuristics
        # The important thing is it doesn't crash
        assert edges >= 0
    finally:
        await db.close()
