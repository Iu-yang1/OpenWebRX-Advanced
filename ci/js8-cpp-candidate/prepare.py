"""Expose a synchronous CI entry point in the pinned upstream worker."""
from pathlib import Path
import sys

path = Path(sys.argv[1]) / "JS8.cpp"
source = path.read_text()
anchor = "        explicit Worker(QSemaphore * semaphore,"
if source.count(anchor) != 1:
    raise RuntimeError("Pinned worker constructor changed")
source = source.replace(anchor, """        static void runHeadless(struct dec_data & data, Event::Emitter emitEvent)
        {
            auto impl = std::make_unique<Impl>(data);
            (*impl)(emitEvent);
        }

""" + anchor, 1)
source += """
void owrx_headless_decode(JS8::Event::Emitter emitEvent)
{
    JS8::Worker::runHeadless(dec_data, emitEvent);
}
"""
path.write_text(source)
