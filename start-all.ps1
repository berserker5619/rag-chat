################################################################################
# One Piece AI — start all services + Cloudflare tunnel
#
# Usage:  .\start-all.ps1
#
# Starts:
#   1. FastAPI  (RAG + agent)   — port 8000
#   2. Express  (BFF)           — port 3000
#   3. Cloudflare quick tunnel  — exposes :3000 to the internet
#
# The tunnel URL is printed at the end. Share it or update environment.prod.ts
# and rebuild the APK if the URL changed since the last build.
################################################################################

$JAVA_HOME_PATH = "L:\Program Files\Android Studio\jbr"

# ── Paths ─────────────────────────────────────────────────────────────────────
$ROOT      = "L:\LLM"
$RAG_DIR   = "$ROOT\onepiece-rag"
$API_DIR   = "$ROOT\onepiece-api"
$CF_EXE    = "C:\Program Files (x86)\cloudflared\cloudflared.exe"
$CF_LOG    = "$env:TEMP\cf_tunnel.log"

# ── Kill old processes on the ports ───────────────────────────────────────────
Write-Host "`n[*] Stopping any existing processes on ports 8000 / 3000 ..." -ForegroundColor Cyan
foreach ($port in @(8000, 3000)) {
    $pids = (netstat -ano | Select-String ":$port " | Where-Object { $_ -match "LISTENING" } |
             ForEach-Object { ($_ -split '\s+')[-1] }) | Select-Object -Unique
    foreach ($p in $pids) {
        if ($p -match '^\d+$') { Stop-Process -Id $p -Force -ErrorAction SilentlyContinue }
    }
}

# ── Kill old cloudflared ───────────────────────────────────────────────────────
Stop-Process -Name "cloudflared" -Force -ErrorAction SilentlyContinue
Remove-Item $CF_LOG -ErrorAction SilentlyContinue

# ── FastAPI ───────────────────────────────────────────────────────────────────
Write-Host "[*] Starting FastAPI on :8000 ..." -ForegroundColor Cyan
Start-Process -FilePath "cmd.exe" `
    -ArgumentList "/c cd /d `"$RAG_DIR`" && python server.py" `
    -WindowStyle Normal

Start-Sleep -Seconds 4

# ── Express ───────────────────────────────────────────────────────────────────
Write-Host "[*] Starting Express on :3000 ..." -ForegroundColor Cyan
Start-Process -FilePath "cmd.exe" `
    -ArgumentList "/c cd /d `"$API_DIR`" && npm start" `
    -WindowStyle Normal

Start-Sleep -Seconds 3

# ── Cloudflare Tunnel ─────────────────────────────────────────────────────────
Write-Host "[*] Starting Cloudflare tunnel ..." -ForegroundColor Cyan
Start-Process -FilePath $CF_EXE `
    -ArgumentList "tunnel --url http://localhost:3000 --no-autoupdate" `
    -RedirectStandardError $CF_LOG `
    -WindowStyle Hidden

# Wait for tunnel URL to appear in log
Write-Host "[*] Waiting for tunnel URL..." -ForegroundColor Cyan
$tunnelUrl = $null
$attempts  = 0
while (-not $tunnelUrl -and $attempts -lt 20) {
    Start-Sleep -Seconds 2
    $attempts++
    if (Test-Path $CF_LOG) {
        $match = Select-String -Path $CF_LOG -Pattern "https://[a-z0-9\-]+\.trycloudflare\.com" | Select-Object -First 1
        if ($match) {
            $tunnelUrl = ($match.Line | Select-String -Pattern "https://[a-z0-9\-]+\.trycloudflare\.com").Matches[0].Value
        }
    }
}

# ── Result ────────────────────────────────────────────────────────────────────
Write-Host ""
if ($tunnelUrl) {
    Write-Host "╔══════════════════════════════════════════════════════════╗" -ForegroundColor Green
    Write-Host "║  Tunnel live: $tunnelUrl" -ForegroundColor Green
    Write-Host "╚══════════════════════════════════════════════════════════╝" -ForegroundColor Green
    Write-Host ""
    Write-Host "  APK built with: nylon-caps-network-ericsson.trycloudflare.com" -ForegroundColor Yellow
    if ($tunnelUrl -notmatch "nylon-caps-network-ericsson") {
        Write-Host ""
        Write-Host "  [!] URL CHANGED — rebuild the APK:" -ForegroundColor Red
        Write-Host "      1. Update onepiece-app\src\environments\environment.prod.ts" -ForegroundColor Red
        Write-Host "         apiUrl: '$tunnelUrl'" -ForegroundColor Red
        Write-Host "      2. Run: npm run build -- --configuration production" -ForegroundColor Red
        Write-Host "      3. Run: npx cap sync android" -ForegroundColor Red
        Write-Host "      4. Run: .\build-apk.ps1" -ForegroundColor Red
    }
} else {
    Write-Host "[!] Could not determine tunnel URL. Check: $CF_LOG" -ForegroundColor Red
}
Write-Host ""
