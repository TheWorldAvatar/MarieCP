"""Local MOF aggregation PostgreSQL client. Prefer this over remote Ontop when enabled."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from mini_marie.cache_paths import load_repo_env, repo_root

POSTGRES_SOURCE = "postgres_mc2696"


def _load_mofs_env() -> None:
    load_repo_env()
    path = repo_root() / "configs" / "mof_postgres.env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        os.environ.setdefault(key.strip(), val.strip())


def postgres_preferred() -> bool:
    _load_mofs_env()
    return os.environ.get("MOFS_PREFER_POSTGRES", "0").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def postgres_skip_tool_cache() -> bool:
    return os.environ.get("MOFS_POSTGRES_SKIP_CACHE", "1").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def postgres_endpoint_label() -> str:
    host = os.environ.get("PGHOST", "127.0.0.1")
    port = os.environ.get("PGPORT", "5433")
    dbname = os.environ.get("PGDATABASE", "mofs_shared")
    return f"postgresql://{host}:{port}/{dbname}"


def resolve_repo_path(raw: str) -> Path:
    """Absolute path, or a path relative to the repository root."""
    path = Path(os.path.expanduser(raw))
    if not path.is_absolute():
        path = repo_root() / path
    return path


def mofs_data_root() -> Path:
    """Bulky MOF files. Default is a sibling of the repo, not a path inside it."""
    _load_mofs_env()
    return resolve_repo_path(os.environ.get("MOFS_DATA_ROOT", "../mofs-local"))


def curated_root() -> Path:
    _load_mofs_env()
    raw = os.environ.get("MOFS_CURATED", "").strip()
    if raw:
        return resolve_repo_path(raw)
    return (
        mofs_data_root()
        / "MOFs_databases"
        / "work_20261029"
        / "extract"
        / "local-stack"
        / "curated"
    )


def competency_runs_dir() -> Path:
    _load_mofs_env()
    raw = os.environ.get("MOFS_COMPETENCY_RUNS", "").strip()
    if raw:
        return resolve_repo_path(raw)
    return mofs_data_root() / "postgres" / "competency_runs"


def psql_executable() -> str:
    explicit = os.environ.get("PSQL", "").strip()
    if explicit:
        return explicit
    found = shutil.which("psql")
    if found:
        return found
    windows = Path(r"C:\Program Files\PostgreSQL\16\bin\psql.exe")
    if windows.is_file():
        return str(windows)
    return "psql"


def tag_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["_data_source"] = POSTGRES_SOURCE
        item["_postgres"] = postgres_endpoint_label()
        out.append(item)
    return out


def _sql_lit(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


class PostgresClient:
    def __init__(self) -> None:
        _load_mofs_env()
        self.psql = psql_executable()
        self.dbname = os.environ.get("PGDATABASE", "mofs_shared")
        self.host = os.environ.get("PGHOST", "127.0.0.1")
        self.port = os.environ.get("PGPORT", "5433")
        self.username = os.environ.get("PGUSER", "postgres")

    def _base_cmd(self) -> List[str]:
        cmd = [
            self.psql,
            "-X",
            "-w",
            "-v",
            "ON_ERROR_STOP=1",
            "--dbname",
            self.dbname,
        ]
        if self.host:
            cmd.extend(["--host", self.host])
        if self.port:
            cmd.extend(["--port", str(self.port)])
        if self.username:
            cmd.extend(["--username", self.username])
        return cmd

    def rows(self, sql: str, *, timeout_s: int = 300) -> List[Dict[str, Any]]:
        wrapped = (
            "BEGIN READ ONLY; SET LOCAL statement_timeout='"
            + str(int(timeout_s * 1000))
            + "ms'; SELECT row_to_json(q) FROM ("
            + sql.rstrip(";\n")
            + ") q; COMMIT;"
        )
        p = subprocess.run(
            self._base_cmd() + ["-Atq", "-f", "-"],
            input=wrapped,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=timeout_s,
        )
        if p.returncode:
            raise RuntimeError((p.stderr or p.stdout or "psql failed")[-6000:])
        return [json.loads(line) for line in p.stdout.splitlines() if line.strip()]

    def scalar(self, sql: str) -> Any:
        p = subprocess.run(
            self._base_cmd() + ["-Atqc", "-c", sql],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        if p.returncode:
            raise RuntimeError((p.stderr or p.stdout or "psql failed")[-4000:])
        return p.stdout.strip()


_client: Optional[PostgresClient] = None


def db() -> PostgresClient:
    global _client
    if _client is None:
        _client = PostgresClient()
    return _client


def name_alias(mof_name: str) -> str:
    return mof_name.strip().lower()


def limit_clause(limit: Optional[int]) -> str:
    if limit is None:
        return ""
    return f" LIMIT {int(limit)}"


def ping() -> bool:
    try:
        return db().rows("SELECT 1 AS ok")[0]["ok"] == 1
    except Exception:
        return False
