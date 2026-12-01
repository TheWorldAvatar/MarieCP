"""Run every joined competency question and compare it to the reviewed SQL.

Writes a gitignored report under competency_runs. Does not print connection secrets.
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any, Dict, List

from mini_marie.mop_mof.mof.competency_workflow_engine import (
    load_workflow,
    run_competency_workflow,
)
from mini_marie.mop_mof.mof.joined_competency import (
    load_catalog,
    run_sql_text,
    spearman_rows,
    sql_path,
)

REPORT = (
    Path(__file__).resolve().parent / "competency_runs" / "joined_comparison.json"
)


def _order_key(row: Dict[str, Any], keys: List[str]) -> tuple:
    parts = []
    for key in keys:
        value = row.get(key)
        if value is None:
            parts.append((0, ""))
        elif isinstance(value, bool):
            parts.append((1, str(value)))
        elif isinstance(value, (int, float)):
            parts.append((2, float(value)))
        else:
            parts.append((3, str(value)))
    return tuple(parts)


def _same_rows(left: List[Dict[str, Any]], right: List[Dict[str, Any]]) -> bool:
    """Row equality with the same numeric tolerance as mof-join's answer comparison."""
    if len(left) != len(right):
        return False
    keys = sorted({key for row in left + right for key in row})

    def ordered(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return sorted(rows, key=lambda row: _order_key(row, keys))

    for a, b in zip(ordered(left), ordered(right)):
        for key in keys:
            x, y = a.get(key), b.get(key)
            if isinstance(x, bool) or isinstance(y, bool):
                if x != y:
                    return False
            elif isinstance(x, (int, float)) and isinstance(y, (int, float)):
                if isinstance(x, int) and isinstance(y, int):
                    if x != y:
                        return False
                elif not math.isclose(float(x), float(y), rel_tol=1e-8, abs_tol=1e-7):
                    return False
            elif x != y:
                return False
    return True


def _sample(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {}
    out = {}
    for key, value in list(rows[0].items())[:8]:
        text = "" if value is None else str(value)
        out[key] = text if len(text) <= 160 else text[:157] + "..."
    return out


def _semi(qid: str, part: str, semi_main: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Direct execution of the reviewed SQL, not the workflow cache."""
    if part == "analysis":
        return spearman_rows(semi_main)
    return run_sql_text(sql_path(qid, part).read_text(encoding="utf-8"))


def main() -> None:
    from mini_marie.mop_mof.mof import joined_competency as joined

    report: List[Dict[str, Any]] = []
    for item in load_catalog():
        qid = item["id"]
        started = time.perf_counter()
        entry: Dict[str, Any] = {
            "id": qid,
            "question": item["question"],
            "status": "match",
            "parts": [],
        }
        try:
            joined._PART_CACHE.clear()
            workflow = load_workflow(qid)
            result = run_competency_workflow(workflow, mode="online", online_limit=10)
            joined._PART_CACHE.clear()
            steps = {
                str((step.get("input") or {}).get("part") or ""): step
                for step in result.get("call_trace") or []
            }
            semi_main: List[Dict[str, Any]] = []
            for part in item["parts"]:
                step = steps.get(part) or {}
                if step.get("error"):
                    entry["status"] = "mismatch"
                    entry["parts"].append(
                        {
                            "part": part,
                            "match": False,
                            "error": step.get("error"),
                            "marie_rows": 0,
                        }
                    )
                    continue
                if part == "analysis":
                    semi_rows = spearman_rows(semi_main)
                else:
                    semi_rows = run_sql_text(
                        sql_path(qid, part).read_text(encoding="utf-8")
                    )
                    if part == "main":
                        semi_main = semi_rows
                marie_rows = list(step.get("rows") or [])
                same = _same_rows(semi_rows, marie_rows)
                part_report = {
                    "part": part,
                    "match": same,
                    "semi_rows": len(semi_rows),
                    "marie_rows": len(marie_rows),
                    "sample": _sample(marie_rows),
                }
                if not same:
                    entry["status"] = "mismatch"
                    part_report["semi_sample"] = _sample(semi_rows)
                entry["parts"].append(part_report)
            if result.get("status") == "error" and entry["status"] == "match":
                entry["status"] = "mismatch"
                entry["error"] = result.get("answer")
        except Exception as exc:
            entry["status"] = "not-run"
            entry["error"] = f"{type(exc).__name__}: {exc}"
        entry["seconds"] = round(time.perf_counter() - started, 1)
        report.append(entry)
        print(
            f"{qid}\t{entry['status']}\t{entry['seconds']}s\t{entry.get('error', '')}",
            flush=True,
        )
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    counts: Dict[str, int] = {}
    for row in report:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    print("SUMMARY", counts, "report", REPORT)


if __name__ == "__main__":
    main()
