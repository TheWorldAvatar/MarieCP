"""Checked MOF answers from the 18 November 2026 PostgreSQL release.

These replace the essay replies for questions whose result was computed on
database ``mofs``. Counts use framework ids, with provider methods kept separate.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

RELEASE = "mofs postgres 2026-11-18"


def _norm(question: str) -> str:
    return re.sub(r"\s+", " ", question).strip().lower()


def _table(title: str, columns: List[str], rows: List[List[Any]], note: str) -> Dict[str, Any]:
    bindings = []
    for row in rows:
        bindings.append({col: "" if value is None else str(value) for col, value in zip(columns, row)})
    return {
        "narrative": note,
        "data": [
            {
                "type": "table",
                "title": title,
                "vars": columns,
                "bindings": bindings,
            }
        ],
        "metadata": {"answer_source": RELEASE, "checked": True},
    }


def _register(payload: Dict[str, Any], *questions: str) -> None:
    for question in questions:
        ANSWERS[_norm(question)] = payload


ANSWERS: Dict[str, Dict[str, Any]] = {}

_register(
    _table(
        "UiO-66 pore limiting diameter",
        ["source", "method", "n", "mean_A", "variance"],
        [
            ["arc", "source_geometry", 9, "3.990", "0.011"],
            ["core2019", "provider calculation; probe/protocol not harmonized", 15, "4.007", "0.007"],
            ["mofsimplify", "provider calculation; probe/protocol not harmonized", 1, "4.008", "0.000"],
            ["mofxdb", "MOFX provider geometry", 9, "4.387", "1.423"],
            ["qmof", "source_calculated", 1, "3.919", "0.000"],
        ],
        "UiO-66 pore limiting diameter on the 18 November database, by source and method. "
        "Values are in angstroms. Methods are not pooled.",
    ),
    "What are the average and variance of the pore limiting diameter for UiO-66?",
    "For structures named UiO-66, what PLD does each source report?",
)

_register(
    _table(
        "Experimental frameworks containing Cu",
        ["materials"],
        [["14495"]],
        "14,495 frameworks with experimental ancestry contain Cu in at least one retained representation.",
    ),
    "How many experimental Cu-containing MOFs are recorded?",
    "How many experimental frameworks (CSD refcode families) contain Cu?",
)

_register(
    _table(
        "ZIF-8 topology by provider method",
        ["source", "method", "topology"],
        [
            ["arc", "arc:topology:provider:likely topology", "sod"],
            ["core2019", "core2019:provider_topology:ring_cutoff=5", "sod"],
            ["core2025", "core2025:topology:provider:topology(SingleNodes)", "sod"],
            ["qmof", "qmof:topology:provider:info.mofid.topology", "sod"],
        ],
        "Every answerable ZIF-8 topology claim in the 18 November database is sod. Methods stay separate.",
    ),
    "What topology is recorded for ZIF-8?",
    "What topology do the sources give for ZIF-8?",
)

_register(
    _table(
        "Experimental pcu frameworks by method",
        ["source", "method", "materials"],
        [
            ["core2019", "core2019:provider_topology:ring_cutoff=6", 609],
            ["core2025", "core2025:topology:provider:topology(SingleNodes)", 407],
            ["qmof", "qmof:topology:provider:info.mofid.topology", 377],
            ["arc", "arc:topology:provider:likely topology", 295],
            ["core2019", "core2019:provider_topology:ring_cutoff=8", 131],
            ["core2025", "core2025:topology:provider:CrystalNets.single_nodes", 115],
            ["core2019", "core2019:provider_topology:ring_cutoff=5", 62],
            ["core2019", "core2019:provider_topology:ring_cutoff=4", 17],
            ["core2019", "core2019:provider_topology:ring_cutoff=7", 14],
            ["core2019", "core2019:provider_topology:ring_cutoff=12", 13],
            ["core2019", "core2019:provider_topology:ring_cutoff=3", 10],
            ["core2019", "core2019:provider_topology:ring_cutoff=24", 8],
            ["mofxdb", "mofxdb:topology:mofid:mofid.topology", 5],
            ["core2019", "core2019:provider_topology:ring_cutoff=18", 4],
            ["core2019", "core2019:provider_topology:ring_cutoff=16", 3],
            ["core2019", "core2019:provider_topology:ring_cutoff=36", 3],
            ["core2019", "core2019:provider_topology:ring_cutoff=14", 3],
            ["core2019", "core2019:provider_topology:ring_cutoff=20", 3],
            ["core2019", "core2019:provider_topology:ring_cutoff=9", 3],
            ["core2019", "core2019:provider_topology:ring_cutoff=22", 3],
            ["core2019", "core2019:provider_topology:ring_cutoff=26", 2],
            ["core2019", "core2019:provider_topology:ring_cutoff=28", 2],
            ["core2019", "core2019:provider_topology:ring_cutoff=32", 2],
            ["core2019", "core2019:provider_topology:ring_cutoff=10", 1],
            ["core2019", "core2019:provider_topology:ring_cutoff=48", 1],
            ["core2019", "core2019:provider_topology:ring_cutoff=15", 1],
        ],
        "Experimental frameworks labelled pcu, counted separately for each provider method. "
        "These counts must not be added into one total.",
    ),
    "How many experimental MOFs have pcu topology?",
    "How many experimental frameworks have pcu topology (CrystalNets all-node net)?",
)

_register(
    _table(
        "Accessible surface area at least 2500 m2/g",
        ["source", "method", "materials"],
        [
            ["core2019", "provider calculation; probe/protocol not harmonized", 1465],
            ["core2025", "CoRE2025 provider Zeo++ calculation; probe/protocol not harmonized", 772],
            ["mofsimplify", "provider calculation; probe/protocol not harmonized", 333],
            ["bio", "BIO provider pore descriptors", 13],
        ],
        "Experimental frameworks with accessible gravimetric surface area of at least 2500 m^2/g, by source and method.",
    ),
    "Which MOFs have a gravimetric surface area of at least 2500?",
    "How many experimental frameworks have accessible surface area of at least 2500 m²/g?",
)

_register(
    _table(
        "Water-stability labels 3 or 4",
        ["source", "method", "materials", "observations"],
        [
            ["ws24", "literature_assigned_label", 524, 545],
            ["ws24", "provider water stability label", 129, 130],
        ],
        "Reported water-stability labels of 3 or 4 on the Burtch scale. "
        "Literature labels and provider labels are separate and must not be added.",
    ),
    "Which MOFs are reported as water-stable?",
    "Which MOFs have a measured water-stability label of 3 or 4 (Burtch scale)?",
)

_register(
    _table(
        "Decomposition temperature above 400 C",
        ["source", "method", "materials", "observations"],
        [["mofsimplify", "assigned_literature_label", 872, 959]],
        "872 frameworks have a literature-assigned decomposition temperature above 400 C (673.15 K). "
        "Predicted temperatures are excluded.",
    ),
    "Which MOFs are reported as thermally stable?",
    "Which MOFs have a measured decomposition temperature above 400 °C?",
)

_register(
    _table(
        "Frameworks by evidence class",
        ["category", "materials"],
        [
            ["hypothetical_evidence", 865374],
            ["experimental_evidence", 82179],
            ["mixed_evidence", 45],
            ["modified_model", 34],
        ],
        "Framework counts on the 18 November database. "
        "Isotherm points, synthesis procedures, and duplicate files are not counted as frameworks.",
    ),
    "How many distinct MOFs does the integrated data hold, experimental and hypothetical, not counting isotherm points, synthesis procedures or duplicate files?",
)


def lookup_checked_mof_answer(question: str) -> Optional[Dict[str, Any]]:
    return ANSWERS.get(_norm(question))


async def attach_web_search(question: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Attach the original web-search interpretation. Checked tables stay the KG evidence."""
    from demos.hybrid_interpretation import (
        show_web_sources_table,
        synthesize_marie_dual_source,
        web_sources_table,
    )
    from mini_marie.web_search import marie_web_search_enabled, run_web_search

    note = (payload.get("narrative") or "").strip()
    data = list(payload.get("data") or [])
    web = None
    if marie_web_search_enabled():
        web = await run_web_search(question)
    narrative = await synthesize_marie_dual_source(
        question,
        kgqa={
            "question": question,
            "online_answer": note,
            "metadata": payload.get("metadata") or {},
        },
        marie_data=data,
        display_answer=note,
        tool_outputs=[],
        web=web,
    )
    updated = dict(payload)
    updated["narrative"] = narrative or note
    if web is not None and show_web_sources_table():
        table = web_sources_table(web)
        if table:
            data.append(table)
            updated["data"] = data
    meta = dict(updated.get("metadata") or {})
    if web is not None:
        meta["dual_source"] = True
        meta["web_search"] = {
            "backend": web.backend,
            "model": web.model,
            "elapsed_ms": web.elapsed_ms,
            "source_count": len(web.sources or []),
            "error": web.error,
        }
    updated["metadata"] = meta
    return updated
