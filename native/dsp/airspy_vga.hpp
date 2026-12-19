#pragma once
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>

// R2/Mini hardware AGC drives LNA and MIX only. Measure the unscaled wideband
// IQ before demodulation. A high peak takes priority over a quiet average.
class AirspyVga {
    float peak = 0;
    unsigned quiet = 0;
    std::int64_t start = -1;
public:
    template<class Sample>
    bool feed(const Sample* iq, std::size_t count, float scale, std::int64_t nowMs) {
        if (start < 0) start = nowMs;
        for (std::size_t i = 0; i < 2 * count; ++i)
            peak = std::max(peak, std::fabs(float(iq[i])) * scale);
        return nowMs - start >= 100;
    }

    int step(int current, bool automatic) {
        const float level = peak;
        peak = 0;
        start = -1;
        if (automatic && level > 0 && level < 0.18f) {
            if (++quiet < 8) return current;
            quiet = 0;
            return std::min(15, current + 1);
        }
        quiet = 0;
        if (!automatic || level < 0.70f) return current;
        return std::max(0, current - (level >= 0.95f ? 3 : 1));
    }
};
