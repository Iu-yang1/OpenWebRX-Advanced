"""Replay the recovered broadcast to simultaneous viewers and a late joiner."""
from contextlib import contextmanager, ExitStack
from pathlib import Path
from queue import Queue
from threading import Event
from types import SimpleNamespace

from owrx.dtmb_video import watch, programs


@contextmanager
def subscribe():
    yield SimpleNamespace(stop=Event(), clients={source}), source


source = Queue()
with ExitStack() as stack:
    def join():
        return stack.enter_context(watch(("station", 8, 554000000), 1, 0, subscribe()))

    encoder, first = join()
    viewers = [join() for _ in range(14)]
    assert len(programs) == 1
    assert all(stream is encoder for stream, _ in viewers)
    source.put(Path("recovered.ts").read_bytes())
    fragment = first.get(timeout=15)
    assert b"moov" in encoder.init and b"moof" in fragment
    for _, client in viewers:
        assert client.get(timeout=5) == fragment
    late, client = join()
    assert late is encoder
    source.put(Path("recovered.ts").read_bytes())
    Path("shared.mp4").write_bytes(late.init + client.get(timeout=10))
    source.put(b"")
assert not programs

# A pause between LDPC bursts must not look like EOF to FFmpeg.
from threading import Thread
from time import sleep
from owrx.dtmb_video import ProgramStream


class Sink:
    def __init__(self):
        self.blocks = []

    def write(self, block):
        self.blocks.append(block)

    def close(self):
        self.closed = True


live = ProgramStream(202, 0)
sink = Sink()
source = Queue()
with subscribe() as (mux, queue):
    writer = Thread(target=live.feed, args=(sink, mux, queue, b"initial"))
    writer.start()
    sleep(1.6)
    queue.put(b"resumed")
    queue.put(b"")
    writer.join(3)
    assert sink.closed and sink.blocks == [b"initial", b"resumed"]
