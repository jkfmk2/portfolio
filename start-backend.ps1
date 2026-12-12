# Start the backend with an interactively entered SQLCipher password.
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Python environment not found. Install backend dependencies first."
}

$previousKey = $env:PORTFOLIO_DB_KEY
$password = $null
$exitCode = 1

Push-Location (Join-Path $root "backend")
try {
    $password = Read-Host "Database password" -AsSecureString
    if ($password.Length -eq 0) {
        throw "Database password must not be empty."
    }
    $env:PORTFOLIO_DB_KEY = [System.Net.NetworkCredential]::new("", $password).Password
    & $python -m flask --app run.py run --port 5001 --no-reload
    $exitCode = $LASTEXITCODE
}
finally {
    $env:PORTFOLIO_DB_KEY = $previousKey
    if ($null -ne $password) {
        $password.Dispose()
    }
    Pop-Location
}

exit $exitCode
