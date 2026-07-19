# start-unified.ps1 -- Start unified API + RAG + Angular app
# Usage:
#   .\start-unified.ps1 -App darkarchive    (default)
#   .\start-unified.ps1 -App otakuai
#   .\start-unified.ps1 -App both           (run both personas simultaneously)

param(
  [ValidateSet('darkarchive','otakuai','both')]
  [string]$App = 'darkarchive'
)

$root = $PSScriptRoot

$personas = @{
  darkarchive = @{
    ragDir        = 'foundation-rag'
    ragPort       = 8001
    apiPort       = 3001
    appPort       = 8100
    appConfig     = ''
    accentColor   = 'DarkRed'
    label         = 'DARK ARCHIVE'
    appSecret     = 'void-dark-archive-app-2026'
    sessionSecret = 'void-dark-archive-secret-2026'
  }
  otakuai = @{
    ragDir        = 'onepiece-rag'
    ragPort       = 8000
    apiPort       = 3002
    appPort       = 8101
    appConfig     = '--configuration=otakuai'
    accentColor   = 'Cyan'
    label         = 'OtakuAI'
    appSecret     = 'otakuai_super_secret_change_me_please'
    sessionSecret = 'otakuai_session_secret_change_me'
  }
}

function Start-Persona {
  param([string]$Name, [hashtable]$Cfg)

  $ragDir  = Join-Path $root $Cfg.ragDir
  $apiDir  = Join-Path $root 'unified-api'
  $appDir  = Join-Path $root 'unified-app'
  $accent  = $Cfg.accentColor
  $label   = $Cfg.label

  Write-Host ""
  Write-Host "  [$label]" -ForegroundColor $accent
  Write-Host "  RAG :$($Cfg.ragPort)  API :$($Cfg.apiPort)  App :$($Cfg.appPort)" -ForegroundColor Gray

  # RAG
  $ragCmd = "Set-Location '$ragDir'; python -m uvicorn server:app --host 0.0.0.0 --port $($Cfg.ragPort)"
  $ragProc = Start-Process powershell -ArgumentList '-NoExit', '-Command', $ragCmd -PassThru
  Write-Host "  RAG  PID $($ragProc.Id)  -> http://localhost:$($Cfg.ragPort)" -ForegroundColor Gray

  Start-Sleep -Seconds 5

  # API
  $apiCmd = "`$env:APP_ID = '$Name'; `$env:APP_SECRET = '$($Cfg.appSecret)'; `$env:SESSION_SECRET = '$($Cfg.sessionSecret)'; `$env:PORT = '$($Cfg.apiPort)'; Set-Location '$apiDir'; node src/server.js"
  $apiProc = Start-Process powershell -ArgumentList '-NoExit', '-Command', $apiCmd -PassThru
  Write-Host "  API  PID $($apiProc.Id)  -> http://localhost:$($Cfg.apiPort)" -ForegroundColor Gray

  Start-Sleep -Seconds 2

  # Angular
  $serveArgs = "ionic serve --port $($Cfg.appPort)"
  if ($Cfg.appConfig) { $serveArgs += " $($Cfg.appConfig)" }
  $appCmd = "Set-Location '$appDir'; npx $serveArgs"
  $appProc = Start-Process powershell -ArgumentList '-NoExit', '-Command', $appCmd -PassThru
  Write-Host "  App  PID $($appProc.Id)  -> http://localhost:$($Cfg.appPort)" -ForegroundColor Gray
}

# ── Launch ────────────────────────────────────────────────────────────────────

if ($App -eq 'both') {
  Write-Host ""
  Write-Host "  Starting BOTH personas..." -ForegroundColor Yellow

  Start-Persona -Name 'darkarchive' -Cfg $personas.darkarchive
  Start-Persona -Name 'otakuai'     -Cfg $personas.otakuai

  Write-Host ""
  Write-Host "  ALL SERVICES STARTED" -ForegroundColor Yellow
  Write-Host ""
  Write-Host "  DARK ARCHIVE  RAG -> http://localhost:8001/health" -ForegroundColor DarkRed
  Write-Host "  DARK ARCHIVE  API -> http://localhost:3001/health" -ForegroundColor DarkRed
  Write-Host "  DARK ARCHIVE  App -> http://localhost:8100"        -ForegroundColor DarkRed
  Write-Host ""
  Write-Host "  OtakuAI       RAG -> http://localhost:8000/health" -ForegroundColor Cyan
  Write-Host "  OtakuAI       API -> http://localhost:3002/health" -ForegroundColor Cyan
  Write-Host "  OtakuAI       App -> http://localhost:8101"        -ForegroundColor Cyan
  Write-Host ""
} else {
  $cfg = $personas[$App]
  Start-Persona -Name $App -Cfg $cfg

  Write-Host ""
  Write-Host "  [$($cfg.label)] ALL SERVICES STARTED" -ForegroundColor $cfg.accentColor
  Write-Host "  RAG -> http://localhost:$($cfg.ragPort)/health" -ForegroundColor White
  Write-Host "  API -> http://localhost:$($cfg.apiPort)/health" -ForegroundColor White
  Write-Host "  App -> http://localhost:$($cfg.appPort)"        -ForegroundColor White
  Write-Host ""
}

Write-Host "  Each service runs in its own window. Close windows to stop." -ForegroundColor DarkGray
Write-Host ""
