################################################################################
# One Piece AI - start all services + ngrok tunnel
#
# Usage:  .\start-all.ps1
#
# Starts:
#   1. FastAPI  (RAG + agent)  - port 8000
#   2. Express  (BFF)          - port 3000
#   3. ngrok                   - fixed domain: precisely-nearby-foal.ngrok-free.app
################################################################################

$ROOT      = "L:\LLM"
$RAG_DIR   = "$ROOT\onepiece-rag"
$API_DIR   = "$ROOT\onepiece-api"
$NGROK_CFG = "$ROOT\ngrok.yml"

# Kill old processes on ports 8000 / 3000
Write-Host "`n[*] Stopping any existing processes on ports 8000 / 3000 ..." -ForegroundColor Cyan
foreach ($port in @(8000, 3000)) {
    $pids = (netstat -ano | Select-String ":$port " | Where-Object { $_ -match "LISTENING" } |
             ForEach-Object { ($_ -split '\s+')[-1] }) | Select-Object -Unique
    foreach ($p in $pids) {
        if ($p -match '^\d+$') { Stop-Process -Id $p -Force -ErrorAction SilentlyContinue }
    }
}
Stop-Process -Name "ngrok" -Force -ErrorAction SilentlyContinue

# FastAPI
Write-Host "[*] Starting FastAPI on :8000 ..." -ForegroundColor Cyan
$env:JAVA_HOME = "L:\Program Files\Android Studio\jbr"
Start-Process -FilePath "python" `
    -ArgumentList "-m uvicorn server:app --host 0.0.0.0 --port 8000" `
    -WorkingDirectory $RAG_DIR `
    -WindowStyle Normal

Start-Sleep -Seconds 4

# Express
Write-Host "[*] Starting Express on :3000 ..." -ForegroundColor Cyan
Start-Process -FilePath "cmd.exe" `
    -ArgumentList "/k cd /d `"$API_DIR`" && npm start" `
    -WindowStyle Normal

Start-Sleep -Seconds 3

# ngrok
Write-Host "[*] Starting ngrok ..." -ForegroundColor Cyan
Start-Process -FilePath "ngrok" `
    -ArgumentList "start onepiece --config `"$NGROK_CFG`"" `
    -WindowStyle Normal

Start-Sleep -Seconds 3

# Result
Write-Host ""
Write-Host "==========================================================" -ForegroundColor Green
Write-Host "  Tunnel: https://precisely-nearby-foal.ngrok-free.app" -ForegroundColor Green
Write-Host "  (fixed domain - no rebuild needed on restart)" -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
Write-Host ""
