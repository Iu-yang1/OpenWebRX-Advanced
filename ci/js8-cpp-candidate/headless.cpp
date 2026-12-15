// Experimental standalone adapter. Upstream decoder implementation is unmodified
// apart from exposing its synchronous worker entry point.
#include "JS8.hpp"
#include "commons.h"
#include <QCoreApplication>
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
#include <tuple>
#include <vector>

struct dec_data dec_data{};
struct specData specData{};
std::mutex fftw_mutex;
void owrx_headless_decode(JS8::Event::Emitter);

static unsigned u16(const unsigned char *p) {
    return unsigned(p[0]) | unsigned(p[1]) << 8;
}
static unsigned u32(const unsigned char *p) {
    return u16(p) | u16(p + 2) << 16;
}
static std::vector<int16_t> readWav(const std::string &path) {
    std::ifstream in(path, std::ios::binary);
    std::array<unsigned char,12> header{};
    if (!in.read(reinterpret_cast<char*>(header.data()), header.size()) ||
        std::string(reinterpret_cast<char*>(header.data()),4) != "RIFF" ||
        std::string(reinterpret_cast<char*>(header.data()+8),4) != "WAVE")
        throw std::runtime_error("invalid WAV header");
    bool format = false;
    std::vector<int16_t> data;
    std::array<unsigned char,8> chunk{};
    while (in.read(reinterpret_cast<char*>(chunk.data()), chunk.size())) {
        auto size = u32(chunk.data()+4);
        auto id = std::string(reinterpret_cast<char*>(chunk.data()),4);
        if (id == "fmt ") {
            if (size < 16 || size > 4096) throw std::runtime_error("invalid fmt chunk");
            std::vector<unsigned char> bytes(size);
            if (!in.read(reinterpret_cast<char*>(bytes.data()), size))
                throw std::runtime_error("truncated fmt");
            format = u16(bytes.data()) == 1 && u16(bytes.data()+2) == 1 &&
                     u32(bytes.data()+4) == 12000 && u16(bytes.data()+14) == 16;
        } else if (id == "data") {
            if (!format || size % 2 || size > JS8_RX_SAMPLE_SIZE * 2)
                throw std::runtime_error("expected mono 12 kHz signed PCM");
            std::vector<unsigned char> bytes(size);
            if (!in.read(reinterpret_cast<char*>(bytes.data()), size))
                throw std::runtime_error("truncated PCM");
            data.resize(size/2);
            for (size_t i=0; i<data.size(); ++i)
                data[i] = static_cast<int16_t>(u16(bytes.data()+2*i));
            break;
        } else {
            in.seekg(size, std::ios::cur);
        }
        if (size % 2) in.seekg(1, std::ios::cur);
    }
    if (data.empty()) throw std::runtime_error("missing PCM");
    return data;
}
int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    try {
        if (argc != 3) throw std::runtime_error("usage: owrx-js8-cpp A|B|C|E file.wav");
        std::string mode = argv[1];
        auto samples = readWav(argv[2]);
        int maxSamples = 0;
        auto &p = dec_data.params;
        if (mode == "A") {p.nsubmodes=1; maxSamples=15*12000; p.kszA=maxSamples;}
        else if (mode == "B") {p.nsubmodes=2; maxSamples=10*12000; p.kszB=maxSamples;}
        else if (mode == "C") {p.nsubmodes=4; maxSamples=6*12000; p.kszC=maxSamples;}
        else if (mode == "E") {p.nsubmodes=8; maxSamples=30*12000; p.kszE=maxSamples;}
        else throw std::runtime_error("unsupported mode");
        if (samples.size() > static_cast<size_t>(maxSamples))
            throw std::runtime_error("audio exceeds submode period");
        std::copy(samples.begin(), samples.end(), dec_data.d2);
        p.nutc=0; p.nfqso=1500; p.nfa=200; p.nfb=4000;
        p.newdat=true; p.kin=maxSamples;
        std::map<std::tuple<int,std::string,int>, JS8::Event::Decoded> decoded;
        int count=-1;
        owrx_headless_decode([&](const JS8::Event::Variant &event){
            if (const auto *frame=std::get_if<JS8::Event::Decoded>(&event)) {
                auto key=std::make_tuple(frame->mode,frame->data,frame->type);
                auto it=decoded.find(key);
                if (it==decoded.end() || it->second.snr<frame->snr) decoded.insert_or_assign(key,*frame);
            } else if (const auto *finished=std::get_if<JS8::Event::DecodeFinished>(&event)) {
                count=finished->decoded;
            }
        });
        for (const auto &[key,frame]: decoded)
            std::printf("%06d %3d %4.1f %4d %c  %-21s%d\n", frame.utc, frame.snr,
                        frame.xdt, int(frame.frequency+0.5f), mode[0], frame.data.c_str(), frame.type);
        std::printf("<DecodeFinished> %d\n", count);
        if (count<0 || count!=int(decoded.size())) throw std::runtime_error("event count mismatch");
        return 0;
    } catch(const std::exception &e) {
        std::cerr << e.what() << "\n";
        return 1;
    }
}
