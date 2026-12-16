// Verify the actual patched SatDump stream, not an independent mock.
#include "common/dsp/buffer.h"
#include <cassert>
#include <thread>
#include <vector>

namespace dsp {
    int STREAM_BUFFER_SIZE = 64;
    int RING_BUF_SZ = 64;
}

int main() {
    dsp::stream<int> stream(64);
    std::thread producer([&] {
        for (int k = 0; k < 3; ++k) {
            const int count = k == 2 ? 3 : 8;
            for (int i = 0; i < count; ++i)
                stream.writeBuf[i] = k * 8 + i;
            assert(stream.swap(count));
        }
        stream.finishWriter();
    });
    std::vector<int> result;
    while (true) {
        int count = stream.read();
        if (count < 0) {
            assert(stream.isDrained());
            break;
        }
        result.insert(result.end(), stream.readBuf, stream.readBuf + count);
        stream.flush();
    }
    producer.join();
    assert(result.size() == 19);
    for (unsigned i = 0; i < result.size(); ++i)
        assert(result[i] == static_cast<int>(i));

    dsp::stream<int> empty(64);
    empty.finishWriter();
    assert(empty.read() == -1 && empty.isDrained());

    dsp::stream<int> aborted(64);
    aborted.stopReader();
    assert(aborted.read() == -1 && !aborted.isDrained());
}
