# Backward-compatible Dev entrypoint. Runtime configuration is centralized in run-api.ps1.
& (Join-Path $PSScriptRoot "run-api.ps1") -Environment dev
exit $LASTEXITCODE
