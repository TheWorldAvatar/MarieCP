# MOP/MOF — metal-organic frameworks & polyhedra

**mop_mof** covers MOF corpus queries and local MOP synthesis TWAs. These are separate from Zaha (buildings) and Marie (chemistry Blazegraph).

| Package | MCP server | Data |
|---------|------------|------|
| `mof/` | `mof-twa` | Local MOF aggregation Postgres when `MOFS_PREFER_POSTGRES=1`, otherwise remote OntoMOFs SPARQL |
| `mops/` | `twa-mops` | Local merged TTL (`evaluation/data/merged_tll`) |

Also includes `marie_agent.py` (LLM agent for MOP synthesis) and `webapp/` (Flask UI).

## Quick start

```bash
python -m mini_marie.mop_mof.mof.main
python -m mini_marie.mop_mof.mops.main
python -m mini_marie.mop_mof.mof.run_competency_probe --workflow CQ06_TOPOLOGY_ZIF8
```

Config: `configs/mof_twa.json`, `configs/marie_twa.json`

## Local MOF PostgreSQL

Release `20261029-context-v1` (database `mofs_shared`, port `5433`). Bulky files stay outside the git checkout. Paths below are relative to the repository root.

```text
../mofs-local/
  postgres/mofs_pgdata/          # PGDATA. Do not put this inside a file-sync folder.
  postgres/competency_runs/
  postgres/mini_marie_data/
  MOFs_databases/
    MOFs_aggregation_20261029/MOFs_20261029.dump
    work_20261029/extract/local-stack/curated/
    work_20261029/extract/local-stack/gold/
    work_20261029/extract/mofs_workflow/
```

1. Install PostgreSQL 16 and put `psql` and `pg_ctl` on `PATH`, or set `PSQL` and `PGBIN`.
2. Copy the examples and keep the copies local:

```bash
cp configs/mof_postgres.env.example configs/mof_postgres.env
cp configs/demo_mofs_postgres.env.example configs/demo_mofs_postgres.env
```

3. Create a cluster whose data directory is `../mofs-local/postgres/mofs_pgdata`, listening on `127.0.0.1:5433` with trust authentication for local connections. Create the database:

```bash
createdb -h 127.0.0.1 -p 5433 -U postgres mofs_shared
pg_restore -h 127.0.0.1 -p 5433 -U postgres -d mofs_shared --no-owner \
  ../mofs-local/MOFs_databases/MOFs_aggregation_20261029/MOFs_20261029.dump
```

4. If `mofs_qa` is missing after the restore, install the query interface from the extract (it expects the cleaned release, the recovery supplement, and the context repair to already be in the database):

```bash
python ../mofs-local/MOFs_databases/work_20261029/extract/local-stack/curated/install.py
```

5. Start and stop the cluster from the repo:

```powershell
./scripts/start_mofs_postgres.ps1
./scripts/stop_mofs_postgres.ps1
```

6. Check row counts and the curated files:

```bash
python -m mini_marie.mop_mof.mof.verify_postgres_competency_data
```

API keys stay in the repo-root `.env`, which is not committed. Set `DEMO_CONFIG=demo_mofs_postgres` to load `configs/demo_mofs_postgres.env`.
