# Build OvertimeNHL24.exe into the app's own folder (Overtime-NHL24, beside source\ and the builds) with PyInstaller.
#   powershell -ExecutionPolicy Bypass -File packaging\build.ps1 [-Python <python.exe with the packages below>]
# Without -Python it makes and uses its own environment, .venv-build.
param([string]$Python = '', [switch]$NoSplash)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$appDir = Split-Path -Parent $root
$name = 'OvertimeNHL24'
if (-not $Python) {
    $Python = Join-Path $root '.venv-build\Scripts\python.exe'
    if (-not (Test-Path $Python)) {
        py -3.12 -m venv .venv-build
        if ($LASTEXITCODE -ne 0) { throw 'could not make the build environment (.venv-build)' }
    }
    & $Python -m pip install --quiet pyinstaller 'pywebview==6.2.1' certifi pillow lz4 xxhash
    if ($LASTEXITCODE -ne 0) { throw 'could not install the packages' }
}
New-Item -ItemType Directory -Force build | Out-Null
$options = @('--noconfirm', '--clean', '--onefile', '--windowed', '--name', $name, '--paths', $root,
    '--add-data', "$root\overtime_roster\web;overtime_roster\web",
    '--add-data', "$root\overtime_roster\assets;overtime_roster\assets",
    '--add-data', "$root\LICENSE;.", '--add-data', "$root\NOTICE.md;.", '--add-data', "$root\LICENSES;LICENSES",
    '--collect-data', 'nhl24_core', '--collect-submodules', 'nhl24_core', '--collect-all', 'lz4', '--collect-all', 'xxhash',
    '--collect-all', 'webview', '--collect-all', 'pythonnet', '--collect-all', 'clr_loader',
    '--icon', "$root\overtime_roster\assets\app.ico",
    '--distpath', $appDir, '--workpath', 'build\pyi', '--specpath', 'build')
if (-not $NoSplash) {
    & $Python packaging\make_splash.py build\splash.png
    if ($LASTEXITCODE -ne 0) { throw 'could not draw the splash' }
    $options += @('--splash', "$root\build\splash.png")
}
& $Python -m PyInstaller @options packaging\launcher.py
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }
Get-FileHash (Join-Path $appDir "$name.exe") -Algorithm SHA256 | Format-List Path, Hash
