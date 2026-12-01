"""
OntoMOFs TWA MCP Server

FastMCP server exposing atomic SPARQL-backed tools for the MOF TWA.
Query limits are hardcoded in mof_operations.py.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from functools import wraps

from fastmcp import FastMCP

from mini_marie.cache_paths import load_repo_env

load_repo_env()

from mini_marie.mop_mof.mof.workflow_mcp import (
    MCP_ONLINE_LIMIT,
    list_workflows_text,
    replay_workflow_offline,
    run_workflow_online,
)
from mini_marie.mop_mof.mof.competency_workflow_mcp import (
    list_competency_workflows_text,
    replay_competency_offline as replay_mof_competency_offline,
    run_competency_online as run_mof_competency_online,
)
from mini_marie.mop_mof.mof.mof_postgres import postgres_preferred
from mini_marie.mop_mof.mof import mof_atomic
from mini_marie.mop_mof.mof import mof_competency_operations as competency
from mini_marie.mop_mof.mof.mof_operations import (
    format_results_as_tsv,
    get_large_pore_co2_candidates,
    get_mof_properties_by_mofid_fragment,
    get_mof_total_count,
    get_mofs_by_sourcedb,
    get_source_database_stats,
    get_tobassco_co2_coverage,
    get_tobassco_co2_uptake_stats,
    get_tobassco_mofs_by_metal_node,
    get_tobassco_mofs_by_topology,
    get_tobassco_topology_counts,
    get_top_tobassco_co2_uptake,
    get_top_tobassco_co2_valid_pore_geometry,
    lookup_mof_by_mofid_fragment,
)

logger = logging.getLogger("mof_twa_mcp")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(logging.WARNING)
    handler.setFormatter(
        logging.Formatter(
            "[%(asctime)s] [%(name)s] %(levelname)s - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    logger.addHandler(handler)


def mof_twa_tool_logger(func):
    """Log MCP tool invocations."""

    if asyncio.iscoroutinefunction(func):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            logger.info("Tool call: %s args=%s kwargs=%s", func.__name__, args, kwargs)
            try:
                return await func(*args, **kwargs)
            except Exception:
                logger.exception("Tool failed: %s", func.__name__)
                raise

        return async_wrapper

    @wraps(func)
    def sync_wrapper(*args, **kwargs):
        logger.info("Tool call: %s args=%s kwargs=%s", func.__name__, args, kwargs)
        try:
            return func(*args, **kwargs)
        except Exception:
            logger.exception("Tool failed: %s", func.__name__)
            raise

    return sync_wrapper


mcp = FastMCP(name="mof-twa")


@mcp.prompt(name="instruction")
def instruction_prompt():
    return (
        "Query the MOF corpus with generic atomic tools. With MOFS_PREFER_POSTGRES=1 these "
        "read the local PostgreSQL database. Each call returns a small probe sample (limit). "
        "Do not ask for the full corpus in the probe. Full-scale replay of the same calls "
        "happens outside the chat.\n\n"
        "Atomic tools: search_materials, query_geometry, query_elements, query_topology, "
        "query_chemistry, query_crystal, query_synthesis, query_adsorption, query_isotherms, "
        "query_observations, summarize_adsorption, summarize_observations, "
        "summarize_synthesis, summarize_geometry, compare_sources, correlate_adsorption_geometry, "
        "query_publications, summarize_shared_materials.\n"
        "For a count, a maximum, or a per-source breakdown, use summarize_adsorption or "
        "summarize_observations. Experimental accessible surface area is counted on CoRE "
        "unless a source is named; match_count is distinct materials, and per-source counts overlap. "
        "summarize_shared_materials joins two facets, such as isotherms from nist with chemistry from core. "
        "get_source_database_stats is the corpus size of each source. "
        "compare_sources pairs one geometry field across two sources. "
        "Pass value_unit=C when a temperature threshold is in Celsius. "
        "Put pressure and temperature in the scenario string; min_mmol_g is uptake, not pressure. "
        "Compose filters yourself. Do not use a prewritten competency workflow.\n\n"
        "**Prefix:** mofs: <https://www.theworldavatar.com/kg/ontomofs_vkg/>\n\n"
        "**Corpus tools:**\n"
        "1. get_mof_total_count - total MOF count\n"
        "2. get_source_database_stats - MOF counts per source database\n\n"
        "**Tobassco / CO2 tools (P=15 bar, T=298 K):**\n"
        "3. get_tobassco_co2_coverage - count Tobassco MOFs with CO2 uptake data\n"
        "4. get_tobassco_co2_uptake_stats - avg/min/max CO2 uptake for Tobassco\n"
        "5. get_top_tobassco_co2_uptake - top Tobassco MOFs by CO2 uptake (seed query)\n"
        "6. get_top_tobassco_co2_valid_pore_geometry - top uptake with valid PLD/LCD (>0)\n"
        "7. get_large_pore_co2_candidates - PLD>=10 A, uptake below 300 mmol/g cap\n"
        "8. get_tobassco_topology_counts - MOF counts by RCSR topology\n\n"
        "**Filtered lookup tools:**\n"
        "9. get_tobassco_mofs_by_topology - filter Tobassco by topology (e.g. pcu, nbo)\n"
        "10. get_tobassco_mofs_by_metal_node - filter by metal-node SMILES (e.g. [Zn][Zn])\n"
        "11. get_mofs_by_sourcedb - top MOFs from any source database name\n"
        "12. lookup_mof_by_mofid_fragment - search MOFid-v1 substring\n"
        "13. get_mof_properties_by_mofid_fragment - full property list for first MOF match\n\n"
        "**Competency tools (hasNames MOFs: UiO-66, ZIF-8, HKUST-1, MIL-53, etc.):**\n"
        "17. get_pld_stats_by_mof_name - avg/variance PLD for a named MOF\n"
        "18. get_mofs_by_metal - Zn/Cu/Zr MOFs; use count_only, experimental_only, list_sources\n"
        "19. get_synthesis_by_mof_name - synthesis method, solvent, temperature, DOI\n"
        "20. get_mof_identity_by_name - topology, space group, refcode per source\n"
        "21. get_linkers_by_mof_name / get_publications_by_mof_name\n"
        "22. get_mofs_with_same_topology_as - peers sharing topology with ZIF-8, etc.\n"
        "23. count_hypothetical_same_topology_as / count_experimental_by_topology\n"
        "24. get_pore_metrics_by_mof_name / get_asa_by_mof_name\n"
        "25. get_mofs_by_gsa_min / get_mofs_by_lcd_max\n"
        "26. get_top_synthesis_solvents - solvent frequency (excl. DMF/DMA)\n"
        "27. get_mofs_by_metal_and_linker / get_mofs_by_topology_all_sources\n"
        "28. get_refcodes_by_mof_name / get_water_stable_mofs / get_thermal_stable_mofs\n"
        "29. get_aqueous_low_temp_syntheses / get_high_binary_gas_uptake_mofs\n\n"
        "**Notes:**\n"
        "- Result row limits are hardcoded (typically 10 rows).\n"
        "- CO2 uptake max of 363 mmol/g is often a model cap; prefer tools 6 or 7 for ranking.\n"
        "- PLD/LCD of -1 means missing pore geometry.\n"
        "- Topology property is hasRCSRSym (not hasTopology).\n"
        "- Metal node property is hasNodeSmile.\n"
        "- All tool outputs are TSV for easy parsing.\n\n"
        "**Scalable workflows (online probe → record → offline replay):**\n"
        "14. list_workflows - available multi-step MOF workflows\n"
        "15. run_workflow_online(workflow_name) - LIMIT 10 per rank step; saves recording\n"
        "16. replay_workflow_offline(recording_path) - full-scale replay without agent timeout\n"
        "17. list_competency_workflows - human competency questions as cached workflows\n"
        "18. run_competency_online(workflow_id) - online probe for competency workflow\n"
        "19. replay_competency_offline(recording_path) - full cache replay (orchestrator use)\n"
    )


def _tsv_or_message(
    results,
    empty_message: str,
    *,
    row_limit: int = MCP_ONLINE_LIMIT,
) -> str:
    if not results:
        return empty_message
    if len(results) > row_limit:
        results = results[:row_limit]
    return format_results_as_tsv(results)


@mof_twa_tool_logger
@mcp.tool(name="get_mof_total_count", description="Total number of MOFs in the OntoMOFs TWA")
async def get_mof_total_count_tool() -> str:
    if postgres_preferred():
        return mof_atomic.get_mof_total_count()
    return _tsv_or_message(get_mof_total_count(), "No MOF count returned")


@mof_twa_tool_logger
@mcp.tool(name="get_source_database_stats", description="MOF counts grouped by source database")
async def get_source_database_stats_tool() -> str:
    if postgres_preferred():
        return mof_atomic.get_source_database_stats()
    return _tsv_or_message(get_source_database_stats(), "No source database stats found")


@mof_twa_tool_logger
@mcp.tool(
    name="get_tobassco_co2_coverage",
    description="Count Tobassco MOFs with predicted CO2 uptake at 15 bar and 298 K",
)
async def get_tobassco_co2_coverage_tool() -> str:
    return _tsv_or_message(get_tobassco_co2_coverage(), "No Tobassco CO2 coverage data found")


@mof_twa_tool_logger
@mcp.tool(
    name="get_tobassco_co2_uptake_stats",
    description="Average, minimum, and maximum Tobassco CO2 uptake (mmol/g) at 15 bar, 298 K",
)
async def get_tobassco_co2_uptake_stats_tool() -> str:
    return _tsv_or_message(get_tobassco_co2_uptake_stats(), "No Tobassco CO2 stats found")


@mof_twa_tool_logger
@mcp.tool(
    name="get_top_tobassco_co2_uptake",
    description="Top Tobassco MOFs by predicted CO2 uptake; returns MOFid, PLD, LCD, uptake",
)
async def get_top_tobassco_co2_uptake_tool() -> str:
    return _tsv_or_message(get_top_tobassco_co2_uptake(), "No Tobassco CO2 uptake results found")


@mof_twa_tool_logger
@mcp.tool(
    name="get_top_tobassco_co2_valid_pore_geometry",
    description="Top Tobassco CO2 uptake where PLD and LCD are both positive",
)
async def get_top_tobassco_co2_valid_pore_geometry_tool() -> str:
    return _tsv_or_message(
        get_top_tobassco_co2_valid_pore_geometry(),
        "No Tobassco MOFs with valid pore geometry found",
    )


@mof_twa_tool_logger
@mcp.tool(
    name="get_large_pore_co2_candidates",
    description="Tobassco MOFs with PLD >= 10 A and CO2 uptake below 300 mmol/g model cap",
)
async def get_large_pore_co2_candidates_tool() -> str:
    return _tsv_or_message(get_large_pore_co2_candidates(), "No large-pore CO2 candidates found")


@mof_twa_tool_logger
@mcp.tool(
    name="get_tobassco_topology_counts",
    description="Tobassco MOF counts grouped by RCSR topology symbol (hasRCSRSym)",
)
async def get_tobassco_topology_counts_tool() -> str:
    return _tsv_or_message(get_tobassco_topology_counts(), "No Tobassco topology counts found")


@mof_twa_tool_logger
@mcp.tool(
    name="get_tobassco_mofs_by_topology",
    description="Top Tobassco MOFs for an RCSR topology symbol (e.g. pcu, nbo, sra)",
)
async def get_tobassco_mofs_by_topology_tool(topology: str) -> str:
    results = get_tobassco_mofs_by_topology(topology)
    return _tsv_or_message(results, f"No Tobassco MOFs found for topology: {topology}")


@mof_twa_tool_logger
@mcp.tool(
    name="get_tobassco_mofs_by_metal_node",
    description="Top Tobassco MOFs whose metal-node SMILES contains the given fragment (e.g. [Zn][Zn])",
)
async def get_tobassco_mofs_by_metal_node_tool(metal_smiles: str) -> str:
    results = get_tobassco_mofs_by_metal_node(metal_smiles)
    return _tsv_or_message(results, f"No Tobassco MOFs found for metal node: {metal_smiles}")


@mof_twa_tool_logger
@mcp.tool(
    name="get_mofs_by_sourcedb",
    description="Top MOFs from a named source database (exact match on hasSourcedb)",
)
async def get_mofs_by_sourcedb_tool(source_db: str) -> str:
    if postgres_preferred():
        return mof_atomic.get_mofs_by_sourcedb(source_db)
    results = get_mofs_by_sourcedb(source_db)
    return _tsv_or_message(results, f"No MOFs found for source database: {source_db}")


@mof_twa_tool_logger
@mcp.tool(
    name="lookup_mof_by_mofid_fragment",
    description="Search MOFs by substring match on MOFid-v1 (hasMofidV1)",
)
async def lookup_mof_by_mofid_fragment_tool(mofid_fragment: str) -> str:
    results = lookup_mof_by_mofid_fragment(mofid_fragment)
    return _tsv_or_message(results, f"No MOFs found matching MOFid fragment: {mofid_fragment}")


@mof_twa_tool_logger
@mcp.tool(
    name="get_mof_properties_by_mofid_fragment",
    description="Return predicate/value pairs for the first MOF matching a MOFid-v1 fragment",
)
async def get_mof_properties_by_mofid_fragment_tool(mofid_fragment: str) -> str:
    results = get_mof_properties_by_mofid_fragment(mofid_fragment)
    return _tsv_or_message(results, f"No properties found for MOFid fragment: {mofid_fragment}")


def _competency_tsv(rows, empty: str) -> str:
    return _tsv_or_message(rows, empty)


@mof_twa_tool_logger
@mcp.tool(name="get_pld_stats_by_mof_name", description="Average and variance PLD for MOFs with hasNames (e.g. UiO-66)")
async def get_pld_stats_by_mof_name_tool(mof_name: str) -> str:
    return _competency_tsv(competency.get_pld_stats_by_mof_name(mof_name), f"No PLD data for {mof_name}")


@mof_twa_tool_logger
@mcp.tool(name="get_mofs_by_metal", description="MOFs containing a metal (hasMetal or hasNodeSmile); optional count/sources")
async def get_mofs_by_metal_tool(
    metal: str,
    count_only: bool = False,
    experimental_only: bool = False,
    list_sources: bool = False,
) -> str:
    rows = competency.get_mofs_by_metal(
        metal,
        count_only=count_only,
        experimental_only=experimental_only,
        list_sources=list_sources,
        limit=MCP_ONLINE_LIMIT,
    )
    return _competency_tsv(rows, f"No MOFs found for metal {metal}")


@mof_twa_tool_logger
@mcp.tool(name="get_synthesis_by_mof_name", description="Synthesis routes for a named MOF (method, solvent, temp, DOI)")
async def get_synthesis_by_mof_name_tool(mof_name: str) -> str:
    return _competency_tsv(
        competency.get_synthesis_by_mof_name(mof_name, limit=MCP_ONLINE_LIMIT),
        f"No synthesis for {mof_name}",
    )


@mof_twa_tool_logger
@mcp.tool(name="get_mof_identity_by_name", description="Topology, space group, refcode, sources for a MOF name")
async def get_mof_identity_by_name_tool(mof_name: str) -> str:
    return _competency_tsv(
        competency.get_mof_identity_by_name(mof_name, limit=MCP_ONLINE_LIMIT),
        f"No identity for {mof_name}",
    )


@mof_twa_tool_logger
@mcp.tool(name="get_linkers_by_mof_name", description="Linker SMILES for a named MOF (e.g. HKUST-1)")
async def get_linkers_by_mof_name_tool(mof_name: str) -> str:
    if postgres_preferred():
        return mof_atomic.query_chemistry(name=mof_name, role="linker")
    return _competency_tsv(
        competency.get_linkers_by_mof_name(mof_name, limit=MCP_ONLINE_LIMIT),
        f"No linkers for {mof_name}",
    )


@mof_twa_tool_logger
@mcp.tool(name="get_publications_by_mof_name", description="Reference DOIs for MOFs matching a name fragment")
async def get_publications_by_mof_name_tool(mof_name: str) -> str:
    if postgres_preferred():
        return mof_atomic.query_publications(name=mof_name)
    return _competency_tsv(
        competency.get_publications_by_mof_name(mof_name, limit=MCP_ONLINE_LIMIT),
        f"No DOIs for {mof_name}",
    )


@mof_twa_tool_logger
@mcp.tool(
    name="get_mofs_with_same_topology_as",
    description="Sample MOFs sharing RCSR topology with a reference MOF; set count_only=true for totals",
)
async def get_mofs_with_same_topology_as_tool(
    reference_name: str,
    count_only: bool = False,
) -> str:
    if postgres_preferred():
        return mof_atomic.topology_peers(reference_name)
    return _competency_tsv(
        competency.get_mofs_with_same_topology_as(
            reference_name, count_only=count_only, limit=MCP_ONLINE_LIMIT
        ),
        f"No peers for topology of {reference_name}",
    )


@mof_twa_tool_logger
@mcp.tool(name="count_hypothetical_same_topology_as", description="Count non-experimental MOFs sharing topology with named MOF")
async def count_hypothetical_same_topology_as_tool(reference_name: str) -> str:
    if postgres_preferred():
        return mof_atomic.topology_peers(reference_name, hypothetical_only=True)
    return _competency_tsv(
        competency.count_hypothetical_same_topology_as(reference_name),
        f"No count for {reference_name}",
    )


@mof_twa_tool_logger
@mcp.tool(name="count_experimental_by_topology", description="Count experimental MOFs with given RCSR topology (e.g. pcu)")
async def count_experimental_by_topology_tool(topology: str) -> str:
    if postgres_preferred():
        return mof_atomic.count_experimental_by_topology(topology)
    return _competency_tsv(
        competency.count_experimental_by_topology(topology),
        f"No experimental MOFs for topology {topology}",
    )


@mof_twa_tool_logger
@mcp.tool(name="get_pore_metrics_by_mof_name", description="Max LCD and avg PLD/density/ASA for a MOF name")
async def get_pore_metrics_by_mof_name_tool(mof_name: str) -> str:
    if postgres_preferred():
        return (
            mof_atomic.query_geometry(name=mof_name, aggregate=True)
            + mof_atomic.summarize_observations("crystal density", name=mof_name)
        )
    return _competency_tsv(competency.get_pore_metrics_by_mof_name(mof_name), f"No pore metrics for {mof_name}")


@mof_twa_tool_logger
@mcp.tool(name="get_asa_by_mof_name", description="Accessible surface area (hasASA) per source for a MOF name")
async def get_asa_by_mof_name_tool(mof_name: str) -> str:
    if postgres_preferred():
        return mof_atomic.summarize_observations(
            "accessible surface area", name=mof_name, value_unit="m^2/g"
        )
    return _competency_tsv(
        competency.get_asa_by_mof_name(mof_name, limit=MCP_ONLINE_LIMIT),
        f"No ASA for {mof_name}",
    )


@mof_twa_tool_logger
@mcp.tool(name="get_mofs_by_gsa_min", description="MOFs with geometric surface area >= min_gsa (m2/g)")
async def get_mofs_by_gsa_min_tool(min_gsa: float = 2500) -> str:
    return _competency_tsv(
        competency.get_mofs_by_gsa_min(min_gsa, limit=MCP_ONLINE_LIMIT),
        f"No MOFs with GSA >= {min_gsa}",
    )


@mof_twa_tool_logger
@mcp.tool(name="get_mofs_by_lcd_max", description="MOFs with largest cavity diameter below max_lcd_angstrom")
async def get_mofs_by_lcd_max_tool(max_lcd_angstrom: float = 20) -> str:
    if postgres_preferred():
        return mof_atomic.query_geometry(max_lcd=max_lcd_angstrom, aggregate=True)
    return _competency_tsv(
        competency.get_mofs_by_lcd_max(max_lcd_angstrom, limit=MCP_ONLINE_LIMIT),
        f"No MOFs with LCD < {max_lcd_angstrom}",
    )


@mof_twa_tool_logger
@mcp.tool(name="get_top_synthesis_solvents", description="Top synthesis solvents excluding DMF/DMA/HF by default")
async def get_top_synthesis_solvents_tool(exclude: str = "DMF,DMA,HF") -> str:
    if postgres_preferred():
        return mof_atomic.summarize_synthesis(group="solvent", solvent_excludes=exclude)
    return _competency_tsv(
        competency.get_top_synthesis_solvents(exclude=exclude, limit=MCP_ONLINE_LIMIT),
        "No solvent data",
    )


@mof_twa_tool_logger
@mcp.tool(name="get_mofs_by_metal_and_linker", description="MOFs matching metal node and linker SMILES fragments")
async def get_mofs_by_metal_and_linker_tool(
    metal_fragment: str = "zr",
    linker_fragment: str = "c(=o)o",
) -> str:
    return _competency_tsv(
        competency.get_mofs_by_metal_and_linker(
            metal_fragment, linker_fragment, limit=MCP_ONLINE_LIMIT
        ),
        "No MOFs matching metal/linker filters",
    )


@mof_twa_tool_logger
@mcp.tool(name="get_mofs_by_topology_all_sources", description="MOFs with topology across all source databases")
async def get_mofs_by_topology_all_sources_tool(topology: str) -> str:
    if postgres_preferred():
        return mof_atomic.query_topology(topology=topology, by_method=True)
    return _competency_tsv(
        competency.get_mofs_by_topology_all_sources(topology, limit=MCP_ONLINE_LIMIT),
        f"No MOFs for topology {topology}",
    )


@mof_twa_tool_logger
@mcp.tool(name="get_refcodes_by_mof_name", description="CSD refcodes for a MOF name (e.g. ZIF-8)")
async def get_refcodes_by_mof_name_tool(mof_name: str) -> str:
    return _competency_tsv(
        competency.get_refcodes_by_mof_name(mof_name, limit=MCP_ONLINE_LIMIT),
        f"No refcodes for {mof_name}",
    )


@mof_twa_tool_logger
@mcp.tool(name="get_water_stable_mofs", description="MOFs with predicted or Burtch water-stability signals")
async def get_water_stable_mofs_tool() -> str:
    return _competency_tsv(
        competency.get_water_stable_mofs(limit=MCP_ONLINE_LIMIT),
        "No water-stable MOFs found",
    )


@mof_twa_tool_logger
@mcp.tool(name="get_thermal_stable_mofs", description="MOFs with experimental thermal stability above min_thermal")
async def get_thermal_stable_mofs_tool(min_thermal: float = 400) -> str:
    return _competency_tsv(
        competency.get_thermal_stable_mofs(min_thermal=min_thermal, limit=MCP_ONLINE_LIMIT),
        f"No MOFs with thermal stability > {min_thermal}",
    )


@mof_twa_tool_logger
@mcp.tool(name="get_aqueous_low_temp_syntheses", description="Aqueous low-temperature syntheses without DMF/DMA")
async def get_aqueous_low_temp_syntheses_tool() -> str:
    return _competency_tsv(
        competency.get_aqueous_low_temp_syntheses(limit=MCP_ONLINE_LIMIT),
        "No aqueous low-temp syntheses found",
    )


@mof_twa_tool_logger
@mcp.tool(name="get_high_binary_gas_uptake_mofs", description="High CO2/N2 or CO2/H2 binary uptake (ARC_MOF predictions)")
async def get_high_binary_gas_uptake_mofs_tool() -> str:
    return _competency_tsv(
        competency.get_high_binary_gas_uptake_mofs(limit=MCP_ONLINE_LIMIT),
        "No high binary uptake MOFs found",
    )


@mof_twa_tool_logger
@mcp.tool(
    name="list_workflows",
    description="List available multi-step MOF workflows for online probe and offline replay",
)
async def list_workflows_tool() -> str:
    return list_workflows_text()


@mof_twa_tool_logger
@mcp.tool(
    name="run_workflow_online",
    description=(
        "Run a recorded MOF workflow online with LIMIT 10 on rank/list SPARQL steps. "
        "Returns compact TSV + recording_path for replay_workflow_offline."
    ),
)
async def run_workflow_online_tool(
    workflow_name: str,
    online_limit: int = MCP_ONLINE_LIMIT,
) -> str:
    if online_limit > 20:
        online_limit = MCP_ONLINE_LIMIT
    return run_workflow_online(workflow_name, online_limit=online_limit)


@mof_twa_tool_logger
@mcp.tool(
    name="replay_workflow_offline",
    description=(
        "Replay a MOF workflow from recording_path with limits removed/raised for full results."
    ),
)
async def replay_workflow_offline_tool(
    recording_path: str,
    offline_cap: int = 500_000,
    workflow_name: str = "",
    workflow_path: str = "",
) -> str:
    return replay_workflow_offline(
        recording_path,
        offline_cap=offline_cap,
        workflow_name=workflow_name or None,
        workflow_path=workflow_path or None,
    )


@mof_twa_tool_logger
@mcp.tool(
    name="search_materials",
    description=(
        "Find MOF material ids by name or alias. "
        "by_source=true counts entries and materials per source for exact aliases. "
        "Pass several aliases separated by commas when they name one framework."
    ),
)
async def search_materials_tool(name: str, by_source: bool = False, limit: int = 10) -> str:
    return mof_atomic.search_materials(name, by_source=by_source, limit=limit)


@mof_twa_tool_logger
@mcp.tool(
    name="query_geometry",
    description=(
        "Calculated pore-geometry profiles (PLD, LCD, LFPD, pore volume). "
        "Filter by name, source, min_surface_area, max_lcd. "
        "Set aggregate=true for a mean and variance per source and method. "
        "Gravimetric surface area in m^2/g is an observation, not this profile table."
    ),
)
async def query_geometry_tool(
    name: str = "",
    source: str = "",
    min_surface_area: float = -1,
    max_lcd: float = -1,
    aggregate: bool = False,
    limit: int = 10,
) -> str:
    return mof_atomic.query_geometry(
        name=name,
        source=source,
        min_surface_area=min_surface_area,
        max_lcd=max_lcd,
        aggregate=aggregate,
        limit=limit,
    )


@mof_twa_tool_logger
@mcp.tool(
    name="query_elements",
    description=(
        "Materials containing an element. match_count is the number of materials. "
        "Set by_source=true only when the question asks for a per-source split. "
        "Set experimental_only=true when the question says experimental. "
        "source=core limits the count to CoRE 2019 and CoRE 2025. "
        "match_count is distinct materials; do not add the per-source column."
    ),
)
async def query_elements_tool(
    element: str,
    experimental_only: bool = False,
    by_source: bool = False,
    source: str = "",
    limit: int = 10,
) -> str:
    return mof_atomic.query_elements(
        element,
        experimental_only=experimental_only,
        by_source=by_source,
        source=source,
        limit=limit,
    )


@mof_twa_tool_logger
@mcp.tool(
    name="query_topology",
    description=(
        "Topology claims. Filter by material name and/or topology. "
        "A topology without by_method still leads with material counts by source and method. "
        "Do not add those counts across methods."
    ),
)
async def query_topology_tool(
    name: str = "",
    topology: str = "",
    experimental_only: bool = False,
    by_method: bool = False,
    limit: int = 10,
) -> str:
    return mof_atomic.query_topology(
        name=name,
        topology=topology,
        experimental_only=experimental_only,
        by_method=by_method,
        limit=limit,
    )


@mof_twa_tool_logger
@mcp.tool(
    name="query_chemistry",
    description=(
        "Node or linker SMILES. smiles_contains matches the node when linker_contains is also set; "
        "both fragments must belong to the same decomposition. "
        "match_count is the number of materials. "
        "c(=o)o and [Zr] match the usual SMILES spellings. "
        "Set experimental_only=true when the question says experimental."
    ),
)
async def query_chemistry_tool(
    name: str = "",
    role: str = "",
    smiles_contains: str = "",
    linker_contains: str = "",
    element: str = "",
    experimental_only: bool = False,
    limit: int = 10,
) -> str:
    return mof_atomic.query_chemistry(
        name=name,
        role=role,
        smiles_contains=smiles_contains,
        linker_contains=linker_contains,
        element=element,
        experimental_only=experimental_only,
        limit=limit,
    )


@mof_twa_tool_logger
@mcp.tool(name="query_crystal", description="Crystal claims such as space group for a named material.")
async def query_crystal_tool(name: str, limit: int = 10) -> str:
    return mof_atomic.query_crystal(name, limit=limit)


@mof_twa_tool_logger
@mcp.tool(
    name="query_synthesis",
    description=(
        "Synthesis procedures for a material, including temperature in K, solvents, and DOI. "
        "For a count of procedures, or the most common solvents, use summarize_synthesis."
    ),
)
async def query_synthesis_tool(
    name: str = "",
    solvent_contains: str = "",
    solvent_excludes: str = "",
    source: str = "",
    min_temperature: float = -1,
    max_temperature: float = -1,
    value_unit: str = "",
    limit: int = 10,
) -> str:
    return mof_atomic.query_synthesis(
        name=name,
        solvent_contains=solvent_contains,
        solvent_excludes=solvent_excludes,
        source=source,
        min_temperature=min_temperature,
        max_temperature=max_temperature,
        value_unit=value_unit,
        limit=limit,
    )


@mof_twa_tool_logger
@mcp.tool(
    name="query_adsorption",
    description=(
        "Adsorption values in mmol/g, ranked high to low. "
        "Put pressure and temperature in scenario, for example 0.15 bar 298 K. "
        "min_mmol_g is an uptake floor, not a pressure. "
        "For a maximum or a count per source, use summarize_adsorption."
    ),
)
async def query_adsorption_tool(
    name: str = "",
    scenario: str = "",
    min_mmol_g: float = -1,
    source: str = "",
    limit: int = 10,
) -> str:
    return mof_atomic.query_adsorption(
        name=name, scenario=scenario, min_mmol_g=min_mmol_g, source=source, limit=limit
    )


@mof_twa_tool_logger
@mcp.tool(
    name="query_isotherms",
    description="Isotherm curves linked to materials. Filter by name, source, and gas.",
)
async def query_isotherms_tool(
    name: str = "",
    source: str = "",
    gas: str = "",
    limit: int = 10,
) -> str:
    return mof_atomic.query_isotherms(name=name, source=source, gas=gas, limit=limit)


@mof_twa_tool_logger
@mcp.tool(
    name="query_observations",
    description=(
        "Scalar observation rows such as stability labels and temperatures. "
        "Temperatures are stored in K; pass value_unit=C when min_value is in Celsius. "
        "For a count by source and method, use summarize_observations."
    ),
)
async def query_observations_tool(
    name: str = "",
    property_name: str = "",
    min_value: float = -1,
    value_unit: str = "",
    limit: int = 10,
) -> str:
    return mof_atomic.query_observations(
        name=name,
        property_name=property_name,
        min_value=min_value,
        limit=limit,
        value_unit=value_unit,
    )


@mof_twa_tool_logger
@mcp.tool(
    name="summarize_observations",
    description=(
        "Count materials for one stored property, grouped by source and method. "
        "Use this when the question asks how many. "
        "property_name is a label such as accessible surface area or decomposition temperature. "
        "value_unit is the unit of min_value, such as m^2/g, or C when the threshold is in Celsius. "
        "experimental_only keeps experimental materials. source limits the database."
    ),
)
async def summarize_observations_tool(
    property_name: str,
    min_value: float = -1,
    value_unit: str = "",
    experimental_only: bool = False,
    source: str = "",
    limit: int = 10,
) -> str:
    return mof_atomic.summarize_observations(
        property_name=property_name,
        min_value=min_value,
        value_unit=value_unit,
        experimental_only=experimental_only,
        source=source,
        limit=limit,
    )


@mof_twa_tool_logger
@mcp.tool(
    name="summarize_adsorption",
    description=(
        "Adsorption summary grouped by source, scenario, and experimental/hypothetical class. "
        "Returns the material count, the maximum mmol/g, the material id at that maximum, "
        "and how many materials meet min_mmol_g. "
        "min_mmol_g is an uptake threshold, not a pressure. "
        "name is a MOF such as UiO-66. Put a database or conditions, such as Boyd-Woo or "
        "0.15 bar 298 K or CO2/N2, in scenario."
    ),
)
async def summarize_adsorption_tool(
    scenario: str = "",
    min_mmol_g: float = -1,
    name: str = "",
    limit: int = 10,
) -> str:
    return mof_atomic.summarize_adsorption(
        scenario=scenario, min_mmol_g=min_mmol_g, name=name, limit=limit
    )


@mof_twa_tool_logger
@mcp.tool(
    name="compare_sources",
    description=(
        "Compare one geometry field for materials that have a value in two sources. "
        "field is pld, lcd, lfpd, surface_area, pore_volume, or void_fraction. "
        "Returns the mean per material, source, and method."
    ),
)
async def compare_sources_tool(
    field: str,
    source_a: str,
    source_b: str,
    limit: int = 10,
) -> str:
    return mof_atomic.compare_sources(field=field, source_a=source_a, source_b=source_b, limit=limit)


@mof_twa_tool_logger
@mcp.tool(
    name="summarize_synthesis",
    description=(
        "Count synthesis procedures and papers, or rank solvents when group=solvent. "
        "solvent_excludes is a comma-separated list. "
        "Pass value_unit=C when the temperature bounds are in Celsius. "
        "source is a database label such as park."
    ),
)
async def summarize_synthesis_tool(
    name: str = "",
    solvent_contains: str = "",
    solvent_excludes: str = "",
    source: str = "",
    min_temperature: float = -1,
    max_temperature: float = -1,
    value_unit: str = "",
    group: str = "",
    limit: int = 10,
) -> str:
    return mof_atomic.summarize_synthesis(
        name=name,
        solvent_contains=solvent_contains,
        solvent_excludes=solvent_excludes,
        source=source,
        min_temperature=min_temperature,
        max_temperature=max_temperature,
        value_unit=value_unit,
        group=group,
        limit=limit,
    )


@mof_twa_tool_logger
@mcp.tool(
    name="summarize_geometry",
    description=(
        "Count pore-geometry profiles whose diameters are out of order. "
        "The physical order is pore-limiting diameter, then largest free path, then largest cavity. "
        "tolerance is the allowed difference in angstroms."
    ),
)
async def summarize_geometry_tool(check: str = "diameter_order", tolerance: float = 0.001, limit: int = 10) -> str:
    return mof_atomic.summarize_geometry(check=check, tolerance=tolerance, limit=limit)


@mof_twa_tool_logger
@mcp.tool(
    name="correlate_adsorption_geometry",
    description=(
        "Spearman rank correlation between pore-geometry fields and one adsorption scenario. "
        "Put pressure and temperature in scenario. "
        "Optional source and geometry method narrow the join. "
        "Omit field to return every pore metric in one call."
    ),
)
async def correlate_adsorption_geometry_tool(
    scenario: str,
    source: str = "",
    method: str = "",
    field: str = "",
) -> str:
    return mof_atomic.correlate_adsorption_geometry(
        scenario=scenario, source=source, method=method, field=field
    )


@mof_twa_tool_logger
@mcp.tool(
    name="query_publications",
    description=(
        "DOIs for a named material from reference claims, synthesis procedures, and isotherms. "
        "A hyphenated name with no exact alias also tries the compact form."
    ),
)
async def query_publications_tool(name: str, limit: int = 10) -> str:
    return mof_atomic.query_publications(name=name, limit=limit)


@mof_twa_tool_logger
@mcp.tool(
    name="summarize_shared_materials",
    description=(
        "Count materials present in two facets, and return a short sample. "
        "Facets are isotherms, chemistry, adsorption, or observations. "
        "Use this for a join, such as NIST isotherms with CoRE chemistry. "
        "Do not retrieve each side separately. "
        "left_source and right_source take source codes; source=core means CoRE 2019 and CoRE 2025."
    ),
)
async def summarize_shared_materials_tool(
    left: str,
    right: str,
    left_source: str = "",
    right_source: str = "",
    limit: int = 10,
) -> str:
    return mof_atomic.summarize_shared_materials(
        left=left,
        right=right,
        left_source=left_source,
        right_source=right_source,
        limit=limit,
    )


@mof_twa_tool_logger
@mcp.tool(
    name="list_competency_workflows",
    description="List the joined MOF competency questions (questions_groups.csv except G10)",
)
async def list_competency_workflows_tool() -> str:
    return list_competency_workflows_text()


@mof_twa_tool_logger
@mcp.tool(
    name="run_competency_online",
    description=(
        "Run a MOF competency workflow online (LIMIT 10). "
        "Returns compact TSV + recording_path for offline replay."
    ),
)
async def run_competency_online_tool(
    workflow_id: str,
    online_limit: int = MCP_ONLINE_LIMIT,
) -> str:
    if online_limit > 20:
        online_limit = MCP_ONLINE_LIMIT
    return run_mof_competency_online(workflow_id, online_limit=online_limit)


@mof_twa_tool_logger
@mcp.tool(
    name="replay_competency_offline",
    description="Replay MOF competency workflow from recording_path at full cache tier.",
)
async def replay_competency_offline_tool(recording_path: str) -> str:
    return replay_mof_competency_offline(recording_path)


if __name__ == "__main__":
    mcp.run(transport="stdio")
