# NHL 24 PC — Tallcedar-native build (NHL24 PC v1.1.7)

A native Windows emulator build for **NHL 24 (CUSA37933)** that combines three lines of work into
one Tallcedar-native build:

| Source | What it contributes |
|---|---|
| **HajDEO/nhl24pc `v0.9.5`** | the newer stable base |
| **VRAM reclaim memory fix** | stops VRAM creeping over 2–3 full-game sessions |
| **hilals/nhl24pc `v1.0.2`** | NVIDIA DLSS (SR + DLAA), up to 144 FPS cap, PS4 Pro mode, cutscene black-bar fix, Utah Mammoth branding/crests, `user\texture_override\*.dds` loader, startup/crash/freeze fixes |

**Current build:** `NHL24 PC v1.1.7`, included with Overtime NHL 24 from `v0.1.43`. The emulator has its own version series, separate from the Overtime app versions.

**New in v1.1.7:** when video memory is full, game buffers go to system memory (slower) instead of ending the game. The game closes with a reason in the log when the graphics card finishes nothing for 30 seconds, and after a fatal error the program ends within 5 seconds. `NHLPORT_RENDER_RES` draws the game at another size (experimental). Ideas and parts of the code come from NHL24PC V3.2 by LEVASTAK. None of this has been checked in the game yet.

## Ready-to-run release

The `release\` folder contains the Windows build for download:

- `nhl24.exe` — **NHL24 PC v1.1.7**, 61,322,240 bytes, SHA-256 `b135df39637fa4aa950bb698b89b2ee233404be2d49535724f80491cdcc3f724` (FileVersion 1.1.7.0)
- `launcher.exe`, `bbport_dlss.dll`, `nvngx_dlss.dll`, `msvcp140.dll`, `msvcp140_atomic_wait.dll`, `vcruntime140.dll`, `vcruntime140_1.dll`
- `user\config.json`, `user\input_config\`, `user\patches\nhl24.xml`
- `LICENSE`, `LICENSES\`, `README.md`, `README.txt`, `tallcedar-native.txt`, `nhl24-tallcedar-native.patch`

No game files, saves, or modified Utah `.dds` textures are bundled here. Overtime NHL 24 installs the Utah textures from its own app data when setting up the build.

## Features

- **DLSS Super Resolution + DLAA** (with ultrawide support).
- **Frame-rate cap up to 144 FPS** and **experimental PS4 Pro ("neo") mode**.
- **Utah Mammoth presentation**: names/arena/crests rewritten in-game, and the leftover Coyotes crest hidden on Utah jerseys.
- **Texture override**: drop `.dds` files in `user\texture_override\` (filename = 16-hex hash or anything ending `_<16 hex>`) to replace textures in-game.
- **Cutscene black-bar fix** and the **replay-compression fix** (black-ice / frozen gameplay), applied as XML game patches for both APP_VER 01.00 and 01.60.
- **VRAM reclaim** (see below) — the memory fix that keeps long sessions stable.

## The memory fix

`NHLPORT_VRAM_GC` (default `1`; `0` turns the memory fix off; Overtime passes `1` when the Setup card's **Memory fix** switch is on and `0` when it is off):

- **bit 0 (1)** — free *superseded* GPU-written images (a newer image overwrote ≥ half the same guest range and the old one sat idle ≥ 60 GC ticks) and run the backport of shadPS4 mainline's **tiled-image download-back GC** (#3396), **edge-hash free** (#5450) and the **GC-download race fix** (#5820): idle GPU-written *tiled* images are detiled and written back to guest memory before being freed. The download path is gated to never touch layered arrays (jersey crests) or texture-override targets.
- **bit 2 (4)** — experimental and opt-in: reclaim idle buffer-arena blocks (idle ≥ 1800 frames, only when device memory is above 60% of budget). It stops by itself once a bound shader reads the arena by raw address (DMA), and its bind-batch timeline wait chain only starts once it has actually queued an unbind, so the default mask never runs it.

With bit 0 clear (`NHLPORT_VRAM_GC=0`) the texture cache takes the v0.9.5 code paths: `GarbageCollectImages` runs the upstream body (no `Collected` flag, no download queue, no edge hashes, 160/80/16 ticks) and `DownloadImageMemory` runs the upstream mip-0 download (no detiling).

Diagnostics: run with `NHLPORT_DIAG=1` for the memory-detail line in the overlay (F1).

## Running

The emulator looks for `user\` next to `nhl24.exe` (on Windows it ignores `NHLPORT_USER_DIR`). Do not start a bare copy of `nhl24.exe` without its `user\` folder.

1. Point `user\game_path.txt` at your game's `eboot.bin`. The path must **not contain spaces** (e.g. `S:\NHL24\game\eboot.bin` — copy the game to a plain-letter path if needed).
2. Keep `user\patches\nhl24.xml` in place (ships under `release\user\patches\`).
3. Run `nhl24.exe`, or use `launcher.exe` (built from `launcher\Launcher.cs`) to pick the PKG and settings.

Runtime DLLs that must sit next to `nhl24.exe`: `msvcp140.dll`, `msvcp140_atomic_wait.dll`, `vcruntime140.dll`, `vcruntime140_1.dll`, and for DLSS `nvngx_dlss.dll` + `bbport_dlss.dll`.

Settings (`config.json` under `user\`) are generated on first run; DLSS / FPS cap / PS4 Pro mode are configured there or via the launcher.

## Building

Requires the Windows toolchain (LLVM clang-cl + CMake + Ninja) and populated `externals\` submodules. `release\` holds the ready-to-run Windows build produced from this source tree.

## Related project

Overtime NHL 24 (`https://github.com/tallcedar-iptv/Overtime-NHL24`) bundles this emulator build in its `emulator\dist\` folder and adds roster/ratings editing, Suite tools and Scorebug previews. The emulator is also maintained standalone here:
`https://github.com/tallcedar-iptv/NHL24-TallCedar-Native`.

## Credits & licence

- [shadPS4](https://github.com/shadps4-emu/shadPS4) (upstream emulator)
- [HajDEO/nhl24pc](https://github.com/HajDEO/nhl24pc) (base, `v0.9.5`)
- [hilals/nhl24pc](https://github.com/hilals/nhl24pc) (`v1.0.2`)

All GPL-2.0-or-later. See `LICENSE` and `LICENSES\`. No game files, saves, or hilals `.dds` textures are committed to this repository.
