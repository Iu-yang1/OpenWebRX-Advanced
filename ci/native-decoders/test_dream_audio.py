"""Compile the production decoder body with a mock that changes StreamInfo after decode."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from dream_audio import DECODE


class TestDreamAudio(unittest.TestCase):
    def test_usac_capacity_and_post_decode_stream_info(self):
        stub = r'''
#include <cassert>
#include <cstdint>
#include <cstddef>
#include <iostream>
#include <vector>
using namespace std;
using UINT = unsigned;
using UCHAR = unsigned char;
using INT_PCM = int16_t;
using _REAL = double;
enum AAC_DECODER_ERROR { AAC_DEC_OK, AAC_DEC_CRC_ERROR, AAC_DEC_NOT_ENOUGH_BITS, AAC_DEC_UNKNOWN };
struct CStreamInfo { int frameSize=0, numChannels=0, sampleRate=0; };
static CStreamInfo info;
static int nextFrame = 4096, nextChannels = 2, nextRate = 48000;
static bool failDecode = false;
static vector<uint8_t> fed;
static AAC_DECODER_ERROR aacDecoder_Fill(void*, UCHAR** data, UINT* size, UINT* valid) {
    fed.assign(*data, *data+*size); *valid=0; return AAC_DEC_OK;
}
static AAC_DECODER_ERROR aacDecoder_DecodeFrame(void*, INT_PCM* out, int capacity, int) {
    assert(capacity == 8*4096);
    if (failDecode) return AAC_DEC_NOT_ENOUGH_BITS;
    info = {nextFrame, nextChannels, nextRate};
    for(int i=0; i<nextFrame*nextChannels; ++i) out[i]=INT_PCM(i%1000+10);
    return AAC_DEC_OK;
}
static CStreamInfo* aacDecoder_GetStreamInfo(void*) { return &info; }
template<typename T> struct CVector {
    vector<T> v;
    void Init(int n,T x){v.assign(n,x);}
    T& operator[](int i){return v.at(i);}
};
struct CAudioCodec { enum EDecError { DECODER_ERROR_OK, DECODER_ERROR_UNKNOWN }; };
struct FdkAacCodec : CAudioCodec {
    void* hDecoder = this;
    bool bUsac = true;
    INT_PCM decode_buf[8*4096];
    int decodedSampleRate=0;
    void writeFile(const vector<uint8_t>&) {}
    EDecError Decode(const vector<uint8_t>&, uint8_t, CVector<_REAL>&, CVector<_REAL>&);
};
'''
        main = r'''
int main() {
    FdkAacCodec c;
    CVector<_REAL> l,r;
    assert(info.numChannels==0);
    assert(c.Decode({1,2,3},0,l,r)==CAudioCodec::DECODER_ERROR_OK);
    assert(l.v.size()==4096 && r.v.size()==4096);
    assert(l[0]==10 && r[0]==11 && c.decodedSampleRate==48000);
    assert(fed==vector<uint8_t>({1,2,3}));
    nextFrame=768; nextChannels=1; nextRate=24000;
    assert(c.Decode({4,5},0,l,r)==CAudioCodec::DECODER_ERROR_OK);
    assert(l.v.size()==768 && l[0]==5 && r[0]==5 && c.decodedSampleRate==24000);
    c.bUsac=false;
    assert(c.Decode({7,8},9,l,r)==CAudioCodec::DECODER_ERROR_OK);
    assert(fed==vector<uint8_t>({9,7,8}));
    failDecode=true;
    assert(c.Decode({1},0,l,r)==CAudioCodec::DECODER_ERROR_UNKNOWN);
    assert(c.Decode({},0,l,r)==CAudioCodec::DECODER_ERROR_UNKNOWN);
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"test.cpp"
            exe=Path(tmp)/"test"
            source.write_text(stub+DECODE+main)
            subprocess.run(["g++","-std=c++17","-Wall","-Wextra","-Werror",str(source),"-o",str(exe)],check=True)
            subprocess.run([str(exe)],check=True)
