################################################################################
# Build + sign a new release APK
# Run this after updating environment.prod.ts with the new tunnel URL
################################################################################

$env:JAVA_HOME = "L:\Program Files\Android Studio\jbr"
$env:PATH      = "$env:JAVA_HOME\bin;$env:PATH"

$APP_DIR    = "L:\LLM\onepiece-app"
$ANDROID    = "$APP_DIR\android"
$UNSIGNED   = "$ANDROID\app\build\outputs\apk\release\app-release-unsigned.apk"
$SIGNED     = "$ANDROID\app\release\app-release.apk"
$KEYSTORE   = "$ANDROID\app\onepiece.jks"
$APKSIGNER  = "C:\Users\admin\AppData\Local\Android\Sdk\build-tools\36.1.0\apksigner.bat"

Set-Location $APP_DIR

Write-Host "[1/4] Angular production build..." -ForegroundColor Cyan
npm run build -- --configuration production
if ($LASTEXITCODE -ne 0) { Write-Host "Angular build failed" -ForegroundColor Red; exit 1 }

Write-Host "[2/4] Capacitor sync..." -ForegroundColor Cyan
npx cap sync android
if ($LASTEXITCODE -ne 0) { Write-Host "Cap sync failed" -ForegroundColor Red; exit 1 }

Write-Host "[3/4] Gradle assembleRelease..." -ForegroundColor Cyan
Set-Location $ANDROID
.\gradlew.bat assembleRelease --rerun-tasks 2>&1 | Select-String -Pattern "BUILD|FAILED|error:" | Select-Object -Last 5
if ($LASTEXITCODE -ne 0) { Write-Host "Gradle build failed" -ForegroundColor Red; exit 1 }

Write-Host "[4/4] Signing APK..." -ForegroundColor Cyan
& $APKSIGNER sign `
    --ks $KEYSTORE `
    --ks-key-alias onepiece `
    --ks-pass pass:onepiece123 `
    --key-pass pass:onepiece123 `
    --out $SIGNED `
    $UNSIGNED

if (Test-Path $SIGNED) {
    $f = Get-Item $SIGNED
    Write-Host ""
    Write-Host "APK ready: $($f.FullName)  ($([math]::Round($f.Length/1MB,2)) MB)" -ForegroundColor Green
    Write-Host "Install: adb install -r `"$SIGNED`"" -ForegroundColor Yellow
} else {
    Write-Host "Signing failed" -ForegroundColor Red
}
