#pragma once
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>

// Index into libairspy's 22-step linearity table, not decibels.
// Evaluate wideband IQ before any channel filtering, independent of viewers.
class AirspyGain {
    float peak = 0;
    unsigned quiet = 0;
    unsigned hot = 0;
    std::int64_t start = -1;
    std::int64_t holdUntil = 0;
public:
    template<class Sample>
    bool feed(const Sample* iq, std::size_t count, float scale, std::int64_t nowMs) {
        if (start < 0) start = nowMs;
        for (std::size_t i = 0; i < 2 * count; ++i) {
            const float magnitude = std::fabs(float(iq[i])) * scale;
            peak = std::max(peak, magnitude);
            hot += magnitude >= 0.70f;
        }
        return nowMs - start >= 100 || hot >= 64;
    }

    int step(int current, std::int64_t nowMs) {
        const float level = peak;
        const unsigned high = hot;
        peak = 0;
        hot = 0;
        start = -1;
        if (current < 0 || nowMs < holdUntil) {
            quiet = 0;
            return current;
        }
        // Ignore isolated impulses. Allow the tuner and buffered USB samples
        // to settle after a change before making the next decision.
        if (high >= 8) {
            quiet = 0;
            holdUntil = nowMs + 120;
            return std::max(0, current - (level >= 0.95f ? 3 : 1));
        }
        if (level > 0 && level < 0.18f) {
            if (++quiet < 8) return current;
            holdUntil = nowMs + 120;
            quiet = 0;
            return std::min(21, current + 1);
        }
        quiet = 0;
        return current;
    }
};
