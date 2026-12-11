[CmdletBinding()]
param(
    [string]$OutputDirectory = "backups"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$DestinationDirectory = Join-Path $ProjectRoot $OutputDirectory
$Stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMdd-HHmmssZ")
$ContainerDump = "/tmp/phase6-workspace-$Stamp.dump"
$DestinationFile = Join-Path $DestinationDirectory "phase6-workspace-$Stamp.dump"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker CLI was not found. Start Docker Desktop and retry."
}

New-Item -ItemType Directory -Force -Path $DestinationDirectory | Out-Null
Push-Location $ProjectRoot
try {
    Write-Host "Creating a PostgreSQL custom-format backup..." -ForegroundColor Cyan
    # Keep the SQL command literal in PowerShell; the container shell expands its own env vars.
    # Pass the temporary filename as a positional argument to avoid shell interpolation.
    docker compose exec -T postgres sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB" -f "$1"' sh $ContainerDump
    if ($LASTEXITCODE -ne 0) { throw "pg_dump failed. Check that the postgres service is running and healthy." }

    # docker compose cp transfers the file as bytes; do not route dump data through PowerShell stdout/redirection.
    docker compose cp "postgres:$ContainerDump" $DestinationFile
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $DestinationFile) -or (Get-Item $DestinationFile).Length -eq 0) {
        throw "Could not copy the database backup to $DestinationFile"
    }

    Write-Host "Database backup created: $DestinationFile" -ForegroundColor Green
    Write-Host "Keep this backup outside public web roots and protect it as confidential company data."
}
finally {
    docker compose exec -T postgres rm -f $ContainerDump 2>$null | Out-Null
    Pop-Location
}
