// Enumerate OnAir's transmitter profiles. This is an interoperability test, not certification.
#include "dect2/dtmb/dtmb_gen.h"
#include "dect2/dtmb/dtmb_rx.h"
#include <cstdio>
#include <cstdlib>
#include <vector>

using namespace dect2;
using namespace dect2::dtmb;

struct Mode { int carriers; Header header; bool rotate; };
constexpr Mode modes[] = {
    {1, Header::Pn595, false}, {3780, Header::Pn595, false},
    {3780, Header::Pn420, false}, {3780, Header::Pn420, true},
    {3780, Header::Pn945, false}, {3780, Header::Pn945, true}
};

int main(int argc, char** argv) {
    const int width = argc > 1 ? std::atoi(argv[1]) : 8;
    if (width != 6 && width != 8) return 2;
    int failures = 0;
    puts("MHz,carriers,pn,rotate,si,packets,corrupt,gaps");
    for (const auto& mode : modes) {
        for (int si = 3; si <= 24; ++si) {
            SignalConfig sc;
            sc.symbolRate = symbolRateFor(width);
            sc.snrDb = 160;
            sc.tx.header = mode.header;
            sc.tx.phaseRotate = mode.rotate;
            sc.tx.carriers = mode.carriers;
            if (!profileFromSi(si, sc.tx.profile) || siIndex(sc.tx.profile) != si) return 2;
            Signal signal(sc, testPacketSource(1));
            unsigned good = 0, corrupt = 0, gaps = 0;
            uint32_t next = 0;
            DtmbReceiver rx;
            rx.setDecoderThreads(0);
            rx.setComputeMode(0);
            rx.configure(sc.rate, width);
            rx.setPacketCallback([&](const uint8_t* data, size_t count, double) {
                for (size_t i = 0; i < count; ++i) {
                    uint32_t n = UINT32_MAX;
                    if (!checkTestPacket(data + 188*i, 1, &n)) { ++corrupt; continue; }
                    if (good && n != next) ++gaps;
                    next = n + 1;
                    ++good;
                }
            });
            std::vector<cf32> iq(32768);
            for (int i = 0; i < 460; ++i) {
                signal.generate(iq.data(), iq.size());
                rx.feed(iq.data(), iq.size());
            }
            rx.flush();
            printf("%d,%d,%d,%d,%d,%u,%u,%u\n", width, mode.carriers,
                   headerInfo(mode.header).length, mode.rotate, si, good, corrupt, gaps);
            fflush(stdout);
            if (good < 100 || corrupt || gaps) ++failures;
        }
    }
    return failures ? 1 : 0;
}
