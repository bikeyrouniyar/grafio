"""Tests for the context assembler."""

from __future__ import annotations

import pytest
import pytest_asyncio

from grafio.db.connection import Database
from grafio.retriever.context_assembler import (
    assemble_context,
    estimate_tokens,
    load_snippet,
)
from grafio.retriever.scorer import ScoredCandidate


class TestEstimateTokens:
    def test_empty_string(self):
        assert estimate_tokens("") == 0

    def test_short_code(self):
        assert estimate_tokens("def foo():") == 2  # 10 chars // 4

    def test_longer_code(self):
        code = "x" * 400
        assert estimate_tokens(code) == 100


class TestLoadSnippet:
    @pytest.mark.asyncio
    async def test_load_existing_file(self, tmp_path):
        f = tmp_path / "test.py"
        f.write_text("line1\nline2\nline3\nline4\nline5\nline6\nline7\nline8\nline9\nline10\n")
        snippet = await load_snippet("test.py", 3, 5, tmp_path, context_lines=1)
        assert "line2" in snippet  # context line before
        assert "line3" in snippet
        assert "line5" in snippet
        assert "line6" in snippet  # context line after

    @pytest.mark.asyncio
    async def test_load_nonexistent_file(self, tmp_path):
        snippet = await load_snippet("missing.py", 1, 5, tmp_path)
        assert snippet == ""

    @pytest.mark.asyncio
    async def test_line_numbers_opt_in(self, tmp_path):
        # Line-number gutter is now opt-in (was a per-call token tax of ~320
        # for an 8-node bundle, for info the formatter header already shows).
        f = tmp_path / "test.py"
        f.write_text("a\nb\nc\n")
        with_gutter = await load_snippet(
            "test.py", 1, 3, tmp_path, context_lines=0, line_numbers=True
        )
        assert "   1 |" in with_gutter
        assert "   3 |" in with_gutter

        without_gutter = await load_snippet("test.py", 1, 3, tmp_path, context_lines=0)
        assert without_gutter == "a\nb\nc"
        assert "|" not in without_gutter


def _make_scored(node_id, name, kind="function", distance_score=0.5, total_score=0.5,
                 confidence="high", file_path="a.py", start=1, end=10):
    node = {
        "id": node_id,
        "name": name,
        "kind": kind,
        "fq_name": f"mod.{name}",
        "file_path": file_path,
        "start_line": start,
        "end_line": end,
        "language": "python",
        "signature": f"def {name}():",
    }
    return ScoredCandidate(
        node=node,
        total_score=total_score,
        graph_distance_score=distance_score,
        embedding_similarity_score=0.0,
        git_recency_score=0.0,
        git_cochange_score=0.0,
        node_kind_boost=0.5,
        path=[("CALLS", node_id)],
        max_edge_confidence=confidence,
    )


class TestAssembleContext:
    @pytest_asyncio.fixture
    async def setup(self, db: Database, tmp_path):
        # Create a source file
        src = tmp_path / "a.py"
        src.write_text("\n".join(f"line {i}" for i in range(1, 51)))
        return db, tmp_path

    @pytest.mark.asyncio
    async def test_anchor_always_included(self, setup):
        db, root = setup
        anchor = {
            "id": 1, "name": "main", "kind": "function", "fq_name": "mod.main",
            "file_path": "a.py", "start_line": 1, "end_line": 5, "language": "python",
        }
        result = await assemble_context(anchor, [], "query", db, root)
        assert len(result["nodes"]) == 1
        assert result["nodes"][0]["name"] == "main"
        assert result["nodes"][0]["relevance_score"] == 1.0

    @pytest.mark.asyncio
    async def test_token_budget_respected(self, setup):
        db, root = setup
        anchor = {
            "id": 1, "name": "main", "kind": "function", "fq_name": "mod.main",
            "file_path": "a.py", "start_line": 1, "end_line": 5, "language": "python",
        }
        # Create many candidates that would exceed a tiny budget
        candidates = [_make_scored(i, f"func_{i}") for i in range(2, 20)]
        result = await assemble_context(anchor, candidates, "query", db, root, max_tokens=50)
        assert result["estimated_tokens"] <= 50

    @pytest.mark.asyncio
    async def test_summary_contains_anchor(self, setup):
        db, root = setup
        anchor = {
            "id": 1, "name": "main", "kind": "function", "fq_name": "mod.main",
            "file_path": "a.py", "start_line": 1, "end_line": 5, "language": "python",
        }
        result = await assemble_context(anchor, [], "query", db, root)
        assert "mod.main" in result["high_level_summary"]

    @pytest.mark.asyncio
    async def test_paths_deduplicated(self, setup):
        db, root = setup
        anchor = {
            "id": 1, "name": "main", "kind": "function", "fq_name": "mod.main",
            "file_path": "a.py", "start_line": 1, "end_line": 5, "language": "python",
        }
        c1 = _make_scored(2, "func_a")
        # same path endpoints
        c1_dup = ScoredCandidate(
            node=c1.node, total_score=0.3,
            graph_distance_score=0.3, embedding_similarity_score=0.0,
            git_recency_score=0.0, git_cochange_score=0.0,
            node_kind_boost=0.5, path=[("CALLS", 2), ("USES_TYPE", 2)],
            max_edge_confidence="high",
        )
        result = await assemble_context(anchor, [c1, c1_dup], "query", db, root)
        # Even though c1 appears twice in candidates, node is deduplicated (same id skip)
        node_ids = [n["id"] for n in result["nodes"]]
        assert node_ids.count(2) <= 1

    @pytest.mark.asyncio
    async def test_max_nodes_respected(self, setup):
        db, root = setup
        anchor = {
            "id": 1, "name": "main", "kind": "function", "fq_name": "mod.main",
            "file_path": "a.py", "start_line": 1, "end_line": 5, "language": "python",
        }
        candidates = [_make_scored(i, f"func_{i}") for i in range(2, 30)]
        result = await assemble_context(anchor, candidates, "query", db, root,
                                         max_tokens=100000, max_nodes=3)
        # anchor + up to 3 candidates
        assert len(result["nodes"]) <= 4
