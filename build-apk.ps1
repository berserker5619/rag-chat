[CmdletBinding()]
param(
  [string]$Persona = 'otakuai',
  [ValidateSet('Release', 'Debug')]
  [string]$BuildType = 'Release'
)

$root     = $PSScriptRoot
$APP_DIR  = Join-Path $root 'unified-app'
$ANDROID  = Join-Path $APP_DIR 'android'

$jsonObj = Get-Content (Join-Path $root 'personas.json') -Raw | ConvertFrom-Json
$defaultId = $jsonObj.defaultAndroidPersona
$defaultBg = $jsonObj.androidDefaults.launcherBg

$target = $jsonObj.personas | Where-Object { $_.id -eq $Persona }
if (-not $target) {
  Write-Host "Unknown Persona '$Persona'. Available: $($jsonObj.personas.id -join ', ')" -ForegroundColor Red
  exit 1
}

$defaultPersona = $jsonObj.personas | Where-Object { $_.id -eq $defaultId }
$oldAppId = $defaultPersona.android.applicationId
$oldName  = $defaultPersona.name
$newAppId = $target.android.applicationId
$newName  = $target.name
$newBg    = $target.android.launcherBg
$suffix   = $target.android.iconSuffix

Write-Host "Building APK for [$($target.name)] ($($target.id)) -- Config: $($target.prodConfig)" -ForegroundColor Cyan

# 1. Angular production build
Set-Location $APP_DIR
Write-Host "[1/5] Angular build ($($target.prodConfig))..." -ForegroundColor Cyan
npx ng build --configuration=$($target.prodConfig)
if ($LASTEXITCODE -ne 0) {
  Write-Host "Angular build failed" -ForegroundColor Red
  exit 1
}

# 2. Capacitor sync
Write-Host "[2/5] Capacitor sync..." -ForegroundColor Cyan
npx cap sync android
if ($LASTEXITCODE -ne 0) {
  Write-Host "Cap sync failed" -ForegroundColor Red
  exit 1
}

# 3. Swap Android persona files if not default
$swapped = $false
$gradleFile   = Join-Path $ANDROID "app\build.gradle"
$stringsFile  = Join-Path $ANDROID "app\src\main\res\values\strings.xml"
$launcherBg   = Join-Path $ANDROID "app\src\main\res\values\ic_launcher_background.xml"
$resDir       = Join-Path $ANDROID "app\src\main\res"

if ($target.id -ne $defaultId) {
  Write-Host "[3/5] Swapping Android persona files for $($target.name)..." -ForegroundColor Yellow
  $swapped = $true

  (Get-Content $gradleFile) -replace "applicationId `"$oldAppId`"", "applicationId `"$newAppId`"" | Set-Content $gradleFile
  (Get-Content $stringsFile) -replace [regex]::Escape($oldAppId), $newAppId -replace ">$oldName<", ">$newName<" | Set-Content $stringsFile
  (Get-Content $launcherBg) -replace [regex]::Escape($defaultBg), $newBg | Set-Content $launcherBg

  foreach ($density in @('mdpi', 'hdpi', 'xhdpi', 'xxhdpi', 'xxxhdpi')) {
    $srcFg = Join-Path $resDir "mipmap-$density\ic_launcher_foreground_$suffix.png"
    $dstFg = Join-Path $resDir "mipmap-$density\ic_launcher_foreground.png"
    if (Test-Path $srcFg) { Copy-Item -Force $srcFg $dstFg }

    $srcIc = Join-Path $resDir "mipmap-$density\ic_launcher_$suffix.png"
    $dstIc = Join-Path $resDir "mipmap-$density\ic_launcher.png"
    if (Test-Path $srcIc) { Copy-Item -Force $srcIc $dstIc }
  }
} else {
  Write-Host "[3/5] Using default Android files ($oldName)..." -ForegroundColor Gray
}

