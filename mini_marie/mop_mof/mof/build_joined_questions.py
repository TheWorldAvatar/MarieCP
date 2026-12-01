"""Copy reviewed SQL into Marie and rebuild the joined competency catalogue.

Reads the sibling mof-join checkout. Does not query a database.
"""
from __future__ import annotations

import csv
import html
import json
import re
import shutil
import sys
from pathlib import Path

from mini_marie.mop_mof.mof.joined_competency import ROOT

REPO = Path(__file__).resolve().parents[3]
JOIN = REPO.parent / "mof-join"
CSV_PATH = JOIN / "paper" / "figures" / "fig3" / "questions_groups.csv"
QROOT = JOIN / "knowledge_graph" / "questions"
SUITE_PATH = (
    REPO
    / "mini_marie"
    / "mop_mof"
    / "mof"
    / "workflows"
    / "competency_suite.json"
)
INDEX_PATH = REPO / "demos" / "marie-classic" / "index.html"

# Natural-language questions for the G/E contracts. Planned questions use the
# SQL comment. G10 is omitted: its SQL needs CSD geometry on the same framework.
HUMAN = {
    "G01": "What are the average and variance of the pore limiting diameter for UiO-66?",
    "G02": "How many frameworks with experimental evidence contain copper?",
    "G03": "What identifiers, sources, space groups and topologies are recorded for DUT-67?",
    "G04": "What topology does each source and method record for ZIF-8?",
    "G05": "How many frameworks with experimental evidence have pcu topology, counted separately by source and method?",
    "G06": "How many experimental-evidence frameworks in CoRE MOF 2019 or CoRE MOF 2025 have an accessible surface area of at least 2500 m2/g, by source and method?",
    "G07": "How many experimental-evidence frameworks have a zirconium node and a carboxylate linker in the same decomposition?",
    "G08": "How many frameworks have a reported water-stability label of 3 or 4, by source and method?",
    "G09": "How many frameworks have a reported decomposition temperature above 400 C, by source and method?",
    "G11": "What is the highest ordinary Boyd–Woo CO2 uptake at 0.15 bar and 298 K, in mmol/g?",
    "G12": "How many linked NIST CO2 curves for DUT-67 are retained, and from how many papers?",
    "G13": "How many frameworks are in each provenance category, and how many structural representations do they have?",
    "G14": "What synthesis procedures are linked to ZIF-8, including source, temperature, solvents and method?",
    "G15": "How many Park procedures use water, no amide solvent, and a temperature between 20 and 100 C, and from how many papers?",
    "G16": "For each simulated source, scenario and provenance, what is the highest CO2/N2 mixture uptake, how many frameworks are included, and how many take up at least 2 mmol/g?",
    "G17": "How many retained NIST CO2 curves are ready to compare with a pure-gas ARC-MOF simulation at about 0.15 bar near room temperature on the same uptake basis?",
    "G18": "In Boyd–Woo, how strongly does each pore metric rank with CO2 uptake at 0.15 bar and 298 K?",
    "G19": "Which sources hold MOF-5 or IRMOF-1, how many records and frameworks does each have, and what pore properties and NIST CO2 isotherms do they report?",
    "G20": "What pore-limiting diameter, largest free path diameter and largest cavity diameter are recorded for FIQCEN_clean_pacman, DB0-m2_o30_o30_f0_tbo and str_m2_o30_o30_tbo_sym.2?",
    "G21": "In each source and method, how many geometry profiles have pore diameters out of the order the definitions allow?",
    "E01": "What is each property's canonical unit, and which OM unit does that symbol map to?",
    "E02": "Which values had their unit changed from the one the source gave, by dataset and property, and what are both OM units?",
    "E03": "How many values were derived from each source release?",
    "E04": "How many linkers does each decomposition method find in experimental frameworks and in hypothetical frameworks?",
    "E05": "For generated structures, does each topology method give the net that appears in the name?",
    "E06": "How many synthesis procedures, inputs and chemicals does each dataset record, by chemical role?",
    "E07": "How many heating steps does each synthesis dataset record, and what temperatures in degrees Celsius do they use?",
    "E08": "For SynMOF, which solvents are used for each framework metal with at least 10 procedures, and what mole ratios are reported?",
    "E09": "What text-mining fixes and flags does the graph record for synthesis?",
    "E10": "How many structures have a file checksum, and how many distinct checksums are there?",
    "E11": "How many topology claims does each dataset and method record with a usable net, and how many without?",
}

COMMENT_Q = re.compile(
    r"^([A-Z]+\d+)(?:\s*\([^)]*\))?\.\s+(.+)$"
)


def _sql_dir(qid: str) -> Path:
    if qid.startswith("G"):
        return QROOT / "competency" / "queries"
    if qid.startswith("E"):
        return QROOT / "extension" / "queries"
    return QROOT / "planned" / "queries"


def _question_from_sql(qid: str, text: str) -> str:
    if qid in HUMAN:
        return HUMAN[qid]
    for line in text.splitlines():
        body = line.strip()
        if not body.startswith("--"):
            if body:
                break
            continue
        match = COMMENT_Q.match(body[2:].strip())
        if match and match.group(1) == qid:
            return match.group(2).strip()
    raise ValueError(f"{qid} has no question comment and no human question")


def _limitation(qid: str, competency: dict, extension: dict) -> str:
    if qid in competency:
        row = competency[qid]
        note = (row.get("note") or "").strip()
        reason = (row.get("limitation_reason") or "").strip()
        status = (row.get("answer_status") or "").strip()
        bits = [bit for bit in (note, reason) if bit]
        text = " ".join(bits)
        if status and status not in {"supported_with_stated_scope", "answered"}:
            text = f"{text} Answer status: {status}."
        return text.strip()
    if qid in extension:
        row = extension[qid]
        sensible = (row.get("sensible_if") or "").strip()
        title = (row.get("title") or "").strip()
        if sensible:
            return sensible
        return title
    return ""


