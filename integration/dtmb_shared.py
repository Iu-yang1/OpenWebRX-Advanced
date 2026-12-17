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
