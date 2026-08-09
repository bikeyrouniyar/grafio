"""Deterministic cost benchmark: Grafio MCP vs native Grep/Read.

Answers the question the retrieval eval (run_eval.py) cannot: for a fixed set of
realistic code questions, does routing through the Grafio MCP server cost more
or fewer **billed tokens** than letting the model use native Grep + Read?

For each task we build the two arms as an agent loop (a list of token_model.Step)
and price both with the same cached-prefix model and char-based estimator:

  Native arm  — mechanically derived from the repo: a real ripgrep for the
                symbol (its output = the tokens the model would read), then one
                Read per call site (the enclosing function's bytes). One tool
                round-trip per Grep/Read.
  Grafio arm  — one MCP call. Its result is sized by rendering the same compact
                text the TS formatters produce (search / context / impact), plus
                the always-loaded Grafio tool-definition overhead on the prefix.
                For "ungraphable" tasks the graph has no useful answer, so the
                arm is one wasted MCP call followed by the full native path —
                this is the honest -EV case and the benchmark must show it.

Run:  python tests/evaluation/cost_bench.py [--model claude-opus-4-8]
Exit non-zero if Grafio is net-negative on a type it claims to win
(multi_hop_impact, cross_file_flow).
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from grafio.config import load_config  # noqa: E402
from grafio.db.connection import Database  # noqa: E402
from grafio.indexer.orchestrator import Indexer  # noqa: E402
from grafio.retriever.retriever import Retriever  # noqa: E402
from grafio.server.schemas import (  # noqa: E402
    ContextQueryRequest,
    ImpactAnalysisRequest,
    QueryOptions,
)

sys.path.insert(0, str(Path(__file__).parent))
from token_model import Step, account_session, estimate_tokens  # noqa: E402

# --- Loop constants. Held identical across both arms so they cancel in the
# delta; they affect only the absolute numbers (which live_ab.py validates).
BASE_PROMPT_TOKENS = 1500  # system prompt + harness + user question
ANSWER_TOKENS = 120  # final answer — same regardless of how info was gathered
REASON_TOKENS = 30  # short per-turn model reasoning
TOOLCALL_TOKENS = 25  # cost to emit one tool_use JSON block

# Grafio's two always-loaded tool descriptions (find + impact) ride in every
# system prompt. Measured from mcp-server/src/tools.ts (defer_loading: false).
GRAFIO_ALWAYS_LOADED_TOKENS = 220

FIXTURES = Path(__file__).parent.parent / "fixtures"
WIN_TYPES = {"multi_hop_impact", "cross_file_flow"}

# Mirror of mcp-server/src/routing.ts:deferToGrepMessage — keep in sync. The
# "intelligent" arm uses this to decide, before any daemon call, that a literal
# lookup should go straight to Grep.
_LITERAL_HINTS = (
    "log message", "log line", "logger", "logging", "error message",
    "error string", "string literal", "config key", "config value",
    "configuration", "setting", "env var", "environment variable",
    "header value", "feature flag", "regex",
)


def _has_code_identifier(query: str) -> bool:
    import re

    return bool(
        re.search(r"\b[A-Z][a-zA-Z0-9]{2,}\b", query)
        or re.search(r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b", query)
        or re.search(r"/[A-Za-z]", query)
    )


def _looks_literal(query: str) -> bool:
    import re

    q = query.lower()
    quoted = bool(re.search(r"[\"'`][^\"'`]{2,}[\"'`]", query))
    hinted = any(h in q for h in _LITERAL_HINTS)
    return quoted or (hinted and not _has_code_identifier(query))


@dataclass
class ArmResult:
    steps: int
    cache_creation: int
    cache_read: int
    output: int
    usd: float


@dataclass
class TaskResult:
    task_id: str
    type: str
    native: ArmResult
    grafio: ArmResult
    grafio_gated: ArmResult

    @property
    def usd_delta(self) -> float:
        """Plain Grafio vs native (negative = Grafio cheaper)."""
        return self.grafio.usd - self.native.usd

    @property
    def gated_delta(self) -> float:
        """Gated Grafio vs native (the dynamic-routing arm)."""
        return self.grafio_gated.usd - self.native.usd


# --------------------------------------------------------------------------
# Native arm — real ripgrep + real file reads
# --------------------------------------------------------------------------


def _ripgrep_tokens(root: Path, query: str) -> int:
    """Tokens of what `rg <query>` would put in the model's context."""
    try:
        out = subprocess.run(
            ["rg", "--no-heading", "--line-number", query, str(root)],
            capture_output=True,
            text=True,
            timeout=20,
        ).stdout
    except (FileNotFoundError, subprocess.SubprocessError):
        # Fall back to grep -rn if ripgrep isn't installed.
        out = subprocess.run(
            ["grep", "-rn", query, str(root)],
            capture_output=True,
            text=True,
            timeout=20,
        ).stdout
    return estimate_tokens(out)