def _details() -> dict:
    sys.path.insert(0, str(JOIN / "knowledge_graph"))
    from questions.details import DETAILS  # type: ignore

    out = {}
    for qid, parts in DETAILS.items():
        if qid == "G10":
            continue
        out[qid] = [(name, sql) for name, sql, _rq in parts]
    return out


def _tsv(path: Path) -> dict:
    with path.open(encoding="utf-8", newline="") as handle:
        return {row["id"]: row for row in csv.DictReader(handle, delimiter="\t")}


def _html_option(question: str) -> str:
    asked = html.escape(question, quote=True)
    return f'                        <option value="{asked}">{asked}</option>'


def _mof_optgroups(questions: list) -> str:
    groups: list = []
    by_group: dict = {}
    for item in questions:
        key = item["group_name"]
        if key not in by_group:
            groups.append(key)
            by_group[key] = []
        by_group[key].append(item)
    blocks = []
    for name in groups:
        options = "\n".join(_html_option(item["question"]) for item in by_group[name])
        blocks.append(
            f'                    <optgroup label="{html.escape(name, quote=True)}">\n'
            f"{options}\n"
            "                    </optgroup>"
        )
    return "\n".join(blocks)


def _splice_html(questions: list) -> None:
    text = INDEX_PATH.read_text(encoding="utf-8")
    start = text.find('<optgroup label="The same MOF in several databases">')
    end = text.find("</select>", start)
    if start < 0 or end < 0:
        raise RuntimeError("Could not find the MOF question select in index.html")
    text = text[:start] + _mof_optgroups(questions) + "\n                " + text[end:]
    note = (
        '<p class="mof-open-note">MOF answers use the openly licensed databases only. '
        "CSD-licensed values are not served, so a result can differ from the paper. "
        "A zero is the result inside this release and its stated limits, not a claim that the literature has no such measurement.</p>"
    )
    if 'class="mof-open-note"' not in text:
        text = text.replace(
            '<label for="question-select">Questions by topic</label>',
            note + '\n                <label for="question-select">Questions by topic</label>',
            1,
        )
    INDEX_PATH.write_text(text, encoding="utf-8")


def build() -> list:
    if not CSV_PATH.is_file():
        raise FileNotFoundError(CSV_PATH)
    competency = _tsv(QROOT / "competency" / "contracts.tsv")
    extension = _tsv(QROOT / "extension" / "contracts.tsv")
    details = _details()
    with CSV_PATH.open(encoding="utf-8", newline="") as handle:
        selected = [row for row in csv.DictReader(handle) if row["id"] != "G10"]
    if len(selected) != 97:
        raise RuntimeError(f"Expected 97 questions, found {len(selected)}")

    if ROOT.exists():
        shutil.rmtree(ROOT)
    (ROOT / "details").mkdir(parents=True)

    questions = []
    seen = set()
    for row in selected:
        qid = row["id"]
        src = _sql_dir(qid) / f"{qid}.sql"
        if not src.is_file():
            raise FileNotFoundError(src)
        text = src.read_text(encoding="utf-8")
        question = _question_from_sql(qid, text)
        if question in seen:
            raise RuntimeError(f"Duplicate question text for {qid}: {question}")
        seen.add(question)
        (ROOT / f"{qid}.sql").write_text(text, encoding="utf-8")
        parts = ["main"]
        secondary = src.with_name(f"{qid}_2.sql")
        if secondary.is_file():
            (ROOT / f"{qid}_2.sql").write_text(
                secondary.read_text(encoding="utf-8"), encoding="utf-8"
            )
            parts.append("secondary")
        for name, sql in details.get(qid, []):
            (ROOT / "details" / f"{qid}_{name}.sql").write_text(
                sql.strip() + "\n", encoding="utf-8"
            )
            parts.append(name)
        if qid == "G18":
            parts.append("analysis")
        questions.append(
            {
                "id": qid,
                "question": question,
                "group": row["group"],
                "group_name": row["group_name"],
                "limitation": _limitation(qid, competency, extension),
                "parts": parts,
            }
        )

    (ROOT / "catalog.json").write_text(
        json.dumps({"questions": questions}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    workflows = []
    for item in questions:
        workflows.append(
            {
                "id": item["id"],
                "question": item["question"],
                "joined": True,
                "group": item["group"],
                "group_name": item["group_name"],
                "limitation": item["limitation"],
                "steps": [
                    {
                        "id": part,
                        "tool": "answer_joined_part",
                        "args": {"question_id": item["id"], "part": part},
                    }
                    for part in item["parts"]
                ],
            }
        )
    suite = {
        "id": "MOF_JOINED_COMPETENCY",
        "description": (
            "Joined MOF competency questions from questions_groups.csv except G10. "
            "Each workflow runs the reviewed SQL on the open PostgreSQL database. "
            "G10 is omitted because it needs CSD geometry on the same framework."
        ),
        "online_limit": 10,
        "offline_cap": 500000,
        "workflows": workflows,
    }
    SUITE_PATH.write_text(
        json.dumps(suite, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    _splice_html(questions)
    from mini_marie.mop_mof.mof.joined_competency import load_catalog

    load_catalog.cache_clear()
    print(f"registered {len(questions)} questions")
    return questions


if __name__ == "__main__":
    build()
