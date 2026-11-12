"""
LLM probe over MOF competency questions using generic atomic tools, then full replay.

The model chooses tools. This script does not call a prewritten workflow.
After each probe, the recorded calls are replayed with the limit removed and
compared to the curated SQL ground truth (G01–G21).

Usage (repo root):
  python -m mini_marie.mop_mof.mof.run_atomic_competency_test --limit 21
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import os
import sys
import time
from pathlib import Path

# langchain-mcp-adapters still imports the pre-rename symbol.
import mcp.client.streamable_http as _streamable_http

if not hasattr(_streamable_http, "streamablehttp_client"):
    _streamable_http.streamablehttp_client = _streamable_http.streamable_http_client

from mini_marie.cache_paths import load_repo_env, repo_root

ROOT = repo_root()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("DEMO_CONFIG", "demo_mofs_postgres")
load_repo_env()

from mini_marie.kgqa.agent import KgqaAgent
from mini_marie.kgqa.mcp_router import RouteResult
from mini_marie.mop_mof.mof.mof_atomic import probe_dir, replay_session
from mini_marie.mop_mof.mof.mof_postgres import competency_runs_dir, curated_root, resolve_repo_path

GOLD = resolve_repo_path(os.environ["MOFS_GOLD_CSV"]) if os.environ.get("MOFS_GOLD_CSV") else (
    curated_root().parent / "gold" / "gold_questions.csv"
)
GT_DIR = (
    resolve_repo_path(os.environ["MOFS_GT_DIR"])
    if os.environ.get("MOFS_GT_DIR")
    else competency_runs_dir() / "curated_g01_g21"
)
OUT = (
    resolve_repo_path(os.environ["MOFS_ATOMIC_REPORT"])
    if os.environ.get("MOFS_ATOMIC_REPORT")
    else competency_runs_dir() / "atomic_llm_report.json"
)


def _nums(value, bag: set) -> None:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, (int, float)):
        bag.add(round(float(value), 4))
    elif isinstance(value, str):
        try:
            bag.add(round(float(value), 4))
        except ValueError:
            pass
    elif isinstance(value, dict):
        for item in value.values():
            _nums(item, bag)
    elif isinstance(value, list):
        for item in value:
            _nums(item, bag)


def _close(left: set, right: set) -> int:
    hit = 0
    for value in left:
        if any(math.isclose(value, other, rel_tol=1e-3, abs_tol=1e-3) for other in right):
            hit += 1
    return hit


def compare(qid: str, full: dict) -> dict:
    gt_path = GT_DIR / f"{qid}.sql.json"
    gt = json.loads(gt_path.read_text(encoding="utf-8")) if gt_path.is_file() else []
    gt_nums: set = set()
    _nums(gt, gt_nums)
    replay_nums: set = set()
    _nums(full.get("calls") or [], replay_nums)
    return {
        "gt_path": str(gt_path),
        "gt_rows": len(gt) if isinstance(gt, list) else None,
        "gt_numbers": len(gt_nums),
        "replay_numbers": len(replay_nums),
        "gt_numbers_found_in_replay": _close(gt_nums, replay_nums),
    }


async def ask_one(agent: KgqaAgent, question: str) -> dict:
    route = RouteResult(
        mcp_servers=["mof-twa"],
        domain="mof",
        domains=["mof"],
        reason="atomic MOF corpus tools; no prewritten competency workflow",
    )
    answer, metadata = await agent.ask(question, route=route, recursion_limit=12)
    return {"answer": answer, "metadata": metadata}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=21)
    parser.add_argument("--only", default="", help="Comma-separated ids, e.g. G01,G04")
    parser.add_argument("--suite", default="gold", choices=["gold", "legacy"])
    args = parser.parse_args()
    if not (os.environ.get("OPENAI_API_KEY") or os.environ.get("REMOTE_API_KEY")):
        raise SystemExit("No API key in the environment (.env).")

    if args.suite == "legacy":
        suite_path = Path(__file__).resolve().parent / "workflows" / "competency_suite.json"
        suite = json.loads(suite_path.read_text(encoding="utf-8"))
        questions = [
            {"id": item["id"], "question_made_precise": item["question"]}
            for item in suite["workflows"]
        ]
    else:
        questions = list(csv.DictReader(GOLD.open(encoding="utf-8")))
    if args.only:
        wanted = {x.strip().upper() for x in args.only.split(",") if x.strip()}
        questions = [q for q in questions if q["id"].upper() in wanted]
    questions = questions[: args.limit]

    agent = KgqaAgent(model_name=os.environ.get("DEMO_LLM_MODEL", "gpt-4o-mini"))
    report = []
    for row in questions:
        qid = row["id"].upper()
        question = row.get("question_made_precise") or row.get("question_as_in_marie") or qid
        session = f"atomic_{qid}"
        os.environ["MOFS_PROBE_SESSION"] = session
        (probe_dir() / "current_session.txt").write_text(session, encoding="utf-8")
        log = probe_dir() / f"{session}.jsonl"
        if log.exists():
            log.unlink()
        print(f"PROBE {qid}", flush=True)
        started = time.perf_counter()
        case = {"id": qid, "question": question, "status": "pending"}
        try:
            online = asyncio.run(ask_one(agent, question))
            case["online_answer"] = (online["answer"] or "")[:1500]
            tools = (online["metadata"].get("tool_activity") or {}).get("executed_tool_name_set")
            case["tools"] = tools
            case["probe_ms"] = round((time.perf_counter() - started) * 1000)
            replay = replay_session(session)
            case["replay"] = replay
            full = json.loads(Path(replay["full_path"]).read_text(encoding="utf-8"))
            case["gt"] = compare(qid, full)
            case["status"] = "pass" if replay["call_count"] else "no_tool_calls"
        except Exception as exc:
            case["status"] = "error"
            case["error"] = str(exc)
            print(f"  ERROR {qid}: {exc}", flush=True)
        report.append(case)
        print(
            f"  {case['status']} tools={case.get('tools')} replay_rows={((case.get('replay') or {}).get('row_counts'))}",
            flush=True,
        )
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")

    failed = [c for c in report if c["status"] != "pass"]
    print(f"Wrote {OUT}  pass={len(report)-len(failed)}/{len(report)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
