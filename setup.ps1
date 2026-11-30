<#
  StudyBuddy one-time setup for Windows (PowerShell 5.1+).
  Installs project dependencies and checks Ollama. It does NOT install system software for you -
  it tells you what is missing and how to get it.

    .\setup.ps1              # Pixi-based setup (recommended)
    .\setup.ps1 -NoPixi      # fallback: Python venv + npm (uses the Python/Node already installed)
#>
param([switch]$NoPixi, [string]$Model = "qwen2.5:3b", [string]$VisionModel = "qwen2.5vl:3b", [switch]$SkipVision)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Have($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Step($t) { Write-Host "`n==> $t" -ForegroundColor Cyan }

Step "Checking prerequisites"
if (-not (Have "ollama")) { Write-Warning "Ollama not found. Install it from https://ollama.com/download, then re-run." }

if (-not $NoPixi -and (Have "pixi")) {
    Step "Installing Python + Node dependencies with Pixi"
    pixi install
    pixi run setup
    $run = "pixi run dev"
} else {
    if (-not $NoPixi) { Write-Warning "Pixi not found (install: winget install prefix-dev.pixi). Falling back to venv + npm." }
    if (-not (Have "python")) { throw "Python 3.12+ is required." }
    if (-not (Have "npm")) { throw "Node.js 20+ is required." }
    Step "Creating .venv and installing backend"
    python -m venv .venv
    & .\.venv\Scripts\python.exe -m pip install -q -e "backend[dev]"
    Step "Installing frontend packages (npm ci)"
    Push-Location frontend; npm ci; Pop-Location
    $run = ".\.venv\Scripts\python.exe scripts\dev.py"
}

if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host "Created .env from .env.example" }

if (Have "ollama") {
    Step "Checking Ollama model '$Model'"
    $have = $false
    try { $have = (Invoke-RestMethod http://127.0.0.1:11434/api/tags).models.name -contains $Model } catch { Write-Warning "Ollama isn't running - start the Ollama app." }
    if (-not $have) { Write-Host "Pulling $Model (about 2 GB, one time)..."; ollama pull $Model }
    if (-not $SkipVision) {
        $haveV = $false
        try { $haveV = (Invoke-RestMethod http://127.0.0.1:11434/api/tags).models.name -contains $VisionModel } catch {}
        if (-not $haveV) { Write-Host "Pulling vision model $VisionModel for images and video (about 3 GB, one time; use -SkipVision to skip)..."; ollama pull $VisionModel }
    }
}

Write-Host "`nAll set. Start StudyBuddy with:  $run" -ForegroundColor Green
Write-Host "Then open http://localhost:5173"
