"""Apply the experimental estimator to the pinned OnAir source; fail on drift."""
import sys
from pathlib import Path
src = Path(sys.argv[1]).read_text()
def replace(old, new):
    global src
    assert src.count(old) == 1, old
    src = src.replace(old, new)
replace('#include <cmath>', '#include <cmath>\n#include <cstdlib>')
replace('const float lim = threshold * sigmaTap;', '''const float lim = threshold * sigmaTap;
    static const bool experimental = std::getenv("DTMB_BASELINE") == nullptr;''')
replace('if (p < lim) { t.v[(size_t)i] = cf32(0, 0); p = 0; }', '''if (p < lim) { t.v[(size_t)i] = cf32(0, 0); p = 0; }
        else if (experimental && p > 0) {
            // Empirical Wiener shrinkage of retained LS taps.
            t.v[(size_t)i] *= std::max(0.f, 1.f - sigmaTap / p);
            p = std::norm(t.v[(size_t)i]);
        }''')
replace('const float noise = 0.5f * (ha.noise + hb.noise) + 0.25f * diff;', '''float noise = 0.5f * (ha.noise + hb.noise) + 0.25f * diff;
    static const bool experimental = std::getenv("DTMB_BASELINE") == nullptr;
    if (experimental) {
        // Estimate the response at the body midpoint using coherent phase interpolation.
        cf32 cross(0, 0);
        unsigned activeA = 0, activeB = 0;
        for (int m = -std::max(ha.pre,hb.pre); m < std::max(ha.post,hb.post); ++m) {
            cross += std::conj(ha.at(m)) * hb.at(m);
            activeA += std::norm(ha.at(m)) > 0;
            activeB += std::norm(hb.at(m)) > 0;
        }
        const float coherence = std::abs(cross) / std::max(1e-12f, std::sqrt(ha.energy * hb.energy));
        if (coherence > 0.8f && std::abs(std::arg(cross)) < 0.8f) {
            const auto rot = std::polar(1.f, 0.5f * std::arg(cross));
            std::fill(hh_.begin(), hh_.end(), cf32(0,0));
            for (int m = -std::max(ha.pre,hb.pre); m < std::max(ha.post,hb.post); ++m)
                hh_[(size_t)((m+N)%N)] += 0.5f * (ha.at(m)*rot + hb.at(m)*std::conj(rot));
            fft_.forward(hh_.data());
            resp_ = hh_;
        }
        // Propagate retained tap estimation uncertainty into the LLR variance.
        noise += 0.25f * (activeA * ha.tapVar + activeB * hb.tapVar);
    }''')
replace('var[k] = noise / den;', '''var[k] = noise / den;
        if (experimental) {
            // Erase near-null carriers rather than emit confidently biased symbols.
            // For non-null carriers unbiased scalar MMSE equals ZF.
            if (p < 1e-9f) { bins[k] = cf32(0,0); var[k] = 1e9f; }
            else var[k] = std::max(var[k], 1e-9f);
        }''')
# Correct residual linear phase across the body before FFT, including folded tails.
replace('    const float norm = 1.f / std::sqrt((float)N);', '''    static const bool trackPhase = std::getenv("DTMB_BASELINE") == nullptr;
    if (trackPhase) {
        cf32 cross(0,0);
        for (int m = -std::max(ha.pre,hb.pre); m < std::max(ha.post,hb.post); ++m)
            cross += std::conj(ha.at(m)) * hb.at(m);
        const float coherence = std::abs(cross) / std::max(1e-12f, std::sqrt(ha.energy * hb.energy));
        const float phase = std::arg(cross);
        if (coherence > 0.8f && std::abs(phase) < 0.8f) {
            const float slope = phase / (N + Lh);
            const auto step = std::polar(1.f, -slope);
            auto rot = std::polar(1.f, slope * (0.5f*(N-1) + pre));
            for (int i = 0; i < N + pre + post; ++i) {
                z_[(size_t)i] *= rot;
                rot *= step;
            }
            for (int t = 0; t < N; ++t) y_[(size_t)t] = z_[(size_t)(t+pre)];
            for (int t = 0; t < post; ++t) y_[(size_t)t] += z_[(size_t)(N+t+pre)];
            for (int t = N-pre; t < N; ++t) y_[(size_t)t] += z_[(size_t)(t-N+pre)];
        }
    }
    const float norm = 1.f / std::sqrt((float)N);''')
Path(sys.argv[2]).write_text(src)
