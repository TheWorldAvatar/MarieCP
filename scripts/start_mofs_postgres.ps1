# Start the local MOF PostgreSQL cluster.
# Reads configs/mof_postgres.env. Relative paths are from the repository root.
$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $Repo "configs\mof_postgres.env"
if (-not (Test-Path $EnvFile)) {
    Write-Error "Missing $EnvFile. Copy configs/mof_postgres.env.example and edit it."
}

Get-Content $EnvFile | ForEach-Object {
    $line = $_.Trim()
    if (-not $line -or $line.StartsWith("#") -or -not $line.Contains("=")) { return }
    $key, $val = $line.Split("=", 2)
    Set-Item -Path "Env:$($key.Trim())" -Value $val.Trim()
}

function Resolve-RepoPath([string]$Raw) {
    if ([System.IO.Path]::IsPathRooted($Raw)) { return $Raw }
    return [System.IO.Path]::GetFullPath((Join-Path $Repo $Raw))
}

$Data = Resolve-RepoPath $(if ($env:PGDATA) { $env:PGDATA } else { "../mofs-local/postgres/mofs_pgdata" })
$LogDir = Join-Path (Split-Path $Data -Parent) "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Log = Join-Path $LogDir "server.log"

$PgBin = $env:PGBIN
if (-not $PgBin) {
    $cmd = Get-Command pg_ctl -ErrorAction SilentlyContinue
    if ($cmd) { $PgBin = Split-Path $cmd.Source -Parent }
}
if (-not $PgBin) {
    $candidate = "C:\Program Files\PostgreSQL\16\bin"
    if (Test-Path (Join-Path $candidate "pg_ctl.exe")) { $PgBin = $candidate }
}
if (-not $PgBin) { Write-Error "pg_ctl not found. Set PGBIN to the PostgreSQL bin directory." }

& (Join-Path $PgBin "pg_ctl.exe") -D $Data -l $Log start
Write-Host "MOF PostgreSQL PGDATA=$Data port=$($env:PGPORT)"
