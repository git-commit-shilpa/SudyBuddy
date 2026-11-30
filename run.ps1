<#
  Start StudyBuddy (API + web UI). Uses Pixi if available, otherwise the local .venv created by setup.ps1.
#>
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (Get-Command pixi -ErrorAction SilentlyContinue) { pixi run dev }
elseif (Test-Path .\.venv\Scripts\python.exe) { & .\.venv\Scripts\python.exe scripts\dev.py }
else { Write-Error "Not set up yet. Run .\setup.ps1 first." }
