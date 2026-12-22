# NHL 24 PC — Tallcedar-native build (HajDEO + VRAM reclaim + hilals)

A native Windows emulator build for **NHL 24 (CUSA37933)**, combining three lines of work into one
"peak options" Tallcedar-native build so nothing is lost:

| Source | What it contributes |
|---|---|
| **HajDEO/nhl24pc `v0.9.5`** | the newer stable base |
| **VRAM reclaim memory fix** | stops VRAM creeping over 2–3 full-game sessions (this fork's headline) |
| **hilals/nhl24pc `v1.0.2`** | NVIDIA DLSS (SR + DLAA), up to 144 FPS cap, PS4 Pro mode, cutscene black-bar fix, Utah Mammoth branding/crests, `user\texture_override\*.dds` loader, startup/crash/freeze fixes |

## Features

- **DLSS Super Resolution + DLAA** (with ultrawide support).
- **Frame-rate cap up to 144 FPS** and **experimental PS4 Pro ("neo") mode**.
- **Utah Mammoth presentation**: names/arena/crests rewritten in-game, and the leftover Coyotes
  crest hidden on Utah jerseys.
- **Texture override**: drop `.dds` files in `user\texture_override\` (filename = 16-hex hash or
  anything ending `_<16 hex>`) to replace textures in-game.
- **Cutscene black-bar fix** and the **replay-compression fix** (black-ice / frozen gameplay),
  applied as XML game patches for both APP_VER 01.00 and 01.60.
- **VRAM reclaim** (see below) — the memory fix that keeps long sessions stable.

## Utah Mammoth

- 32 Utah Mammoth jersey/logo `.dds` textures are installed in `user\texture_override\`; the 8-layer Coyotes chest
  crest/shoulder layers are blanked at runtime (`ARRAYBLANK`).
- The exe's UI-string hook renames the team in game — Arizona → Utah, Coyotes → Mammoth, ARI/ARZ/PHX → UTA, arena →
  Delta Center — on **APP_VER 01.00 and 01.60** (it tries both known eboot offsets with the same prologue check). No
  Utah roster file is required: keep updating your own roster with the app's roster update.
- **Related build:** the app separately installs a rebuilt hilals v1.0.2 `nhl24.exe` (release asset
  `hilals-nhl24-1.0.2-utah.exe`) for a hilals build on APP_VER 01.00. It uses the same APP_VER 01.00/01.60 hook
  (01.60 kept as hilals ships it; not runtime-tested locally); its source patch is `..\hilals-1.0.2-utah.patch`
  (GPL-2.0-or-later). This `dist\` build is not changed.

## The memory fix

`NHLPORT_VRAM_GC` (default `1`; `0` turns the memory fix off; the app passes `1` when the Setup card's **Memory fix** switch is on and `0` when it is off):

- **bit 0 (1)** — the memory fix: free *superseded* GPU-written images (a newer image overwrote ≥ half
  the same guest range and the old one sat idle ≥ 60 GC ticks) and run this fork's backport of shadPS4
  mainline's **tiled-image download-back GC** (#3396), **edge-hash free** (#5450) and the
  **GC-download race fix** (#5820): idle GPU-written *tiled* images are detiled and written back to
  guest memory before being freed, so the "stuck" images the superseded-only reclaim could not reach
  are also reclaimed under pressure. The download path is deliberately gated to never touch layered
  arrays (jersey crests) or texture-override targets.
- **bit 2 (4)** — experimental and opt-in: reclaim idle buffer-arena blocks (idle ≥ 1800 frames,
  only when device memory is above 60% of budget). It stops by itself once any bound shader reads the
  arena by raw address (DMA), and its bind-batch timeline wait chain only starts once it has actually
  queued an unbind, so the default mask never runs either.

With bit 0 clear (`NHLPORT_VRAM_GC=0`) the texture cache takes the v0.9.5 code paths:
`GarbageCollectImages` runs the upstream body (no `Collected` flag, no download queue, no edge
hashes, 160/80/16 ticks) and `DownloadImageMemory` runs the upstream mip-0 download (no detiling).
Other fork features (hilals' feature set, texture/portrait overrides, `NHLPORT_DEPTH_COLOR_FIX`, the
CMASK/HTILE metadata handling, the barrier changes and the whole-image tiling in
`SynchronizeMemoryFromImage`) are not gated by `NHLPORT_VRAM_GC`.

Diagnostics: run with `NHLPORT_DIAG=1` for the memory-detail line in the overlay (F1). In the
memory line, `texture cache N MB in M images` is Vulkan device-memory heap usage and the live
image count, not image bytes; the `vram detail ... images X MB` figure is the image-allocation
census of the live-image LRU.

## Running

The emulator looks for `user\` next to `nhl24.exe` (on Windows it ignores `NHLPORT_USER_DIR`).

1. Point `user\game_path.txt` at your game's `eboot.bin`. The path must **not contain spaces**
   (e.g. `S:\NHL24\game\eboot.bin` — copy the game to a plain-letter path if needed).
2. Put the `user\patches\nhl24.xml` in place (ships in this repo under
   `release\user\patches\`).
3. Run `nhl24.exe`.

Runtime DLLs that must sit next to `nhl24.exe`:
`msvcp140.dll`, `msvcp140_atomic_wait.dll`, `vcruntime140.dll`, `vcruntime140_1.dll`,
and for DLSS: `nvngx_dlss.dll` (NVIDIA SDK) + `bbport_dlss.dll` (bridge, built from
`dlss_bridge\`).

Settings (`config.json` under `user\`) are generated on first run; DLSS / FPS cap / PS4 Pro mode
are configured there (or via the launcher, built separately from `launcher\Launcher.cs`).

## Building

Requires the local Windows toolchain (LLVM clang-cl + CMake + Ninja) and populated `externals\`
submodules. The build script expects a `tools\` directory next to itself:

```powershell
pwsh -NoProfile -File build.ps1 -Source <src-root> -Build <build-dir> -Jobs 6
```

See `work\BUILD_WIRING.md` (in the planning workspace) for the exact junction/wiring used to build
without modifying the personal app copy.

## Credits & licence

- [shadPS4](https://github.com/shadps4-emu/shadPS4) (upstream emulator)
- [HajDEO/nhl24pc](https://github.com/HajDEO/nhl24pc) (base, `v0.9.5`)
- [hilals/nhl24pc](https://github.com/hilals/nhl24pc) (`v1.0.2`)

All GPL-2.0-or-later. See `LICENSE` and `LICENSES\`. No game files, saves, or hilals `.dds`
textures are committed to this repository.
