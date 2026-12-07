$ErrorActionPreference = "Stop"
$previousSettingsFile = $env:APP_SETTINGS_FILE

Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath ".env.dev" -PathType Leaf)) {
        throw "Missing backend/.env.dev. Copy .env.dev.example and fill local Dev secrets first."
    }
    if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe" -PathType Leaf)) {
        throw "Missing backend virtual environment at .venv\Scripts\python.exe."
    }

    $env:APP_SETTINGS_FILE = ".env.dev"
    & ".\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
    if ($LASTEXITCODE -ne 0) {
        throw "Dev API exited with code $LASTEXITCODE."
    }
}
finally {
    if ($null -eq $previousSettingsFile) {
        Remove-Item Env:APP_SETTINGS_FILE -ErrorAction SilentlyContinue
    }
    else {
        $env:APP_SETTINGS_FILE = $previousSettingsFile
    }
    Pop-Location
}