async def _enclosing_snippet_tokens(db: Database, repo_id: str, root: Path, target: str) -> int:
    """Tokens of the function body the model would Read at `file:line`."""
    file_path, _, line_s = target.rpartition(":")
    line = int(line_s)
    node = await db.fetchone(
        """SELECT start_line, end_line FROM nodes
           WHERE repo_id = ? AND file_path = ?
             AND start_line <= ? AND end_line >= ?
             AND kind IN ('function','method','class')
           ORDER BY (end_line - start_line) ASC LIMIT 1""",
        (repo_id, file_path, line, line),
    )
    abs_path = root / file_path
    try:
        lines = abs_path.read_text().splitlines()
    except OSError:
        return 0
    if node:
        start, end = node["start_line"], node["end_line"]
    else:  # unindexed (e.g. a route decorator line) — model reads a window
        start, end = max(1, line - 2), line + 12
    body = "\n".join(lines[start - 1 : end])
    return estimate_tokens(body)


async def native_steps(
    db: Database, repo_id: str, root: Path, task: dict, include_prompt: bool
) -> list[Step]:
    """The Grep + per-call-site Read round-trips the model would run.

    ``include_prompt`` is False when these steps are appended after a wasted
    Grafio call (the prompt is already in context)."""
    query = task.get("grep_query", task.get("symbol", ""))
    grep_tokens = _ripgrep_tokens(root, query)
    read_targets = task.get("native_reads", [])

    steps: list[Step] = []
    if include_prompt:
        steps.append(Step(BASE_PROMPT_TOKENS, REASON_TOKENS + TOOLCALL_TOKENS, "prompt+grep"))
    else:
        steps.append(Step(0, REASON_TOKENS + TOOLCALL_TOKENS, "grep"))
    # Turn: read grep output, emit the first Read.
    steps.append(Step(grep_tokens, REASON_TOKENS + TOOLCALL_TOKENS, "grep-result"))
    # One Read round-trip per call site.
    for i, target in enumerate(read_targets):
        snip = await _enclosing_snippet_tokens(db, repo_id, root, target)
        is_last = i == len(read_targets) - 1
        out = ANSWER_TOKENS if is_last else REASON_TOKENS + TOOLCALL_TOKENS
        steps.append(Step(snip, out, f"read:{target}"))
    if not read_targets:
        steps.append(Step(0, ANSWER_TOKENS, "answer"))
    return steps


async def native_arm(db: Database, repo_id: str, root: Path, task: dict) -> ArmResult:
    steps = await native_steps(db, repo_id, root, task, include_prompt=True)
    return _price("native", steps, task)


# --------------------------------------------------------------------------
# Grafio arm — one MCP call, result sized by mirroring the TS formatters
# --------------------------------------------------------------------------


async def _search_render_tokens(db: Database, repo_id: str, symbol: str) -> int:
    rows = await db.fetchall(
        """SELECT kind, fq_name, file_path, start_line, signature FROM nodes
           WHERE repo_id = ? AND name LIKE ? AND kind != 'file' LIMIT 5""",
        (repo_id, f"%{symbol}%"),
    )
    lines = [f"search {len(rows)} matches:"]
    for r in rows:
        row = f"  {r['kind']} {r['fq_name']} {r['file_path']}:{r['start_line']}"
        if r["signature"]:
            row += f" | {r['signature']}"
        lines.append(row)
    return estimate_tokens("\n".join(lines))


