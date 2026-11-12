"""
Check that the local MOF PostgreSQL database matches release 20261029-context-v1.

Connection and file locations come from configs/mof_postgres.env.
Paths there may be relative to the repository root. See
mini_marie/mop_mof/README.md for the local layout.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from mini_marie.cache_paths import repo_root
from mini_marie.mop_mof.mof.mof_postgres import competency_runs_dir, curated_root, db

EXPECTED = {
    "mofs.mofs": 947640,
    "mofs.representations": 1030214,
    "mofs_context.all_observations": 19946144,
    "mofs_qa.geometry": 1157362,
    "mofs_qa.chemistry": 5387070,
    "mofs.procedures": 3582,
    "mofs.isotherms": 957332,
}

REQUIRED_SCHEMAS = {
    "mofs",
    "mofs_clean",
    "mofs_context",
    "mofs_recovered",
    "mofs_qa",
    "mofs_source_data",
    "mofs_registry",
}


def _count(sql: str) -> int:
    rows = db().rows(sql)
    if not rows:
        return 0
    value = next(iter(rows[0].values()))
    return int(value)


def main() -> int:
    failures: list[str] = []
    print("=== Release row counts ===")
    for label, expected in EXPECTED.items():
        got = _count(f"SELECT count(*)::int AS n FROM {label}")
        mark = "OK" if got == expected else "MISMATCH"
        print(f"  {label}: {got} (expected {expected}) {mark}")
        if got != expected:
            failures.append(f"{label}: {got} != {expected}")

    schemas = [
        row["nspname"]
        for row in db().rows(
            "SELECT nspname FROM pg_namespace WHERE nspname LIKE 'mofs%' ORDER BY 1"
        )
    ]
    missing = sorted(REQUIRED_SCHEMAS - set(schemas))
    print("\n=== Schemas ===")
    print(" ", ", ".join(schemas))
    if missing:
        failures.append("missing schemas: " + ", ".join(missing))
        print("  MISSING:", ", ".join(missing))
    else:
        print("  required schemas present")

    owner_rows = db().rows("SELECT value FROM mofs_qa.build_info WHERE key = 'owner'")
    owner = owner_rows[0]["value"] if owner_rows else ""
    print("\n=== QA interface ===")
    print(f"  build_info.owner = {owner!r}")
    if owner != "local-stack-curated-v1":
        failures.append(f"mofs_qa not installed (owner={owner!r})")

    gold_bench = competency_runs_dir() / "curated_g01_g21" / "summary.json"
    print("\n=== Curated G01-G21 SQL benchmark ===")
    if not gold_bench.is_file():
        failures.append(f"missing benchmark run: {gold_bench}")
        print(f"  NOT RUN — {gold_bench}")
    else:
        summary = json.loads(gold_bench.read_text(encoding="utf-8"))
        ok_n = sum(row.get("sql", {}).get("status") == "ok" for row in summary)
        print(f"  {ok_n}/{len(summary)} queries ok — {gold_bench}")
        if ok_n != len(summary):
            failures.append(f"G01-G21 SQL: only {ok_n}/{len(summary)} ok")

    curated = curated_root()
    refs = [
        curated.parents[3] / "MOFs_aggregation_20261029" / "answer_comparison.csv",
        curated / "contracts.tsv",
        curated.parent / "gold" / "gold_questions.csv",
    ]
    print("\n=== Reference artifacts ===")
    for path in refs:
        exists = path.is_file()
        print(f"  {'OK' if exists else 'MISSING'} {path}")
        if not exists:
            failures.append(f"missing file {path}")

    suite = repo_root() / "mini_marie" / "mop_mof" / "mof" / "workflows" / "competency_suite.json"
    if suite.is_file():
        workflows = json.loads(suite.read_text(encoding="utf-8")).get("workflows", [])
        print(f"\n=== Marie competency_suite.json ===\n  {len(workflows)} workflows")
    else:
        failures.append(f"missing Marie suite: {suite}")

    if failures:
        print("\nFAILED:")
        for item in failures:
            print(f"  - {item}")
        return 1
    print("\nAll competency data checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
