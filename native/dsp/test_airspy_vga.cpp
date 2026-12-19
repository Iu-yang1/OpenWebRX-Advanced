#include "airspy_vga.hpp"
#include <cassert>

int main() {
    AirspyVga vga;
    int64_t now = 0;
    auto feed = [&](float amplitude, int gain, bool automatic = true) {
        const float buf[] = {0, -amplitude};
        assert(!vga.feed(buf, 1, 1, now));
        now += 100;
        assert(vga.feed(buf, 1, 1, now));
        return vga.step(gain, automatic);
    };
    assert(feed(1, 10) == 7);
    assert(feed(.8f, 7) == 6);
    assert(feed(.4f, 6) == 6);
    for (int i=0; i<7; ++i) assert(feed(.01f, 6) == 6);
    assert(feed(.01f, 6) == 7);
    for (int i=0; i<10; ++i) assert(feed(.01f, 15) == 15);
    assert(feed(1, 1) == 0);
    assert(feed(1, 11, false) == 11);
    assert(feed(0, 10) == 10);
    const int16_t raw[] = {-32768, 0};
    assert(!vga.feed(raw, 1, 1.f/32768, now));
    assert(vga.feed(raw, 1, 1.f/32768, now+100));
    assert(vga.step(9, true) == 6);
}