async def _context_render_tokens(retriever: Retriever, repo_id: str, task: dict) -> int:
    anchor = task["anchor"]
    resp = await retriever.query(
        ContextQueryRequest(
            repo_id=repo_id,
            file_path=anchor["file"],
            cursor_line=anchor["line"],
            query=task["question"],
            options=QueryOptions(max_nodes=4, max_token_budget=800, detail="code"),
        )
    )
    # Mirror formatContextResponse: one line per node + optional snippet.
    lines = [f"ctx {resp.tier}", f"anchor {resp.anchor.kind} {resp.anchor.fq_name}"]
    for n in resp.nodes:
        lines.append(f"{n.kind} {n.fq_name} {n.file_path}:{n.start_line}-{n.end_line}")
        if n.signature:
            lines.append(f"  sig: {n.signature}")
        if n.code_snippet:
            lines.append(n.code_snippet)
    for p in resp.paths:
        lines.append(f"  {p.from_node} -[{','.join(p.relations)}]-> {p.to_node}")
    return estimate_tokens("\n".join(lines))


async def _impact_render_tokens(retriever: Retriever, repo_id: str, task: dict) -> int:
    anchor = task["anchor"]
    resp = await retriever.impact_analysis(
        ImpactAnalysisRequest(
            repo_id=repo_id,
            file_path=anchor["file"],
            line=anchor["line"],
            depth=2,
        )
    )
    lines = [
        f"impact target {resp.target_node.kind} {resp.target_node.fq_name}",
        f"summary: {resp.summary}",
    ]
    for n in resp.impacted_nodes:
        lines.append(
            f"  {n.fq_name} {n.file_path}:{n.start_line} d={n.distance} "
            f"{n.impact_type} {n.confidence}"
        )
    if resp.truncated:
        lines.append(f"truncated: {resp.truncated} more callers")
    return estimate_tokens("\n".join(lines))


async def grafio_arm(
    db: Database,
    repo_id: str,
    root: Path,
    retriever: Retriever,
    task: dict,
    gated: bool,
) -> ArmResult:
    """`gated` toggles the dynamic routing gate (routing.ts). Off = today's
    "model always calls Grafio"; on = the literal gate redirects -EV literal
    lookups to Grep before doing the wasteful work."""
    ttype = task["type"]
    base = BASE_PROMPT_TOKENS + GRAFIO_ALWAYS_LOADED_TOKENS
    arm = "grafio+gate" if gated else "grafio"

    if ttype == "ungraphable":
        if gated and _looks_literal(task["question"]):
            # Gate fires: one cheap redirect, then straight to native Grep.
            steps = [Step(base, REASON_TOKENS + TOOLCALL_TOKENS, "gate→grep")]
            steps += await native_steps(db, repo_id, root, task, include_prompt=False)
            return _price(arm, steps, task)
        # Ungated: a literal symbol search surfaces weak partial-name matches
        # that lure the model into reading a wrong symbol before it gives up.
        weak = await _search_render_tokens(db, repo_id, task.get("grep_query", ""))
        anchor = task["anchor"]
        wasted = await _enclosing_snippet_tokens(
            db, repo_id, root, f"{anchor['file']}:{anchor['line']}"
        )
        steps = [
            Step(base, REASON_TOKENS + TOOLCALL_TOKENS, "grafio-call"),
            Step(weak, REASON_TOKENS + TOOLCALL_TOKENS, "weak-matches→investigate"),
            Step(wasted, REASON_TOKENS + TOOLCALL_TOKENS, "wasted-read→give-up"),
        ]
        steps += await native_steps(db, repo_id, root, task, include_prompt=False)
        return _price(arm, steps, task)

    if ttype == "symbol_lookup":
        bundle = await _search_render_tokens(db, repo_id, task["symbol"])
    elif ttype in ("in_file_explain", "cross_file_flow"):
        bundle = await _context_render_tokens(retriever, repo_id, task)
    elif ttype == "multi_hop_impact":
        bundle = await _impact_render_tokens(retriever, repo_id, task)
    else:
        raise ValueError(f"unknown task type {ttype}")

    steps = [
        Step(base, REASON_TOKENS + TOOLCALL_TOKENS, "grafio-call"),
        Step(bundle, ANSWER_TOKENS, "bundle→answer"),
    ]
    return _price(arm, steps, task)


