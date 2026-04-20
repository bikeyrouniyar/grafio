"""Tests for configuration system."""

from __future__ import annotations

from grafio.config import (
    GrafioConfig,
    IndexingConfig,
    RetrievalConfig,
    ServerConfig,
    load_config,
)


def test_default_config():
    config = GrafioConfig()
    assert config.server.host == "127.0.0.1"
    assert config.server.port == 9742
    assert config.indexing.batch_size == 50
    assert config.retrieval.default_max_nodes == 12
    assert config.lsp.enabled is True
    assert config.embedding.enabled is False


def test_server_config_defaults():
    sc = ServerConfig()
    assert sc.host == "127.0.0.1"
    assert sc.port == 9742
    assert sc.db_path.name == "graph.db"


def test_indexing_config_ignored_dirs():
    ic = IndexingConfig()
    assert ".git" in ic.ignored_dirs
    assert "node_modules" in ic.ignored_dirs
    assert "__pycache__" in ic.ignored_dirs


def test_indexing_config_ignored_extensions():
    ic = IndexingConfig()
    assert ".min.js" in ic.ignored_extensions
    assert ".pyc" in ic.ignored_extensions


def test_retrieval_scoring_weights_sum_to_one():
    config = RetrievalConfig()
    w = config.scoring_weights
    total = (
        w.graph_distance
        + w.embedding_similarity
        + w.git_recency
        + w.git_cochange
        + w.node_kind_boost
    )
    assert abs(total - 1.0) < 0.001


def test_load_config_with_no_file():
    """load_config should return defaults when no file exists."""
    config = load_config()
    assert config.server.port == 9742
