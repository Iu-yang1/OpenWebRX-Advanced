"""Fix partial-frame reads and rejected-marker recovery in pinned legacy LRPT.
Live stream and M2-x branches remain unchanged.
"""
from pathlib import Path
import sys
from csdr_exec import replace

EDITS = (
    ("                // Read a buffer\n                if (input_data_type == DATA_FILE)\n                    data_in.read((char *)buffer, ENCODED_FRAME_SIZE);\n                else\n                    input_fifo->read((uint8_t *)buffer, ENCODED_FRAME_SIZE);\n\n                int pos = correlator.correlate", "                // File frames must contain real input symbols; a short read\n                // must not reuse bytes from the preceding (phase-rotated) frame.\n                std::streampos candidate_start = 0;\n                if (input_data_type == DATA_FILE)\n                {\n                    candidate_start = data_in.tellg();\n                    if (!data_in.read((char *)buffer, ENCODED_FRAME_SIZE))\n                        break;\n                }\n                else\n                    input_fifo->read((uint8_t *)buffer, ENCODED_FRAME_SIZE);\n\n                int pos = correlator.correlate"),
    ("                    if (input_data_type == DATA_FILE)\n                        data_in.read((char *)&buffer[ENCODED_FRAME_SIZE - pos], pos);\n                    else\n                        input_fifo->read((uint8_t *)&buffer[ENCODED_FRAME_SIZE - pos], pos);\n                }\n\n                // Correct phase ambiguity", "                    if (input_data_type == DATA_FILE)\n                    {\n                        candidate_start += pos;\n                        if (!data_in.read((char *)&buffer[ENCODED_FRAME_SIZE - pos], pos))\n                            break;\n                    }\n                    else\n                        input_fifo->read((uint8_t *)&buffer[ENCODED_FRAME_SIZE - pos], pos);\n                }\n\n                // Correct phase ambiguity"),
    ("                    data_out.write((char *)&frameBuffer[4], FRAME_SIZE - 4);\n                }\n\n                // Update module stats", "                    data_out.write((char *)&frameBuffer[4], FRAME_SIZE - 4);\n                }\n                else if (input_data_type == DATA_FILE)\n                {\n                    // A false ASM or a timing slip must not discard a complete\n                    // frame-sized region. Search again from the next QPSK symbol\n                    // after the rejected candidate. Forward progress is at least\n                    // two soft bytes. A CADU is still written only after all four\n                    // Reed-Solomon blocks pass.\n                    data_in.seekg(candidate_start + std::streamoff(2));\n                    if (!data_in)\n                        break;\n                }\n\n                // Update module stats"),
)

if __name__ == "__main__":
    for old, new in EDITS:
        replace(Path(sys.argv[1]) / "plugins/meteor_support/meteor/module_meteor_lrpt_decoder.cpp", old, new)
