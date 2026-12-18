// Feed a repeating, packet-aligned MPEG-TS fixture into OnAir's signal generator.
#include "dect2/dtmb/dtmb_gen.h"
#include <cstdio>
#include <cstdlib>
#include <vector>

int main(int argc, char** argv) {
    dect2::dtmb::SignalConfig config;
    if (argc > 1) config.symbolRate = dect2::dtmb::symbolRateFor(std::atof(argv[1]));
    if (argc > 2) {
        config.tx.profile.map = argc > 3 ? dect2::dtmb::Mapping::Qam4 : dect2::dtmb::Mapping::Qam16;
        config.tx.profile.rate = argc > 3 ? dect2::dtmb::Rate::R06 : dect2::dtmb::Rate::R08;
        config.tx.profile.mode2 = true;
        config.snrDb = std::atof(argv[2]);
    }
    dect2::dtmb::Signal signal(config, [](uint8_t* packet) {
        if (std::fread(packet, 188, 1, stdin) != 1) {
            std::rewind(stdin);
            if (std::fread(packet, 188, 1, stdin) != 1) std::exit(2);
        }
    });
    std::vector<dect2::cf32> samples(32768);
    for (int i = 0; i < 650; ++i) {
        signal.generate(samples.data(), samples.size());
        if (std::fwrite(samples.data(), sizeof(samples[0]), samples.size(), stdout) != samples.size())
            return 1;
    }
}