# --------------------------------------------------------------------------


def _price(arm: str, steps: list[Step], task: dict) -> ArmResult:
    # Model is injected by the caller via a module global to keep signatures lean.
    cost = account_session(steps, _MODEL)
    return ArmResult(
        steps=len(steps),
        cache_creation=cost.cache_creation,
        cache_read=cost.cache_read,
        output=cost.output,
        usd=cost.usd,
    )


_MODEL = "claude-opus-4-8"


async def run(model: str) -> list[TaskResult]:
    global _MODEL
    _MODEL = model
    tasks = json.loads((Path(__file__).parent / "cost_tasks.json").read_text())
    config = load_config()
    results: list[TaskResult] = []

    by_fixture: dict[str, list[dict]] = {}
    for t in tasks:
        by_fixture.setdefault(t["fixture"], []).append(t)

    for fixture, fixture_tasks in by_fixture.items():
        root = FIXTURES / fixture
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "bench.db")
            await db.connect()
            try:
                indexer = Indexer(db=db, config=config.indexing)
                await indexer.index_repo(fixture, root)
                retriever = Retriever(db=db, config=config.retrieval, root_paths={fixture: root})
                for task in fixture_tasks:
                    nat = await native_arm(db, fixture, root, task)
                    graf = await grafio_arm(
                        db, fixture, root, retriever, task, gated=False
                    )
                    gated = await grafio_arm(
                        db, fixture, root, retriever, task, gated=True
                    )
                    results.append(
                        TaskResult(task["id"], task["type"], nat, graf, gated)
                    )
            finally:
                await db.close()
    return results


def print_report(results: list[TaskResult], model: str) -> bool:
    print(f"\n{'=' * 78}")
    print(f"  Cost benchmark — Grafio MCP vs native Grep/Read   model={model}")
    print(f"{'=' * 78}")
    print(
        f"  {'task':<24} {'type':<17} {'native$':>8} {'grafio$':>8} "
        f"{'+gate$':>8} {'Δplain':>8} {'Δgate':>8}"
    )
    print(f"  {'-' * 76}")

    by_type: dict[str, list[TaskResult]] = {}
    for r in results:
        by_type.setdefault(r.type, []).append(r)
        print(
            f"  {r.task_id:<24} {r.type:<17} {r.native.usd * 1e3:>8.3f} "
            f"{r.grafio.usd * 1e3:>8.3f} {r.grafio_gated.usd * 1e3:>8.3f} "
            f"{r.usd_delta * 1e3:>+8.3f} {r.gated_delta * 1e3:>+8.3f}"
        )

    print(f"  {'-' * 76}")
    print("  (USD x1000; Δ<0 = Grafio cheaper than native. +gate = dynamic routing.)\n")
    print("  Per-type means (Δ vs native):")
    regressions: list[str] = []
    for ttype, rs in by_type.items():
        plain = sum(r.usd_delta for r in rs) / len(rs)
        gate = sum(r.gated_delta for r in rs) / len(rs)
        moved = ""
        if abs(gate - plain) > 1e-9:
            moved = f"  (gate moved it {((gate - plain) * 1e3):+.3f})"
        print(
            f"    {ttype:<18} plainΔ$={plain * 1e3:>+8.3f}  "
            f"gateΔ$={gate * 1e3:>+8.3f}{moved}"
        )
        # The gate is what ships, so judge the win-types on the gated arm.
        if ttype in WIN_TYPES and gate > 0:
            regressions.append(ttype)

    if regressions:
        print(f"\n  FAIL: Grafio is net-negative on claimed-win type(s): {', '.join(regressions)}")
        return False
    print("\n  OK: Grafio wins (or ties) on the types it claims to win.")
    return True


if __name__ == "__main__":
    model = "claude-opus-4-8"
    if "--model" in sys.argv:
        model = sys.argv[sys.argv.index("--model") + 1]
    results = asyncio.run(run(model))
    ok = print_report(results, model)
    sys.exit(0 if ok else 1)
