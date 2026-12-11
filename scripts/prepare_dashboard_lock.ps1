$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$DashboardPath = Join-Path $ProjectRoot "apps\dashboard"

if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw "Node.js is not installed. Install an active LTS release (Node.js 26 LTS is used by the dashboard Dockerfile)."
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    throw "npm was not found. Reinstall Node.js with npm included."
}

Push-Location $DashboardPath
try {
    Write-Host "Node: $(node --version)"
    Write-Host "npm:  $(npm --version)"

    if (-not (Test-Path "package-lock.json")) {
        Write-Host "No package-lock.json exists. Generating it from package.json..."
        npm install --package-lock-only --ignore-scripts --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) {
            throw "Could not generate package-lock.json. Check network access to the npm registry."
        }
    }

    if (-not (Test-Path "package-lock.json")) {
        throw "package-lock.json is still missing."
    }

    Write-Host "Installing exactly the locked dependency tree with npm ci..."
    npm ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw "npm ci failed." }

    npm run test
    if ($LASTEXITCODE -ne 0) { throw "Frontend tests failed." }

    npm run build
    if ($LASTEXITCODE -ne 0) { throw "Frontend production build failed." }

    Write-Host "Dashboard lockfile, tests and production build completed successfully." -ForegroundColor Green
    Write-Host "Commit apps/dashboard/package-lock.json to source control."
}
finally {
    Pop-Location
}
