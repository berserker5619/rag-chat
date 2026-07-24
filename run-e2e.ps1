################################################################################
# run-e2e.ps1 -- Build both APKs, install on Pixel_9_Pro, run E2E tests
#
# Usage:
#   .\run-e2e.ps1                  # full build + install + test
#   .\run-e2e.ps1 -SkipBuild       # skip Angular/Gradle builds (use existing APKs)
#   .\run-e2e.ps1 -OtakuAIOnly     # build+install only OtakuAI (skip Dark Archive)
#   .\run-e2e.ps1 -SkipInstall     # skip adb install (emulator already has both apps)
################################################################################

param(
  [switch]$SkipBuild,
  [switch]$OtakuAIOnly,
  [switch]$SkipInstall
)

$ErrorActionPreference = 'Stop'

# --- Paths ---
$env:JAVA_HOME        = "L:\Program Files\Android Studio\jbr"
$env:ANDROID_HOME     = "C:\Users\admin\AppData\Local\Android\Sdk"
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME
$env:PATH             = "$env:JAVA_HOME\bin;$env:ANDROID_HOME\platform-tools;$env:ANDROID_HOME\emulator;$env:PATH"

$ROOT            = $PSScriptRoot
$APP_DIR         = "$ROOT\unified-app"
$ANDROID_DIR     = "$APP_DIR\android"
$GRADLE          = "$ANDROID_DIR\gradlew.bat"
$DEBUG_APK       = "$ANDROID_DIR\app\build\outputs\apk\debug\app-debug.apk"
$ADB             = "$env:ANDROID_HOME\platform-tools\adb.exe"
$EMULATOR_EXE    = "$env:ANDROID_HOME\emulator\emulator.exe"
$BUILD_GRADLE    = "$ANDROID_DIR\app\build.gradle"
$OTAKUAI_APK     = "$ROOT\otakuai-debug.apk"
$DARKARCHIVE_APK = "$ROOT\darkarchive-debug.apk"

function Write-Step([string]$label) {
  Write-Host ""
  Write-Host "  -- $label" -ForegroundColor Cyan
}

function Assert-OK([string]$label) {
  if ($LASTEXITCODE -ne 0) {
    Write-Host "  FAILED: $label (exit $LASTEXITCODE)" -ForegroundColor Red
    exit $LASTEXITCODE
  }
}

# --- 0. Install unified-e2e node_modules if missing --------------------------
$e2eDir = "$ROOT\unified-e2e"
if (-not (Test-Path "$e2eDir\node_modules\.bin\wdio")) {
  Write-Step "Installing unified-e2e dependencies"
  Push-Location $e2eDir
  npm install --legacy-peer-deps
  Assert-OK "npm install (unified-e2e)"
  Pop-Location
}

# --- 1. Build OtakuAI debug APK ----------------------------------------------
if (-not $SkipBuild) {

  Write-Step "Angular build (configuration=otakuai)"
  Push-Location $APP_DIR
  npm run build -- --configuration=otakuai
  Assert-OK "Angular build otakuai"

  Write-Step "Capacitor sync (OtakuAI)"
  npx cap sync android
  Assert-OK "cap sync otakuai"
  Pop-Location

  Write-Step "Gradle assembleDebug (OtakuAI)"
  Push-Location $ANDROID_DIR
  & $GRADLE assembleDebug
  Assert-OK "Gradle assembleDebug otakuai"
  Pop-Location

  Copy-Item $DEBUG_APK $OTAKUAI_APK -Force
  $mb = [math]::Round((Get-Item $OTAKUAI_APK).Length / 1MB, 1)
  Write-Host "  OtakuAI APK ready: $OTAKUAI_APK  ($mb MB)" -ForegroundColor Green

  # --- 2. Build Dark Archive debug APK ---------------------------------------
  if (-not $OtakuAIOnly) {

    Write-Step "Angular build (default = Dark Archive)"
    Push-Location $APP_DIR
    npm run build
    Assert-OK "Angular build darkarchive"

    Write-Step "Capacitor sync (Dark Archive)"
    npx cap sync android
    Assert-OK "cap sync darkarchive"
    Pop-Location

    # Patch applicationId so both apps can co-exist on the device
    $original = Get-Content $BUILD_GRADLE -Raw
    $patched  = $original -replace 'applicationId "com\.otakuai\.app"', 'applicationId "com.darkarchive.app"'
    Set-Content $BUILD_GRADLE $patched -NoNewline

    Write-Step "Gradle assembleDebug (Dark Archive)"
    Push-Location $ANDROID_DIR
    try {
      & $GRADLE assembleDebug
      Assert-OK "Gradle assembleDebug darkarchive"
    } finally {
      Set-Content $BUILD_GRADLE $original -NoNewline
    }
    Pop-Location

    Copy-Item $DEBUG_APK $DARKARCHIVE_APK -Force
    $mb = [math]::Round((Get-Item $DARKARCHIVE_APK).Length / 1MB, 1)
    Write-Host "  Dark Archive APK ready: $DARKARCHIVE_APK  ($mb MB)" -ForegroundColor Green
  }
}

