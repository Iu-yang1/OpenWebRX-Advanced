#include "airspy_vga.hpp"
#include <cassert>

int main() {
    AirspyGain loop;
    float iq[128] = {};
    iq[0] = 1;
    assert(!loop.feed(iq, 64, 1, 0));
    assert(loop.feed(iq, 64, 1, 100));
    assert(loop.step(14, 100) == 14);
    std::fill_n(iq, 128, 1.f);
    assert(loop.feed(iq, 64, 1, 101));
    assert(loop.step(14, 101) == 11);
    assert(loop.feed(iq, 64, 1, 120));
    assert(loop.step(11, 120) == 11);
    assert(loop.feed(iq, 64, 1, 240));
    assert(loop.step(1, 240) == 0);
    std::int16_t cs[128];
    std::fill_n(cs, 128, 24000);
    assert(loop.feed(cs, 64, 1.f/32768, 400));
    assert(loop.step(12, 400) == 11);
    assert(loop.feed(cs, 64, 1.f/32768, 600));
    assert(loop.step(-1, 600) == -1);
    int now = 700;
    for (int stage = 0; stage < 3; ++stage) {
        std::fill_n(iq, 128, stage ? .1f : 0.f);
        for (int n = 1; n <= 8; ++n, now += 200) {
            assert(!loop.feed(iq, 64, 1, now));
            assert(loop.feed(iq, 64, 1, now+100));
            int level = stage == 2 ? 21 : 14;
            assert(loop.step(level, now+100) == level + (stage == 1 && n == 8));
        }
    }
}
