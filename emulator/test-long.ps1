# Long test of the patched build: starts dist\nhl24.exe with the diagnostic log on, waits until you
# close the game, keeps the log in test-results\ and prints speed and memory in 5-minute steps.
#   pwsh -NoProfile -ExecutionPolicy Bypass -File test-long.ps1            # memory fix on (Gc 1, default)
#   pwsh -NoProfile -ExecutionPolicy Bypass -File test-long.ps1 -Gc 0      # memory fix off (v0.9.5 GC/download/edge-hash paths)
#   pwsh -NoProfile -ExecutionPolicy Bypass -File test-long.ps1 -Gc 5      # adds the experimental arena reclaim; its bind-batch wait chain starts only after a queued unbind
#   pwsh -NoProfile -ExecutionPolicy Bypass -File test-long.ps1 -Report <nhl24_diag.log>   # table only
param(
    [ValidateSet(0, 1, 4, 5)][int]$Gc = 1,
    [string]$Game = '',
    [string]$Report = ''
)
$ErrorActionPreference = 'Stop'
$inv = [Globalization.CultureInfo]::InvariantCulture
if (-not $Game) { $Game = Join-Path (Split-Path -Parent $PSScriptRoot) 'game\eboot.bin' }

function Show-Report([string]$Log) {
    # Every 30 s the log has one speed line ("summary 30 s: ...") followed by one memory line.
    $samples = [Collections.Generic.List[object]]::new()
    $speed = $null
    foreach ($line in [IO.File]::ReadLines($Log)) {
        if ($line -match '^\[\s*([\d.]+)\] summary: summary \d+ s: (.*)$') {
            $speed = [pscustomobject]@{ T = [double]::Parse($Matches[1], $inv); Frames = 0; Fps = 0.0; P99 = 0.0; Stutters = 0 }
            if ($Matches[2] -match '^(\d+) frames, ([\d.]+) fps \(.*?99% ([\d.]+),.*?stutters (\d+)') {
                $speed.Frames = [int]$Matches[1]
                $speed.Fps = [double]::Parse($Matches[2], $inv)
                $speed.P99 = [double]::Parse($Matches[3], $inv)
                $speed.Stutters = [int]$Matches[4]
            }
        } elseif ($speed -and $line -match 'summary: memory: working set (\d+) MB.*?\| vram (\d+) / (\d+) MB') {
            $samples.Add([pscustomobject]@{ S = $speed; Ram = [int]$Matches[1]; Vram = [int]$Matches[2]; Budget = [int]$Matches[3]; Line = $line })
            $speed = $null
        }
    }
    if (-not $samples.Count) { 'No memory samples in the log (did the game run for 30 seconds?)'; return }
    'Speed covers the 5 minutes up to each time: average fps, worst 99% frame time, total stutters.'
    'Memory is the highest value in those 5 minutes.'
    $samples | Group-Object { [int][Math]::Ceiling($_.S.T / 300) } | ForEach-Object {
        $g = $_.Group
        $frames = ($g.S | Measure-Object Frames -Sum).Sum
        $seconds = ($g.S | Where-Object Fps -gt 0 | ForEach-Object { $_.Frames / $_.Fps } | Measure-Object -Sum).Sum
        $vram = ($g | Measure-Object Vram -Maximum).Maximum
        $budget = ($g | Measure-Object Budget -Minimum).Minimum
        [pscustomobject]@{
            'Minute'       = [Math]::Round($g[-1].S.T / 60, 1)
            'fps'          = $seconds ? [Math]::Round($frames / $seconds, 1) : 0
            '99% frame ms' = ($g.S | Measure-Object P99 -Maximum).Maximum
            'Stutters'     = ($g.S | Measure-Object Stutters -Sum).Sum
            'VRAM MB'      = $vram
            'Budget MB'    = $budget
            'Over budget'  = $vram -gt $budget ? 'YES' : 'no'
            'RAM MB'       = ($g | Measure-Object Ram -Maximum).Maximum
        }
    } | Format-Table -AutoSize | Out-String -Width 160
    'First and last memory lines:'
    $samples[0].Line
    $samples[$samples.Count - 1].Line
}

if ($Report) { Show-Report (Resolve-Path -LiteralPath $Report).Path; return }

$dist = Join-Path $PSScriptRoot 'Tallcedar-native'
if (Get-Process nhl24 -ErrorAction SilentlyContinue) { throw 'NHL 24 is already running. Close it first.' }
if (-not (Test-Path -LiteralPath $Game)) { throw "Game not found: $Game" }
# The emulator keeps saves, settings and the shader cache in user\ beside the exe.
$user = Join-Path $dist 'user'
if (-not (Test-Path $user)) { throw "Missing $user (without it the emulator would use %APPDATA%\shadPS4)" }
[IO.File]::WriteAllText((Join-Path $user 'game_path.txt'), $Game)
$env:NHLPORT_DIAG = '1'
$env:NHLPORT_DIAG_INTERVAL = '30'
$env:NHLPORT_VRAM_GC = "$Gc"
$free = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB
'Free RAM before start: {0:n1} GB. Play at least 2 full games (30+ minutes), then quit normally.' -f $free
$started = Get-Date
Start-Process -FilePath (Join-Path $dist 'nhl24.exe') -WorkingDirectory $dist -Wait
$out = Join-Path $PSScriptRoot ('test-results\{0:yyyyMMdd-HHmm}-gc{1}' -f $started, $Gc)
New-Item -ItemType Directory -Force $out | Out-Null
Get-ChildItem (Join-Path $user 'log') -File | Where-Object LastWriteTime -ge $started | Copy-Item -Destination $out
$log = Join-Path $out 'nhl24_diag.log'
if (-not (Test-Path $log)) { throw "No diagnostic log was written, see $out" }
"Logs: $out"
Show-Report $log
