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
    & ".\.venv\Scripts\python.exe" ".\scripts\dev\verify_dev_db.py"
    if ($LASTEXITCODE -ne 0) {
        throw "Dev database connection verification failed."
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
