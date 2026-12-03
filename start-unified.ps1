# start-unified.ps1 -- Start unified API + RAG services + Angular dev servers
# Personas are defined in personas.json (add a persona there; no edits needed here).
# Usage:
#   .\start-unified.ps1 -App darkarchive    (default)
#   .\start-unified.ps1 -App otakuai
#   .\start-unified.ps1 -App both           (all personas)

param(
  [string]$App = 'darkarchive'
)

$root        = $PSScriptRoot
$ngrokDomain = 'precisely-nearby-foal.ngrok-free.app'
$apiPort     = 3001

$configJson = Get-Content (Join-Path $root 'personas.json') -Raw | ConvertFrom-Json
$ragService = $configJson.ragService

$personas = @{}
foreach ($p in $configJson.personas) {
  $personas[$p.id] = $p
}

if ($App -ne 'both' -and -not $personas.ContainsKey($App)) {
  Write-Host "Unknown -App '$App'. Valid: $($personas.Keys -join ', '), both" -ForegroundColor Red
  exit 1
}

function Start-Rag {
  $ragDir = Join-Path $root $ragService.dir
  $cmd    = "Set-Location '$ragDir'; python -m uvicorn server:app --host 127.0.0.1 --port $($ragService.port)"
  $proc   = Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd -PassThru
  Write-Host "  RAG  [unified] PID $($proc.Id)  -> http://127.0.0.1:$($ragService.port)  (all personas)" -ForegroundColor Gray
}

function Start-Api {
  $apiDir = Join-Path $root 'unified-api'
  $cmd    = "`$env:PORT='$apiPort'; `$env:RAG_SERVICE_URL='http://127.0.0.1:$($ragService.port)'; `$env:SESSION_SECRET='unified_session_secret_change_me'; Set-Location '$apiDir'; node src/server.js"
  $proc   = Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd -PassThru
  Write-Host "  API  PID $($proc.Id)  -> http://localhost:$apiPort  (all personas)" -ForegroundColor Green
}

function Start-Ngrok {
  $cmd  = "ngrok http --domain=$ngrokDomain $apiPort"
  $proc = Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd -PassThru
  Write-Host "  ngrok PID $($proc.Id)  -> https://$ngrokDomain" -ForegroundColor DarkYellow
}

function Start-Angular($p) {
  $appDir = Join-Path $root 'unified-app'
  $args   = "ionic serve --port $($p.devPort)"
  if ($p.devConfig) { $args += " --configuration=$($p.devConfig)" }
  $cmd    = "Set-Location '$appDir'; npx $args"
  $proc   = Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd -PassThru
  Write-Host "  App  [$($p.id)] PID $($proc.Id)  -> http://localhost:$($p.devPort)" -ForegroundColor Cyan
}

# ── Launch ─────────────────────────────────────────────────────────────────────

Write-Host ""

$targets = if ($App -eq 'both') { @($personas.Values) } else { @($personas[$App]) }

# Unified RAG service (serves all personas on one port)
Start-Rag
Start-Sleep -Seconds 5

# Single unified API (serves all personas on one port)
Start-Api
Start-Sleep -Seconds 2

# ngrok tunnel
Start-Ngrok
Start-Sleep -Seconds 2

# Angular dev server(s)
foreach ($p in $targets) { Start-Angular $p }

Write-Host ""
Write-Host "  Services started" -ForegroundColor Yellow
Write-Host ""
foreach ($p in $personas.Values) {
  Write-Host "  API    http://localhost:$apiPort/$($p.id)/health" -ForegroundColor White
}
foreach ($p in $personas.Values) {
  Write-Host "  ngrok  https://$ngrokDomain/$($p.id)/health  ($($p.name) mobile)" -ForegroundColor DarkYellow
}
Write-Host ""
foreach ($p in $targets) {
  Write-Host "  App [$($p.id)]  http://localhost:$($p.devPort)" -ForegroundColor Cyan
}
Write-Host ""
Write-Host "  Close individual windows to stop each service." -ForegroundColor DarkGray
Write-Host ""
