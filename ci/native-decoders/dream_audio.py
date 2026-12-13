"""Repair Dream's FDK PCM capacity and dynamic decoded sample-rate contract."""

from pathlib import Path
from compat import replace_required


DECODE = r'''CAudioCodec::EDecError FdkAacCodec::Decode(const vector<uint8_t>& audio_frame, uint8_t aac_crc_bits, CVector<_REAL>& left, CVector<_REAL>& right)
{
    if (hDecoder == nullptr || audio_frame.empty())
        return CAudioCodec::DECODER_ERROR_UNKNOWN;

    writeFile(audio_frame);
    vector<uint8_t> data;
    UCHAR* pData;
    UINT bufferSize;
    if (bUsac) {
        pData = const_cast<uint8_t*>(audio_frame.data());
        bufferSize = UINT(audio_frame.size());
    } else {
        data.reserve(audio_frame.size() + 1);
        data.push_back(aac_crc_bits);
        data.insert(data.end(), audio_frame.begin(), audio_frame.end());
        pData = data.data();
        bufferSize = UINT(data.size());
    }
    UINT bytesValid = bufferSize;
    AAC_DECODER_ERROR err = aacDecoder_Fill(hDecoder, &pData, &bufferSize, &bytesValid);
    if (err != AAC_DEC_OK || bytesValid != 0)
        return CAudioCodec::DECODER_ERROR_UNKNOWN;

    // FDK's third argument is the actual capacity in PCM samples, not the
    // previous frame's length. USAC may report zero channels before its first
    // frame, and an in-band configuration can change the frame dimensions.
    const size_t capacity = sizeof(decode_buf) / sizeof(decode_buf[0]);
    err = aacDecoder_DecodeFrame(hDecoder, decode_buf, int(capacity), 0);
    if (err != AAC_DEC_OK) {
        if (err != AAC_DEC_CRC_ERROR && err != AAC_DEC_NOT_ENOUGH_BITS)
            cerr << "FDK AAC decode error: " << hex << int(err) << dec << endl;
        return CAudioCodec::DECODER_ERROR_UNKNOWN;
    }

    // Read the dimensions and PCM sample rate only AFTER successful decode.
    const CStreamInfo* pinfo = aacDecoder_GetStreamInfo(hDecoder);
    if (!pinfo || pinfo->frameSize <= 0 || pinfo->numChannels <= 0 ||
        pinfo->sampleRate <= 0 ||
        size_t(pinfo->frameSize) > capacity / size_t(pinfo->numChannels))
        return CAudioCodec::DECODER_ERROR_UNKNOWN;

    if (decodedSampleRate != pinfo->sampleRate) {
        decodedSampleRate = pinfo->sampleRate;
        cerr << "DRM PCM: " << decodedSampleRate << " Hz, "
             << pinfo->numChannels << " channel(s), "
             << pinfo->frameSize << " samples/frame" << endl;
    }
    left.Init(pinfo->frameSize, 0.0);
    right.Init(pinfo->frameSize, 0.0);
    for (int i = 0; i < pinfo->frameSize; ++i) {
        const size_t offset = size_t(i) * size_t(pinfo->numChannels);
        if (pinfo->numChannels == 1) {
            left[i] = right[i] = _REAL(decode_buf[offset]) / 2.0;
        } else {
            left[i] = _REAL(decode_buf[offset]);
            right[i] = _REAL(decode_buf[offset + 1]);
        }
    }
    return CAudioCodec::DECODER_ERROR_OK;
}
'''


