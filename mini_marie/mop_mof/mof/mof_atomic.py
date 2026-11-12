"""
Generic atomic reads over the MOF PostgreSQL corpus.

These tools expose corpus facets (names, geometry, elements, topology, chemistry,
crystal claims, synthesis, adsorption, isotherms, observations). They are not
tied to a competency-question id. Callers pass filters; a small `limit` is the
probe sample. Replay re-invokes the same call with the limit removed.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from mini_marie.mop_mof.mof.mof_operations import format_results_as_tsv
from mini_marie.mop_mof.mof.mof_postgres import (
    _sql_lit,
    competency_runs_dir,
    db,
    name_alias,
    postgres_endpoint_label,
    resolve_repo_path,
)

PROBE_DEFAULT_LIMIT = 10
REPLAY_CAP = int(os.environ.get("MOFS_REPLAY_CAP", "100000"))


def probe_dir() -> Path:
    raw = os.environ.get("MOFS_PROBE_DIR", "").strip()
    path = resolve_repo_path(raw) if raw else competency_runs_dir() / "probes"
    path.mkdir(parents=True, exist_ok=True)
    return path


def probe_session() -> str:
    pointer = probe_dir() / "current_session.txt"
    if pointer.is_file():
        text = pointer.read_text(encoding="utf-8").strip()
        if text:
            return text
    return os.environ.get("MOFS_PROBE_SESSION", "default")


def resolve_source(raw: str) -> Tuple[str, str]:
    """Map a caller label onto a corpus source code. Empty code means 'do not filter'."""
    text = " ".join(raw.strip().lower().replace("_", " ").replace("-", " ").split())
    aliases = {
        "arc": "arc",
        "arc mof": "arc",
        "boyd": "boyd",
        "boyd woo": "boyd",
        "csd": "csd",
        "qmof": "qmof",
        "mofxdb": "mofxdb",
        "mofsimplify": "mofsimplify",
        "ws24": "ws24",
        "bio": "bio",
        "core2019": "core2019",
        "core 2019": "core2019",
        "core mof 2019": "core2019",
        "core2025": "core2025",
        "core 2025": "core2025",
        "core mof 2025": "core2025",
    }
    if text in aliases:
        note = "" if text == aliases[text] else f"source '{raw}' resolved to {aliases[text]}"
        return aliases[text], note
    if "core" in text and "2019" in text:
        return "core2019", f"source '{raw}' resolved to core2019"
    if "core" in text and "2025" in text:
        return "core2025", f"source '{raw}' resolved to core2025"
    if text.startswith("arc"):
        return "arc", f"source '{raw}' resolved to arc"
    token = raw.strip().lower()
    if token in {"core", "cores"}:
        return "", f"source '{raw}' means core2019 and core2025 together"
    if re.fullmatch(r"[a-z0-9]+", token):
        return token, f"source '{raw}' used as stored code {token}"
    return "", f"unrecognized source '{raw}' was not applied"


def mof_id_sql(name: str) -> str:
    """Material ids for an alias or a source native key. Match is exact; '_' is literal.

    A hyphenated name with no exact alias also tries the compact form (mil-101 -> mil101).
    The compact form is not used when the exact alias exists, so uio-66 does not absorb uio66 twins.
    """
    alias = _sql_lit(name_alias(name))
    exact = (
        "SELECT mof_id FROM mofs_qa.names WHERE alias = "
        + alias
        + " UNION SELECT mof_id FROM mofs_qa.entries WHERE lower(native_key) = "
        + alias
    )
    compact = re.sub(r"[\s_\-]+", "", name_alias(name))
    if not compact or compact == name_alias(name):
        return "(" + exact + ")"
    compact_sql = _sql_lit(compact)
    return (
        "("
        + exact
        + " UNION SELECT mof_id FROM mofs_qa.names WHERE alias = "
        + compact_sql
        + " AND NOT EXISTS (SELECT 1 FROM mofs_qa.names WHERE alias = "
        + alias
        + "))"
    )


def _known_properties() -> List[str]:
    return [r["property"] for r in db().rows("SELECT DISTINCT property FROM mofs_qa.observations ORDER BY 1")]


def resolve_properties(raw: str) -> Tuple[List[str], str]:
    key = raw.strip().lower().replace("-", "_").replace(" ", "_")
    known = _known_properties()
    if key in known:
        return [key], ""
    fold = {"decomposition": "thermal", "temperature": "thermal", "decomp": "thermal", "heat": "thermal"}
    tokens = []
    for token in re.split(r"[^a-z0-9]+", raw.lower()):
        if len(token) <= 2 or token in {"label", "labels", "value", "values", "measured", "property", "scale"}:
            continue
        folded = fold.get(token, token)
        if folded not in tokens:
            tokens.append(folded)
    def token_hits(token: str, prop: str) -> bool:
        for part in prop.split("_"):
            if part == token or (part.startswith(token) and not part.startswith("non")):
                return True
        return False

    hits = [p for p in known if tokens and all(token_hits(t, p) for t in tokens)]
    if len(hits) == 1:
        return hits, f"property '{raw}' resolved to {hits[0]}"
    if len(hits) > 1:
        measured = [p for p in hits if "prediction" not in p]
        chosen = measured or hits
        return chosen, f"property '{raw}' matched {', '.join(chosen)}"
    sample = ", ".join(known[:8])
    return [], f"no property matched '{raw}'. Stored properties include: {sample}"


def _known_scenarios() -> List[str]:
    rows = db().rows(
        "SELECT DISTINCT benchmark_scenario AS scenario FROM mofs_qa.adsorption_cache "
        "WHERE benchmark_scenario IS NOT NULL ORDER BY 1"
    )
    return [r["scenario"] for r in rows]


def resolve_scenarios(raw: str) -> Tuple[List[str], str]:
    known = _known_scenarios()
    if raw in known:
        return [raw], ""
    stop = {"bar", "woo", "set", "and", "the", "at"}
    text = raw.lower().replace("0.15", "015").replace("_", " ")
    tokens = {t for t in re.findall(r"[a-z0-9]+", text) if t not in stop}

    def score(scenario: str) -> int:
        parts = re.findall(r"[a-z0-9]+", scenario.lower().replace("_", " "))
        hits = 0
        for token in tokens:
            if token in parts or any(part.startswith(token) or token.startswith(part) for part in parts):
                hits += 1
        return hits

    ranked = sorted(((score(s), s) for s in known), reverse=True)
    best = ranked[0][0] if ranked else 0
    chosen = [s for n, s in ranked if n == best and n > 0]
    if len(chosen) == 1:
        return chosen, f"scenario '{raw}' resolved to {chosen[0]}"
    if len(chosen) > 1:
        return chosen, f"scenario '{raw}' matched {', '.join(chosen)}"
    return [], "scenario not recognized; no scenario filter applied. Known: " + ", ".join(known)


def _count(where_sql: str, from_sql: str) -> int:
    rows = db().rows(f"SELECT count(*)::int AS n FROM {from_sql} WHERE {where_sql}")
    return int(rows[0]["n"]) if rows else 0


def _lim(limit: Optional[int]) -> str:
    # None means full-scale replay. A cap avoids pulling multi-million-row tables into memory.
    if limit is None:
        return f" LIMIT {REPLAY_CAP}"
    return f" LIMIT {int(limit)}"


def _record(tool: str, args: Dict[str, Any], rows: List[Dict[str, Any]]) -> None:
    rec = {
        "tool": tool,
        "args": args,
        "row_count": len(rows),
        "endpoint": postgres_endpoint_label(),
    }
    with (probe_dir() / f"{probe_session()}.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(rec) + "\n")


def _public(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{k: v for k, v in row.items() if not str(k).startswith("_")} for row in rows]


def render(
    tool: str,
    args: Dict[str, Any],
    rows: List[Dict[str, Any]],
    *,
    record: bool,
    match_count: Optional[int] = None,
    notes: Optional[List[str]] = None,
) -> str:
    payload = {
        "tool": tool,
        "args": {k: v for k, v in args.items() if k != "record"},
        "row_count": len(rows),
        "match_count": match_count,
    }
    if record:
        _record(tool, args, rows)
        if match_count is not None:
            # Rewrite the last log line so replay can see the full-filter count.
            log = probe_dir() / f"{probe_session()}.jsonl"
            lines = log.read_text(encoding="utf-8").splitlines()
            if lines:
                last = json.loads(lines[-1])
                last["match_count"] = match_count
                lines[-1] = json.dumps(last)
                log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    else:
        payload["rows"] = _public(rows)
        _REPLAY_ROWS.append(payload)
    body = format_results_as_tsv(_public(rows)) if rows else "No results found"
    lines = [
        body,
        "data_source\tpostgres_mc2696",
        f"endpoint\t{postgres_endpoint_label()}",
        f"probe_session\t{probe_session()}",
        f"probe_rows\t{len(rows)}",
        f"tool\t{tool}",
    ]
    if match_count is not None:
        lines.append(f"match_count\t{match_count}")
    for note in notes or []:
        if note:
            lines.append(f"note\t{note}")
    return "\n".join(lines) + "\n"


def search_materials(
    name: str,
    by_source: bool = False,
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Find materials by alias. by_source counts entries and materials for exact aliases."""
    aliases = [name_alias(part) for part in re.split(r"[,;/]|\bor\b", name) if part.strip()]
    if not aliases:
        aliases = [name_alias(name)]
    listed = ", ".join(_sql_lit(alias) for alias in aliases)
    args = {"name": name, "by_source": by_source, "limit": limit}
    if by_source:
        sql = f"""
SELECT e.source, count(DISTINCT e.entity_id)::int AS entries, count(DISTINCT e.mof_id)::int AS materials
FROM mofs_qa.entries e
WHERE e.mof_id IN (SELECT mof_id FROM mofs_qa.names WHERE alias IN ({listed}))
GROUP BY e.source
ORDER BY materials DESC
{_lim(limit)}
"""
        return render("search_materials", args, db().rows(sql), record=record)
    alias = aliases[0]
    sql = f"""
SELECT n.mof_id, n.alias, m.origin_category, m.experimental_evidence, m.hypothetical_evidence
FROM mofs_qa.names n
JOIN mofs_qa.materials m ON m.mof_id = n.mof_id
WHERE n.alias = {_sql_lit(alias)} OR n.alias LIKE '%'||{_sql_lit(alias)}||'%'
ORDER BY (n.alias = {_sql_lit(alias)}) DESC, n.mof_id
{_lim(limit)}
"""
    return render("search_materials", args, db().rows(sql), record=record)


