# start-unified.ps1 -- Start unified API + correct RAG + Angular app
# Usage:
#   .\start-unified.ps1 -App darkarchive    (default)
#   .\start-unified.ps1 -App otakuai

param(
  [ValidateSet('darkarchive','otakuai')]
  [string]$App = 'darkarchive'
)

$root = $PSScriptRoot

$cfg = @{
  darkarchive = @{ ragDir = 'foundation-rag'; ragPort = 8001; accentColor = 'DarkRed'; label = 'DARK ARCHIVE'; appConfig = '';                    appSecret = 'void-dark-archive-app-2026';          sessionSecret = 'void-dark-archive-secret-2026' }
  otakuai     = @{ ragDir = 'onepiece-rag';   ragPort = 8000; accentColor = 'Cyan';    label = 'OtakuAI';      appConfig = '--configuration=otakuai'; appSecret = 'otakuai_super_secret_change_me_please'; sessionSecret = 'otakuai_session_secret_change_me' }
}[$App]

$ragDir   = Join-Path $root $cfg.ragDir
$apiDir   = Join-Path $root 'unified-api'
$appDir   = Join-Path $root 'unified-app'
$ragPort  = $cfg.ragPort
$accent   = $cfg.accentColor
$label    = $cfg.label

Write-Host ""
Write-Host "  [$label] -- Unified Stack" -ForegroundColor $accent
Write-Host "  App: $App  RAG port: $ragPort  API port: 3001" -ForegroundColor Gray
Write-Host ""

# 1. RAG (FastAPI / uvicorn)
Write-Host "[1/3] Starting RAG server ($ragDir)..." -ForegroundColor $accent
$ragCmd = "Set-Location '$ragDir'; python -m uvicorn server:app --host 0.0.0.0 --port $ragPort"
$ragProc = Start-Process powershell -ArgumentList '-NoExit', '-Command', $ragCmd -PassThru
Write-Host "      RAG  PID $($ragProc.Id)  -> http://localhost:$ragPort" -ForegroundColor Gray

Start-Sleep -Seconds 5

# 2. Express BFF (unified-api)
Write-Host "[2/3] Starting unified-api (APP_ID=$App)..." -ForegroundColor $accent
$apiSecret  = $cfg.appSecret
$sesSecret  = $cfg.sessionSecret
$apiCmd = "`$env:APP_ID = '$App'; `$env:APP_SECRET = '$apiSecret'; `$env:SESSION_SECRET = '$sesSecret'; Set-Location '$apiDir'; node src/server.js"
$apiProc = Start-Process powershell -ArgumentList '-NoExit', '-Command', $apiCmd -PassThru
Write-Host "      API  PID $($apiProc.Id)  -> http://localhost:3001" -ForegroundColor Gray

Start-Sleep -Seconds 3

# 3. Ionic Angular (unified-app)
Write-Host "[3/3] Starting unified-app ($App configuration)..." -ForegroundColor $accent
$serveArgs = "ionic serve --port 8100"
if ($cfg.appConfig) { $serveArgs += " $($cfg.appConfig)" }
$appCmd = "Set-Location '$appDir'; npx $serveArgs"
$appProc = Start-Process powershell -ArgumentList '-NoExit', '-Command', $appCmd -PassThru
Write-Host "      App  PID $($appProc.Id)  -> http://localhost:8100" -ForegroundColor Gray

Write-Host ""
Write-Host "  [$label] ALL SERVICES STARTED" -ForegroundColor $accent
Write-Host "  RAG  -> http://localhost:$ragPort/health" -ForegroundColor White
Write-Host "  API  -> http://localhost:3001/health" -ForegroundColor White
Write-Host "  App  -> http://localhost:8100" -ForegroundColor White
Write-Host ""
Write-Host "  Each service runs in its own window. Close windows to stop." -ForegroundColor DarkGray
Write-Host ""
