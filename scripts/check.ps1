# Runs every code check. The three groups are independent, so they run at the same time.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\check.ps1

$root = Split-Path $PSScriptRoot -Parent

$groups = @{
    Backend = {
        param($root)
        Set-Location "$root\backend"
        $python = '.venv\Scripts\python.exe'
        & $python -m ruff format --check . ..\scripts; if ($LASTEXITCODE) { throw 'Formatting check failed' }
        & $python -m ruff check . ..\scripts; if ($LASTEXITCODE) { throw 'Lint failed' }
        & $python -m mypy app tests; if ($LASTEXITCODE) { throw 'Type check failed' }
        # Two processes: more would need a lot of memory next to the frontend build.
        & $python -m pytest -q -n 2; if ($LASTEXITCODE) { throw 'Tests failed' }
    }
    Frontend = {
        param($root)
        Set-Location "$root\frontend"
        npm.cmd run format:check; if ($LASTEXITCODE) { throw 'Formatting check failed' }
        npm.cmd run lint; if ($LASTEXITCODE) { throw 'Lint failed' }
        npm.cmd test -- --watch=false; if ($LASTEXITCODE) { throw 'Tests failed' }
        npm.cmd run build; if ($LASTEXITCODE) { throw 'Build failed' }
    }
    Compose = {
        param($root)
        # .env.example has no passwords, so provide throwaway values for validation.
        $env:POSTGRES_PASSWORD = 'validation-only'
        $env:NEO4J_PASSWORD = 'validation-only'
        $env:GRAFANA_PASSWORD = 'validation-only'
        foreach ($file in 'docker-compose.yml', 'docker-compose.observability.yml') {
            docker compose --env-file "$root\.env.example" -f "$root\infrastructure\docker\$file" config --quiet
            if ($LASTEXITCODE) { throw "$file is invalid" }
        }
        # Compose insists on the file .env.production, so a temporary folder gets the example.
        $folder = Join-Path ([IO.Path]::GetTempPath()) "plantops-check-$PID"
        New-Item -ItemType Directory "$folder\infrastructure\docker" | Out-Null
        try {
            Copy-Item "$root\.env.production.example" "$folder\.env.production"
            Copy-Item "$root\infrastructure\docker\*.yml" "$folder\infrastructure\docker"
            docker compose --env-file "$folder\.env.production" -f "$folder\infrastructure\docker\docker-compose.production.yml" config --quiet
            if ($LASTEXITCODE) { throw 'docker-compose.production.yml is invalid' }
        } finally {
            Remove-Item -Recurse -Force $folder
        }
    }
}

$jobs = foreach ($name in $groups.Keys) {
    Start-Job -Name $name -ScriptBlock $groups[$name] -ArgumentList $root
}

$failed = @()
foreach ($job in $jobs) {
    Wait-Job $job | Out-Null
    Write-Host "`n=== $($job.Name) ==="
    # Tools print normal progress to stderr, so only the job state decides success.
    Receive-Job $job -ErrorAction Continue 2>&1 | ForEach-Object { Write-Host $_ }
    if ($job.State -eq 'Failed') { $failed += $job.Name }
    Remove-Job $job
}

if ($failed) {
    Write-Host "`nFailed: $($failed -join ', ')" -ForegroundColor Red
    exit 1
}
Write-Host "`nAll checks passed." -ForegroundColor Green
