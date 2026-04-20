"""Tests for domain types in models.py."""

from __future__ import annotations

from grafio.models import (
    Confidence,
    EdgeKind,
    EdgeSource,
    ExtractedEdge,
    ExtractedNode,
    IndexStats,
    Language,
    NodeKind,
    ParsedFile,
    QueryTier,
)


def test_language_from_extension():
    assert Language.from_extension("ts") == Language.TYPESCRIPT
    assert Language.from_extension("tsx") == Language.TYPESCRIPT
    assert Language.from_extension("py") == Language.PYTHON
    assert Language.from_extension("java") == Language.JAVA
    assert Language.from_extension("go") == Language.GO
    assert Language.from_extension("rs") == Language.RUST
    assert Language.from_extension("unknown") is None


def test_language_tree_sitter_name():
    assert Language.TYPESCRIPT.tree_sitter_name() == "typescript"
    assert Language.PYTHON.tree_sitter_name() == "python"


def test_node_kind_values():
    assert NodeKind.FILE == "file"
    assert NodeKind.CLASS == "class"
    assert NodeKind.FUNCTION == "function"
    assert NodeKind.METHOD == "method"


def test_edge_kind_values():
    assert EdgeKind.CALLS == "CALLS"
    assert EdgeKind.IMPORTS == "IMPORTS"
    assert EdgeKind.EXTENDS == "EXTENDS"


def test_extracted_node_defaults():
    node = ExtractedNode(
        kind=NodeKind.FUNCTION,
        name="my_func",
        fq_name="module.my_func",
        start_line=1,
        end_line=10,
    )
    assert node.visibility == "public"
    assert node.is_exported is False
    assert node.is_test is False
    assert node.metadata == {}


def test_extracted_edge_defaults():
    edge = ExtractedEdge(
        src_fq_name="a.foo",
        dst_fq_name="b.bar",
        dst_name="bar",
        kind=EdgeKind.CALLS,
    )
    assert edge.confidence == Confidence.MEDIUM
    assert edge.source == EdgeSource.TREESITTER


def test_parsed_file():
    pf = ParsedFile(
        file_path="src/main.py",
        language=Language.PYTHON,
        nodes=[],
        edges=[],
    )
    assert pf.file_path == "src/main.py"
    assert pf.language == Language.PYTHON


def test_index_stats_defaults():
    stats = IndexStats()
    assert stats.files_processed == 0
    assert stats.nodes_created == 0
    assert stats.duration_ms == 0


def test_query_tier_values():
    assert QueryTier.LOCAL == "local"
    assert QueryTier.NEIGHBORHOOD == "neighborhood"
    assert QueryTier.CROSS_CUTTING == "cross_cutting"
