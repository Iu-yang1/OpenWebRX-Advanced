#include "dect2/dtmb/dtmb_rx.h"
#include <cstdio>
#include <algorithm>
#include <sstream>
#include <cmath>
#include <cstdlib>
#include <vector>

static void report(const dect2::DtmbTelemetry& t) {
    if (std::isfinite(t.snrPnDb) && std::isfinite(t.merDb)) {
        std::fprintf(stderr, "metrics [%.2f,%.2f,%llu,%llu,%llu,%llu,%d,%d,%d,%d,%d,%d,%llu,%llu,%d,%d,%.3f,%.2f,%.2f,%.2f]\n",
            t.snrPnDb, t.merDb, (unsigned long long)t.blocksOk,
            (unsigned long long)t.blocksBad, (unsigned long long)t.cwDropped,
            (unsigned long long)t.bchCorrected, t.header, t.carriers,
            t.mapping, t.rate, t.interleaver, int(t.autoWidthMhz),
            (unsigned long long)t.cwSkipped, (unsigned long long)t.packets, int(t.tsLock), int(t.gpuAvailable),
            t.siScore, t.echoSpanUs, t.frameLossPct, t.ldpcIter);
    }
    std::ostringstream line;
    line << "plot " << t.cirFirst << " ";
    for (const auto& cell : t.cells) {
        if (std::isfinite(cell.real()) && std::isfinite(cell.imag()))
            line << cell.real() << "," << cell.imag() << " ";
    }
    line << "|";
    for (auto tap : t.cirDb) line << " " << (std::isfinite(tap) ? tap : -100);
    line << "\n";
    std::fputs(line.str().c_str(), stderr);
}

int main(int argc, char** argv) {
    if (argc < 4 || argc > 6) return 2;
    const double rate = std::atof(argv[1]);
    const double offset = argc >= 5 ? std::atof(argv[4]) : 0;
    const int width = std::atoi(argv[2]);
    if (width != 0 && width != 6 && width != 8) return 2;
    const int initial = width ? width : (rate - std::abs(offset) * 2 >= 8e6 ? 8 : 6);
    if (std::abs(offset) * 2 + initial * 1e6 > rate) return 2;
    const auto step = std::polar(1.0, -2 * std::acos(-1.0) * offset / rate);
    std::complex<double> phase(1, 0);
    dect2::DtmbReceiver rx;
    // Zero in the Web UI means use OnAir's default, not its synchronous test path.
    const int threads = std::atoi(argv[3]);
    if (threads > 0) rx.setDecoderThreads(threads);
    rx.setComputeMode(argc == 6 ? std::atoi(argv[5]) : 2);
    rx.setAutoWidth(width == 0);
    rx.configure(rate, initial);
    if (!rx.ready()) return 3;
    // Batch callbacks instead of flushing stdout for every decoded codeword.
    static char tsBuffer[188 * 64];
    std::setvbuf(stdout, tsBuffer, _IOFBF, sizeof(tsBuffer));
    rx.setPacketCallback([](const uint8_t* data, size_t count, double) {
        if (std::fwrite(data, 188, count, stdout) != count) std::exit(4);
    });
    std::vector<dect2::cf32> block(32768);
    dect2::DtmbTelemetry t;
    uint64_t seq = 0, stalled = 0, previousPackets = 0, previousBad = 0;
    unsigned attempts = 0;
    while (auto n = std::fread(block.data(), sizeof(block[0]), block.size(), stdin)) {
        if (offset != 0) {
            for (size_t i = 0; i < n; ++i) {
                block[i] *= dect2::cf32(phase);
                phase *= step;
            }
            phase /= std::abs(phase);
        }
        rx.feed(block.data(), n);
        stalled += n;
        if (rx.telemetry(t, seq)) {
            seq = t.seq;
            // Reacquire a stale PN/SI solution only after sustained failures.
            // Throttled probes are not counted as failed codewords.
            if (t.tsLock || t.packets != previousPackets || !t.siOk ||
                t.blocksBad <= previousBad) {
                stalled = 0;
                if (t.tsLock) attempts = 0;
            } else if (stalled >= rate * (3u << std::min(attempts, 2u))) {
                rx.reset();
                stalled = 0;
                ++attempts;
                std::fprintf(stderr, "Reacquiring DTMB after sustained FEC failure (%u)\n", attempts);
            }
            previousPackets = t.packets;
            previousBad = t.blocksBad;
            report(t);
            std::fprintf(stderr, "Lock %d | %s | %.1f dBFS | %.2f Mbps | C/N %.1f dB | MER %.1f dB | CFO %.0f Hz | clock %.1f ppm | FEC %llu good %llu bad\n",
                t.state, t.onGpu ? "GPU" : "CPU", t.levelDbfs, t.netMbps, t.snrPnDb, t.merDb, t.cfoHz, t.clockPpm,
                (unsigned long long)t.blocksOk, (unsigned long long)t.blocksBad);
        }
    }
    rx.flush();
    if (std::fflush(stdout)) return 4;
    return std::ferror(stdin) ? 1 : 0;
}
