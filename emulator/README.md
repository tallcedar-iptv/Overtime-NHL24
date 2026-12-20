# NHL 24 on PC: HajDEO v0.9.5 with a video-memory fix

`dist\nhl24.exe` is a modified build of [HajDEO/nhl24pc](https://github.com/HajDEO/nhl24pc) v0.9.5 (commit 035d65c9),
which is itself built on [shadPS4](https://github.com/shadps4-emu/shadPS4). It tries to stop the slowdown after about two
games by giving video memory back in long sessions. Experimental: it compiles and starts, and how much it helps in
long play is still being found out.

Licence: **GPL-2.0-or-later** (`dist\LICENSE`, `src\LICENSE`); third-party notices are in `dist\LICENSES` and
`src\LICENSES`.

| Path | What it is |
|---|---|
| `dist\` | The build: `nhl24.exe`, its DLLs, a clean `user\` template, licences, the source patch |
| `dist\nhl24-vram-reclaim-v0.9.5.patch` | Every source change, GPL-2.0-or-later |
| `src\` | The source of this build: HajDEO's v0.9.5 tree with the patch applied. Third-party submodules are not included; `src\SUBMODULES.txt` lists each one's commit and address |
| `build.ps1`, `test-long.ps1` | Rebuild; long test |

## The game, and the `user` folder

The app beside this folder points every build at the one game in `..\game\eboot.bin` and writes that path into
`user\game_path.txt`. On Windows this emulator ignores `NHLPORT_USER_DIR` (`src\src\common\path_util.cpp:129` is Linux
only): it uses `user\` beside `nhl24.exe`. If that folder is missing it uses `%APPDATA%\shadPS4`, which belongs to
other shadPS4 games, so never start a bare copy of the exe without `user\`.

## Test it (30+ minutes)

1. Start it from the app (Setup, then Play), or with `test-long.ps1` below.
2. Play for about 10 minutes once and quit: the first run builds the shader cache and stutters.
3. Run this (after a restart, with the browser closed and 7 GB of RAM free) and play at least two full games without
   restarting, then quit normally:
   `pwsh -NoProfile -ExecutionPolicy Bypass -File test-long.ps1`
4. Restart and play the same teams and length with the changes switched off:
   `pwsh -NoProfile -ExecutionPolicy Bypass -File test-long.ps1 -Gc 0`

`$Game` defaults to `..\game\eboot.bin`; add `-Game <path to eboot.bin>` for another one. Each run saves its logs in
`test-results\` and prints a table in 5-minute steps: fps, worst 99% frame time, stutters, VRAM against budget, and
the emulator's RAM. To print the table again:
`pwsh -NoProfile -ExecutionPolicy Bypass -File test-long.ps1 -Report <path to nhl24_diag.log>`.

**How to spot VRAM spilling into system RAM:** VRAM at or over its budget in the table, together with a rising *shared
GPU memory* figure in the F9 overlay (or Task Manager > Performance > GPU).

The memory lines in the log also show:

| Text | Meaning |
|---|---|
| `allocated in system RAM at creation` | Textures that started out in system RAM. Textures the driver moves later are **not** counted, so 0 does not mean there is no spill |
| `idle but not collectable` | Old images the normal cleanup skips |
| `buffer arena` | Buffer copies v0.9.5 never frees |
| `reclaimed: superseded ..., arena ...` | What this build gave back |

It worked if the `-Gc 0` run climbs and gets slow in game two while the default run levels off and doesn't. If VRAM
stays under budget but the game still slows down, the cause is something else. Keep both result folders.

If you see black or garbled jerseys, faces, ads or ice, find the part responsible:

| `-Gc` | Superseded images | Buffer arena |
|---|---|---|
| 0 | off | off |
| 1 | on | off |
| 4 | off | on |
| 5 (default) | on | on |

Without the script, set the environment variable `NHLPORT_VRAM_GC` to the same number. Not set means 5. Any other bit,
including the old 2, is ignored and noted once in the log.

## Why it may slow down

- **Known from the code:** v0.9.5 skips tiled images the GPU wrote when it cleans up, and never frees the buffer arena.
- **Measured by HajDEO:** VRAM peaks at 8.3 GB against a 7.1 GB budget.
- **Guess:** those two kinds of memory are what grows, and the spill into system RAM is what makes the game slow.
  Nobody has measured this on every graphics card.
- **Guess:** why old images pile up. Dynamic resolution may place targets at new addresses (the notes of PR #57 say
  so), but HajDEO's own comment in `ResolveOverlap` describes the same surface being resized in place.

## What changed

1. **Superseded images (1).** A GPU-written image idle for 60 frames is freed when a newer image was bound for writing
   over at least half of the same game memory after the old one was last used. If one image lies inside the other,
   this applies only to simple images of the same format.
2. **Buffer arena (4).** Above 60% of the budget, buffer memory idle for 1800 frames is freed, unless the GPU holds the
   only copy. It is uploaded again when needed. Bind changes run strictly in order.
3. **Always on:** a typo fix that lets the cleanup loop stop when its quota is used up. It frees the same images with
   less walking. With `NHLPORT_DIAG=1` the log also gets the memory breakdown above.

The first version also copied idle images back to game memory. That was removed because it could corrupt the game's
memory.

## Remaining limits

- GPU-written images that nothing has replaced, and buffers only the GPU has, are still never freed. If those are most
  of the growth, this build will help little.
- Images already placed in system RAM are not moved back.
- The game itself owns up to about 5.8 GB of RAM (5248 MB direct + 512 MB flexible). This build does not reduce that,
  so RAM use in the 80-90% range on a 16 GB machine is expected to remain.
- Freed data that is needed again must be uploaded again, which can cause a short hitch.
- Upstream PR #48 (out-of-memory fallback) and PR #57 (stale textures) are not included.

## Rebuild it

Needs Visual Studio with the C++ toolset and a Windows SDK, plus LLVM's `clang-cl`, CMake and Ninja (on `PATH`, or in
`tools\llvm\bin`, `tools\cmake\<version>\bin` and `tools\ninja`). The third-party libraries the source builds with are
listed in `src\SUBMODULES.txt`: clone each into `src\externals\...` at its commit, or start from a clone of
HajDEO/nhl24pc v0.9.5 and apply the patch. Then:

    pwsh -NoProfile -File build.ps1

It writes `build\patched\nhl24.exe`; copy it into `dist\`. A full build took about 10 minutes with 6 jobs. The exe
contains the build time, so its hash changes every time.

Based on HajDEO/nhl24pc and shadPS4, GPL-2.0-or-later. The source is in `src\`; the changes are in
`dist\nhl24-vram-reclaim-v0.9.5.patch`.
