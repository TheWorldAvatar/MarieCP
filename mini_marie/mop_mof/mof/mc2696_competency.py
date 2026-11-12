"""G01–G21 mc2696 curated questions via local PostgreSQL SQL contracts."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Dict, List

from mini_marie.mop_mof.mof.mof_postgres import curated_root, db, tag_rows


def answer_mc2696_question(question_id: str) -> List[Dict[str, Any]]:
    """Run the reviewed SQL contract for G01–G21."""
    qid = (question_id or "").strip().upper()
    if not qid.startswith("G"):
        qid = f"G{qid}"
    root = curated_root()
    contracts = {
        r["id"]: r for r in csv.DictReader((root / "contracts.tsv").open(), delimiter="\t")
    }
    if qid not in contracts:
        raise ValueError(f"Unknown mc2696 question {question_id!r}; use G01–G21.")
    sql_path = root / "queries" / f"{qid}.sql"
    if not sql_path.is_file():
        raise FileNotFoundError(sql_path)
    rows = db().rows(sql_path.read_text(encoding="utf-8"))
    tagged = tag_rows(rows)
    if tagged:
        tagged[0]["question_id"] = qid
        tagged[0]["mc2696_title"] = contracts[qid].get("title", "")
    else:
        tagged = tag_rows(
            [
                {
                    "question_id": qid,
                    "mc2696_title": contracts[qid].get("title", ""),
                    "status": "empty",
                }
            ]
        )
    return tagged
