# The performance overlay (F9)

`overtime_roster/perf/` shows how NHL 24 and the PC are doing, drawn over the game. It depends on nothing else in the app.
Windows only. It reads; it never writes into a build's folder and never touches the game's process (no DLL, no hook in it).

F9 goes round: **off**, **compact** (a strip: FPS, GPU, VRAM, RAM, and SPILL when there is some), **detailed**.

## For the launch code

```python
from overtime_roster import perf

env.update(perf.launch_env(settings))                        # before nhl24.exe starts
game = subprocess.Popen([exe], env=env, ...)
perf.start(game.pid, build.id, user_dir, settings, on_view)  # right after
perf.stop()                                                  # at the app's end; not needed when the game ends by itself
```

| Call | |
|---|---|
| `launch_env(settings=None)` | the variables to add, below; `{}` when `settings['fps']` is `False` |
| `start(game_pid, build, user_dir, settings=None, on_view=None)` | `True`, or `False` with the reason in `status()['error']`. Stops a running overlay first. `game_pid` is `nhl24.exe`'s own process, `user_dir` the `user` folder beside that `nhl24.exe` (on Windows the emulator always uses that one), `build` only names the log |
| `stop()` | takes it down, ends the log. Safe to call twice |
| `status()` | `{running, view, error, ended, key_problem, log, reading}` |
| `sessions()` | the session logs' paths, newest first |
| `summarise(path)` | `{text, minutes, typical_fps, drops, cause, path}`; `text` is ready to show |
| `available()` | `False` outside Windows |

The overlay is a thread of the app: when the app closes, it goes too, and the game plays on. `on_view('compact')` is called on
that thread after the key changed the view, so the app can remember it and pass it as `view` next time.

### Environment variables

| Variable | Why |
|---|---|
| `NHLPORT_DIAG=1` | turns the emulator's own log on; both builds have it off otherwise |
| `NHLPORT_DIAG_FRAMES=1` | with one row for each frame (`nhl24_frames.csv`) |
| `NHLPORT_DIAG_INTERVAL=10` | a summary with the graphics memory every 10 seconds (`nhl24_diag.log`) |
| `NHLPORT_DIAG_F1_CS=0` | with the log on, **F1** in the game marks a glitch: a screenshot and a draw log of 3 frames. This leaves out the large image dumps |

### Settings

| Key | Default | |
|---|---|---|
| `key` | `'F9'` | `F1` to `F12` |
| `view` | `'off'` | what shows at the start: `off`, `compact`, `detailed` |
| `corner` | `'top-right'` | or `top-left`, `bottom-right`, `bottom-left` |
| `size` | `1.0` | 0.5 to 3 |
| `target_fps` | `60` | what FPS is judged against; hilals' `vblank_frequency` when it is not 60 |
| `fps` | `True` | `False`: no frame log, FPS shows n/a |
| `log`, `log_dir` | `True`, `None` | the session log; `None` is `logs\perf` in the app's folder |
| `only_in_front` | `True` | hide the panel while another window is in front |

A value that makes no sense becomes the default.

### F9 is also the emulator's pause key

