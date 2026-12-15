"""Recover xHE-AAC audio access-unit boundaries per ETSI ES 201 980 5.3.1."""
from pathlib import Path
from compat import replace_required

PARSE = r'''bool XHEAACSuperFrame::parse(CVectorEx<_BINARY>& asf)
{
    audioFrame.clear();
    auto reject = [&](const char* why) {
        cerr << "DRM xHE-AAC framing: " << why << endl;
        payload.clear();
        haveBoundary = false;
        return false;
    };
    // Size() is the whole bit vector, not the remaining bits.
    if (superFrameSize < 2 || superFrameSize > size_t(asf.Size()) / 8)
        return reject("truncated superframe");

    std::vector<uint8_t> bytes(superFrameSize);
    for (size_t i=0; i<bytes.size(); ++i)
        bytes[i] = uint8_t(asf.Separate(8));
    CCRC crc;
    crc.Reset(8);
    crc.AddByte(bytes[0]);
    const bool headerOK = crc.CheckCRC(bytes[1]);
    // Directory entries repeat the count, allowing recovery of a damaged header.
    const unsigned count = headerOK ? bytes[0] >> 4 : bytes.back() & 15;
    if (2 + 2 * count > bytes.size() || (!headerOK && count == 0))
        return reject("invalid header/directory length");
    const size_t end = bytes.size() - 2 * count;
    const size_t length = end - 2;
    const size_t previous = payload.size();
    std::vector<size_t> positions;
    bool missingDelayed = false;
    for (unsigned i=0; i<count; ++i) {
        const size_t offset = bytes.size() - 2 * (i+1);
        if ((bytes[offset+1] & 15) != count)
            return reject("directory count mismatch");
        const unsigned index = (unsigned(bytes[offset]) << 4) | (bytes[offset+1] >> 4);
        size_t pos;
        if (index >= 0xffe) {
            if (i != 0) return reject("misplaced delayed border");
            const unsigned back = 0x1000 - index;
            if (previous < back) {
                // Tune-in/loss: cannot recover this start, but later starts
                // in the same superframe are still usable.
                missingDelayed = true;
                continue;
            }
            pos = previous - back;
        } else {
            if (index >= length) return reject("border outside payload");
            pos = previous + index;
        }
        if (!positions.empty() && pos <= positions.back())
            return reject("non-increasing borders");
        positions.push_back(pos);
    }
    if (!headerOK)
        cerr << "DRM xHE-AAC framing: recovered header count from directory" << endl;
    payload.insert(payload.end(), bytes.begin()+2, bytes.begin()+end);
    if (missingDelayed) haveBoundary = false;
    size_t consumed = 0;
    unsigned badCRC = 0;
    for (size_t pos : positions) {
        if (haveBoundary && pos > consumed) {
            std::vector<uint8_t> frame(payload.begin()+consumed, payload.begin()+pos);
            // Keep the DRM CRC bytes intact for TT_DRM. Independently
            // count bad CRCs to separate RF damage from parser/codec faults.
            if (frame.size() >= 3) {
                crc.Reset(16);
                for (size_t i=0; i+2<frame.size(); ++i) crc.AddByte(frame[i]);
                if (!crc.CheckCRC((unsigned(frame[frame.size()-2]) << 8) | frame.back()))
                    ++badCRC;
                audioFrame.push_back(std::move(frame));
            } else {
                ++badCRC;
            }
        }
        // Do not submit the incomplete first AU after tune-in or loss.
        haveBoundary = true;
        consumed = pos;
    }
    payload.erase(payload.begin(), payload.begin()+consumed);
    // Until the first known boundary retain the last two bytes for delayed
    // indexes. Bound stale carries using the standard's stereo reservoir
    // maximum (6144 bits/channel), CRC and delayed-border allowance.
    if (payload.size() > 1540) {
        cerr << "DRM xHE-AAC framing: oversized incomplete AU, resynchronizing" << endl;
        haveBoundary = false;
    }
    if (!haveBoundary && payload.size() > 2)
        payload.erase(payload.begin(), payload.end()-2);
    if (badCRC)
        cerr << "DRM xHE-AAC AU CRC16 failures: " << badCRC
             << "/" << audioFrame.size() << endl;
    return true;
}
'''

def port_xhe_framing(source: Path):
    header = source / "src/MSC/xheaacsuperframe.h"
    impl = source / "src/MSC/xheaacsuperframe.cpp"
    replace_required(header, "return borders.size();", "return unsigned(audioFrame.size());")
    replace_required(header, "    deque<uint8_t> payload;",
                     "    deque<uint8_t> payload;\n    bool haveBoundary = false;")
    replace_required(impl, "    payload.resize(0);\n    borders.resize(0);",
                     "    payload.clear();\n    audioFrame.clear();\n    haveBoundary = false;\n    borders.resize(0);")
    text = impl.read_text()
    start = text.index("bool XHEAACSuperFrame::parse(")
    end = text.index("\nvoid\nXHEAACSuperFrame::getFrame(", start)
    impl.write_text(text[:start] + PARSE + text[end:])
