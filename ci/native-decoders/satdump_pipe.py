"""Repair nonseekable CF32 input for the pinned SatDump file source."""
from pathlib import Path
import sys

from csdr_exec import replace


def port(root: Path):
    reader = root / "src-core/common/dsp/io/baseband_interface.h"
    replace(reader, "        bool should_repeat = false;", """        bool should_repeat = false;
        bool input_is_fifo = false;""")
    replace(reader, "            if (std::filesystem::is_fifo(file_path))", """            input_is_fifo = std::filesystem::is_fifo(file_path);
            if (input_is_fifo)""")
    replace(reader, """            main_mtx.lock();
            if (should_repeat && input_file.eof())""", """            main_mtx.lock();
            // Anonymous pipes cannot be rewound. Report only newly read IQ,
            // including the final partial block, instead of stale samples.
            if (input_is_fifo && format == CF_32) {
                input_file.read(reinterpret_cast<char*>(output_buffer),
                                buffer_size * sizeof(complex_t));
                const auto count = input_file.gcount() / sizeof(complex_t);
                progress += count * sizeof(complex_t);
                main_mtx.unlock();
                return static_cast<int>(count);
            }
            if (should_repeat && input_file.eof())""")
    file_source = root / "src-core/common/dsp_source_sink/file_source.cpp"
    replace(file_source, "    baseband_reader.should_repeat = true;",
            "    baseband_reader.should_repeat = !baseband_reader.input_is_fifo;")
    replace(file_source, """            int read = baseband_reader.read_samples(output_stream->writeBuf, buffer_size);

            output_stream->getDataSize();""", """            int read = baseband_reader.read_samples(output_stream->writeBuf, buffer_size);
            if (read <= 0) {
                // An ended pipe remains idle until the live session is stopped.
                std::this_thread::sleep_for(std::chrono::milliseconds(10));
                continue;
            }

            output_stream->getDataSize();""")
    replace(file_source, "            file_progress = (double(baseband_reader.progress) / double(baseband_reader.filesize)) * 100.0;",
            "            if (!baseband_reader.input_is_fifo)\n                file_progress = (double(baseband_reader.progress) / double(baseband_reader.filesize)) * 100.0;")


if __name__ == "__main__":
    port(Path(sys.argv[1]))
