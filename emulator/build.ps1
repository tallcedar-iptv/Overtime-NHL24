# Builds nhl24.exe from a source checkout (the standalone tallcedar-iptv/NHL24-TallCedar-Native repository, or HajDEO/nhl24pc
# v0.9.5 with emulator/Tallcedar-native/nhl24-tallcedar-native.patch applied). This repository no longer holds a source copy, so pass
# -Source with the folder of your checkout (a full path, or one relative to this folder).
# Changes nothing outside this folder: PATH and the Visual Studio variables are set for this process only.
#   pwsh -NoProfile -File build.ps1 -Source ..\..\NHL24-TallCedar-Native    # checkout -> build\patched
#   pwsh -NoProfile -File build.ps1 -Build build\nhl24 -Jobs 4 -Lto
# Needs Visual Studio (with the C++ toolset) and LLVM's clang-cl, CMake and Ninja: on PATH, or placed under .\tools as
# tools\llvm\bin\clang-cl.exe, tools\cmake\<version>\bin\cmake.exe and tools\ninja\ninja.exe.
param(
    [string]$Source = '',
    [string]$Build = 'build\patched',
    [int]$Jobs = 6,
    [switch]$Lto,
    [string[]]$Targets = @()
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if (-not $Source) { throw 'Pass -Source with the folder of a source checkout (see emulator\SOURCE.md): this repository holds no source copy.' }
$src = [IO.Path]::GetFullPath([IO.Path]::Combine($root, $Source))
if (-not (Test-Path -LiteralPath (Join-Path $src 'CMakeLists.txt'))) { throw "No CMakeLists.txt in $src" }
$bld = Join-Path $root $Build

function Find-Tool([string]$inTools, [string]$name) {
    if ($inTools -and (Test-Path -LiteralPath $inTools)) { return (Resolve-Path -LiteralPath $inTools).Path }
    $cmd = Get-Command $name -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) { return $cmd.Source }
    return ''
}
$cmakeTools = ''
$cmakeDir = Get-ChildItem (Join-Path $root 'tools\cmake') -Directory -ErrorAction SilentlyContinue | Select-Object -First 1
if ($cmakeDir) { $cmakeTools = Join-Path $cmakeDir.FullName 'bin\cmake.exe' }
$cl = Find-Tool (Join-Path $root 'tools\llvm\bin\clang-cl.exe') 'clang-cl.exe'
$cmake = Find-Tool $cmakeTools 'cmake.exe'
$ninja = Find-Tool (Join-Path $root 'tools\ninja\ninja.exe') 'ninja.exe'
if (-not $cl) { throw 'clang-cl was not found. Install LLVM, or put it in tools\llvm\bin.' }
if (-not $cmake) { throw 'cmake was not found. Install CMake, or put it in tools\cmake\<version>\bin.' }
if (-not $ninja) { throw 'ninja was not found. Install Ninja, or put it in tools\ninja.' }
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
if (-not (Test-Path -LiteralPath $vswhere)) { throw 'Visual Studio with the C++ toolset was not found' }
$vs = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vs) { throw 'Visual Studio with the C++ toolset was not found' }
# Import the x64 developer environment into this process.
cmd /c "`"$vs\VC\Auxiliary\Build\vcvars64.bat`" >nul 2>&1 && set" | ForEach-Object {
    if ($_ -match '^([^=]+)=(.*)$') { Set-Item -Path "env:$($Matches[1])" -Value $Matches[2] }
}
foreach ($dir in @((Split-Path -Parent $cl), (Split-Path -Parent $cmake), (Split-Path -Parent $ninja))) {
    if ($dir -and ($env:PATH -notlike "*$dir*")) { $env:PATH = "$dir;$env:PATH" }
}
$clC = $cl.Replace('\', '/')
$ninjaC = $ninja.Replace('\', '/')
$t = Get-Date
if (-not (Test-Path "$bld\build.ninja")) {
    & $cmake -S $src -B $bld -G Ninja -DCMAKE_BUILD_TYPE=Release `
        "-DCMAKE_INTERPROCEDURAL_OPTIMIZATION_RELEASE=$(if ($Lto) {'ON'} else {'OFF'})" `
        "-DCMAKE_C_COMPILER=$clC" "-DCMAKE_CXX_COMPILER=$clC" "-DCMAKE_MAKE_PROGRAM=$ninjaC" `
        -DENABLE_DISCORD_RPC=OFF -DENABLE_UPDATER=OFF -DHAVE_ENDIAN_H=0
    if ($LASTEXITCODE) { throw "configure failed ($LASTEXITCODE)" }
}
$a = @('--build', $bld, '--parallel', $Jobs)
if ($Targets) { $a += '--target'; $a += $Targets }
& $cmake @a
if ($LASTEXITCODE) { throw "build failed ($LASTEXITCODE)" }
"Build time: {0:n0} s" -f ((Get-Date) - $t).TotalSeconds
if (Test-Path "$bld\nhl24.exe") { Get-FileHash "$bld\nhl24.exe" | Format-List Path, Hash }
