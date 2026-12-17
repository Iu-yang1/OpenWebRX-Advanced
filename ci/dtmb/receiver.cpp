#include "dect2/dtmb/dtmb_rx.h"
#include <cstdio>
#include <sstream>
#include <cmath>
#include <cstdlib>
#include <vector>

static void report(const dect2::DtmbTelemetry& t) {
    if (std::isfinite(t.snrDb) && std::isfinite(t.merDb)) {
        std::fprintf(stderr, "metrics [%.2f,%.2f,%llu,%llu,%llu,%llu,%d,%d,%d,%d,%d]\n",
            t.snrDb, t.merDb, (unsigned long long)t.blocksOk,
            (unsigned long long)t.blocksBad, (unsigned long long)t.cwDropped,
            (unsigned long long)t.bchCorrected, t.header, t.carriers,
            t.mapping, t.rate, t.interleaver);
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
    if (argc != 4 && argc != 5) return 2;
    const double rate = std::atof(argv[1]);
    const double offset = argc == 5 ? std::atof(argv[4]) : 0;
    if (rate <= 0 || std::abs(offset) * 2 + std::atof(argv[2]) * 1e6 > rate) return 2;
    const auto step = std::polar(1.0, -2 * std::acos(-1.0) * offset / rate);
    std::complex<double> phase(1, 0);
    dect2::DtmbReceiver rx;
    rx.setDecoderThreads(std::atoi(argv[3]));
    rx.configure(std::atof(argv[1]), std::atof(argv[2]));
    if (!rx.ready()) return 3;
    rx.setPacketCallback([](const uint8_t* data, size_t count, double) {
        if (std::fwrite(data, 188, count, stdout) != count) std::exit(4);
        std::fflush(stdout);
    });
    std::vector<dect2::cf32> block(32768);
    dect2::DtmbTelemetry t;
    uint64_t seq = 0;
    while (auto n = std::fread(block.data(), sizeof(block[0]), block.size(), stdin)) {
        if (offset != 0) {
            for (size_t i = 0; i < n; ++i) {
                block[i] *= dect2::cf32(phase);
                phase *= step;
            }
            phase /= std::abs(phase);
        }
        rx.feed(block.data(), n);
        if (rx.telemetry(t, seq)) {
            seq = t.seq;
            report(t);
            std::fprintf(stderr, "Lock %d | %s | %.1f dBFS | %.2f Mbps | C/N %.1f dB | MER %.1f dB | CFO %.0f Hz | clock %.1f ppm | FEC %llu good %llu bad\n",
                t.state, t.onGpu ? "GPU" : "CPU", t.levelDbfs, t.netMbps, t.snrDb, t.merDb, t.cfoHz, t.clockPpm,
                (unsigned long long)t.blocksOk, (unsigned long long)t.blocksBad);
        }
    }
    rx.flush();
    return std::ferror(stdin) ? 1 : 0;
}