try {
  # 4. Gradle assemble
  Set-Location $ANDROID
  $gradleTask = "assembleRelease"
  if ($BuildType -eq 'Debug') {
    $gradleTask = "assembleDebug"
  }
  Write-Host "[4/5] Gradle $($gradleTask)..." -ForegroundColor Cyan
  .\gradlew.bat $gradleTask --rerun-tasks
  if ($LASTEXITCODE -ne 0) {
    throw "Gradle build failed"
  }

  # 5. Signing (if release)
  if ($BuildType -eq 'Release') {
    Write-Host "[5/5] Signing Release APK..." -ForegroundColor Cyan
    $unsignedApk = Join-Path $ANDROID "app\build\outputs\apk\release\app-release-unsigned.apk"
    $signedDir   = Join-Path $root "build-out"
    if (-not (Test-Path $signedDir)) {
      New-Item -ItemType Directory -Path $signedDir | Out-Null
    }
    $signedApk = Join-Path $signedDir "$($target.id)-release.apk"

    $keystore = Join-Path $root "onepiece.jks"
    if ($env:KEYSTORE_PATH) { $keystore = $env:KEYSTORE_PATH }
    $alias = "onepiece"
    if ($env:KEY_ALIAS) { $alias = $env:KEY_ALIAS }
    $storepass = $env:KEYSTORE_PASSWORD
    $keypass   = $env:KEY_PASSWORD

    $sdkToolsDir = Join-Path $env:LOCALAPPDATA "Android\Sdk\build-tools"
    $apksigner   = Get-ChildItem $sdkToolsDir -Filter apksigner.bat -Recurse -ErrorAction SilentlyContinue | Select-Object -Last 1 -ExpandProperty FullName

    if ($apksigner -and (Test-Path $keystore) -and (Test-Path $unsignedApk) -and $storepass -and $keypass) {
      & $apksigner sign --ks $keystore --ks-key-alias $alias --ks-pass "pass:$storepass" --key-pass "pass:$keypass" --out $signedApk $unsignedApk
      if (Test-Path $signedApk) {
        $f = Get-Item $signedApk
        Write-Host "Signed APK Ready: $($f.FullName) ($([math]::Round($f.Length/1MB,2)) MB)" -ForegroundColor Green
      }
    } else {
      Write-Host "Skipping signing (set KEYSTORE_PASSWORD & KEY_PASSWORD env vars to sign). Unsigned APK at: $unsignedApk" -ForegroundColor Yellow
    }
  } else {
    $debugApk = Join-Path $ANDROID "app\build\outputs\apk\debug\app-debug.apk"
    Write-Host "Debug APK Ready: $debugApk" -ForegroundColor Green
  }
} finally {
  # Restore to default persona if swapped
  if ($swapped) {
    Write-Host "Restoring default Android persona ($oldName)..." -ForegroundColor Gray
    (Get-Content $gradleFile) -replace "applicationId `"$newAppId`"", "applicationId `"$oldAppId`"" | Set-Content $gradleFile
    (Get-Content $stringsFile) -replace [regex]::Escape($newAppId), $oldAppId -replace ">$newName<", ">$oldName<" | Set-Content $stringsFile
    (Get-Content $launcherBg) -replace [regex]::Escape($newBg), $defaultBg | Set-Content $launcherBg

    $defSuffix = $defaultPersona.android.iconSuffix
    foreach ($density in @('mdpi', 'hdpi', 'xhdpi', 'xxhdpi', 'xxxhdpi')) {
      $srcFg = Join-Path $resDir "mipmap-$density\ic_launcher_foreground_$defSuffix.png"
      $dstFg = Join-Path $resDir "mipmap-$density\ic_launcher_foreground.png"
      if (Test-Path $srcFg) { Copy-Item -Force $srcFg $dstFg }

      $srcIc = Join-Path $resDir "mipmap-$density\ic_launcher_$defSuffix.png"
      $dstIc = Join-Path $resDir "mipmap-$density\ic_launcher.png"
      if (Test-Path $srcIc) { Copy-Item -Force $srcIc $dstIc }
    }
  }
  Set-Location $root
}
