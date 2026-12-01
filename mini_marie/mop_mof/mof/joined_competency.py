"""Reviewed joined-MOF questions, answered by their SQL on the open database.

The catalogue is the questions in mof-join ``questions_groups.csv`` except G10.
Each part is the reviewed SQL (and, for G18, the Spearman analysis ask.py adds).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from mini_marie.mop_mof.mof.mof_postgres import db

ROOT = Path(__file__).resolve().parent / "queries" / "joined"
CATALOG_PATH = ROOT / "catalog.json"


def _prepare_sql(sql: str) -> str:
    text = sql.strip().lstrip("\ufeff")
    while text.endswith(";"):
        text = text[:-1].rstrip()
    return text


@lru_cache(maxsize=1)
def load_catalog() -> List[Dict[str, Any]]:
    payload = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return list(payload["questions"])


def question_by_id(question_id: str) -> Dict[str, Any]:
    qid = (question_id or "").strip().upper()
    for item in load_catalog():
        if item["id"] == qid:
            return item
    raise KeyError(f"Unknown joined question {question_id!r}")


def sql_path(question_id: str, part: str) -> Path:
    qid = (question_id or "").strip().upper()
    if part == "main":
        path = ROOT / f"{qid}.sql"
    elif part == "secondary":
        path = ROOT / f"{qid}_2.sql"
    elif part == "analysis":
        raise FileNotFoundError("analysis is computed from the main query")
    else:
        path = ROOT / "details" / f"{qid}_{part}.sql"
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def run_sql_text(sql: str, *, timeout_s: int = 1200) -> List[Dict[str, Any]]:
    return db().rows(_prepare_sql(sql), timeout_s=timeout_s)


def run_sql_file(path: Path, *, timeout_s: int = 1200) -> List[Dict[str, Any]]:
    return run_sql_text(path.read_text(encoding="utf-8"), timeout_s=timeout_s)


def _num(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _ranks(values: List[float]) -> List[float]:
    """Average ranks, 1-based, matching questions.client.ranks."""
    out = [0.0] * len(values)
    order = sorted(range(len(values)), key=values.__getitem__)
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and values[order[j]] == values[order[i]]:
            j += 1
        for k in order[i:j]:
            out[k] = (i + j - 1) / 2 + 1
        i = j
    return out


def spearman_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """G18: Spearman rho with average ranks, one row per pore metric."""
    out: List[Dict[str, Any]] = [
        {
            "metric": "population",
            "pairs": len(rows),
            "rho": None,
            "status": "complete nonnegative pairs separately per metric",
        }
    ]
    for key in ("pld", "lcd", "void_fraction", "surface_area", "pore_volume"):
        pairs = []
        for row in rows:
            x = _num(row.get(key))
            y = _num(row.get("uptake"))
            if x is None or y is None or x < 0 or y < 0:
                continue
            pairs.append((x, y))
        if len(pairs) < 2:
            out.append(
                {
                    "metric": key,
                    "pairs": len(pairs),
                    "rho": None,
                    "status": "insufficient_pairs",
                }
            )
            continue
        rx = _ranks([x for x, _y in pairs])
        ry = _ranks([y for _x, y in pairs])
        xm = sum(rx) / len(rx)
        ym = sum(ry) / len(ry)
        den = (sum((x - xm) ** 2 for x in rx) * sum((y - ym) ** 2 for y in ry)) ** 0.5
        rho = (
            sum((x - xm) * (y - ym) for x, y in zip(rx, ry)) / den if den else None
        )
        out.append(
            {"metric": key, "pairs": len(pairs), "rho": rho, "status": "ok"}
        )
    return out


_PART_CACHE: Dict[tuple, List[Dict[str, Any]]] = {}


def answer_joined_part(question_id: str, part: str = "main") -> List[Dict[str, Any]]:
    """Run one reviewed part. Rows match the SQL result columns."""
    item = question_by_id(question_id)
    part = (part or "main").strip()
    if part not in item["parts"] and part != "analysis":
        raise ValueError(f"{item['id']} has no part {part!r}")
    key = (item["id"], part)
    cached = _PART_CACHE.get(key)
    if cached is not None:
        return cached
    if part == "analysis":
        rows = spearman_rows(answer_joined_part(item["id"], "main"))
    else:
        rows = run_sql_file(sql_path(item["id"], part))
    _PART_CACHE[key] = rows
    return rows
