"""SQL implementations for competency MCP tools (mc2696 mofs_qa)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from mini_marie.mop_mof.mof.mof_postgres import (
    PostgresClient,
    db,
    limit_clause,
    name_alias,
    tag_rows,
    _sql_lit,
)


def _li(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return tag_rows(rows)


def get_pld_stats_by_mof_name(mof_name: str) -> List[Dict[str, Any]]:
    alias = name_alias(mof_name)
    sql = f"""
SELECT source, method,
       count(*)::int AS n,
       avg(pld) AS "avgPLD",
       avg(pld*pld)-avg(pld)*avg(pld) AS variance
FROM mofs_qa.geometry g
JOIN mofs_qa.names n ON n.mof_id = g.mof_id
WHERE n.alias = {_sql_lit(alias)} AND g.pld IS NOT NULL AND g.pld >= 0
GROUP BY source, method
ORDER BY source, method
"""
    return _li(db().rows(sql))


def get_mofs_by_metal(
    metal: str,
    *,
    count_only: bool = False,
    experimental_only: bool = False,
    list_sources: bool = False,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    m = metal.strip().lower()
    exp = (
        "JOIN mofs_qa.materials mat ON mat.mof_id = el.mof_id "
        "AND mat.experimental_evidence"
        if experimental_only
        else ""
    )
    if count_only and not list_sources:
        sql = f"""
SELECT count(DISTINCT el.mof_id)::text AS count
FROM mofs_qa.elements el
{exp}
WHERE lower(el.element) LIKE '%'||{_sql_lit(m)}||'%'
"""
        return _li(db().rows(sql))
    if list_sources:
        sql = f"""
SELECT e.source AS sourcedb, count(DISTINCT el.mof_id)::text AS count
FROM mofs_qa.elements el
JOIN mofs_qa.entries e ON e.mof_id = el.mof_id
{exp.replace('el.mof_id', 'e.mof_id') if exp else ''}
WHERE lower(el.element) LIKE '%'||{_sql_lit(m)}||'%'
GROUP BY e.source
ORDER BY count(DISTINCT el.mof_id) DESC
{limit_clause(limit)}
"""
        return _li(db().rows(sql))
    sql = f"""
