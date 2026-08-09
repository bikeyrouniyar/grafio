"""Live A/B: real Claude API, native tools vs Grafio MCP — validates cost_bench.

Runs the cost_tasks.json set twice through the real Anthropic API and reads the
**actual billed usage** (input / output / cache_creation / cache_read), so we
can check the deterministic proxy in cost_bench.py against ground truth rather
than trusting the char-based estimator.

  Arm A (native): the model gets local `grep` and `read_file` tools scoped to
                  the fixture repo — the same affordances Claude Code's Grep/Read
                  give it.
  Arm B (grafio): the model gets the Grafio MCP tools, forwarded to a running
                  daemon over HTTP (so the daemon must be up and the fixture
                  indexed).

This is **not** a CI gate — it costs real money and is non-deterministic. It is
gated on ANTHROPIC_API_KEY and the `anthropic` SDK; both absent → clean skip.

Run:  ANTHROPIC_URL unchanged; GRAFIO_URL optional.
      python tests/evaluation/live_ab.py [--model claude-opus-4-8] [--repo-id python-sample]
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

FIXTURES = Path(__file__).parent.parent / "fixtures"
DEFAULT_MODEL = "claude-opus-4-8"
GRAFIO_URL = os.environ.get("GRAFIO_URL", "http://127.0.0.1:9742")
MAX_TURNS = 12


def _skip(msg: str) -> None:
    print(f"[live_ab] SKIP: {msg}")
    sys.exit(0)


# --- Native tools (local, scoped to the fixture) --------------------------


def _tool_grep(root: Path, pattern: str) -> str:
    try:
        out = subprocess.run(
            ["rg", "--no-heading", "--line-number", pattern, str(root)],
            capture_output=True,
            text=True,
            timeout=20,
        ).stdout
    except (FileNotFoundError, subprocess.SubprocessError):
        out = subprocess.run(
            ["grep", "-rn", pattern, str(root)],
            capture_output=True,
            text=True,
            timeout=20,
        ).stdout
    return out or "(no matches)"


def _tool_read(root: Path, rel_path: str, offset: int = 1, limit: int = 80) -> str:
    target = (root / rel_path).resolve()
    if not str(target).startswith(str(root.resolve())):
        return "error: path escapes repo"
    try:
        lines = target.read_text().splitlines()
    except OSError as e:
        return f"error: {e}"
    chunk = lines[max(0, offset - 1) : offset - 1 + limit]
    return "\n".join(f"{offset + i}: {ln}" for i, ln in enumerate(chunk))


NATIVE_TOOLS = [
    {
        "name": "grep",
        "description": "Search the repository for a regex/string. Returns file:line matches.",
        "input_schema": {
            "type": "object",
            "properties": {"pattern": {"type": "string"}},
            "required": ["pattern"],
        },
    },
    {
        "name": "read_file",
        "description": "Read a slice of a file. Provide a relative path; optional offset/limit.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "offset": {"type": "integer"},
                "limit": {"type": "integer"},
            },
            "required": ["path"],
        },
    },
]

# --- Grafio tools (forwarded to the daemon) -------------------------------

GRAFIO_TOOLS = [
    {
        "name": "code_graph_search",
        "description": "Find symbols by name. Returns ranked name+file+line+signature.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
    {
        "name": "code_graph_impact",
        "description": "Transitive callers of a symbol (impact of changing it), with confidence.",
        "input_schema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "line": {"type": "integer"},
                "symbol": {"type": "string"},
            },
        },
    },
    {
        "name": "code_graph_context",
        "description": "Call-graph context around a file:line anchor (signatures + snippets).",
        "input_schema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "line": {"type": "integer"},
                "query": {"type": "string"},
            },
            "required": ["file_path", "line", "query"],
        },
    },
]


def _grafio_call(httpx_client, repo_id: str, name: str, args: dict) -> str:
    try:
        if name == "code_graph_search":
            r = httpx_client.post(
                f"{GRAFIO_URL}/graph/search",
                json={"repo_id": repo_id, "query": args["query"], "limit": 5},
            )
            return json.dumps(r.json())[:4000]
        if name == "code_graph_impact":
            r = httpx_client.post(
                f"{GRAFIO_URL}/context/impact",
                json={
                    "repo_id": repo_id,
                    "file_path": args.get("file_path"),
                    "line": args.get("line"),
                    "symbol": args.get("symbol"),
                    "depth": 2,
                },
            )
            return json.dumps(r.json())[:4000]
        if name == "code_graph_context":
            r = httpx_client.post(
                f"{GRAFIO_URL}/context/query",
                json={
                    "repo_id": repo_id,
                    "file_path": args["file_path"],
                    "cursor_line": args["line"],
                    "query": args["query"],
                    "options": {"max_nodes": 4, "max_token_budget": 800, "detail": "code"},
                },
            )
            return json.dumps(r.json())[:4000]
    except Exception as e:  # noqa: BLE001
        return f"error: {e}"
    return f"unknown tool {name}"


@dataclass
class Usage:
    input: int = 0
    output: int = 0
    cache_creation: int = 0
    cache_read: int = 0
    tool_calls: int = 0

    def add(self, u) -> None:
        self.input += getattr(u, "input_tokens", 0) or 0
        self.output += getattr(u, "output_tokens", 0) or 0
        self.cache_creation += getattr(u, "cache_creation_input_tokens", 0) or 0
        self.cache_read += getattr(u, "cache_read_input_tokens", 0) or 0


@dataclass
class ArmRun:
    usage: Usage
    answer: str
    correct: bool


def run_arm(client, model, tools, dispatch, question, expect) -> ArmRun:
    """One agent loop. `dispatch(name, args) -> str` executes a tool call."""
    messages = [{"role": "user", "content": question}]
    usage = Usage()
    answer = ""
    for _ in range(MAX_TURNS):
        resp = client.messages.create(
            model=model,
            max_tokens=2048,
            tools=tools,
            messages=messages,
        )
        usage.add(resp.usage)
        messages.append({"role": "assistant", "content": resp.content})
        tool_results = []
        for block in resp.content:
            if block.type == "text":
                answer += block.text
            elif block.type == "tool_use":
                usage.tool_calls += 1
                result = dispatch(block.name, block.input)
                tool_results.append(
                    {"type": "tool_result", "tool_use_id": block.id, "content": result}
                )
        if resp.stop_reason != "tool_use":
            break
        messages.append({"role": "user", "content": tool_results})
    correct = all(e.lower() in answer.lower() for e in expect)
    return ArmRun(usage=usage, answer=answer.strip(), correct=correct)


def main() -> None:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        _skip("ANTHROPIC_API_KEY not set")
    try:
        import anthropic
        import httpx
    except ImportError:
        _skip("pip install anthropic httpx to run the live A/B")

    model = DEFAULT_MODEL
    repo_id = "python-sample"
    if "--model" in sys.argv:
        model = sys.argv[sys.argv.index("--model") + 1]
    if "--repo-id" in sys.argv:
        repo_id = sys.argv[sys.argv.index("--repo-id") + 1]

    root = FIXTURES / repo_id
    client = anthropic.Anthropic(api_key=api_key)
    httpx_client = httpx.Client(timeout=30)

    # Probe the daemon; the grafio arm needs it up + the repo indexed.
    grafio_ok = True
    try:
        httpx_client.get(f"{GRAFIO_URL}/health").raise_for_status()
    except Exception:  # noqa: BLE001
        grafio_ok = False
        print(f"[live_ab] daemon not reachable at {GRAFIO_URL} — running native arm only")

    tasks = json.loads((Path(__file__).parent / "cost_tasks.json").read_text())
    tasks = [t for t in tasks if t["fixture"] == repo_id]

    print(f"\n{'=' * 78}")
    print(f"  LIVE A/B (real billed tokens)   model={model}  repo={repo_id}")
    print(f"{'=' * 78}")
    print(
        f"  {'task':<22} {'arm':<7} {'in':>6} {'out':>6} "
        f"{'cwrite':>7} {'cread':>7} {'calls':>5} {'ok':>3}"
    )

    def native_dispatch(name, args):
        if name == "grep":
            return _tool_grep(root, args["pattern"])
        if name == "read_file":
            return _tool_read(root, args["path"], args.get("offset", 1), args.get("limit", 80))
        return f"unknown tool {name}"

    for task in tasks:
        q = task["question"]
        expect = task.get("expect", [])
        native = run_arm(client, model, NATIVE_TOOLS, native_dispatch, q, expect)
        _print_row(task["id"], "native", native)
        if grafio_ok:
            graf = run_arm(
                client,
                model,
                GRAFIO_TOOLS,
                lambda n, a: _grafio_call(httpx_client, repo_id, n, a),
                q,
                expect,
            )
            _print_row(task["id"], "grafio", graf)

    print("\n  Compare these billed numbers against cost_bench.py's proxy deltas.")


def _print_row(task_id: str, arm: str, run: ArmRun) -> None:
    u = run.usage
    print(
        f"  {task_id:<22} {arm:<7} {u.input:>6} {u.output:>6} "
        f"{u.cache_creation:>7} {u.cache_read:>7} {u.tool_calls:>5} "
        f"{'Y' if run.correct else 'n':>3}"
    )


if __name__ == "__main__":
    main()
