"""Opt-in PCM stage telemetry; the probe does not modify the audio samples."""
from pathlib import Path
from compat import replace_required

LEVEL = r'''
namespace {
struct DrmPcmLevel {
    size_t count = 0;
    double sumsq = 0, peak = 0;
    void add(double x) {
        ++count;
        sumsq += x*x;
        peak = std::max(peak, std::abs(x));
    }
    void add(const CVector<_REAL>& x) {
        for (int i=0; i<x.Size(); ++i) add(x[i]);
    }
    void print(const char* label) const {
        std::cerr << " " << label << "_n=" << count
                  << " " << label << "_rms=" << (count ? std::sqrt(sumsq/count) : 0)
                  << " " << label << "_peak=" << peak;
    }
};
}
'''

def port_dream_pcm_probe(source: Path):
    audio = source / "src/sourcedecoders/AudioSourceDecoder.cpp"
    replace_required(audio, "#include <cmath>\n", "#include <cmath>\n#include <cstdlib>\n")
    replace_required(audio, "/* Implementation *************************************************************/",
        LEVEL + "\n/* Implementation *************************************************************/")
    replace_required(audio,
        "    int iResOutBlockSize = 0;\n    //cerr",
        "    int iResOutBlockSize = 0;\n"
        "    const bool tracePCM = eAudioCoding == CAudioParam::AC_xHE_AAC && std::getenv(\"OWRX_DRM_PCM_TRACE\") != nullptr;\n"
        "    DrmPcmLevel decoded, resampled, postprocessed, pcm16;\n"
        "    unsigned goodAU = 0, badAU = 0;\n"
        "    //cerr")
    replace_required(audio,
        "                const int decodedRate = codec->DecGetSampleRate();",
        "                if (tracePCM) { decoded.add(vecTempResBufInLeft); decoded.add(vecTempResBufInRight); }\n"
        "                const int decodedRate = codec->DecGetSampleRate();")
    replace_required(audio,
        "        /* Postprocessing of audio blocks, status informations -------------- */\n"
        "        ETypeRxStatus status = reverb.apply(bCurBlockOK, bCurBlockFaulty, vecTempResBufOutCurLeft, vecTempResBufOutCurRight);",
        "        if (tracePCM) {\n"
        "            if (bCurBlockOK) { ++goodAU; resampled.add(vecTempResBufOutCurLeft); resampled.add(vecTempResBufOutCurRight); }\n"
        "            else ++badAU;\n"
        "        }\n"
        "        /* Postprocessing of audio blocks, status informations -------------- */\n"
        "        ETypeRxStatus status = reverb.apply(bCurBlockOK, bCurBlockFaulty, vecTempResBufOutCurLeft, vecTempResBufOutCurRight);\n"
        "        if (tracePCM) { postprocessed.add(vecTempResBufOutCurLeft); postprocessed.add(vecTempResBufOutCurRight); }")
    replace_required(audio,
        "    }\n}\n\nvoid\nCAudioSourceDecoder::InitInternal",
        "    }\n"
        "    if (tracePCM) {\n"
        "        for (int i=0; i<iOutputBlockSize; ++i) pcm16.add((*pvecOutputData)[i]);\n"
        "        std::cerr << \"DRM PCM trace: parse=\" << bGoodValues << \" good=\" << goodAU << \" bad=\" << badAU\n"
        "                  << \" in_rate=\" << inputSampleRate << \" out_rate=\" << outputSampleRate;\n"
        "        decoded.print(\"decoded\"); resampled.print(\"resampled\");\n"
        "        postprocessed.print(\"post\"); pcm16.print(\"pcm16\");\n"
        "        std::cerr << std::endl;\n"
        "    }\n}\n\nvoid\nCAudioSourceDecoder::InitInternal")

RESAMPLER_TEST = r'''
#include "resample/speexresampler.h"
#include <cassert>
#include <cmath>
#include <iostream>

int main() {
    // Exercise the pinned Dream wrapper and the real libspeexdsp, not a mock.
    SpeexResampler resampler;
    resampler.Init(2048, 48000.0/32000.0);
    CVector<_REAL> input(2048, 0.0), output(3072, 0.0);
    double ss = 0, prev = 0;
    size_t n = 0, crossings = 0;
    for (int block=0; block<32; ++block) {
        for (int i=0; i<2048; ++i)
            input[i] = 10000.0*std::sin(2.0*3.14159265358979323846*1000.0*(block*2048+i)/32000.0);
        resampler.Resample(input, output);
        assert(output.Size()==3072);
        if (block<2) continue; // remove startup filter delay
        for (int i=0; i<3072; ++i) {
            const double x=output[i];
            assert(std::isfinite(x));
            ss += x*x;
            if (prev<=0 && x>0) ++crossings;
            prev=x;
            ++n;
        }
    }
    const double rms=std::sqrt(ss/n);
    const double hz=48000.0*crossings/n;
    std::cout << "Dream Speex 32000 -> 48000: samples=" << n
              << " rms=" << rms << " frequency=" << hz << " Hz\n";
    assert(n == 30*3072);
    assert(rms > 6500 && rms < 7600);
    assert(hz > 995 && hz < 1005);
}
'''
