# Backward-compatible Dev entrypoint. Runtime configuration is centralized in run-worker.ps1.
& (Join-Path $PSScriptRoot "run-worker.ps1") -Environment dev
exit $LASTEXITCODE