# --- 3. Verify APKs exist ----------------------------------------------------
Write-Step "Verifying APKs"
if (-not (Test-Path $OTAKUAI_APK)) {
  Write-Host "  Missing $OTAKUAI_APK -- run without -SkipBuild" -ForegroundColor Red
  exit 1
}
Write-Host "  OtakuAI:      $OTAKUAI_APK" -ForegroundColor Gray
if (-not $OtakuAIOnly) {
  if (Test-Path $DARKARCHIVE_APK) {
    Write-Host "  Dark Archive: $DARKARCHIVE_APK" -ForegroundColor Gray
  } else {
    Write-Host "  Dark Archive APK not found -- skipping install" -ForegroundColor Yellow
  }
}

# --- 4. Start emulator if not already running --------------------------------
Write-Step "Emulator"
$deviceLines = & $ADB devices 2>&1
$isRunning   = ($deviceLines | Where-Object { $_ -match 'emulator-\d+\s+device$' }).Count -gt 0

if ($isRunning) {
  Write-Host "  Pixel_9_Pro already running" -ForegroundColor Green
} else {
  Write-Host "  Starting Pixel_9_Pro..." -ForegroundColor Yellow
  Start-Process $EMULATOR_EXE `
    -ArgumentList '-avd', 'Pixel_9_Pro', '-no-snapshot-save', '-gpu', 'swiftshader_indirect' `
    -WindowStyle Minimized

  Write-Host "  Waiting for device to come online (up to 3 min)..."
  # wait-for-device blocks until adb sees the emulator — silences the "offline" phase
  $proc = Start-Process $ADB -ArgumentList 'wait-for-device' -NoNewWindow -PassThru
  $proc.WaitForExit(180000) | Out-Null

  Write-Host "  Device online; waiting for full boot..."
  $deadline = (Get-Date).AddMinutes(3)
  $boot = ''
  do {
    Start-Sleep 5
    # Native command stderr can generate PowerShell error records; suppress them
    $raw  = & $ADB shell getprop sys.boot_completed 2>&1
    $boot = ($raw | Where-Object { $_ -is [string] } | Select-Object -First 1)
    if ($boot) { $boot = $boot.Trim() } else { $boot = '' }
  } while ($boot -ne '1' -and (Get-Date) -lt $deadline)

  if ($boot -ne '1') {
    Write-Host "  Emulator did not finish booting within 3 minutes." -ForegroundColor Red
    exit 1
  }
  & $ADB shell input keyevent 82   # dismiss lock screen
  Start-Sleep 1
  Write-Host "  Emulator ready" -ForegroundColor Green
}

# --- 5. Install APKs ---------------------------------------------------------
if (-not $SkipInstall) {
  Write-Step "Installing OtakuAI (com.otakuai.app)"
  & $ADB install -r $OTAKUAI_APK
  Assert-OK "adb install otakuai"

  if (-not $OtakuAIOnly -and (Test-Path $DARKARCHIVE_APK)) {
    Write-Step "Installing Dark Archive (com.darkarchive.app)"
    & $ADB install -r $DARKARCHIVE_APK
    Assert-OK "adb install darkarchive"
  }
}

# --- 6. Run E2E tests --------------------------------------------------------
Write-Step "Running E2E tests (21 specs)"
Push-Location $e2eDir
npm test
$testExit = $LASTEXITCODE
Pop-Location

Write-Host ""
if ($testExit -eq 0) {
  Write-Host "  All tests passed" -ForegroundColor Green
} else {
  Write-Host "  Tests finished with failures (exit $testExit)" -ForegroundColor Yellow
}
exit $testExit
