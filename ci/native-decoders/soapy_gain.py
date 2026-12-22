"""Patch only the pinned private Soapy connector; keep system connectors untouched."""
from pathlib import Path
import runpy
from csdr_exec import replace


def port(source):
    header = source / "include/owrx/connector.hpp"
    replace(header, "            virtual void applyChange(std::string key, std::string value);",
            """            virtual void applyChange(std::string key, std::string value);
            virtual std::string queryGainState() { return "{\\"supported\\":false}"; }""")
    iq = source / "src/lib/iq_connection.cpp"
    replace(iq, "#include <cstring>", "#include <cstring>\n#include <cerrno>")
    replace(iq, """            sent = send(sock, reader->getReadPointer(), available * sizeof(T), MSG_NOSIGNAL);
            reader->advance(available);
            if (sent <= 0) {
                run = false;
            }""", """            const char* data = reinterpret_cast<const char*>(reader->getReadPointer());
            size_t remaining = available * sizeof(T);
            while (remaining) {
                sent = send(sock, data, remaining, MSG_NOSIGNAL);
                if (sent < 0 && errno == EINTR) continue;
                if (sent <= 0) { run = false; break; }
                data += sent;
                remaining -= sent;
            }
            if (!run) break;
            reader->advance(available);""")
    control = source / "src/lib/control_connection.cpp"
    replace(control, "#include <iostream>", "#include <iostream>\n#include <unistd.h>\n#include <cerrno>")
    replace(control, "        uint8_t buf[256];", "        uint8_t buf[256];\n        std::string message;")
    replace(control, "                std::string message = std::string(reinterpret_cast<char const*>(&buf), read_bytes);",
            """                message.append(reinterpret_cast<char const*>(&buf), read_bytes);
                if (message.size() > 65536) break;""")
    replace(control, "                    connector->applyChange(key, value);", """                    if (key == "gain_query") {
                        std::string reply = value + ":" + connector->queryGainState() + "\\n";
                        size_t offset = 0;
                        while (offset < reply.size()) {
                            ssize_t sent = send(control_sock, reply.data()+offset, reply.size()-offset, MSG_NOSIGNAL);
                            if (sent < 0 && errno == EINTR) continue;
                            if (sent <= 0) { run = false; break; }
                            offset += sent;
                        }
                    } else {
                        connector->applyChange(key, value);
                    }""")
    replace(control, '        std::cout << "control connection ended" << std::endl;',
            '        close(control_sock);\n        std::cout << "control connection ended" << std::endl;')
    header = source / "src/app/soapy_connector.hpp"
    replace(header, "        virtual void applyChange(std::string key, std::string value) override;",
            """        virtual void applyChange(std::string key, std::string value) override;
        std::string queryGainState() override;
    private:
        int airspyLevel = -1;
        void setAirspyLevel(int level);""")
    cpp = source / "src/app/soapy_connector.cpp"
    replace(cpp, "#include <vector>", "#include <vector>\n#include <nlohmann/json.hpp>")
    capture = Path(__file__).resolve().parents[2] / "native/dsp/iq_capture.hpp"
    vga = capture.with_name("airspy_vga.hpp")
    (cpp.parent / vga.name).write_bytes(vga.read_bytes())
    replace(cpp, '#include <algorithm>', '#include <algorithm>\n#include <chrono>\n#include "airspy_vga.hpp"')
    (cpp.parent / capture.name).write_bytes(capture.read_bytes())
    replace(cpp, "#include <vector>", '#include <vector>\n#include "iq_capture.hpp"')
    # Generate the native control table from the same data as the manual presets.
    preset = runpy.run_path(str(capture.parents[2] / "owrx/hardware_gain.py"))["airspy_preset"]
    rows = []
    for level in range(22):
        stages = preset("linearity", level)
        rows.append("{%d,%d,%d}" % (stages["LNA"], stages["MIX"], stages["VGA"]))
    replace(cpp, "int SoapyConnector::read() {", """
void SoapyConnector::setAirspyLevel(int level) {
    static const int table[22][3] = {""" + ",".join(rows) + """};
    static const char* names[] = {"LNA", "MIX", "VGA"};
    // Apply reductions first to avoid a transient gain spike.
    for (int pass = 0; pass < 2; ++pass) {
        for (int i = 0; i < 3; ++i) {
            int before = airspyLevel < 0 ? -1 : table[airspyLevel][i];
            int after = table[level][i];
            if (before != after && (after > before) == (pass == 1))
                dev->setGain(SOAPY_SDR_RX, channel, names[i], after);
        }
    }
    airspyLevel = level;
}

int SoapyConnector::read() {""")
    replace(cpp, "\n        dev->activateStream(stream);", """
        dev->activateStream(stream);
        const auto driver = dev->getDriverKey();
        const bool airspy = driver == "Airspy" || driver == "airspy";
        AirspyGain loop;
        DriverCapture capture(format, [this]() { return queryGainState(); });
        const size_t stride = SoapySDR::formatToSize(format);""")
    replace(cpp, "            if (samples_read > 0) {", """            capture.feed(buf, samples_read, stride, flags, timeNs);
            if (samples_read > 0) {
                if (airspy) {
                    using namespace std::chrono;
                    auto now = duration_cast<milliseconds>(steady_clock::now().time_since_epoch()).count();
                    bool ready = format == SOAPY_SDR_CF32
                        ? loop.feed(static_cast<const float*>(buf), samples_read, 1.0f, now)
                        : loop.feed(static_cast<const int16_t*>(buf), samples_read, 1.0f/32768, now);
                    if (ready) {
                        std::lock_guard<std::mutex> lock(devMutex);
                        const int next = loop.step(airspyLevel, now);
                        if (next != airspyLevel) setAirspyLevel(next);
                    }
                }""")
    anchor = "void SoapyConnector::applyChange(std::string key, std::string value) {"
    replace(cpp, anchor, """std::string SoapyConnector::queryGainState() {
    std::lock_guard<std::mutex> lock(devMutex);
    using nlohmann::json;
    json result = {{"supported", false}};
    if (dev == nullptr) return result.dump();
    try {
        result["hardware"] = dev->getHardwareKey();
        result["driver"] = dev->getDriverKey();
        try {
            auto info = dev->getHardwareInfo();
            auto serial = info.find("serial");
            if (serial != info.end()) result["serial"] = serial->second;
        } catch (const std::exception&) {}
        result["frequency"] = dev->getFrequency(SOAPY_SDR_RX, channel);
        // Optional reference metadata must not disable legacy gain readback.
        try {
            result["sample_rate_hz"] = dev->getSampleRate(SOAPY_SDR_RX, channel);
            result["antenna"] = dev->getAntenna(SOAPY_SDR_RX, channel);
            result["channel"] = channel;
            result["bandwidth_hz"] = dev->getBandwidth(SOAPY_SDR_RX, channel);
        } catch (const std::exception&) {}
        result["agc_supported"] = dev->hasGainMode(SOAPY_SDR_RX, channel);
        if (result["agc_supported"] == true)
            result["agc"] = dev->getGainMode(SOAPY_SDR_RX, channel);
        if (result["driver"] == "Airspy" || result["driver"] == "airspy")
        {
            result["hardware_agc"] = result.value("agc", false);
            result["auto_level"] = airspyLevel;
            if (airspyLevel >= 0) result["agc"] = true;
        }
        result["gains"] = json::object();
        for (const auto &name : dev->listGains(SOAPY_SDR_RX, channel)) {
            if (name == "CURRENT") {
                result["gains"][name] = {{"value", dev->getGain(SOAPY_SDR_RX, channel, name)}, {"read_only", true}};
                continue;
            }
            auto range = dev->getGainRange(SOAPY_SDR_RX, channel, name);
            result["gains"][name] = {{"value", dev->getGain(SOAPY_SDR_RX, channel, name)},
                                     {"min", range.minimum()}, {"max", range.maximum()}, {"step", range.step()}};
        }
        result["settings"] = json::object();
        result["frontend_settings"] = json::object();
        for (const auto &setting : dev->getSettingInfo()) {
            if (setting.key == "if_mode" || setting.key == "hdr_ctrl" || setting.key == "rfnotch_ctrl" ||
                setting.key == "dabnotch_ctrl" || setting.key == "amnotch_ctrl" || setting.key == "biasT_ctrl" || setting.key == "rspduo_mode" ||
                setting.key == "biastee" || setting.key == "bitpack") {
                try {
                    result["frontend_settings"][setting.key] = dev->readSetting(setting.key);
                } catch (const std::exception&) {
                    result["frontend_settings"][setting.key] = nullptr;
                }
            }
            if (setting.key != "rfgain_sel" && setting.key != "agc_setpoint") continue;
            try {
                result["settings"][setting.key] = {{"value", dev->readSetting(setting.key)},
                    {"min", setting.range.minimum()}, {"max", setting.range.maximum()}, {"options", setting.options}};
            } catch (const std::exception& e) {
                result["settings"][setting.key] = {{"error", e.what()}};
            }
        }
        result["supported"] = true;
    } catch (const std::exception& e) {
        result["error"] = e.what();
    }
    return result.dump();
}

""" + anchor)
    replace(cpp, '    if (key == "antenna") {\n        antenna = value;',
            """    if (key == "rfgr") {
        std::lock_guard<std::mutex> lock(devMutex);
        try {
            if (dev != nullptr) dev->setGain(SOAPY_SDR_RX, channel, "RFGR", std::stod(value));
        } catch (const std::exception& e) {
            std::cerr << "RFGR update failed: " << e.what() << std::endl;
        }
        return;
    }
    if (key == "antenna") {
        antenna = value;""")
    replace(cpp, "    SimpleGainSpec* simple_gain;", """    airspyLevel = -1;
    SimpleGainSpec* simple_gain;""")
    replace(cpp, "            for (const auto &p : gains) {", """            if (gains.size() == 1 && gains.count("HWAGC") &&
                    (dev->getDriverKey() == "Airspy" || dev->getDriverKey() == "airspy")) {
                dev->setGain(SOAPY_SDR_RX, channel, "VGA", 10);
                dev->setGainMode(SOAPY_SDR_RX, channel, true);
                return 0;
            }
            for (const auto &p : gains) {""")
    replace(cpp, "\n            dev->setGainMode(SOAPY_SDR_RX, channel, true);", """
            const auto driver = dev->getDriverKey();
            if (driver == "Airspy" || driver == "airspy") {
                dev->setGainMode(SOAPY_SDR_RX, channel, false);
                setAirspyLevel(14);
                return 0;
            } else if (driver == "AirspyHF" || driver == "airspyhf") {
                // Restore SoapyAirspyHF startup settings after a manual override.
                for (const auto &stage : dev->listGains(SOAPY_SDR_RX, channel)) {
                    if (stage == "LNA") dev->setGain(SOAPY_SDR_RX, channel, stage, 0);
                    if (stage == "RF") dev->setGain(SOAPY_SDR_RX, channel, stage, -24);
                }
            }
            dev->setGainMode(SOAPY_SDR_RX, channel, true);""")
    # Private executable, not a replacement for libowrx-connector or soapy_connector.
    (source / "CMakeLists.txt").write_text("""cmake_minimum_required(VERSION 3.15)
project(owrx_advanced_soapy LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 11)
find_package(Threads REQUIRED)
find_package(Csdr 0.18 REQUIRED)
find_package(SoapySDR 0.5 REQUIRED)
add_executable(soapy_connector_advanced
    src/app/soapy_connector.cpp src/lib/connector.cpp src/lib/iq_connection.cpp
    src/lib/rtl_tcp_connection.cpp src/lib/control_connection.cpp src/lib/gainspec.cpp)
target_include_directories(soapy_connector_advanced PRIVATE include ${SoapySDR_INCLUDE_DIRS})
target_compile_definitions(soapy_connector_advanced PRIVATE VERSION="0.6.5-advanced")
target_link_libraries(soapy_connector_advanced PRIVATE Csdr::csdr++ ${SoapySDR_LIBRARIES} Threads::Threads)
""")


if __name__ == "__main__":
    import sys
    port(Path(sys.argv[1]))