def query_geometry(
    name: str = "",
    source: str = "",
    min_surface_area: float = -1,
    max_lcd: float = -1,
    aggregate: bool = False,
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Pore geometry profiles. aggregate=True groups by source and method."""
    where = ["TRUE"]
    notes: List[str] = []
    if name.strip():
        alias = _sql_lit(name_alias(name))
        # An alias selects the material. A native key selects that representation only,
        # so source-specific twins that share one mof_id stay distinct.
        where.append(
            "(g.mof_id IN (SELECT mof_id FROM mofs_qa.names WHERE alias = "
            + alias
            + ") OR lower(g.native_key) = "
            + alias
            + ")"
        )
    if source.strip():
        codes, src_notes = _source_codes(source)
        notes.extend(src_notes)
        if codes:
            where.append("g.source IN (" + ", ".join(_sql_lit(code) for code in codes) + ")")
    if min_surface_area >= 0:
        where.append(f"g.surface_area >= {float(min_surface_area)}")
    if max_lcd >= 0:
        where.append(f"g.lcd IS NOT NULL AND g.lcd < {float(max_lcd)}")
    filt = " AND ".join(where)
    if aggregate:
        sql = f"""
SELECT g.source, g.method, count(*)::int AS n,
       avg(g.pld) AS mean_pld, avg(g.pld*g.pld)-avg(g.pld)*avg(g.pld) AS var_pld,
       avg(g.lcd) AS mean_lcd, max(g.lcd) AS max_lcd, avg(g.surface_area) AS mean_surface_area
FROM mofs_qa.geometry g
WHERE {filt} AND g.pld IS NOT NULL AND g.pld >= 0
GROUP BY g.source, g.method
ORDER BY g.source, g.method
{_lim(limit)}
"""
    else:
        sql = f"""
SELECT g.mof_id, g.source, g.native_key, g.method, g.pld, g.lcd, g.lfpd, g.surface_area, g.pore_volume, g.void_fraction
FROM mofs_qa.geometry g
WHERE {filt}
{_lim(limit)}
"""
    args = {
        "name": name,
        "source": source,
        "min_surface_area": min_surface_area,
        "max_lcd": max_lcd,
        "aggregate": aggregate,
        "limit": limit,
    }
    rows = db().rows(sql)
    if name.strip() and not aggregate:
        grouped = db().rows(
            f"""
SELECT g.source, g.method, count(*)::int AS n,
       avg(g.pld) AS mean_pld, avg(g.pld*g.pld)-avg(g.pld)*avg(g.pld) AS var_pld,
       avg(g.lcd) AS mean_lcd, max(g.lcd) AS max_lcd
FROM mofs_qa.geometry g
WHERE {filt} AND g.pld IS NOT NULL AND g.pld >= 0
GROUP BY g.source, g.method
ORDER BY g.source, g.method
"""
        )
        rows = grouped + rows
        notes.append("the first rows are the per-source mean and variance")
    filt = " AND ".join(where)
    counted = _count(filt + (" AND g.pld IS NOT NULL AND g.pld >= 0" if aggregate else ""), "mofs_qa.geometry g")
    return render("query_geometry", args, rows, record=record, match_count=counted, notes=notes)


def query_elements(
    element: str,
    experimental_only: bool = False,
    by_source: bool = False,
    source: str = "",
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Materials containing an element, optionally counted per source database."""
    exp = "AND m.experimental_evidence" if experimental_only else ""
    elem = element.strip()
    codes, notes = _source_codes(source)
    src = ""
    if codes:
        listed = ", ".join(_sql_lit(code) for code in codes)
        src = f"AND e.source IN ({listed})"
    # A source filter is a per-source question. Return the counts even if by_source was left false.
    if by_source or codes:
        sql = f"""
SELECT e.source, count(DISTINCT el.mof_id)::int AS n
FROM mofs_qa.elements el
JOIN mofs_qa.entries e ON e.mof_id = el.mof_id
JOIN mofs_qa.materials m ON m.mof_id = el.mof_id
WHERE lower(el.element) = {_sql_lit(elem.lower())} {exp} {src}
GROUP BY e.source
ORDER BY n DESC
{_lim(limit)}
"""
    else:
        sql = f"""
SELECT DISTINCT el.mof_id, el.element, m.origin_category
FROM mofs_qa.elements el
JOIN mofs_qa.materials m ON m.mof_id = el.mof_id
WHERE lower(el.element) = {_sql_lit(elem.lower())} {exp}
{"AND el.mof_id IN (SELECT mof_id FROM mofs_qa.entries e WHERE e.source IN (" + ", ".join(_sql_lit(code) for code in codes) + "))" if codes else ""}
{_lim(limit)}
"""
    args = {
        "element": element,
        "experimental_only": experimental_only,
        "by_source": by_source,
        "source": source,
        "limit": limit,
    }
    counted = db().rows(
        "SELECT count(DISTINCT el.mof_id)::int AS n FROM mofs_qa.elements el "
        "JOIN mofs_qa.materials m ON m.mof_id = el.mof_id "
        + ("JOIN mofs_qa.entries e ON e.mof_id = el.mof_id " if codes else "")
        + f"WHERE lower(el.element) = {_sql_lit(elem.lower())} {exp} {src}"
    )
    total = int(counted[0]["n"]) if counted else 0
    if by_source or codes:
        notes.append(
            "n is the element count in that source. It is not the corpus size of the source. "
            "Per-source n can overlap; match_count is distinct materials."
        )
    return render("query_elements", args, db().rows(sql), record=record, match_count=total, notes=notes)


def query_topology(
    name: str = "",
    topology: str = "",
    experimental_only: bool = False,
    hypothetical_only: bool = False,
    by_method: bool = False,
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Topology claims, filtered by material alias and/or topology token."""
    where = ["t.is_answerable"]
    if name.strip():
        where.append(
            "t.mof_id IN (SELECT mof_id FROM mofs_qa.names WHERE alias = "
            + _sql_lit(name_alias(name))
            + ")"
        )
    if topology.strip():
        where.append(f"lower(t.topology) = {_sql_lit(topology.strip().lower())}")
    if experimental_only:
        where.append(
            "t.mof_id IN (SELECT mof_id FROM mofs_qa.materials WHERE experimental_evidence)"
        )
    if hypothetical_only:
        where.append(
            "t.mof_id IN (SELECT mof_id FROM mofs_qa.materials "
            "WHERE hypothetical_evidence AND NOT experimental_evidence)"
        )
    filt = " AND ".join(where)
    if by_method:
        sql = f"""
SELECT t.source, t.method_key AS method, t.topology, count(DISTINCT t.mof_id)::int AS n
FROM mofs_qa.topologies t
WHERE {filt}
GROUP BY t.source, t.method_key, t.topology
ORDER BY n DESC
{_lim(limit)}
"""
    else:
        sql = f"""
SELECT DISTINCT t.source, t.method_key AS method, t.topology
FROM mofs_qa.topologies t
WHERE {filt}
ORDER BY t.source, t.method_key
{_lim(limit)}
"""
    args = {
        "name": name,
        "topology": topology,
        "experimental_only": experimental_only,
        "hypothetical_only": hypothetical_only,
        "by_method": by_method,
        "limit": limit,
    }
    rows = db().rows(sql)
    notes: List[str] = []
    if topology.strip() and not by_method:
        grouped = db().rows(
            f"""
SELECT t.source, t.method_key AS method, t.topology, count(DISTINCT t.mof_id)::int AS n
FROM mofs_qa.topologies t
WHERE {filt}
GROUP BY t.source, t.method_key, t.topology
ORDER BY n DESC
"""
        )
        rows = grouped + rows
        notes.append("the first rows count materials by source and method; n is not additive across methods")
    return render("query_topology", args, rows, record=record, notes=notes)


def _smiles_predicate(column: str, fragment: str) -> str:
    """Match a SMILES fragment, including the common carboxylate spellings."""
    raw = fragment.strip()
    variants = [raw]
    key = raw.lower().replace(" ", "")
    if key in {"c(=o)o", "c(=o)oh", "cooh", "carboxylate", "carboxylic", "carboxyl"}:
        variants.extend(["C(=O)O", "C(=O)[O-]", "c(=o)o", "c(=o)[o-]"])
    if key in {"zr", "[zr]"}:
        variants.extend(["[Zr]", "[zr]"])
    seen: List[str] = []
    for variant in variants:
        if variant and variant not in seen:
            seen.append(variant)
    return "(" + " OR ".join(f"position({_sql_lit(v)} in {column})>0" for v in seen) + ")"


def query_chemistry(
    name: str = "",
    role: str = "",
    smiles_contains: str = "",
    linker_contains: str = "",
    element: str = "",
    experimental_only: bool = False,
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Chemical fragment assertions. linker_contains requires the same decomposition."""
    where = ["TRUE"]
    if name.strip():
        where.append(
            "c.mof_id IN (SELECT mof_id FROM mofs_qa.names WHERE alias = "
            + _sql_lit(name_alias(name))
            + ")"
        )
    role_l = role.strip().lower()
    if role_l in {"linker", "linkers"}:
        where.append("c.namespace = 'smiles:linkers'")
    elif role_l in {"node", "nodes"} or linker_contains.strip():
        where.append("c.namespace = 'smiles:nodes'")
    if smiles_contains.strip():
        where.append(_smiles_predicate("c.value", smiles_contains))
    if linker_contains.strip():
        where.append(
            "EXISTS (SELECT 1 FROM mofs_qa.chemistry l "
            "WHERE l.decomposition_id = c.decomposition_id "
            "AND l.namespace = 'smiles:linkers' AND "
            + _smiles_predicate("l.value", linker_contains)
            + ")"
        )
    if element.strip():
        where.append(
            "c.mof_id IN (SELECT mof_id FROM mofs_qa.elements WHERE lower(element) = "
            + _sql_lit(element.strip().lower())
            + ")"
        )
    if experimental_only:
        where.append(
            "c.mof_id IN (SELECT mof_id FROM mofs_qa.materials WHERE experimental_evidence)"
        )
    filt = " AND ".join(where)
    sql = f"""
SELECT c.mof_id, c.source, c.namespace, c.value, c.method, c.origin
FROM mofs_qa.chemistry c
WHERE {filt}
{_lim(limit)}
"""
    args = {
        "name": name,
        "role": role,
        "smiles_contains": smiles_contains,
        "linker_contains": linker_contains,
        "element": element,
        "experimental_only": experimental_only,
        "limit": limit,
    }
    counted_rows = db().rows(
        f"SELECT count(DISTINCT c.mof_id)::int AS n FROM mofs_qa.chemistry c WHERE {filt}"
    )
    counted = int(counted_rows[0]["n"]) if counted_rows else 0
    return render("query_chemistry", args, db().rows(sql), record=record, match_count=counted)


def query_crystal(name: str, limit: Optional[int] = PROBE_DEFAULT_LIMIT, *, record: bool = True) -> str:
    """Space-group and related crystal claims for a named material."""
    sql = f"""
SELECT c.mof_id, c.source, c.field, c.value
FROM mofs_qa.crystal_metadata c
WHERE c.mof_id IN (SELECT mof_id FROM mofs_qa.names WHERE alias = {_sql_lit(name_alias(name))})
{_lim(limit)}
"""
    return render("query_crystal", {"name": name, "limit": limit}, db().rows(sql), record=record)


def _solvent_regex(token: str) -> str:
    text = token.strip().lower()
    if text in {"water", "h2o"}:
        return r"(^|[^a-z0-9])(water|h2o)([^a-z0-9]|$)"
    return r"(^|[^a-z0-9])(" + re.escape(text) + r")([^a-z0-9]|$)"


def _kelvin(value: float, value_unit: str) -> float:
    unit = value_unit.strip().lower().replace("°", "")
    if unit in {"c", "celsius", "degc"} and float(value) < 200:
        return float(value) + 273.15
    return float(value)


def _synthesis_where(
    name: str,
    solvent_contains: str,
    solvent_excludes: str,
    source: str,
    min_temperature: float,
    max_temperature: float,
    value_unit: str,
) -> Tuple[List[str], List[str], str]:
    where = ["TRUE"]
    notes: List[str] = []
    join = ""
    if name.strip():
        ids = mof_id_sql(name)
        join = "LEFT JOIN mofs_qa.procedure_links pl ON pl.procedure_id = p.record_id"
        where.append(
            "(pl.mof_id IN "
            + ids
            + " OR lower(p.product_name) IN (SELECT alias FROM mofs_qa.names WHERE mof_id IN "
            + ids
            + ") OR lower(p.product_name) IN (SELECT lower(native_key) FROM mofs_qa.entries WHERE mof_id IN "
            + ids
            + "))"
        )
    if source.strip():
        codes, src_notes = _source_codes(source)
        notes.extend(src_notes)
        if codes:
            where.append("p.source IN (" + ", ".join(_sql_lit(code) for code in codes) + ")")
    if solvent_contains.strip():
        where.append(f"lower(coalesce(p.solvents,'')) ~ {_sql_lit(_solvent_regex(solvent_contains))}")
    exclude_tokens = [token.strip() for token in re.split(r"[,;/]", solvent_excludes) if token.strip()]
    amide = {"dmf", "def", "dma", "dmac", "nmp", "amide"}
    if any(token.lower() in amide for token in exclude_tokens):
        for extra in ("formamide", "acetamide", "pyrrolidone"):
            if extra not in {token.lower() for token in exclude_tokens}:
                exclude_tokens.append(extra)
    for token in exclude_tokens:
        if token.lower() in {"formamide", "acetamide", "pyrrolidone"}:
            where.append(
                f"position({_sql_lit(token.lower())} in lower(coalesce(p.solvents,''))) = 0"
            )
        else:
            where.append(f"NOT lower(coalesce(p.solvents,'')) ~ {_sql_lit(_solvent_regex(token))}")
    if min_temperature >= 0:
        kelvin = _kelvin(min_temperature, value_unit)
        where.append(f"p.temperature_k >= {kelvin}")
        if value_unit.strip():
            notes.append(f"minimum temperature {min_temperature} {value_unit} stored as {kelvin:.2f} K")
    if max_temperature >= 0:
        kelvin = _kelvin(max_temperature, value_unit)
        where.append(f"p.temperature_k <= {kelvin}")
        if value_unit.strip():
            notes.append(f"maximum temperature {max_temperature} {value_unit} stored as {kelvin:.2f} K")
    return where, notes, join


def query_synthesis(
    name: str = "",
    solvent_contains: str = "",
    solvent_excludes: str = "",
    source: str = "",
    min_temperature: float = -1,
    max_temperature: float = -1,
    value_unit: str = "",
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Synthesis procedure rows. Temperatures in the question's unit use value_unit."""
    where, notes, join = _synthesis_where(
        name, solvent_contains, solvent_excludes, source, min_temperature, max_temperature, value_unit
    )
    sql = f"""
SELECT DISTINCT p.record_id, p.source, p.product_name, p.synthesis_method, p.temperature_k, p.solvents, p.doi
FROM mofs_qa.procedures p
{join}
WHERE {' AND '.join(where)}
{_lim(limit)}
"""
    args = {
        "name": name,
        "solvent_contains": solvent_contains,
        "solvent_excludes": solvent_excludes,
        "source": source,
        "min_temperature": min_temperature,
        "max_temperature": max_temperature,
        "value_unit": value_unit,
        "limit": limit,
    }
    rows = db().rows(sql)
    if name.strip() and not rows and _known_material(name):
        notes.append(
            "the name matches a material, and no synthesis procedure is linked to it or titled with its aliases"
        )
    return render("query_synthesis", args, rows, record=record, notes=notes)


def summarize_synthesis(
    name: str = "",
    solvent_contains: str = "",
    solvent_excludes: str = "",
    source: str = "",
    min_temperature: float = -1,
    max_temperature: float = -1,
    value_unit: str = "",
    group: str = "",
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Count synthesis procedures, or rank solvents when group='solvent'."""
    where, notes, join = _synthesis_where(
        name, solvent_contains, solvent_excludes, source, min_temperature, max_temperature, value_unit
    )
    filt = " AND ".join(where)
    args = {
        "name": name,
        "solvent_contains": solvent_contains,
        "solvent_excludes": solvent_excludes,
        "source": source,
        "min_temperature": min_temperature,
        "max_temperature": max_temperature,
        "value_unit": value_unit,
        "group": group,
        "limit": limit,
    }
    if group.strip().lower() == "solvent":
        sql = f"""
SELECT trim(lower(s.solvent)) AS solvent, count(*)::int AS procedures
FROM mofs_qa.procedures p
{join}
CROSS JOIN LATERAL unnest(string_to_array(coalesce(p.solvents,''), ';')) AS s(solvent)
WHERE {filt} AND trim(s.solvent) <> ''
GROUP BY 1
ORDER BY procedures DESC
{_lim(limit)}
"""
        return render("summarize_synthesis", args, db().rows(sql), record=record, notes=notes)
    sql = f"""
SELECT count(DISTINCT p.record_id)::int AS procedures, count(DISTINCT p.doi)::int AS papers
FROM mofs_qa.procedures p
{join}
WHERE {filt}
"""
    return render("summarize_synthesis", args, db().rows(sql), record=record, notes=notes)


def _payload_number(source: str, header_prefix: str) -> str:
    """SQL expression reading one numeric screening column, keyed by that source's header."""
    rows = db().rows(
        "SELECT id, headers_json FROM mofs.source_tables "
        f"WHERE source = {_sql_lit(source)} AND headers_json IS NOT NULL"
    )
    cases = []
    for row in rows:
        headers = row["headers_json"]
        if isinstance(headers, str):
            headers = json.loads(headers)
        index = next(
            (i for i, header in enumerate(headers) if str(header).lower().startswith(header_prefix)),
            None,
        )
        if index is None:
            continue
        cases.append(
            f"WHEN r.table_id = {int(row['id'])} "
            f"THEN NULLIF(r.payload_json::json ->> {index}, '')::float"
        )
    if not cases:
        return "NULL::float"
    return "CASE " + " ".join(cases) + " ELSE NULL::float END"


def correlate_adsorption_geometry(
    scenario: str,
    source: str = "",
    method: str = "",
    field: str = "",
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Spearman rank correlation between pore-geometry fields and an adsorption scenario.

    Boyd source_geometry leaves PLD and LCD empty. Those diameters are still in the
    screening row: LCD is largest_free_sphere_diameter, and PLD is
    largest_included_sphere_along_free_sphere_path_diameter.
    """
    del limit
    notes: List[str] = []
    where = ["a.unit = 'mmol/g'", "a.benchmark_scenario IS NOT NULL"]
    if scenario.strip():
        chosen, note = resolve_scenarios(scenario)
        if note:
            notes.append(note)
        if chosen:
            where.append(
                "a.benchmark_scenario IN (" + ", ".join(_sql_lit(item) for item in chosen) + ")"
            )
        else:
            where.append("FALSE")
    codes, src_notes = _source_codes(source)
    notes.extend(src_notes)
    if codes:
        where.append("g.source IN (" + ", ".join(_sql_lit(code) for code in codes) + ")")
    if method.strip():
        where.append(f"g.method = {_sql_lit(method.strip())}")
    filt = " AND ".join(where)
    pld_sql = _payload_number("boyd", "largest_included_sphere_along_free_sphere_path_diameter")
    lcd_sql = _payload_number("boyd", "largest_free_sphere_diameter")
    notes.append(
        "Boyd source_geometry stores LCD as largest_free_sphere_diameter and PLD as "
        "largest_included_sphere_along_free_sphere_path_diameter. "
        "Quote each coefficient with its n and method; a few dozen rows are not the corpus correlation."
    )
    fields = {
        "pld": f"COALESCE(g.pld, CASE WHEN g.source = 'boyd' AND g.method = 'source_geometry' THEN {pld_sql} END)",
        "lcd": f"COALESCE(g.lcd, CASE WHEN g.source = 'boyd' AND g.method = 'source_geometry' THEN {lcd_sql} END)",
        "lfpd": "g.lfpd",
        "void_fraction": "g.void_fraction",
        "surface_area": "g.surface_area",
        "pore_volume": "g.pore_volume",
    }
    metric_sql = ", ".join(f"{expr} AS {name}" for name, expr in fields.items())
    parts = []
    for name in fields:
        parts.append(
            f"""
SELECT source, method, '{name}' AS metric, corr(xr, yr) AS spearman, count(*)::int AS n
FROM (
    SELECT source, method,
           rank() OVER (PARTITION BY source, method ORDER BY {name})::float AS xr,
           rank() OVER (PARTITION BY source, method ORDER BY uptake)::float AS yr
    FROM joined
    WHERE {name} >= 0 AND uptake IS NOT NULL
) ranked
GROUP BY source, method
"""
        )
    wanted = field.strip().lower().replace(" ", "_")
    if wanted and wanted not in fields:
        notes.append("field must be one of " + ", ".join(fields) + "; every metric was returned")
        wanted = ""
    elif wanted:
        parts = [part for name, part in zip(fields, parts) if name == wanted]
    sql = f"""
WITH joined AS MATERIALIZED (
    SELECT g.source, g.method, a.value AS uptake, {metric_sql}
    FROM mofs_qa.geometry g
    JOIN mofs_qa.adsorption a ON a.entity_id = g.entity_id AND a.record_id = g.record_id
    LEFT JOIN mofs.records r ON r.id = g.record_id
      AND g.source = 'boyd' AND g.method = 'source_geometry'
    WHERE {filt}
)
""" + " UNION ALL ".join(parts) + "\nORDER BY n DESC, metric"
    args = {"scenario": scenario, "source": source, "method": method, "field": field}
    return render("correlate_adsorption_geometry", args, db().rows(sql), record=record, notes=notes)


def summarize_geometry(
    check: str = "diameter_order",
    tolerance: float = 0.001,
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Count geometry profiles whose pore diameters violate PLD <= LFPD <= LCD."""
    del check
    tol = float(tolerance)
    sql = f"""
SELECT source, method, count(*)::int AS profiles,
       sum(CASE WHEN pld > lcd + {tol}
                  OR (lfpd IS NOT NULL AND (pld > lfpd + {tol} OR lfpd > lcd + {tol}))
                THEN 1 ELSE 0 END)::int AS out_of_order
FROM mofs_qa.geometry
WHERE pld >= 0 AND lcd >= 0 AND (lfpd IS NULL OR lfpd >= 0)
GROUP BY source, method
ORDER BY out_of_order DESC, profiles DESC
{_lim(limit)}
"""
    args = {"check": "diameter_order", "tolerance": tolerance, "limit": limit}
    notes = [f"a profile is out of order when PLD, LFPD, or LCD disagree by more than {tol} angstrom"]
    return render("summarize_geometry", args, db().rows(sql), record=record, notes=notes)


def query_adsorption(
    name: str = "",
    scenario: str = "",
    min_mmol_g: float = -1,
    source: str = "",
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Adsorption observations, optionally by benchmark scenario, ranked by value."""
    where = ["a.unit = 'mmol/g'"]
    notes: List[str] = []
    if name.strip():
        where.append("a.mof_id IN " + mof_id_sql(name))
    codes, src_notes = _source_codes(source)
    notes.extend(src_notes)
    if codes:
        where.append("a.source IN (" + ", ".join(_sql_lit(code) for code in codes) + ")")
    if scenario.strip():
        chosen, note = resolve_scenarios(scenario)
        if note:
            notes.append(note)
        if chosen:
            listed = ", ".join(_sql_lit(s) for s in chosen)
            where.append(f"a.benchmark_scenario IN ({listed})")
        else:
            where.append("FALSE")
    else:
        where.append("a.benchmark_scenario IS NOT NULL")
    if min_mmol_g >= 0:
        where.append(f"a.value >= {float(min_mmol_g)}")
    sql = f"""
SELECT a.mof_id, a.source, a.benchmark_scenario, a.gas, a.value, a.unit
FROM mofs_qa.adsorption_cache a
WHERE {' AND '.join(where)}
ORDER BY a.value DESC NULLS LAST
{_lim(limit)}
"""
    args = {"name": name, "scenario": scenario, "min_mmol_g": min_mmol_g, "source": source, "limit": limit}
    filt = " AND ".join(where)
    counted = _count(filt, "mofs_qa.adsorption_cache a")
    return render("query_adsorption", args, db().rows(sql), record=record, match_count=counted, notes=notes)


def query_isotherms(
    name: str = "",
    source: str = "",
    gas: str = "",
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Linked isotherm curves."""
    where = ["TRUE"]
    notes: List[str] = []
    if name.strip():
        where.append("cl.mof_id IN " + mof_id_sql(name))
    codes, src_notes = _source_codes(source)
    notes.extend(src_notes)
    if codes:
        where.append("c.source IN (" + ", ".join(_sql_lit(code) for code in codes) + ")")
    if gas.strip():
        where.append(f"c.gas = {_sql_lit(gas.strip())}")
    sql = f"""
SELECT c.id, c.source, c.gas, cl.mof_id, c.doi
FROM mofs_qa.curves c
JOIN mofs_qa.curve_links cl ON cl.isotherm_id = c.id
WHERE {' AND '.join(where)}
{_lim(limit)}
"""
    args = {"name": name, "source": source, "gas": gas, "limit": limit}
    return render("query_isotherms", args, db().rows(sql), record=record, notes=notes)


_GEOMETRY_FIELDS = {"pld", "lcd", "lfpd", "surface_area", "pore_volume", "void_fraction"}


_CORE_FAMILY = {
    "core",
    "cores",
    "core mof",
    "core mofs",
    "core database",
    "core databases",
    "core mof database",
    "core mof databases",
}


def _source_codes(raw: str) -> Tuple[List[str], List[str]]:
    codes: List[str] = []
    notes: List[str] = []
    parts = re.split(r"[,;/]|\band\b", raw)
    for part in parts:
        if not part.strip():
            continue
        text = " ".join(part.strip().lower().replace("_", " ").replace("-", " ").split())
        if text in _CORE_FAMILY:
            note = f"source '{part.strip()}' expanded to core2019 and core2025"
            if note not in notes:
                notes.append(note)
            for code in ("core2019", "core2025"):
                if code not in codes:
                    codes.append(code)
            continue
        code, note = resolve_source(part)
        if note:
            notes.append(note)
        if code and code not in codes:
            codes.append(code)
    return codes, notes


def _stored_units(properties: List[str]) -> List[str]:
    if not properties:
        return []
    listed = ", ".join(_sql_lit(p) for p in properties)
    rows = db().rows(
        "SELECT DISTINCT unit FROM mofs_qa.observations WHERE property IN (" + listed + ")"
    )
    return [str(row["unit"]) for row in rows if row.get("unit")]


def _interpret_value_unit(
    value_unit: str,
    stored_units: List[str],
    min_value: float,
    notes: List[str],
) -> Tuple[float, str]:
    """Return the stored-unit threshold and a unit filter. Empty filter means no unit predicate."""
    raw = value_unit.strip().lower().replace("°", "").replace(" ", "").replace("²", "^2")
    if raw in {"c", "celsius", "degc", "centigrade"}:
        if "K" in stored_units and min_value >= 0:
            converted = float(min_value) + 273.15
            notes.append(f"threshold {min_value} C converted to {converted:.2f} K")
            return converted, "K"
        notes.append("value_unit C was not applied because this property is not stored in K")
        return min_value, ""
    unit_map = {
        "k": "K",
        "kelvin": "K",
        "m2/g": "m^2/g",
        "m^2/g": "m^2/g",
        "m2/cm3": "m^2/cm^3",
        "m^2/cm3": "m^2/cm^3",
        "m^2/cm^3": "m^2/cm^3",
        "ordinal": "ordinal_class",
        "ordinal_class": "ordinal_class",
    }
    if not raw:
        if "K" in stored_units:
            notes.append("stored temperature unit is K; pass value_unit=C if the threshold is in Celsius")
        return min_value, ""
    stored = unit_map.get(raw, "")
    if stored:
        return min_value, stored
    notes.append(f"value_unit '{value_unit}' was not applied")
    return min_value, ""


def _observation_where(
    name: str,
    property_name: str,
    min_value: float,
    value_unit: str,
    experimental_only: bool,
    source: str,
) -> Tuple[List[str], List[str]]:
    where = ["TRUE"]
    notes: List[str] = []
    chosen: List[str] = []
    if name.strip():
        where.append("o.mof_id IN " + mof_id_sql(name))
    if property_name.strip():
        chosen, note = resolve_properties(property_name)
        if note:
            notes.append(note)
        gravimetric = [p for p in chosen if "gravimetric" in p]
        volumetric = [p for p in chosen if "volumetric" in p]
        if gravimetric and volumetric:
            unit_text = value_unit.strip().lower()
            if "volumetric" in property_name.lower() or "cm" in unit_text:
                chosen = volumetric
                notes.append("both surface-area properties matched; the volumetric one was kept")
            else:
                chosen = gravimetric
                notes.append(
                    "both surface-area properties matched; the gravimetric one was kept "
                    "because volumetric was not named"
                )
        if not chosen:
            where.append("FALSE")
            notes.append("No rows returned because the property name did not match.")
    stored = _stored_units(chosen)
    threshold, unit_filter = _interpret_value_unit(value_unit, stored, min_value, notes)
    if chosen:
        listed = ", ".join(_sql_lit(p) for p in chosen)
        where.append(f"o.property IN ({listed})")
    if unit_filter:
        where.append(f"o.unit = {_sql_lit(unit_filter)}")
    if min_value >= 0:
        where.append(f"o.value >= {float(threshold)}")
    if experimental_only:
        where.append(
            "o.mof_id IN (SELECT mof_id FROM mofs_qa.materials WHERE experimental_evidence)"
        )
    codes, src_notes = _source_codes(source)
    notes.extend(src_notes)
    if codes:
        where.append("o.source IN (" + ", ".join(_sql_lit(code) for code in codes) + ")")
    return where, notes


def query_observations(
    name: str = "",
    property_name: str = "",
    min_value: float = -1,
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    value_unit: str = "",
    experimental_only: bool = False,
    source: str = "",
    *,
    record: bool = True,
) -> str:
    """Scalar observations (stability, temperatures, and other stored properties)."""
    where, notes = _observation_where(
        name, property_name, min_value, value_unit, experimental_only, source
    )
    filt = " AND ".join(where)
    sql = f"""
SELECT o.mof_id, o.source, o.property, o.value, o.unit, o.method, o.evidence_kind
FROM mofs_qa.observations o
WHERE {filt}
{_lim(limit)}
"""
    args = {
        "name": name,
        "property_name": property_name,
        "min_value": min_value,
        "limit": limit,
        "value_unit": value_unit,
        "experimental_only": experimental_only,
        "source": source,
    }
    counted = _count(filt, "mofs_qa.observations o") if "o.property" in filt or name.strip() else None
    rows = db().rows(sql)
    if property_name.strip() and not name.strip():
        grouped = db().rows(
            f"""
SELECT o.source, o.method, count(DISTINCT o.mof_id)::int AS materials, count(*)::int AS observations
FROM mofs_qa.observations o
WHERE {filt}
GROUP BY o.source, o.method
ORDER BY materials DESC
"""
        )
        rows = grouped + rows
        notes.append("the first rows count materials and observations by source and method")
    return render(
        "query_observations",
        args,
        rows,
        record=record,
        match_count=counted,
        notes=notes,
    )


def summarize_observations(
    property_name: str,
    min_value: float = -1,
    value_unit: str = "",
    experimental_only: bool = False,
    source: str = "",
    name: str = "",
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Count materials for one property, grouped by source and method."""
    applied_source = source
    policy: List[str] = []
    if experimental_only and not source.strip() and property_name.strip():
        chosen, _note = resolve_properties(property_name)
        if "accessible_surface_area_gravimetric" in chosen:
            applied_source = "core"
            policy.append(
                "experimental accessible surface area is counted on CoRE 2019 and CoRE 2025 "
                "unless a source is named. Other sources repeat those materials or use another protocol."
            )
    where, notes = _observation_where(
        name, property_name, min_value, value_unit, experimental_only, applied_source
    )
    notes = policy + notes
    filt = " AND ".join(where)
    sql = f"""
SELECT o.source, o.method, count(DISTINCT o.mof_id)::int AS materials, count(*)::int AS observations
FROM mofs_qa.observations o
WHERE {filt}
GROUP BY o.source, o.method
ORDER BY materials DESC
{_lim(limit)}
"""
    args = {
        "property_name": property_name,
        "min_value": min_value,
        "value_unit": value_unit,
        "experimental_only": experimental_only,
        "source": source,
        "name": name,
        "limit": limit,
    }
    counted_rows = db().rows(
        f"SELECT count(DISTINCT o.mof_id)::int AS n FROM mofs_qa.observations o WHERE {filt}"
    ) if "o.property" in filt else []
    counted = int(counted_rows[0]["n"]) if counted_rows else None
    notes.append("match_count is distinct materials. Per-source materials overlap, so do not add that column.")
    return render(
        "summarize_observations",
        args,
        db().rows(sql),
        record=record,
        match_count=counted,
        notes=notes,
    )


def _known_material(name: str) -> bool:
    rows = db().rows("SELECT mof_id FROM " + mof_id_sql(name) + " ids LIMIT 1")
    return bool(rows)


def summarize_adsorption(
    scenario: str = "",
    min_mmol_g: float = -1,
    name: str = "",
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Group adsorption by source, scenario, and evidence class. min_mmol_g counts, it does not filter the max."""
    where = ["a.unit = 'mmol/g'"]
    notes: List[str] = []
    if name.strip():
        if _known_material(name):
            where.append("a.mof_id IN " + mof_id_sql(name))
        else:
            notes.append(f"'{name}' is not a material name, so that filter was not applied")
    if scenario.strip():
        chosen, note = resolve_scenarios(scenario)
        if note:
            notes.append(note)
        if chosen:
            where.append(
                "a.benchmark_scenario IN (" + ", ".join(_sql_lit(item) for item in chosen) + ")"
            )
        else:
            where.append("FALSE")
    else:
        where.append("a.benchmark_scenario IS NOT NULL")
    threshold = float(min_mmol_g) if min_mmol_g >= 0 else 0.0
    above = (
        f"count(DISTINCT a.mof_id) FILTER (WHERE a.value >= {threshold})::int AS at_or_above"
        if min_mmol_g >= 0
        else "NULL::int AS at_or_above"
    )
    filt = " AND ".join(where)
    sql = f"""
SELECT a.source, a.benchmark_scenario AS scenario, m.origin_category AS provenance,
       count(DISTINCT a.mof_id)::int AS materials, max(a.value) AS maximum_mmol_g,
       (array_agg(a.mof_id ORDER BY a.value DESC NULLS LAST))[1] AS top_mof_id, {above}
FROM mofs_qa.adsorption_cache a
JOIN mofs_qa.materials m ON m.mof_id = a.mof_id
WHERE {filt}
GROUP BY a.source, a.benchmark_scenario, m.origin_category
ORDER BY maximum_mmol_g DESC NULLS LAST
{_lim(limit)}
"""
    args = {"scenario": scenario, "min_mmol_g": min_mmol_g, "name": name, "limit": limit}
    return render(
        "summarize_adsorption",
        args,
        db().rows(sql),
        record=record,
        notes=notes,
    )


def compare_sources(
    field: str,
    source_a: str,
    source_b: str,
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Mean of one geometry field for materials that have it in both sources."""
    column = field.strip().lower()
    code_a, note_a = resolve_source(source_a)
    code_b, note_b = resolve_source(source_b)
    notes = [note for note in (note_a, note_b) if note]
    args = {"field": field, "source_a": source_a, "source_b": source_b, "limit": limit}
    if column not in _GEOMETRY_FIELDS:
        notes.append("field must be one of " + ", ".join(sorted(_GEOMETRY_FIELDS)))
        return render("compare_sources", args, [], record=record, notes=notes)
    if not code_a or not code_b:
        notes.append("both sources must resolve to a corpus source code")
        return render("compare_sources", args, [], record=record, notes=notes)
    lit_a = _sql_lit(code_a)
    lit_b = _sql_lit(code_b)
    shared = f"""
g.source IN ({lit_a}, {lit_b})
AND g.{column} IS NOT NULL AND g.{column} >= 0
AND EXISTS (
    SELECT 1 FROM mofs_qa.geometry h
    WHERE h.mof_id = g.mof_id
      AND h.source IN ({lit_a}, {lit_b})
      AND h.source <> g.source
      AND h.{column} IS NOT NULL AND h.{column} >= 0
)
"""
    sql = f"""
SELECT g.mof_id AS id, g.source, g.method, avg(g.{column}) AS mean, count(*)::int AS profiles
FROM mofs_qa.geometry g
WHERE {shared}
GROUP BY g.mof_id, g.source, g.method
ORDER BY g.mof_id, g.source
{_lim(limit)}
"""
    count_sql = f"SELECT count(*)::int AS n FROM (SELECT 1 FROM mofs_qa.geometry g WHERE {shared} GROUP BY g.mof_id, g.source, g.method) grouped"
    counted_rows = db().rows(count_sql)
    counted = int(counted_rows[0]["n"]) if counted_rows else 0
    return render(
        "compare_sources",
        args,
        db().rows(sql),
        record=record,
        match_count=counted,
        notes=notes,
    )


def get_mof_total_count(limit: Optional[int] = PROBE_DEFAULT_LIMIT, *, record: bool = True) -> str:
    """Count materials in the corpus. `limit` is ignored; kept so replay can pass it."""
    del limit
    rows = db().rows(
        "SELECT origin_category AS category, count(*)::int AS materials, "
        "sum(representations)::int AS representations "
        "FROM mofs_qa.materials GROUP BY origin_category ORDER BY materials DESC"
    )
    total = sum(int(r["materials"]) for r in rows)
    return render("get_mof_total_count", {}, rows, record=record, match_count=total)


def get_mofs_by_sourcedb(source_db: str, limit: Optional[int] = PROBE_DEFAULT_LIMIT, *, record: bool = True) -> str:
    """List materials recorded under one source code."""
    code, note = resolve_source(source_db)
    notes = [note] if note else []
    if not code:
        rows = db().rows("SELECT source, count(DISTINCT mof_id)::int AS n FROM mofs_qa.entries GROUP BY source ORDER BY n DESC")
        return render("get_mofs_by_sourcedb", {"source_db": source_db, "limit": limit}, rows, record=record, notes=notes)
    sql = f"""
SELECT e.mof_id, e.source, e.native_key
FROM mofs_qa.entries e
WHERE e.source = {_sql_lit(code)}
{_lim(limit)}
"""
    counted = _count(f"e.source = {_sql_lit(code)}", "mofs_qa.entries e")
    return render(
        "get_mofs_by_sourcedb",
        {"source_db": source_db, "limit": limit},
        db().rows(sql),
        record=record,
        match_count=counted,
        notes=notes,
    )


def topology_peers(
    reference_name: str,
    experimental_only: bool = False,
    hypothetical_only: bool = False,
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Topology of a named material, then the same topology counted by source and method."""
    alias = _sql_lit(name_alias(reference_name))
    found = db().rows(
        "SELECT DISTINCT lower(t.topology) AS topology FROM mofs_qa.topologies t "
        "WHERE t.is_answerable AND t.mof_id IN "
        f"(SELECT mof_id FROM mofs_qa.names WHERE alias = {alias})"
    )
    parts = [
        query_topology(name=reference_name, limit=limit, record=record),
    ]
    for row in found:
        parts.append(
            query_topology(
                topology=row["topology"],
                experimental_only=experimental_only,
                hypothetical_only=hypothetical_only,
                by_method=True,
                limit=limit,
                record=record,
            )
        )
    return "\n".join(parts)


def query_publications(
    name: str,
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """DOIs recorded for a named material: reference claims, procedures, and isotherms."""
    ids = mof_id_sql(name)
    notes: List[str] = []
    if not _known_material(name):
        notes.append(f"'{name}' did not match an alias or a compact alias such as mil101 for mil-101")
    sql = f"""
SELECT DISTINCT kind, source, doi FROM (
    SELECT 'reference' AS kind, c.source, c.value AS doi
    FROM mofs_qa.chemistry c
    WHERE c.mof_id IN {ids} AND c.namespace ILIKE '%doi%'
    UNION ALL
    SELECT 'procedure', p.source, p.doi
    FROM mofs_qa.procedures p
    JOIN mofs_qa.procedure_links pl ON pl.procedure_id = p.record_id
    WHERE pl.mof_id IN {ids} AND coalesce(p.doi, '') <> ''
    UNION ALL
    SELECT 'isotherm', cu.source, cu.doi
    FROM mofs_qa.curves cu
    JOIN mofs_qa.curve_links cl ON cl.isotherm_id = cu.id
    WHERE cl.mof_id IN {ids} AND coalesce(cu.doi, '') <> ''
) pubs
WHERE coalesce(doi, '') <> ''
ORDER BY kind, source, doi
{_lim(limit)}
"""
    rows = db().rows(sql)
    counted = db().rows(
        f"""
SELECT count(*)::int AS n FROM (
    SELECT DISTINCT c.value AS doi
    FROM mofs_qa.chemistry c
    WHERE c.mof_id IN {ids} AND c.namespace ILIKE '%doi%' AND coalesce(c.value, '') <> ''
    UNION
    SELECT p.doi FROM mofs_qa.procedures p
    JOIN mofs_qa.procedure_links pl ON pl.procedure_id = p.record_id
    WHERE pl.mof_id IN {ids} AND coalesce(p.doi, '') <> ''
    UNION
    SELECT cu.doi FROM mofs_qa.curves cu
    JOIN mofs_qa.curve_links cl ON cl.isotherm_id = cu.id
    WHERE cl.mof_id IN {ids} AND coalesce(cu.doi, '') <> ''
) d
"""
    )
    total = int(counted[0]["n"]) if counted else 0
    return render(
        "query_publications",
        {"name": name, "limit": limit},
        rows,
        record=record,
        match_count=total,
        notes=notes,
    )


def _facet_mof_sql(facet: str, source: str) -> Tuple[str, List[str]]:
    """SQL selecting mof_id for one corpus facet."""
    codes, notes = _source_codes(source)
    listed = ", ".join(_sql_lit(code) for code in codes)
    src = f" AND source IN ({listed})" if codes else ""
    kind = facet.strip().lower()
    if kind in {"isotherm", "isotherms", "curve", "curves", "nist"}:
        if kind == "nist" and not codes:
            src = " AND cu.source = 'nist'"
            notes.append("facet 'nist' read as isotherms from source nist")
        return (
            "SELECT DISTINCT cl.mof_id FROM mofs_qa.curves cu "
            "JOIN mofs_qa.curve_links cl ON cl.isotherm_id = cu.id "
            f"WHERE TRUE{src.replace('source', 'cu.source')}",
            notes,
        )
    if kind in {"chemistry", "core", "core chemistry"}:
        if kind != "chemistry" and not codes:
            src = " AND c.source IN ('core2019', 'core2025')"
            notes.append("facet '" + facet + "' read as CoRE chemistry")
        return (
            f"SELECT DISTINCT c.mof_id FROM mofs_qa.chemistry c WHERE TRUE{src.replace('source', 'c.source')}",
            notes,
        )
    if kind in {"adsorption", "uptake"}:
        return (
            "SELECT DISTINCT a.mof_id FROM mofs_qa.adsorption_cache a "
            f"WHERE a.unit = 'mmol/g'{src.replace('source', 'a.source')}",
            notes,
        )
    if kind in {"observation", "observations"}:
        return (
            f"SELECT DISTINCT o.mof_id FROM mofs_qa.observations o WHERE TRUE{src.replace('source', 'o.source')}",
            notes,
        )
    notes.append("facet must be isotherms, chemistry, adsorption, or observations")
    return "SELECT NULL::bigint AS mof_id WHERE FALSE", notes


def summarize_shared_materials(
    left: str,
    right: str,
    left_source: str = "",
    right_source: str = "",
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Count materials that appear in two facets, with a short sample.

    This is the join. It does not return each side's full table.
    """
    left_sql, left_notes = _facet_mof_sql(left, left_source)
    right_sql, right_notes = _facet_mof_sql(right, right_source)
    notes = left_notes + right_notes
    notes.append(
        "functional-group claims are not stored as their own column; "
        "the result is the materials present in both facets"
    )
    sql = f"""
WITH shared AS (
    {left_sql}
    INTERSECT
    {right_sql}
)
SELECT s.mof_id,
       (SELECT min(n.alias) FROM mofs_qa.names n WHERE n.mof_id = s.mof_id) AS alias
FROM shared s
ORDER BY s.mof_id
{_lim(limit)}
"""
    counted = db().rows(
        f"""
WITH shared AS (
    {left_sql}
    INTERSECT
    {right_sql}
)
SELECT count(*)::int AS n FROM shared
"""
    )
    total = int(counted[0]["n"]) if counted else 0
    args = {
        "left": left,
        "right": right,
        "left_source": left_source,
        "right_source": right_source,
        "limit": limit,
    }
    return render(
        "summarize_shared_materials",
        args,
        db().rows(sql),
        record=record,
        match_count=total,
        notes=notes,
    )


def get_source_database_stats(
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Distinct materials and entries in each source. match_count is the corpus size."""
    del limit
    rows = db().rows(
        "SELECT source, count(DISTINCT mof_id)::int AS materials, count(*)::int AS entries "
        "FROM mofs_qa.entries GROUP BY source ORDER BY materials DESC"
    )
    total_rows = db().rows("SELECT count(*)::int AS n FROM mofs_qa.materials")
    total = int(total_rows[0]["n"]) if total_rows else 0
    notes = [
        "materials counts one source at a time and overlaps across sources. "
        "match_count is the number of distinct materials in the corpus."
    ]
    return render("get_source_database_stats", {}, rows, record=record, match_count=total, notes=notes)


def count_experimental_by_topology(
    topology: str,
    limit: Optional[int] = PROBE_DEFAULT_LIMIT,
    *,
    record: bool = True,
) -> str:
    """Count experimental materials for one topology, split by source and method."""
    return query_topology(
        topology=topology,
        experimental_only=True,
        by_method=True,
        limit=limit,
        record=record,
    )


_DISPATCH = {
    "search_materials": search_materials,
    "query_geometry": query_geometry,
    "query_elements": query_elements,
    "query_topology": query_topology,
    "query_chemistry": query_chemistry,
    "query_crystal": query_crystal,
    "query_synthesis": query_synthesis,
    "summarize_synthesis": summarize_synthesis,
    "summarize_geometry": summarize_geometry,
    "correlate_adsorption_geometry": correlate_adsorption_geometry,
    "query_adsorption": query_adsorption,
    "query_isotherms": query_isotherms,
    "query_observations": query_observations,
    "summarize_observations": summarize_observations,
    "summarize_adsorption": summarize_adsorption,
    "compare_sources": compare_sources,
    "query_publications": query_publications,
    "summarize_shared_materials": summarize_shared_materials,
    "get_source_database_stats": get_source_database_stats,
    "get_mof_total_count": get_mof_total_count,
    "get_mofs_by_sourcedb": get_mofs_by_sourcedb,
    "count_experimental_by_topology": count_experimental_by_topology,
}


_REPLAY_ROWS: List[Dict[str, Any]] = []


def replay_session(session: Optional[str] = None) -> Dict[str, Any]:
    """Re-run a recorded probe with limits removed. Full rows stay on disk."""
    global _REPLAY_ROWS
    session = session or probe_session()
    log_path = probe_dir() / f"{session}.jsonl"
    if not log_path.is_file():
        raise FileNotFoundError(log_path)
    calls = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    _REPLAY_ROWS = []
    for call in calls:
        fn = _DISPATCH[call["tool"]]
        args = dict(call["args"])
        args["limit"] = None
        args["record"] = False
        fn(**args)
    out = {
        "session": session,
        "endpoint": postgres_endpoint_label(),
        "calls": _REPLAY_ROWS,
    }
    dest = probe_dir() / f"{session}_full.json"
    dest.write_text(json.dumps(out, default=str), encoding="utf-8")
    counts = [c["row_count"] for c in _REPLAY_ROWS]
    return {
        "session": session,
        "full_path": str(dest),
        "call_count": len(counts),
        "row_counts": counts,
    }