SELECT DISTINCT el.mof_id::text AS mof, e.source AS sourcedb
FROM mofs_qa.elements el
JOIN mofs_qa.entries e ON e.mof_id = el.mof_id
{exp.replace('el.mof_id', 'e.mof_id') if exp else ''}
WHERE lower(el.element) LIKE '%'||{_sql_lit(m)}||'%'
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def get_synthesis_by_mof_name(
    mof_name: str,
    name_mode: str = "contains",
    *,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    key = name_alias(mof_name)
    if name_mode == "contains":
        name_pred = f"n.alias LIKE '%'||{_sql_lit(key)}||'%'"
    else:
        name_pred = f"n.alias = {_sql_lit(key)}"
    sql = f"""
SELECT DISTINCT p.product_name AS name, p.source AS sourcedb,
       p.synthesis_method AS method, p.solvents AS solvent, p.doi AS doi
FROM mofs_qa.procedure_links pl
JOIN mofs_qa.names n ON n.mof_id = pl.mof_id
JOIN mofs_qa.procedures p ON p.record_id = pl.procedure_id
WHERE {name_pred}
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def get_mof_identity_by_name(mof_name: str, *, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    alias = name_alias(mof_name)
    sql = f"""
SELECT n.alias AS name, e.source AS sourcedb,
       t.topology AS topology, c.value AS space_group, i.identifier AS refcode
FROM mofs_qa.names n
LEFT JOIN mofs_qa.entries e ON e.mof_id = n.mof_id
LEFT JOIN mofs_qa.topologies t ON t.mof_id = n.mof_id AND t.source = e.source
LEFT JOIN mofs_qa.crystal_metadata c ON c.mof_id = n.mof_id AND c.source = e.source
LEFT JOIN mofs.identifiers i ON i.mof_id = n.mof_id AND i.key LIKE 'CSD:%'
WHERE n.alias = {_sql_lit(alias)}
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def get_linkers_by_mof_name(mof_name: str, *, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    alias = name_alias(mof_name)
    sql = f"""
SELECT DISTINCT c.value AS linker, c.source
FROM mofs_qa.chemistry c
JOIN mofs_qa.names n ON n.mof_id = c.mof_id
WHERE n.alias = {_sql_lit(alias)} AND c.namespace = 'smiles:linkers'
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def get_publications_by_mof_name(mof_name: str, *, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    key = name_alias(mof_name)
    sql = f"""
SELECT DISTINCT p.doi AS doi, p.source, n.alias AS name
FROM mofs_qa.procedures p
JOIN mofs_qa.procedure_links pl ON pl.procedure_id = p.record_id
JOIN mofs_qa.names n ON n.mof_id = pl.mof_id
WHERE n.alias LIKE '%'||{_sql_lit(key)}||'%' AND p.doi IS NOT NULL
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def _topology_for_name(mof_name: str) -> Optional[str]:
    alias = name_alias(mof_name)
    rows = db().rows(
        f"""
SELECT DISTINCT lower(t.topology) AS topology
FROM mofs_qa.topologies t
JOIN mofs_qa.names n ON n.mof_id = t.mof_id
WHERE n.alias = {_sql_lit(alias)} AND t.topology IS NOT NULL
LIMIT 1
"""
    )
    return str(rows[0]["topology"]) if rows else None


def get_mofs_with_same_topology_as(
    reference_name: str,
    *,
    count_only: bool = False,
    include_reference: bool = False,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    topo = _topology_for_name(reference_name)
    if not topo:
        return []
    excl = ""
    if not include_reference:
        excl = f"""
AND NOT EXISTS (
  SELECT 1 FROM mofs_qa.names refn
  WHERE refn.mof_id = t.mof_id AND refn.alias = {_sql_lit(name_alias(reference_name))}
)"""
    if count_only:
        sql = f"""
SELECT count(DISTINCT t.mof_id)::text AS count, {_sql_lit(topo)} AS topology
FROM mofs_qa.topologies t
WHERE lower(t.topology) = {_sql_lit(topo)} {excl}
"""
        return _li(db().rows(sql))
    sql = f"""
SELECT DISTINCT t.mof_id::text AS mof, e.source, t.topology AS topology
FROM mofs_qa.topologies t
LEFT JOIN mofs_qa.entries e ON e.mof_id = t.mof_id
WHERE lower(t.topology) = {_sql_lit(topo)} {excl}
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def count_hypothetical_same_topology_as(reference_name: str) -> List[Dict[str, Any]]:
    topo = _topology_for_name(reference_name)
    if not topo:
        return [{"count": "0"}]
    sql = f"""
SELECT count(DISTINCT m.mof_id)::text AS count
FROM mofs_qa.materials m
JOIN mofs_qa.topologies t ON t.mof_id = m.mof_id
WHERE lower(t.topology) = {_sql_lit(topo)}
  AND m.hypothetical_evidence AND NOT m.experimental_evidence
"""
    return _li(db().rows(sql))


def count_experimental_by_topology(topology: str) -> List[Dict[str, Any]]:
    topo = topology.strip().lower()
    sql = f"""
SELECT count(DISTINCT m.mof_id)::text AS count
FROM mofs_qa.materials m
JOIN mofs_qa.topologies t ON t.mof_id = m.mof_id
WHERE lower(t.topology) = {_sql_lit(topo)} AND m.experimental_evidence
"""
    return _li(db().rows(sql))


def get_pore_metrics_by_mof_name(mof_name: str) -> List[Dict[str, Any]]:
    alias = name_alias(mof_name)
    if alias == "hkust-1":
        name_sql = f"(n.alias = 'hkust-1' OR n.alias LIKE '%cu-btc%')"
    else:
        name_sql = f"n.alias = {_sql_lit(alias)}"
    sql = f"""
SELECT max(g.lcd) AS "maxLCD", avg(g.pld) AS "avgPLD",
       avg(g.surface_area) AS "avgDensity",
       count(DISTINCT g.mof_id)::text AS n
FROM mofs_qa.geometry g
JOIN mofs_qa.names n ON n.mof_id = g.mof_id
WHERE {name_sql}
"""
    return _li(db().rows(sql))


def get_asa_by_mof_name(mof_name: str, *, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    alias = name_alias(mof_name)
    sql = f"""
SELECT g.source, g.method, g.surface_area AS asa
FROM mofs_qa.geometry g
JOIN mofs_qa.names n ON n.mof_id = g.mof_id
WHERE n.alias LIKE '%'||{_sql_lit(alias)}||'%' AND g.surface_area IS NOT NULL
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def get_mofs_by_gsa_min(min_gsa: float = 2500, *, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    sql = f"""
SELECT DISTINCT g.mof_id::text AS mof, g.source AS sourcedb, g.surface_area AS gsa
FROM mofs_qa.geometry g
WHERE g.surface_area >= {float(min_gsa)}
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def get_mofs_by_lcd_max(max_lcd_angstrom: float = 20, *, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    sql = f"""
SELECT DISTINCT g.mof_id::text AS mof, g.lcd, g.source AS sourcedb
FROM mofs_qa.geometry g
WHERE g.lcd IS NOT NULL AND g.lcd < {float(max_lcd_angstrom)}
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def get_top_synthesis_solvents(
    exclude: Optional[List[str]] = None,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    ex = exclude or ["dmf", "dma", "def", "nmp"]
    clauses = " AND ".join(
        f"lower(coalesce(p.solvents,'')) NOT LIKE '%{x.replace(chr(39), '')}%'" for x in ex
    )
    sql = f"""
SELECT p.solvents AS solvent, count(*)::text AS count
FROM mofs_qa.procedures p
WHERE p.solvents IS NOT NULL AND {clauses}
GROUP BY p.solvents
ORDER BY count(*) DESC
{limit_clause(limit or 10)}
"""
    return _li(db().rows(sql))


def get_mofs_by_metal_and_linker(
    metal: str = "Zr",
    linker_pattern: str = "c(=o)[o]",
    *,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    sql = f"""
SELECT DISTINCT n.mof_id::text AS mof
FROM mofs_qa.names n
JOIN mofs_qa.elements el ON el.mof_id = n.mof_id
JOIN mofs_qa.chemistry c ON c.mof_id = n.mof_id AND c.namespace = 'smiles:linkers'
JOIN mofs_qa.materials m ON m.mof_id = n.mof_id
WHERE lower(el.element) LIKE '%'||{_sql_lit(metal.lower())}||'%'
  AND lower(c.value) LIKE '%'||{_sql_lit(linker_pattern.lower())}||'%'
  AND m.experimental_evidence
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def get_mofs_by_topology_all_sources(topology: str, *, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    topo = topology.strip().lower()
    sql = f"""
SELECT t.source, t.method, count(DISTINCT t.mof_id)::text AS count
FROM mofs_qa.topologies t
WHERE lower(t.topology) = {_sql_lit(topo)}
GROUP BY t.source, t.method_key
ORDER BY count(DISTINCT t.mof_id) DESC
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def get_refcodes_by_mof_name(mof_name: str, *, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    alias = name_alias(mof_name)
    sql = f"""
SELECT DISTINCT i.key AS refcode, e.source AS sourcedb
FROM mofs_qa.names n
JOIN mofs.identifiers i ON i.mof_id = n.mof_id
LEFT JOIN mofs_qa.entries e ON e.mof_id = n.mof_id
WHERE n.alias = {_sql_lit(alias)} AND i.key LIKE 'CSD:%'
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def get_water_stable_mofs(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    sql = f"""
SELECT o.mof_id::text AS mof, o.value::text AS stability, o.source
FROM mofs_qa.observations o
WHERE o.property = 'water_stability_ordinal' AND o.value >= 3
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def get_thermal_stable_mofs(
    min_k: float = 673.15,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    sql = f"""
SELECT o.mof_id::text AS mof, o.value AS temp_k, o.source
FROM mofs_qa.observations o
WHERE o.property = 'thermal_stability_observation' AND o.value >= {float(min_k)}
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def get_aqueous_low_temp_syntheses(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    sql = f"""
SELECT p.record_id::text AS mof, p.source, p.synthesis_method AS method, p.solvents
FROM mofs_qa.procedures p
WHERE lower(coalesce(p.solvents,'')) ~ '(water|h2o)'
  AND lower(coalesce(p.solvents,'')) !~ '(dmf|dma|def|nmp)'
{limit_clause(limit or 100)}
"""
    return _li(db().rows(sql))


def get_high_binary_gas_uptake_mofs(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    sql = f"""
SELECT a.mof_id::text AS mof, a.source, a.benchmark_scenario, a.value AS uptake
FROM mofs_qa.adsorption_cache a
WHERE a.benchmark_scenario IS NOT NULL AND a.value >= 2 AND a.unit = 'mmol/g'
ORDER BY a.value DESC
{limit_clause(limit or 100)}
"""
    return _li(db().rows(sql))


def get_nist_exp_adsorption_rows(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    sql = f"""
SELECT c.mof_id::text AS mof, c.gas, c.source, c.id::text AS curve_id
FROM mofs_qa.curves c
WHERE c.source = 'nist' AND c.gas = 'CO2'
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def get_core_name_chemistry_rows(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    sql = f"""
SELECT c.mof_id::text AS mof, c.namespace, c.value, c.source
FROM mofs_qa.chemistry c
WHERE c.source IN ('core2019','core2025')
{limit_clause(limit)}
"""
    return _li(db().rows(sql))


def get_tobassco_func_groups_by_mofid(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    sql = f"""
SELECT i.key AS mofid, c.value AS func_group
FROM mofs_qa.chemistry c
JOIN mofs.identifiers i ON i.mof_id = c.mof_id
WHERE c.source = 'tobacco' OR i.key LIKE 'tobacco:%'
{limit_clause(limit or 50)}
"""
    return _li(db().rows(sql))
