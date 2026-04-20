"""Evaluation runner for retrieval quality.

Indexes fixture repos, runs eval queries, and reports recall/accuracy metrics.
Can compare graph-RAG retrieval against a file-only baseline.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from grafio.config import RetrievalConfig, ScoringWeights, load_config  # noqa: E402
from grafio.db.connection import Database  # noqa: E402
from grafio.indexer.orchestrator import Indexer  # noqa: E402
from grafio.retriever.retriever import Retriever  # noqa: E402
from grafio.server.schemas import ContextQueryRequest  # noqa: E402


@dataclass
class EvalResult:
    query_id: str
    tier_correct: bool
    anchor_correct: bool
    must_include_recall: float
    should_include_recall: float
    must_not_violated: bool
    query_time_ms: int
    token_count: int
    nodes_returned: int
    error: str | None = None


@dataclass
class EvalSummary:
    total_queries: int = 0
    tier_accuracy: float = 0.0
    anchor_accuracy: float = 0.0
    must_include_recall: float = 0.0
    should_include_recall: float = 0.0
    must_not_violations: int = 0
    mean_query_time_ms: float = 0.0
    mean_tokens: float = 0.0
    errors: int = 0
    results: list[EvalResult] = field(default_factory=list)


async def index_fixture(
    db: Database, config: load_config, fixture_name: str, fixtures_path: Path
) -> None:
    """Index a fixture repo into the database."""
    fixture_path = fixtures_path / fixture_name
    if not fixture_path.exists():
        raise FileNotFoundError(f"Fixture not found: {fixture_path}")

    indexer = Indexer(db=db, config=config.indexing)
    await indexer.index_repo(fixture_name, fixture_path)


async def run_single_query(
    retriever: Retriever, query_spec: dict
) -> EvalResult:
    """Run a single evaluation query and check expectations."""
    try:
        request = ContextQueryRequest(
            repo_id=query_spec["fixture"],
            file_path=query_spec["filePath"],
            cursor_line=query_spec["line"],
            query=query_spec["query"],
        )

        response = await retriever.query(request)

        # Check tier
        tier_correct = response.tier == query_spec["expectedTier"]

        # Check anchor
        anchor_correct = query_spec["expectedAnchor"] in response.anchor.fq_name

        # Check must-include nodes
        returned_names = {n.fq_name for n in response.nodes}
        must_include = query_spec.get("mustIncludeNodes", [])
        must_hits = sum(
            1
            for m in must_include
            if any(m in name for name in returned_names)
        )
        must_recall = must_hits / len(must_include) if must_include else 1.0

        # Check should-include nodes
        should_include = query_spec.get("shouldIncludeNodes", [])
        should_hits = sum(
            1
            for s in should_include
            if any(s in name for name in returned_names)
        )
        should_recall = (
            should_hits / len(should_include) if should_include else 1.0
        )

        # Check must-not-include nodes
        must_not = query_spec.get("mustNotIncludeNodes", [])
        must_not_violated = any(
            any(m in name for name in returned_names) for m in must_not
        )

        return EvalResult(
            query_id=query_spec["id"],
            tier_correct=tier_correct,
            anchor_correct=anchor_correct,
            must_include_recall=must_recall,
            should_include_recall=should_recall,
            must_not_violated=must_not_violated,
            query_time_ms=response.stats.query_time_ms,
            token_count=response.stats.estimated_tokens,
            nodes_returned=response.stats.nodes_returned,
        )

    except Exception as e:
        return EvalResult(
            query_id=query_spec["id"],
            tier_correct=False,
            anchor_correct=False,
            must_include_recall=0.0,
            should_include_recall=0.0,
            must_not_violated=False,
            query_time_ms=0,
            token_count=0,
            nodes_returned=0,
            error=str(e),
        )


async def run_evaluation(
    eval_path: Path,
    fixtures_path: Path,
    retrieval_config: RetrievalConfig | None = None,
) -> EvalSummary:
    """Run the full evaluation suite."""
    queries = json.loads(eval_path.read_text())
    summary = EvalSummary(total_queries=len(queries))

    # Group queries by fixture to avoid re-indexing
    fixture_queries: dict[str, list[dict]] = {}
    for q in queries:
        fixture_queries.setdefault(q["fixture"], []).append(q)

    config = load_config()
    if retrieval_config:
        config.retrieval = retrieval_config

    for fixture_name, fixture_qs in fixture_queries.items():
        # Create a temp DB per fixture
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / f"eval_{fixture_name}.db"
            db = Database(db_path)
            await db.connect()

            try:
                # Index the fixture
                await index_fixture(db, config, fixture_name, fixtures_path)

                # Build retriever
                fixture_path = fixtures_path / fixture_name
                retriever = Retriever(
                    db=db,
                    config=config.retrieval,
                    root_paths={fixture_name: fixture_path},
                )

                # Run each query
                for q in fixture_qs:
                    result = await run_single_query(retriever, q)
                    summary.results.append(result)
                    if result.error:
                        summary.errors += 1

            finally:
                await db.close()

    # Compute aggregates
    valid = [r for r in summary.results if r.error is None]
    n = len(valid)
    if n > 0:
        summary.tier_accuracy = sum(r.tier_correct for r in valid) / n
        summary.anchor_accuracy = sum(r.anchor_correct for r in valid) / n
        summary.must_include_recall = (
            sum(r.must_include_recall for r in valid) / n
        )
        summary.should_include_recall = (
            sum(r.should_include_recall for r in valid) / n
        )
        summary.must_not_violations = sum(r.must_not_violated for r in valid)
        summary.mean_query_time_ms = sum(r.query_time_ms for r in valid) / n
        summary.mean_tokens = sum(r.token_count for r in valid) / n

    return summary


def print_summary(summary: EvalSummary) -> None:
    """Print a human-readable evaluation report."""
    n = summary.total_queries
    v = len([r for r in summary.results if r.error is None])

    print(f"\n{'=' * 50}")
    print(f"  Evaluation Results ({n} queries, {v} successful)")
    print(f"{'=' * 50}")
    print(f"  Tier accuracy:          {summary.tier_accuracy:.0%}")
    print(f"  Anchor accuracy:        {summary.anchor_accuracy:.0%}")
    print(f"  Must-include recall:    {summary.must_include_recall:.0%}")
    print(f"  Should-include recall:  {summary.should_include_recall:.0%}")
    print(f"  Must-not violations:    {summary.must_not_violations}/{v}")
    print(f"  Mean query time:        {summary.mean_query_time_ms:.0f}ms")
    print(f"  Mean tokens:            {summary.mean_tokens:.0f}")
    print(f"  Errors:                 {summary.errors}/{n}")
    print(f"{'=' * 50}")

    # Per-query detail
    if summary.results:
        print("\nPer-query results:")
        for r in summary.results:
            status = "ERR" if r.error else ("OK " if r.must_include_recall == 1.0 else "LOW")
            tier_mark = "T" if r.tier_correct else "."
            anchor_mark = "A" if r.anchor_correct else "."
            print(
                f"  [{status}] {r.query_id:<28s} "
                f"tier={tier_mark} anchor={anchor_mark} "
                f"must={r.must_include_recall:.0%} should={r.should_include_recall:.0%} "
                f"{r.query_time_ms}ms {r.nodes_returned}nodes"
            )
            if r.error:
                print(f"         ERROR: {r.error}")


async def run_baseline_comparison(
    eval_path: Path, fixtures_path: Path
) -> None:
    """Run evaluation with default weights and compare."""
    print("\n--- Grafio (default weights) ---")
    default_summary = await run_evaluation(eval_path, fixtures_path)
    print_summary(default_summary)

    # Baseline: zero out graph/git signals, rely only on embedding + kind
    print("\n--- File-only baseline (no graph signals) ---")
    baseline_config = RetrievalConfig(
        scoring_weights=ScoringWeights(
            graph_distance=0.0,
            embedding_similarity=0.5,
            git_recency=0.0,
            git_cochange=0.0,
            node_kind_boost=0.5,
        )
    )
    baseline_summary = await run_evaluation(
        eval_path, fixtures_path, retrieval_config=baseline_config
    )
    print_summary(baseline_summary)

    # Compare
    print(f"\n{'=' * 50}")
    print("  Comparison: Grafio vs File-only baseline")
    print(f"{'=' * 50}")
    delta_must = default_summary.must_include_recall - baseline_summary.must_include_recall
    delta_should = default_summary.should_include_recall - baseline_summary.should_include_recall
    print(f"  Must-include recall delta:    {delta_must:+.0%}")
    print(f"  Should-include recall delta:  {delta_should:+.0%}")
    print(f"  Grafio mean query time:    {default_summary.mean_query_time_ms:.0f}ms")
    print(f"  Baseline mean query time:     {baseline_summary.mean_query_time_ms:.0f}ms")


if __name__ == "__main__":
    eval_path = Path(__file__).parent / "eval_queries.json"
    fixtures_path = Path(__file__).parent.parent / "fixtures"

    if "--compare" in sys.argv:
        asyncio.run(run_baseline_comparison(eval_path, fixtures_path))
    else:
        summary = asyncio.run(run_evaluation(eval_path, fixtures_path))
        print_summary(summary)

        # Exit with error code if must-include recall is below 60%
        if summary.must_include_recall < 0.6:
            sys.exit(1)