Both builds bind F9 to `hotkey_pause` (`src/input/input_handler.cpp`; also in each build's `user\input_config\global.ini`).
While the game is in front, the overlay registers F9 with Windows, and Windows then gives the key press to the overlay only: the
game does not pause. With another window in front F9 is released and keeps its usual meaning. To have both, change one:

- the overlay: the setting `key`. F1 to F8 and F10 to F12 are taken by the emulator too, so this swaps one clash for another;
- the emulator: in `user\input_config\global.ini` set `hotkey_pause = pausebreak` (the Pause key). This app does not do it.

If another program holds F9 (some recorders do), `status()['key_problem']` says so and the overlay tries again every second.
Ctrl+Alt+F9 (the emulator's frame dump) is not affected.

## Where each figure comes from

| Shown | Source | |
|---|---|---|
| FPS, frame time | the emulator's frame log | the last second of frames |
| worst | the same | the longest frame since the last look |
| 1% low | the same | 1000 / the frame time that 99% of the last minute's frames stay under, as the emulator's own summary has it |
| Graphics card %, °C, MHz | NVML (`nvml.dll`, from the NVIDIA driver) | another make: Windows' `GPU Engine` counters, the busiest engine as in Task Manager; no temperature, no MHz |
| VRAM | NVML | all programs. Another make: `GPU Adapter Memory` and the card's size from DXGI |
| VRAM data in RAM | Windows' `GPU Process Memory`, *Shared Usage*, for the game on the card it draws on | below |
| Processor | `GetSystemTimes`, `GetProcessTimes` | % of the whole processor. Task Manager's figure can be higher: it counts boost clocks |
| RAM | `GlobalMemoryStatusEx` | |
| Game's own | `PrivateUsage` of the process | memory it has reserved for itself. Windows counts the game's VRAM in it too, so it is larger than what it takes of the RAM; "in RAM" beside it is the working set |
| Disk as memory | `Memory\Pages Input/sec` | pages read back from the disk, all programs. Loading also raises it for a moment |
| Since start, Last 10 min | | growth. "Since start" counts from the overlay's first look, so it includes the game's loading; the 10 minutes show a leak |
| the time at the top | | since the game's process started |

What could not be read shows **n/a**. Nothing is estimated.

### Spill

When VRAM is full, Windows keeps some of the game's graphics data in RAM, which is much slower. *Shared Usage* is the figure
that shows it, but it is never 0: the buffers a game uploads through live there by design (a test with 256 MB of them showed
257 MB). So the size alone means little. The overlay calls it a spill only when VRAM is at 90% or more **and** the figure grew
by 256 MB (yellow) or 1 GB (red) within 10 minutes.

On a laptop the screen can hang on the processor's own graphics chip, where the game has a small copy too. Only the card the
game draws on is counted. If the game runs on the built-in chip, the overlay says so.

### Colours

Yellow with an open triangle: watch. Red with a filled one: a problem.

| | Yellow | Red |
|---|---|---|
| FPS, 1% low | under 90% of `target_fps` | under 75% |
| VRAM | 90% | 96% |
| RAM | 90% | 95% |
| VRAM data in RAM | +256 MB in 10 min, VRAM at 90% or more | +1 GB |
| Graphics card | 97% busy, or 83 °C | 87 °C, or it slows itself down because of heat |
| Processor | 90% | 97% |
| Disk as memory | 1000 pages/s | 5000 pages/s |

## Why the frame log

| | |
|---|---|
| **The emulator's frame log** (used) | counts the frames the game really shows, in both builds (`diag_log.cpp` and `.h` are the same file in both). No admin rights |
| Window title | never changes after the start in either build: no FPS in it |
| The emulator's F10 counter | draws on its own picture; nothing outside can read it |
| Windows' present events (ETW) | need admin rights: refused on this PC without them ("Access is denied") |
| A DLL in the game | ruled out |

What it costs, from the source and measured on this PC:

- Each frame: about 20 Windows calls and one formatted line. The same calls made from Python, which is slower than the
  emulator, took 18 µs: 0.1% of a 16.7 ms frame. The lines go to the disk once a second.
- Once a second, on a thread of its own, the emulator lists every thread on the PC (41 ms from Python, 4,750 threads).
- Another thread asks the graphics driver every 2 ms how far it is. Its cost could not be measured without the game.
- Disk: 228 bytes a row, so about **50 MB an hour** at 60 FPS. The emulator has no limit, but it starts the file
  again at every launch, so one session's file is all there ever is. `nhl24_threads.csv` adds a few MB.

The overlay opens the file once a second and reads only what is new (about 14 KB), never more than 1 MB at once. It
keeps no lock on it. A file left from an earlier game is not read, and half-written or broken rows are left out. With no new
frame for 3.5 seconds FPS shows n/a and says why; a paused game does that.

## The window

One layered, click-through, top-most window that never takes the focus, drawn with GDI+ (Overtime's technique). It sits in a
corner of the game's picture and follows it through Windows' own window events, on any monitor, in that monitor's real pixels.
It is hidden while the game is minimized or behind another window. While off there is no window at all, but figures are still
read once a second for the session log.

| Game window | |
|---|---|
| Windowed | works |
| Borderless (the emulator's *Fullscreen (Borderless)*) | works |
| *Fullscreen* | the emulator asks SDL for the desktop's own mode, and its code never asks for exclusive access. Where the graphics driver takes exclusive control anyway, Windows shows no other window: the overlay is then **invisible**, F9 still switches it, and the log is still written |

## The session log

`logs\perf\session-<date>-<time>-<build>.csv` in the app's folder (`%LOCALAPPDATA%\OvertimeNHL24`), one row every 5 seconds,
written whether the panel shows or not. The newest 10 are kept; a file stops at 2 MB (about 20 hours). An empty cell was not known.
`fps` is frames divided by time, `worst_ms` the longest frame of the row; the percentages are averages, memory is the last value.
`vram_budget_mb` (what Windows lets the game have on the card) and `picture_cache_mb` come from `nhl24_diag.log`.
`picture_cache_mb` is the number in the emulator's `texture cache N MB in M images` field: Vulkan device-memory heap usage (images, the sparse buffer arena, staging/stream buffers, swapchain, driver slack) and the live image count, not just texture bytes. The `vram detail (...)` tail of the same line is diagnostic only (the app does not parse it): `images X MB` is the summed allocation size of the live images' backing images, `reclaimed: superseded N images, arena M MB` counts what the reclaim freed. The shipped Tallcedar-native exe's `texture cache` line and `vram detail` census measure different things and must not be compared as one figure.

`summarise` finds every stretch of 10 seconds or more under 80% of the session's usual FPS and tells when it was, how low it
went, and how high RAM, VRAM and graphics data in RAM were. It names a cause only when one state (spill, paging, heat, a busy card, a
busy processor) held in at least half of the slow time and clearly less in the rest. That is a pointer, not proof.

```
py -3.12 -m overtime_roster.perf --summary                  the newest session in words
py -3.12 -m overtime_roster.perf --pid 1234 --user-dir "...\user" --view detailed     watch a game without the app
```

## Files

`native.py` window, drawing, keys; `winperf.py` Windows' figures; `gpu.py` the card; `frames.py` the emulator's logs; `sampler.py`
one reading and what is a problem; `panel.py` the look; `overlay.py` the thread; `sessionlog.py` log and summary.

Tests: `py -3.12 -m pytest -q tests/perf` puts nothing on the screen. `tests/perf/standin.py` is a small window that writes the
emulator's logs in their real form, for live checks.

## Checked, and not checked

Checked on 19 Dec 2026 on a Windows 11 laptop (RTX 5050 Laptop 8 GB, 15.5 GB RAM, 16 threads, screen at 250%), with the stand-in:

- F9 goes round the three views; the game's window never loses the focus and never gets the F9 press; a click on the panel
  reaches the game; the panel follows a move in under 0.1 s, a resize, minimize and restore; it hides behind another window, and
  F9 is free again then; it shows over a borderless window that fills the screen.
- It ends within 0.1 s of the game closing or crashing.
- GPU %, VRAM and temperature against `nvidia-smi`: within 2 points, 1 MB and 0 °C, at 0% and at 78% load. Without NVML: the
  load within 4 points, VRAM 5 MB higher (it counts a little more). Game VRAM and shared memory, against `typeperf`: the same to 1 MB.
  The game's private memory and working set, against PowerShell: the same to 1 MB. Processor: within 1.5 points. A program
  that keeps one thread busy: 6.2% of 16 threads, 100% of one in `typeperf`. Free RAM: within 300 MB, and paging only of the
  same order: both swing within the second between two looks.
- Cost over 11 minutes: detailed view 0.55% of one thread (0.03% of the processor), view off 0.21%. Its memory stayed at 37 to
  38 MB for a whole Python with the overlay in it (8 MB before it started); handles and windows did not grow.

Not checked, because NHL 24 itself was not started:

- the frame log of a real game: the format is taken from the source, not from a recorded file; and what `NHLPORT_DIAG` costs the game;
- that the emulator does not pause on F9. SDL takes keys from window messages, which the test window did not get either;
- the emulator's *Fullscreen* mode, and whether a window over the game costs it frames or delay;
- a real spill with VRAM over its limit: the limits in the tables are judgement, not measurements;
- a second monitor with another scale: none was connected for the final run. AMD and Intel cards: only with made-up figures,
  and the counters they need on the NVIDIA card.