def port_dream_audio(source: Path):
    root = source / "src/sourcedecoders"
    codec = root / "fdk_aac_codec.cpp"
    header = root / "fdk_aac_codec.h"
    base = root / "AudioCodec.h"
    audio = root / "AudioSourceDecoder.cpp"

    replace_required(codec,
        "    LIB_INFO info[12];\n    memset(info, 0, sizeof(info));",
        "    LIB_INFO info[FDK_MODULE_LAST] = {};\n    inf = {};")
    replace_required(codec,
        "for(int i=0; info[i].module_id!=FDK_NONE && i<12; i++)",
        "for(int i=0; i<FDK_MODULE_LAST; i++)")
    replace_required(header, "    int16_t decode_buf[13840];",
        "    // FDK documents up to 4096 samples/channel for USAC.\n"
        "    INT_PCM decode_buf[8 * 4096];\n"
        "    int decodedSampleRate = 0;")
    replace_required(base, "    virtual void DecClose() = 0;",
        "    // Zero means this codec uses the rate returned by DecOpen.\n"
        "    virtual int DecGetSampleRate() const { return 0; }\n"
        "    virtual void DecClose() = 0;")
    replace_required(header, "    virtual void DecClose();",
        "    int DecGetSampleRate() const override { return decodedSampleRate; }\n"
        "    virtual void DecClose();")
    replace_required(codec, "    hDecoder = aacDecoder_Open (TRANSPORT_TYPE::TT_DRM, 3);",
        "    DecClose();\n"
        "    decodedSampleRate = 0;\n"
        "    bUsac = AudioParam.eAudioCoding == CAudioParam::AC_xHE_AAC;\n"
        "    hDecoder = aacDecoder_Open(TRANSPORT_TYPE::TT_DRM, 1);")
    replace_required(codec, "    case CAudioParam::AS_12KHZ:\n        iDefaultSampleRate = 12000;",
        "    case CAudioParam::AS_9_6KHZ: iDefaultSampleRate = 9600; break;\n"
        "    case CAudioParam::AS_16KHZ: iDefaultSampleRate = 16000; break;\n"
        "    case CAudioParam::AS_19_2KHZ: iDefaultSampleRate = 19200; break;\n"
        "    case CAudioParam::AS_32KHZ: iDefaultSampleRate = 32000; break;\n"
        "    case CAudioParam::AS_38_4KHZ: iDefaultSampleRate = 38400; break;\n"
        "    case CAudioParam::AS_48KHZ: iDefaultSampleRate = 48000; break;\n"
        "    case CAudioParam::AS_12KHZ:\n        iDefaultSampleRate = 12000;")
    replace_required(codec, "    t9 = &type9[0];",
        "    if (type9.empty()) { DecClose(); iAudioSampleRate = iDefaultSampleRate; return false; }\n"
        "    t9 = type9.data();")
    replace_required(codec, "            return true;// TODO",
        "            DecClose();\n            return false;")
    replace_required(codec, "        iAudioSampleRate = pinfo->extSamplingRate;",
        "        iAudioSampleRate = pinfo->sampleRate > 0 ? pinfo->sampleRate : pinfo->extSamplingRate;")
    replace_required(codec,
        "    iAudioSampleRate = iDefaultSampleRate;  // get from AudioParam if codec couldn't get it\n    return true; // TODO",
        "    cerr << \"FDK AAC configuration failed: \" << hex << int(err) << dec << endl;\n"
        "    DecClose();\n    iAudioSampleRate = iDefaultSampleRate;\n    return false;")
    text = codec.read_text()
    start = text.index("CAudioCodec::EDecError FdkAacCodec::Decode(")
    end = text.index("\nvoid\nFdkAacCodec::DecClose()", start)
    codec.write_text(text[:start] + DECODE + text[end:])

    # Always decode into the source-rate buffers, then decide whether the
    # just-decoded PCM actually requires resampling. The first USAC frame can
    # reveal a different rate from DecOpen's tentative value.
    replace_required(audio,
        "            uint8_t aac_crc_bits;\n"
        "            pAudioSuperFrame->getFrame(audio_frame, aac_crc_bits, j);\n"
        "            if(inputSampleRate != outputSampleRate) {\n"
        "                eDecError = codec->Decode(audio_frame, aac_crc_bits, vecTempResBufInLeft, vecTempResBufInRight);\n"
        "                if(eDecError==CAudioCodec::DECODER_ERROR_OK) {",
        "            uint8_t aac_crc_bits = 0;\n"
        "            pAudioSuperFrame->getFrame(audio_frame, aac_crc_bits, j);\n"
        "            eDecError = codec->Decode(audio_frame, aac_crc_bits, vecTempResBufInLeft, vecTempResBufInRight);\n"
        "            if(eDecError==CAudioCodec::DECODER_ERROR_OK) {\n"
        "                const int decodedRate = codec->DecGetSampleRate();\n"
        "                const bool rateChanged = decodedRate > 0 && decodedRate != inputSampleRate;\n"
        "                if (rateChanged) inputSampleRate = decodedRate;\n"
        "                if(inputSampleRate != outputSampleRate) {")
    replace_required(audio,
        "                    if(iResOutBlockSize != vecTempResBufOutCurLeft.Size()) {",
        "                    if(rateChanged || init_LPF || iResOutBlockSize != vecTempResBufOutCurLeft.Size()) {")
    replace_required(audio,
        "                    ResampleObjR.Resample(vecTempResBufInRight, vecTempResBufOutCurRight);\n"
        "                }\n"
        "            }\n"
        "            else {\n"
        "                eDecError = codec->Decode(audio_frame, aac_crc_bits, vecTempResBufOutCurLeft, vecTempResBufOutCurRight);\n"
        "            }",
        "                    ResampleObjR.Resample(vecTempResBufInRight, vecTempResBufOutCurRight);\n"
        "                } else {\n"
        "                    const int n = vecTempResBufInLeft.Size();\n"
        "                    vecTempResBufOutCurLeft.Init(n, 0.0);\n"
        "                    vecTempResBufOutCurRight.Init(n, 0.0);\n"
        "                    for (int i = 0; i < n; ++i) {\n"
        "                        vecTempResBufOutCurLeft[i] = vecTempResBufInLeft[i];\n"
        "                        vecTempResBufOutCurRight[i] = vecTempResBufInRight[i];\n"
        "                    }\n"
        "                    if (rateChanged) init_LPF = true;\n"
        "                }\n"
        "            }")
    replace_required(audio, "        codec->DecOpen(service.AudioParam, inputSampleRate);",
        "        // The null codec intentionally returns false for unsupported audio.\n"
        "        // Keep metadata available; failed real codec opens must not be used.\n"
        "        if (!codec->DecOpen(service.AudioParam, inputSampleRate) && codec->CanDecode(eAudioCoding))\n"
        "            throw CInitErr(ET_AUDDECODER);\n"
        "        init_LPF = true;\n        do_LPF = false;")
