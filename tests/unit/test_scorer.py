"""Tests for the hybrid scorer."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from grafio.config import ScoringWeights
from grafio.retriever.graph_traversal import TraversalCandidate
from grafio.retriever.scorer import NODE_KIND_SCORES, score_candidates


def _make_candidate(
    node_id=1,
    name="func",
    kind="function",
    distance=1,
    confidence="high",
    path=None,
    last_modified_at=None,
    is_test=0,
):
    node = {
        "id": node_id,
        "name": name,
        "kind": kind,
        "fq_name": f"mod.{name}",
        "file_path": "a.py",
        "start_line": 1,
        "end_line": 10,
        "language": "python",
        "is_test": is_test,
        "last_modified_at": last_modified_at,
    }
    return TraversalCandidate(
        node=node,
        distance=distance,
        path=path or [("CALLS", node_id)],
        max_edge_confidence=confidence,
    )


class TestScoreCandidates:
    def test_closer_node_ranks_higher(self):
        c1 = _make_candidate(node_id=1, name="close", distance=1)
        c2 = _make_candidate(node_id=2, name="far", distance=3)
        scored = score_candidates([c1, c2], {}, "test", ScoringWeights())
        assert scored[0].node["name"] == "close"

    def test_high_confidence_boosts_score(self):
        c_high = _make_candidate(node_id=1, name="high", confidence="high", distance=1)
        c_medium = _make_candidate(node_id=2, name="medium", confidence="medium", distance=1)
        scored = score_candidates([c_high, c_medium], {}, "test", ScoringWeights())
        assert scored[0].node["name"] == "high"

    def test_embedding_similarity_used(self):
        c1 = _make_candidate(node_id=1, name="relevant", distance=2)
        c2 = _make_candidate(node_id=2, name="irrelevant", distance=2)
        embeddings = {1: 0.95, 2: 0.1}
        scored = score_candidates([c1, c2], embeddings, "test", ScoringWeights())
        assert scored[0].node["name"] == "relevant"

    def test_git_recency_boosts_recent(self):
        now = datetime(2025, 1, 15, tzinfo=UTC)
        recent = (now - timedelta(days=1)).isoformat()
        old = (now - timedelta(days=365)).isoformat()
        c1 = _make_candidate(node_id=1, name="recent", distance=1, last_modified_at=recent)
        c2 = _make_candidate(node_id=2, name="old", distance=1, last_modified_at=old)
        scored = score_candidates([c1, c2], {}, "test", ScoringWeights(), now=now)
        assert scored[0].node["name"] == "recent"

    def test_cochange_path_gives_bonus(self):
        c1 = _make_candidate(node_id=1, name="cochanged", distance=1, path=[("CO_CHANGES", 1)])
        c2 = _make_candidate(node_id=2, name="normal", distance=1, path=[("CALLS", 2)])
        scored = score_candidates([c1, c2], {}, "test", ScoringWeights())
        assert scored[0].node["name"] == "cochanged"

    def test_test_node_boosted_when_query_mentions_test(self):
        c1 = _make_candidate(node_id=1, name="test_func", kind="test", is_test=1, distance=1)
        c2 = _make_candidate(node_id=2, name="helper", kind="variable", distance=1)
        scored = score_candidates([c1, c2], {}, "show me the test", ScoringWeights())
        assert scored[0].node["name"] == "test_func"

    def test_function_ranks_over_variable(self):
        c1 = _make_candidate(node_id=1, name="do_work", kind="function", distance=1)
        c2 = _make_candidate(node_id=2, name="counter", kind="variable", distance=1)
        scored = score_candidates([c1, c2], {}, "query", ScoringWeights())
        assert scored[0].node["name"] == "do_work"

    def test_empty_candidates(self):
        scored = score_candidates([], {}, "query", ScoringWeights())
        assert scored == []

    def test_sorted_descending(self):
        candidates = [
            _make_candidate(node_id=i, name=f"func_{i}", distance=i)
            for i in range(1, 6)
        ]
        scored = score_candidates(candidates, {}, "query", ScoringWeights())
        scores = [s.total_score for s in scored]
        assert scores == sorted(scores, reverse=True)

    def test_node_kind_scores_cover_all_expected(self):
        expected = {"function", "method", "class", "struct", "interface", "trait",
                    "route", "enum", "type_alias", "variable", "constant", "test",
                    "file", "module", "decorator", "external"}
        assert expected == set(NODE_KIND_SCORES.keys())

    def test_sibling_via_class_penalized(self):
        """Candidates reached via OWNS→OWNS (sibling) should get heavy penalty."""
        # Direct CALLS edge — no penalty
        c_direct = _make_candidate(
            node_id=1, name="direct", distance=1,
            path=[("CALLS", 1)],
        )
        # Sibling via class: OWNS up then OWNS down
        c_sibling = _make_candidate(
            node_id=2, name="sibling", distance=2,
            path=[("OWNS", 10), ("OWNS", 2)],
        )
        scored = score_candidates(
            [c_direct, c_sibling], {}, "test", ScoringWeights()
        )
        # Direct should rank higher despite being similar distance
        assert scored[0].node["name"] == "direct"
        # Sibling should have a much lower score
        sibling_score = next(s for s in scored if s.node["name"] == "sibling")
        direct_score = next(s for s in scored if s.node["name"] == "direct")
        assert sibling_score.total_score < direct_score.total_score * 0.5
