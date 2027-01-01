# NHL 24 on PC: the Tallcedar-native build (NHL24 PC v1.1.8)

`Tallcedar-native\nhl24.exe` is the Tallcedar-native build for NHL 24 (CUSA37933): **NHL24 PC v1.1.8** (FileVersion 1.1.8.0),
combining **HajDEO/nhl24pc v0.9.5** (commit 035d65c9), **hilals/nhl24pc v1.0.2** features and the **VRAM reclaim
memory fix**. All of it is built on [shadPS4](https://github.com/shadps4-emu/shadPS4) and distributed under
**GPL-2.0-or-later**. The emulator has its own version series, separate from Overtime's app version. The standalone
repository is [tallcedar-iptv/NHL24-TallCedar-Native](https://github.com/tallcedar-iptv/NHL24-TallCedar-Native)
(formerly `OT-NHL24-Memfix-Utah`); this `emulator\Tallcedar-native` folder is the same build used by Overtime.

It replaces the earlier experimental "HajDEO + memory fix" build in the app; the app shows it as
**Tallcedar-native** and picks it first.

## What it has

- The VRAM reclaim memory fix (`NHLPORT_VRAM_GC`, default `1`; `0` turns it off; Overtime's **Memory fix**
  switch (Settings, group Performance) passes `1` when on and `0` when off). Bit 0 (1) is the memory fix: superseded GPU-written images are freed
  and the backported tiled-image download-back GC, edge-hash free and GC-download race fix run. With `0` the texture
  cache takes the v0.9.5 GC/download/edge-hash code paths, so it is a real A/B for those paths. Bit 2 (4) is the
  experimental sparse-arena reclaim, opt-in: it stops by itself after DMA use and its bind-batch timeline wait chain
  only starts once it has actually queued an unbind, so the default never runs it. Other fork features are not gated
  by the variable. Details in `Tallcedar-native\README.md` and the source patch `Tallcedar-native\nhl24-tallcedar-native.patch`.
- hilals v1.0.2 features: DLSS Super Resolution / DLAA, frame-rate cap up to 144 FPS, experimental PS4 Pro (`neo_mode`)
  mode, stretch-to-fill, 16x anisotropic filtering and mip LOD bias, cutscene black-bar / replay-compression fixes.
- Utah Mammoth branding/crests in code and `user\texture_override\*.dds` loading (in Overtime, the Utah textures are put into
  `Tallcedar-native\user\texture_override\` only when you press **Apply Utah update to all builds**). The team rename (Arizona → Utah, Coyotes → Mammoth, ARI/ARZ/PHX → UTA, arena → Delta
  Center) is applied by the exe's UI-string hook on **APP_VER 01.00 and 01.60**; the leftover Coyotes crest is hidden on
  the Utah jerseys by `ARRAYBLANK`.

## Files

| Path | What it is |
|---|---|
| `Tallcedar-native\` | The build: `nhl24.exe`, `bbport_dlss.dll`, `nvngx_dlss.dll`, runtime DLLs, licences, `user\`, source patch |
| `Tallcedar-native\tallcedar-native.txt` | Marker the app reads to tell the Tallcedar-native build from hilals' build (both have `bbport_dlss.dll`) |
| `Tallcedar-native\nhl24-tallcedar-native.patch` | Every source change from HajDEO v0.9.5 to the Tallcedar-native build (GPL-2.0-or-later) |
| `hilals-1.0.2-utah.patch` | GPL source patch for the separately released rebuilt hilals v1.0.2 `nhl24.exe` (release asset `hilals-nhl24-1.0.2-utah.exe`; not bundled in `Tallcedar-native\`) |
| `Tallcedar-native\user\` | Its own settings, controls, patches (`patches\nhl24.xml`); Utah textures go in `texture_override\` when you apply the Utah update |
| `Tallcedar-native\README.md` | The Tallcedar-native build's own notes (features, memory fix, credits) |
| `SOURCE.md` | Where the source of the bundled build lives (there is no source copy in this repository) |
| `build.ps1`, `test-long.ps1` | Build and long-run test scripts for a source checkout of the standalone repository |

## Related hilals build

The app can also install a rebuilt hilals v1.0.2 `nhl24.exe` (release asset `hilals-nhl24-1.0.2-utah.exe`, 59,892,224
bytes, sha256 `b9e6488ae22704b87de3ff9cbbe68f2d9f5455b0d9e1af4324f943e3da960bed`). It is hilals/nhl24pc tag `v1.0.2` with only
`src/common/memory_patcher.cpp` changed: the Utah branding hook tries **APP_VER 01.00** (offset `0x25e9580`) first, then
**APP_VER 01.60** (offset `0x256cab0`), both guarded by the same 17-byte prologue check, and logs which APP_VER
installed. 01.60 is static-preserved (identical to the combined hook; not runtime-tested locally). The source patch is
`hilals-1.0.2-utah.patch` in this folder (GPL-2.0-or-later). `emulator\Tallcedar-native\` is unchanged and stays the
Tallcedar-native build.

## Keep the `user` folder next to nhl24.exe

On Windows this emulator ignores `NHLPORT_USER_DIR` (`src/common/path_util.cpp` is Linux only). It uses `user\` beside
the exe; if that folder is missing it uses `%APPDATA%\shadPS4`, which belongs to other shadPS4 games. So never start a
bare copy of the exe without `user\`.

`user\game_path.txt` holds the full path of the game's `eboot.bin`. The app points every build at `..\game\eboot.bin`
beside this folder and keeps that path written for you. `user\patches\nhl24.xml` is the union of the replay
and dynamic-resolution patches for APP_VER 01.00 and 01.60 and is loaded automatically when `nhl24.exe` runs without
arguments.

## Licences

GPL-2.0-or-later (`Tallcedar-native\LICENSE`). Third-party notices are in `Tallcedar-native\LICENSES\`. The source is described in `SOURCE.md`.
Based on HajDEO/nhl24pc, hilals/nhl24pc and shadPS4. If you give someone this build, include the source patch and the
licence texts. Do not distribute the modified Utah `.dds` textures as game art; they are modified copies of game art
for personal use with a copy of the game you own.
