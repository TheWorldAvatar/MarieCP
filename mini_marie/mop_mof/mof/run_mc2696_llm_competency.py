"""
Run real LLM competency probes against mc2696 Postgres-backed mof-twa tools.

Usage (from repo root, .env with API keys present):
  set DEMO_CONFIG=demo_mofs_postgres
  python -m mini_marie.mop_mof.mof.run_mc2696_llm_competency --limit 3
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from mini_marie.cache_paths import load_repo_env, repo_root

ROOT = repo_root()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DEMO_CONFIG", "demo_mofs_postgres")
load_repo_env()

from mini_marie.mop_mof.mof.competency_workflow_engine import (
    load_manifest,
    run_competency_workflow,
)

OUT = Path(__file__).resolve().parent / "competency_runs" / "mc2696_llm_report.json"


def _postgres_hits(trace: list) -> bool:
    for step in trace or []:
        meta = step.get("cache_meta") or {}
        if meta.get("data_source") == "postgres" or meta.get("endpoint", "").startswith(
            "postgresql://"
        ):
            return True
        rows = step.get("rows") or step.get("result_rows") or []
        for r in rows[:3]:
            if isinstance(r, dict) and r.get("_data_source") == "postgres_mc2696":
                return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--workflow-prefix", default="MC2696_", help="Filter workflow ids")
    parser.add_argument("--direct-only", action="store_true", help="Skip LLM; run workflows only")
    args = parser.parse_args()

    if not os.environ.get("MOFS_PREFER_POSTGRES"):
        os.environ["MOFS_PREFER_POSTGRES"] = "1"

    manifest = load_manifest()
    workflows = [
        w
        for w in manifest.get("workflows", [])
        if str(w.get("id", "")).startswith(args.workflow_prefix)
    ][: args.limit]

    report: dict = {"workflows": [], "llm": []}
    for wf in workflows:
        t0 = time.perf_counter()
        result = run_competency_workflow(wf, mode="online", online_limit=1000, use_cache=False)
        trace = result.get("call_trace") or []
        pg = _postgres_hits(trace)
        report["workflows"].append(
            {
                "workflow_id": wf.get("id"),
                "question": wf.get("question"),
                "postgres_trace": pg,
                "row_count": result.get("row_count"),
                "ms": round((time.perf_counter() - t0) * 1000),
                "digest": result.get("answer_digest"),
            }
        )
        print(wf.get("id"), "postgres=", pg, "rows=", result.get("row_count"), flush=True)

    if not args.direct_only:
        from mini_marie.kgqa.llm_router import llm_routing_available
        from mini_marie.kgqa.orchestrator import run_online_phase
        from mini_marie.kgqa.question_catalog import filter_catalog, load_catalog

    if not args.direct_only and llm_routing_available():
        entries = [
            e
            for e in filter_catalog(load_catalog(), kind="competency", domain="mof")
            if e.workflow_id.startswith(args.workflow_prefix)
        ][: args.limit]
        model = os.environ.get("DEMO_LLM_MODEL", "gpt-4o-mini")
        for entry in entries:
            t0 = time.perf_counter()
            partial = run_online_phase(
                entry.question,
                model_name=model,
                recursion_limit=12,
            )
            report["llm"].append(
                {
                    "id": entry.id,
                    "question": entry.question,
                    "tools": partial.get("metadata", {})
                    .get("tool_activity", {})
                    .get("executed_tool_name_set"),
                    "answer_preview": (partial.get("online_answer") or "")[:500],
                    "ms": round((time.perf_counter() - t0) * 1000),
                }
            )
            print("LLM", entry.id, partial.get("metadata", {}).get("route"), flush=True)
    else:
        print("LLM phase skipped (no API key or --direct-only)", flush=True)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Wrote", OUT)
    bad = [w for w in report["workflows"] if not w.get("postgres_trace")]
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
