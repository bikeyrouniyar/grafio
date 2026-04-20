"""Tests for the query tier classifier."""

from __future__ import annotations

from grafio.models import QueryTier
from grafio.retriever.classifier import classify_query


class TestClassifyQuery:
    def test_local_explain_this(self):
        assert classify_query("explain this function", "function") == QueryTier.LOCAL

    def test_local_document_this(self):
        assert classify_query("document this class", "class") == QueryTier.LOCAL

    def test_local_refactor_this(self):
        assert classify_query("refactor this method", "method") == QueryTier.LOCAL

    def test_local_summarize_this(self):
        assert classify_query("summarize this code", "function") == QueryTier.LOCAL

    def test_local_what_does_this(self):
        assert classify_query("what does this do", "function") == QueryTier.LOCAL

    def test_local_optimize_this(self):
        assert classify_query("optimize this loop", "function") == QueryTier.LOCAL

    def test_local_annotate_this(self):
        assert classify_query("annotate this function", "function") == QueryTier.LOCAL

    def test_cross_cutting_impact(self):
        result = classify_query(
            "what is the impact of changing this?", "function"
        )
        assert result == QueryTier.CROSS_CUTTING

    def test_cross_cutting_who_uses(self):
        assert classify_query("who uses this function?", "function") == QueryTier.CROSS_CUTTING

    def test_cross_cutting_all_callers(self):
        assert classify_query("find all callers", "method") == QueryTier.CROSS_CUTTING

    def test_cross_cutting_what_will_break(self):
        result = classify_query(
            "what will break if I change this?", "class"
        )
        assert result == QueryTier.CROSS_CUTTING

    def test_cross_cutting_downstream(self):
        result = classify_query("show downstream dependencies", "function")
        assert result == QueryTier.CROSS_CUTTING

    def test_cross_cutting_end_to_end(self):
        result = classify_query("trace the end to end flow", "route")
        assert result == QueryTier.CROSS_CUTTING

    def test_cross_cutting_architecture(self):
        result = classify_query("show me the architecture", "module")
        assert result == QueryTier.CROSS_CUTTING

    def test_neighborhood_default(self):
        result = classify_query("how does authentication work?", "class")
        assert result == QueryTier.NEIGHBORHOOD

    def test_neighborhood_generic(self):
        result = classify_query("add error handling here", "function")
        assert result == QueryTier.NEIGHBORHOOD

    def test_tier_override_local(self):
        result = classify_query(
            "who uses this?", "function", tier_override="local"
        )
        assert result == QueryTier.LOCAL

    def test_tier_override_cross_cutting(self):
        result = classify_query(
            "explain this", "function", tier_override="cross_cutting"
        )
        assert result == QueryTier.CROSS_CUTTING

    def test_case_insensitive(self):
        result = classify_query("EXPLAIN THIS function", "function")
        assert result == QueryTier.LOCAL

    def test_cross_cutting_all_references(self):
        result = classify_query("find all references", "variable")
        assert result == QueryTier.CROSS_CUTTING

    # --- New tests for expanded keywords ---

    def test_local_trace_this_method(self):
        assert classify_query("trace this method's flow", "method") == QueryTier.LOCAL

    def test_local_what_does_this_do(self):
        assert classify_query("what does this function do?", "function") == QueryTier.LOCAL

    def test_local_show_me_this(self):
        assert classify_query("show me this method step by step", "method") == QueryTier.LOCAL

    def test_local_line_reference(self):
        assert classify_query("what happens at line 150?", "method") == QueryTier.LOCAL

    def test_local_walk_through(self):
        assert classify_query("walk me through this logic", "method") == QueryTier.LOCAL

    def test_local_fix_this(self):
        assert classify_query("fix this bug", "method") == QueryTier.LOCAL

    def test_local_why_does_this(self):
        assert classify_query("why does this return null?", "method") == QueryTier.LOCAL

    def test_local_how_does_this_work(self):
        assert classify_query("how does this work?", "function") == QueryTier.LOCAL

    def test_cross_cutting_find_all(self):
        assert classify_query("find all places that use this service", "class") == QueryTier.CROSS_CUTTING

    def test_cross_cutting_full_lifecycle(self):
        assert classify_query("show the complete request lifecycle", "method") == QueryTier.CROSS_CUTTING

    def test_cross_cutting_everywhere(self):
        assert classify_query("where is this used everywhere?", "function") == QueryTier.CROSS_CUTTING

    def test_cross_cutting_entire_codebase(self):
        assert classify_query("search the entire codebase", "class") == QueryTier.CROSS_CUTTING

    def test_neighborhood_how_does_work(self):
        result = classify_query("how does order creation work?", "method")
        assert result == QueryTier.NEIGHBORHOOD

    def test_local_file_reference(self):
        result = classify_query("what's at app.py:42?", "method")
        assert result == QueryTier.LOCAL
