"""Route competency MCP calls to mc2696 PostgreSQL when MOFS_PREFER_POSTGRES=1."""
from __future__ import annotations

import inspect
from typing import Any, Callable, Dict

from mini_marie.mop_mof.mof import mof_competency_operations as co
from mini_marie.mop_mof.mof import mof_competency_postgres as pg
from mini_marie.mop_mof.mof.mc2696_competency import answer_mc2696_question
from mini_marie.mop_mof.mof.mof_postgres import ping, postgres_preferred

PG_TOOLS: Dict[str, Callable[..., Any]] = {
    "get_pld_stats_by_mof_name": pg.get_pld_stats_by_mof_name,
    "get_mofs_by_metal": pg.get_mofs_by_metal,
    "get_synthesis_by_mof_name": pg.get_synthesis_by_mof_name,
    "get_mof_identity_by_name": pg.get_mof_identity_by_name,
    "get_linkers_by_mof_name": pg.get_linkers_by_mof_name,
    "get_publications_by_mof_name": pg.get_publications_by_mof_name,
    "get_mofs_with_same_topology_as": pg.get_mofs_with_same_topology_as,
    "count_hypothetical_same_topology_as": pg.count_hypothetical_same_topology_as,
    "count_experimental_by_topology": pg.count_experimental_by_topology,
    "get_pore_metrics_by_mof_name": pg.get_pore_metrics_by_mof_name,
    "get_asa_by_mof_name": pg.get_asa_by_mof_name,
    "get_mofs_by_gsa_min": pg.get_mofs_by_gsa_min,
    "get_mofs_by_lcd_max": pg.get_mofs_by_lcd_max,
    "get_top_synthesis_solvents": pg.get_top_synthesis_solvents,
    "get_mofs_by_metal_and_linker": pg.get_mofs_by_metal_and_linker,
    "get_mofs_by_topology_all_sources": pg.get_mofs_by_topology_all_sources,
    "get_refcodes_by_mof_name": pg.get_refcodes_by_mof_name,
    "get_water_stable_mofs": pg.get_water_stable_mofs,
    "get_thermal_stable_mofs": pg.get_thermal_stable_mofs,
    "get_aqueous_low_temp_syntheses": pg.get_aqueous_low_temp_syntheses,
    "get_high_binary_gas_uptake_mofs": pg.get_high_binary_gas_uptake_mofs,
    "get_nist_exp_adsorption_rows": pg.get_nist_exp_adsorption_rows,
    "get_core_name_chemistry_rows": pg.get_core_name_chemistry_rows,
    "get_tobassco_func_groups_by_mofid": pg.get_tobassco_func_groups_by_mofid,
    "answer_mc2696_question": answer_mc2696_question,
}

_applied = False


def _wrap(sparql_fn: Callable[..., Any], pg_fn: Callable[..., Any]) -> Callable[..., Any]:
    sig = inspect.signature(sparql_fn)

    def wrapped(*args: Any, **kwargs: Any) -> Any:
        if postgres_preferred():
            if not ping():
                raise RuntimeError(
                    "MOFS_PREFER_POSTGRES is set but PostgreSQL is unreachable. "
                    "Start the local cluster with scripts/start_mofs_postgres.ps1"
                )
            bound = sig.bind_partial(*args, **kwargs)
            bound.apply_defaults()
            return pg_fn(*bound.args, **bound.kwargs)
        return sparql_fn(*args, **kwargs)

    wrapped.__name__ = sparql_fn.__name__
    wrapped.__doc__ = sparql_fn.__doc__
    return wrapped


def apply_postgres_overrides() -> None:
    global _applied
    if _applied:
        return
    for name, pg_fn in PG_TOOLS.items():
        sparql_fn = getattr(co, name, None)
        if sparql_fn is None:
            setattr(co, name, pg_fn)
            continue
        setattr(co, name, _wrap(sparql_fn, pg_fn))
    _applied = True
