# start-unified.ps1 -- Start unified API + RAG services + Angular dev servers
# Usage:
#   .\start-unified.ps1 -App darkarchive    (default)
#   .\start-unified.ps1 -App otakuai
#   .\start-unified.ps1 -App both

param(
  [ValidateSet('darkarchive','otakuai','both')]
  [string]$App = 'darkarchive'
)

$root        = $PSScriptRoot
$ngrokDomain = 'precisely-nearby-foal.ngrok-free.app'
$apiPort     = 3001

$rags = @{
  darkarchive = @{ dir = 'foundation-rag'; port = 8001 }
  otakuai     = @{ dir = 'onepiece-rag';   port = 8000 }
}

$appServe = @{
  darkarchive = @{ port = 8100; config = '' }
  otakuai     = @{ port = 8101; config = '--configuration=otakuai' }
}

function Start-Rag([string]$Name) {
  $cfg    = $rags[$Name]
  $ragDir = Join-Path $root $cfg.dir
  $cmd    = "Set-Location '$ragDir'; python -m uvicorn server:app --host 0.0.0.0 --port $($cfg.port)"
  $proc   = Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd -PassThru
  Write-Host "  RAG  [$Name] PID $($proc.Id)  -> http://localhost:$($cfg.port)" -ForegroundColor Gray
}

function Start-Api {
  $apiDir = Join-Path $root 'unified-api'
  $cmd    = "`$env:PORT='$apiPort'; `$env:SESSION_SECRET='unified_session_secret_change_me'; Set-Location '$apiDir'; node src/server.js"
  $proc   = Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd -PassThru
  Write-Host "  API  PID $($proc.Id)  -> http://localhost:$apiPort  (both personas)" -ForegroundColor Green
}

function Start-Ngrok {
  $cmd  = "ngrok http --domain=$ngrokDomain $apiPort"
  $proc = Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd -PassThru
  Write-Host "  ngrok PID $($proc.Id)  -> https://$ngrokDomain" -ForegroundColor DarkYellow
}

function Start-Angular([string]$Name) {
  $cfg    = $appServe[$Name]
  $appDir = Join-Path $root 'unified-app'
  $args   = "ionic serve --port $($cfg.port)"
  if ($cfg.config) { $args += " $($cfg.config)" }
  $cmd    = "Set-Location '$appDir'; npx $args"
  $proc   = Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd -PassThru
  Write-Host "  App  [$Name] PID $($proc.Id)  -> http://localhost:$($cfg.port)" -ForegroundColor Cyan
}

# ── Launch ─────────────────────────────────────────────────────────────────────

Write-Host ""

$targets = if ($App -eq 'both') { @('darkarchive', 'otakuai') } else { @($App) }

# RAG services
foreach ($name in $targets) { Start-Rag $name }
Start-Sleep -Seconds 5

# Single unified API (serves all personas on one port)
Start-Api
Start-Sleep -Seconds 2

# ngrok tunnel
Start-Ngrok
Start-Sleep -Seconds 2

# Angular dev server(s)
foreach ($name in $targets) { Start-Angular $name }

Write-Host ""
Write-Host "  Services started" -ForegroundColor Yellow
Write-Host ""
Write-Host "  API  http://localhost:$apiPort/otakuai/health"                          -ForegroundColor White
Write-Host "  API  http://localhost:$apiPort/darkarchive/health"                      -ForegroundColor White
Write-Host "  ngrok  https://$ngrokDomain/otakuai/health     (OtakuAI mobile)"       -ForegroundColor DarkYellow
Write-Host "  ngrok  https://$ngrokDomain/darkarchive/health (Dark Archive mobile)"   -ForegroundColor DarkYellow
Write-Host ""
foreach ($name in $targets) {
  Write-Host "  App [$name]  http://localhost:$($appServe[$name].port)" -ForegroundColor Cyan
}
Write-Host ""
Write-Host "  Close individual windows to stop each service." -ForegroundColor DarkGray
Write-Host ""
