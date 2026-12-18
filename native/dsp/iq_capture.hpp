#pragma once
#include <SoapySDR/Constants.h>
#include <SoapySDR/Errors.h>
#include <iostream>
#include <vector>
#include <chrono>
#include <cstdlib>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstring>
#include <fstream>
#include <thread>
#include <functional>
#include <unistd.h>
#include <nlohmann/json.hpp>

// One bounded three-second snapshot. The worker allocates and touches all pages
// before arming. Only the readStream thread writes the armed buffer.
class DriverCapture {
    using Json = nlohmann::json;
    enum State { Idle, Armed, Ready };
    std::atomic<State> state{Idle};
    std::atomic<bool> stopping{false};
    std::vector<unsigned char> bytes;
    size_t used = 0;
    int timeouts = 0, overflows = 0;
    long long first = -1, last = -1;
    std::thread worker;

    template<class T> void stats(Json& meta, double scale) {
        double sum[2] = {}, power = 0, peak = 0;
        size_t rails = 0, n = used / sizeof(T);
        for (size_t i = 0; i < n; ++i) {
            T value;
            std::memcpy(&value, bytes.data() + i * sizeof(T), sizeof(T));
            const double x = value / scale;
            sum[i % 2] += x;
            power += x*x;
            peak = std::max(peak, std::abs(x));
            rails += std::abs(x) >= 32767.0/32768;
        }
        if (n) {
            meta["dc_i"] = 2*sum[0]/n;
            meta["dc_q"] = 2*sum[1]/n;
            meta["rms"] = std::sqrt(2*power/n);
            meta["component_peak"] = peak;
            meta["near_full_scale_fraction"] = double(rails)/n;
        }
    }

    void loop(std::string format, std::function<std::string()> snapshot) {
        const char* dir = std::getenv("OWRX_IQ_DIR");
        const auto base = std::string(dir ? dir : "/var/lib/openwebrx") + "/iq-" + std::to_string(getpid());
        const auto request = base + ".request", active = base + ".active";
        const size_t stride = format == "CF32" ? 8 : 4;
        while (!stopping.load()) {
            std::this_thread::sleep_for(std::chrono::milliseconds(150));
            if (stopping || access(request.c_str(), F_OK) || rename(request.c_str(), active.c_str())) continue;
            try {
                Json meta = Json::parse(snapshot());
                meta.erase("serial");
                const double rate = meta.at("sample_rate_hz").get<double>();
                if (!(rate > 0 && rate <= 20000000)) throw std::runtime_error("Invalid IQ rate");
                bytes.resize(size_t(rate * 3) * stride);
                used = 0;
                first = last = -1;
                timeouts = overflows = 0;
                state = Armed;
                while (state == Armed && !stopping)
                    std::this_thread::sleep_for(std::chrono::milliseconds(25));
                if (state != Ready) break;
                meta["format"] = format;
                meta["samples"] = used / stride;
                meta["timeouts"] = timeouts;
                meta["overflows"] = overflows;
                meta["first_hardware_ns"] = first;
                meta["last_block_hardware_ns"] = last;
                if (stride == 8) stats<float>(meta, 1);
                else stats<int16_t>(meta, 32768);
                std::ofstream raw(active + "/samples.iq", std::ios::binary);
                raw.exceptions(std::ios::badbit | std::ios::failbit);
                raw.write(reinterpret_cast<const char*>(bytes.data()), used);
                raw.close();
                std::ofstream info(active + "/capture.json");
                info.exceptions(std::ios::badbit | std::ios::failbit);
                info << meta.dump(2);
                info.close();
                if (rename(active.c_str(), (base + ".done").c_str()))
                    throw std::runtime_error("Move previous IQ capture before recording again");
            } catch (const std::exception& e) {
                std::cerr << "Driver capture: " << e.what() << std::endl;
            }
            std::vector<unsigned char>().swap(bytes);
            state = Idle;
        }
    }
public:
    DriverCapture(std::string format, std::function<std::string()> snapshot)
        : worker(&DriverCapture::loop, this, format, snapshot) {}
    ~DriverCapture() { stopping = true; worker.join(); }
    void feed(const void* src, int count, size_t stride, int flags, long long timeNs) {
        if (state != Armed) return;
        if (count <= 0) {
            timeouts += count == SOAPY_SDR_TIMEOUT;
            overflows += count == SOAPY_SDR_OVERFLOW;
            return;
        }
        if (flags & SOAPY_SDR_HAS_TIME) {
            if (!used) first = timeNs;
            last = timeNs;
        }
        const size_t n = std::min(bytes.size()-used, size_t(count)*stride);
        std::memcpy(bytes.data()+used, src, n);
        used += n;
        if (used == bytes.size()) state = Ready;
    }
};
