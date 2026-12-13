import subprocess
from pathlib import Path
import tempfile
import unittest
from dream_xhe import PARSE

STUB = r'''
#include <cassert>
#include <cstdint>
#include <deque>
#include <iostream>
#include <vector>
#include <utility>
using namespace std;
using _BINARY = uint8_t;
template<typename T> struct CVectorEx {
    vector<uint8_t> bytes;
    size_t pos=0;
    int Size() const {return int(bytes.size()*8);}
    unsigned Separate(int n){assert(n==8 && pos<bytes.size()); return bytes[pos++];}
};
struct CCRC {
    unsigned n=8, reg=0, mask=0, poly=0;
    void Reset(int d){n=d;mask=(1u<<n)-1;reg=mask;poly=n==8?0x1d:0x1021;}
    void AddByte(uint8_t x){for(int i=7;i>=0;--i){bool top=((reg>>(n-1))&1)^((x>>i)&1);reg=(reg<<1)&mask;if(top)reg^=poly;}}
    unsigned GetCRC(){return reg^mask;}
    bool CheckCRC(unsigned x){return x==GetCRC();}
};
struct XHEAACSuperFrame {
    size_t superFrameSize=0;
    deque<uint8_t> payload;
    bool haveBoundary=false;
    vector<vector<uint8_t>> audioFrame;
    bool parse(CVectorEx<_BINARY>&);
};
static vector<uint8_t> au(uint8_t x){
    CCRC c;c.Reset(16);c.AddByte(x);unsigned crc=c.GetCRC();
    return {x,uint8_t(crc>>8),uint8_t(crc)};
}
static bool feed(XHEAACSuperFrame& p, vector<uint8_t> data, vector<unsigned> borders,
                 bool badHeader=false, bool badDirectory=false){
    CCRC c;c.Reset(8);uint8_t h=uint8_t(borders.size()<<4);c.AddByte(h);
    CVectorEx<_BINARY> f{{h,uint8_t(c.GetCRC()^(badHeader?1:0))}};
    f.bytes.insert(f.bytes.end(),data.begin(),data.end());
    for(auto i=borders.rbegin();i!=borders.rend();++i){
        f.bytes.push_back(uint8_t(*i>>4));
        f.bytes.push_back(uint8_t((*i<<4)|(borders.size()^(badDirectory?1:0))));
    }
    p.superFrameSize=f.bytes.size();
    return p.parse(f);
}
static vector<uint8_t> cat(vector<uint8_t> a,const vector<uint8_t>& b){a.insert(a.end(),b.begin(),b.end());return a;}
int main(){
    auto a=au(10),b=au(20),c=au(30),d=au(40);
    XHEAACSuperFrame p;
    // Tune in halfway through an AU; recover later complete AUs.
    assert(feed(p,cat({99},cat(a,b)),{1,4}));
    assert(p.audioFrame==vector<vector<uint8_t>>{a});
    // Complete the carried AU, then preserve the next AU.
    assert(feed(p,c,{0}));
    assert(p.audioFrame==vector<vector<uint8_t>>{b});
    // Bad header but valid repeated directory count.
    assert(feed(p,d,{0},true));
    assert(p.audioFrame==vector<vector<uint8_t>>{c});
    // Invalid directory must clear old carry and emit nothing.
    assert(!feed(p,a,{0},false,true));
    assert(p.payload.empty() && !p.haveBoundary && p.audioFrame.empty());
    assert(feed(p,cat(a,b),{0,3}));
    assert(p.audioFrame==vector<vector<uint8_t>>{a});
    // Delayed border at last byte of previous ASF, completes across frames.
    XHEAACSuperFrame q;
    assert(feed(q,cat(a,{b[0]}),{0}));
    assert(feed(q,{b[1],b[2],c[0],c[1],c[2]},{0xfff,2}));
    assert(q.audioFrame==(vector<vector<uint8_t>>{a,b}));
    // Two-byte delayed start.
    XHEAACSuperFrame r;
    assert(feed(r,cat(a,{b[0],b[1]}),{0}));
    assert(feed(r,{b[2],c[0],c[1],c[2]},{0xffe,1}));
    assert(r.audioFrame==(vector<vector<uint8_t>>{a,b}));
    // No borders: continuation remains pending.
    assert(feed(r,d,{}));
    assert(r.audioFrame.empty());
    // Reject out-of-range and reversed borders, no unsigned underflow.
    assert(!feed(r,a,{3}));
    assert(!feed(r,cat(a,b),{3,0}));
    // Missing delayed bytes at acquisition must not suppress later valid AU.
    XHEAACSuperFrame s;
    assert(feed(s,cat({99},cat(a,b)),{0xffe,1,4}));
    assert(s.audioFrame==vector<vector<uint8_t>>{a});
}
'''
class TestXheFraming(unittest.TestCase):
    def test_native_parser(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"test.cpp"
            exe=Path(tmp)/"test"
            # The production parser needs its class declaration first.
            start=STUB.index("int main()")
            path.write_text(STUB[:start]+PARSE+STUB[start:])
            subprocess.run(["g++","-std=c++17","-Wall","-Wextra","-Werror",str(path),"-o",str(exe)],check=True)
            subprocess.run([str(exe)],check=True)
