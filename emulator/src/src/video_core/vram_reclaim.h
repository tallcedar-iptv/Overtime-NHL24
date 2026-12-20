// SPDX-FileCopyrightText: Copyright 2026 nhlport
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <atomic>
#include <cstdlib>
#include <string>
#include <fmt/format.h>
#include "common/logging/log.h"
#include "common/types.h"

// nhlport: optional reclaim of video memory that upstream never gives back.
// NHLPORT_VRAM_GC is a bit mask of the features below, default 5; 0 restores the behaviour of
// v0.9.5. Bit 2 belonged to a removed feature and is ignored.
namespace VideoCore::VramReclaim {

enum Feature : u32 {
    Superseded = 1 << 0, ///< drop GPU-written images whose memory a newer GPU-written image took over
    Arena = 1 << 2,      ///< unbind and free idle blocks of the sparse buffer arena
};

inline u32 Mask() {
    static const u32 mask = [] {
        const char* env = std::getenv("NHLPORT_VRAM_GC");
        constexpr u32 supported = Superseded | Arena;
        const u32 requested =
            env && *env ? static_cast<u32>(std::strtoul(env, nullptr, 0)) : supported;
        if (requested & ~supported) {
            LOG_WARNING(Render, "NHLPORT_VRAM_GC={}: unsupported bits ignored, using {}", requested,
                        requested & supported);
        }
        return requested & supported;
    }();
    return mask;
}

inline bool Enabled(Feature feature) {
    return (Mask() & feature) != 0;
}

// Written by the GPU thread, read by the diagnostic log.
inline std::atomic<u64> superseded_images{0};
inline std::atomic<u64> arena_bytes{0};
inline std::atomic<u64> arena_allocations{0};
inline std::atomic<u64> arena_freed_bytes{0};
inline std::atomic<u64> arena_gpu_owned_bytes{0}; ///< idle, but the GPU copy is the only one
// Census of the live images (host allocation sizes), refreshed every few seconds.
inline std::atomic<u64> image_bytes{0};
inline std::atomic<u64> image_system_bytes{0}; ///< memory type chosen at creation, not driver spill
inline std::atomic<u64> image_stuck_bytes{0};  ///< idle > 300 ticks and skipped by the collector
inline std::atomic<u64> image_stuck_count{0};

inline std::string DiagLine() {
    const auto mb = [](const std::atomic<u64>& v) { return v.load(std::memory_order_relaxed) >> 20; };
    const auto n = [](const std::atomic<u64>& v) { return v.load(std::memory_order_relaxed); };
    return fmt::format(
        "vram detail (NHLPORT_VRAM_GC={}): images {} MB (allocated in system RAM at creation {} MB, "
        "idle but not collectable {} MB in {}), buffer arena {} MB in {} allocations (idle "
        "GPU-owned {} MB) | reclaimed: superseded {} images, arena {} MB",
        Mask(), mb(image_bytes), mb(image_system_bytes), mb(image_stuck_bytes),
        n(image_stuck_count), mb(arena_bytes), n(arena_allocations), mb(arena_gpu_owned_bytes),
        n(superseded_images), mb(arena_freed_bytes));
}

} // namespace VideoCore::VramReclaim
