# Where the emulator source is

The emulator bundled with Overtime (`emulator\Tallcedar-native\nhl24.exe`) is **NHL24 PC v1.1.9**, the Tallcedar-native build. It is
based on shadPS4 and is free software under the **GPL-2.0-or-later**. This repository holds the finished build, not a
copy of its source code. You can get the source here:

- **Standalone repository:** [tallcedar-iptv/NHL24-TallCedar-Native](https://github.com/tallcedar-iptv/NHL24-TallCedar-Native).
  It has the full source and the ready-to-run build.
- **Patch in this repository:** `emulator\Tallcedar-native\nhl24-tallcedar-native.patch` holds every source change from HajDEO
  nhl24pc v0.9.5 (commit 035d65c9) to this build. The three NVIDIA DLSS library files are not in the
  patch: they are in the standalone repository under `externals\dlss_sdk\lib`.
- **Upstream projects:** [HajDEO/nhl24pc](https://github.com/HajDEO/nhl24pc) v0.9.5 (the base),
  [hilals/nhl24pc](https://github.com/hilals/nhl24pc) v1.0.2 (DLSS, frame cap, PS4 Pro mode, Utah Mammoth) and
  [shadPS4](https://github.com/shadps4-emu/shadPS4).
- **Rebuilt hilals build:** `emulator\hilals-1.0.2-utah.patch` is the patch for the separately released hilals v1.0.2
  `nhl24.exe`. It is not part of `emulator\Tallcedar-native`.

To build the emulator yourself, use the standalone repository with `emulator\build.ps1 -Source <folder>`.

The licence texts are in `emulator\Tallcedar-native\LICENSE` and `emulator\Tallcedar-native\LICENSES\`. If you pass the build on, include
them and the patch file.

Older releases of this repository (before the one that added this file) also contain a full copy of an earlier source
baseline, HajDEO v0.9.5 with the first memory fix, under `emulator\src`. It is not the source of the current build, and
it stays available in the repository history.
