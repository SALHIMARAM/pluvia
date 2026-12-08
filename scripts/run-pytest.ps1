$repositoryRoot = Split-Path -Parent $PSScriptRoot
$services = @('api', 'ingestion', 'risk', 'alerts', 'forecast')

foreach ($service in $services) {
    $serviceRoot = Join-Path (Join-Path $repositoryRoot 'services') $service
    $python = Join-Path $serviceRoot 'venv\Scripts\python.exe'

    if (-not (Test-Path -LiteralPath $python)) {
        Write-Error "Missing services\$service\venv. Create the environment and install its requirements.txt."
        exit 1
    }

    Write-Host "`n=== pytest: $service ==="
    $pytestExitCode = 1
    Push-Location $serviceRoot
    try {
        & $python -m pytest -q
        $pytestExitCode = $LASTEXITCODE
    }
    finally {
        Pop-Location
    }

    if ($pytestExitCode -ne 0) {
        exit $pytestExitCode
    }
}

exit 0
