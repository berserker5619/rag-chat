$host.UI.RawUI.WindowTitle = "One Piece AI Startup"

Write-Host ""
Write-Host "================================================" -ForegroundColor Yellow
Write-Host "  One Piece AI - Starting All Services" -ForegroundColor Yellow
Write-Host "================================================" -ForegroundColor Yellow
Write-Host ""

# 1. Check Ollama
Write-Host "[1/4] Checking Ollama..." -ForegroundColor Cyan
try {
    Invoke-WebRequest -Uri "http://localhost:11434" -TimeoutSec 2 -ErrorAction Stop | Out-Null
    Write-Host "      Ollama already running" -ForegroundColor Green
} catch {
    Write-Host "      Starting Ollama..." -ForegroundColor Yellow
    $ollamaPath = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
    if (Test-Path $ollamaPath) {
        Start-Process $ollamaPath
        Start-Sleep -Seconds 3
        Write-Host "      Ollama started" -ForegroundColor Green
    } else {
        Write-Host "      Ollama not found - please start manually" -ForegroundColor Red
    }
}

Write-Host ""

# 2. FastAPI
Write-Host "[2/4] Starting FastAPI RAG Server..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd L:\LLM\onepiece-rag; python -m uvicorn server:app --host 0.0.0.0 --port 8000 --reload"
Start-Sleep -Seconds 5
Write-Host "      FastAPI started on port 8000" -ForegroundColor Green

Write-Host ""

# 3. Express
Write-Host "[3/4] Starting Express API..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd L:\LLM\onepiece-api; npm run dev"
Start-Sleep -Seconds 3
Write-Host "      Express started on port 3000" -ForegroundColor Green

Write-Host ""

# 4. Ngrok
Write-Host "[4/4] Starting Ngrok Tunnel..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "ngrok start onepiece --config L:\LLM\ngrok.yml"
Start-Sleep -Seconds 3
Write-Host "      Ngrok tunnel started" -ForegroundColor Green

Write-Host ""
Write-Host "================================================" -ForegroundColor Yellow
Write-Host "  All services started!" -ForegroundColor Green
Write-Host ""
Write-Host "  FastAPI : http://localhost:8000/health" -ForegroundColor White
Write-Host "  Express : http://localhost:3000/health" -ForegroundColor White
Write-Host "  Ngrok   : https://precisely-nearby-foal.ngrok-free.app" -ForegroundColor White
Write-Host "================================================" -ForegroundColor Yellow
Write-Host ""

Start-Sleep -Seconds 2
Start-Process "http://localhost:8000/health"
Start-Sleep -Seconds 1
Start-Process "http://localhost:3000/health"

Write-Host ""
Write-Host "Done! Your One Piece AI is ready." -ForegroundColor Green
Write-Host ""
Read-Host "Press Enter to close"