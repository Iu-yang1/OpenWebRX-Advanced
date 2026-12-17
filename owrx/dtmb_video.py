"""Share one fragmented MP4 encoder per multiplex, service and audio track."""
from contextlib import contextmanager
import os
from queue import Empty, Full, Queue
import subprocess
from threading import Event, Lock, Thread


def encoder_options(name):
    if name == "h264_vaapi":
        return ["-vaapi_device", os.getenv("OWRX_VAAPI_DEVICE", "/dev/dri/renderD128"),
                "-vf", "format=nv12,hwupload", "-c:v", name]
    if name in ("h264_qsv", "h264_nvenc"):
        return ["-c:v", name, "-pix_fmt", "nv12", "-bf", "0"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
            "-pix_fmt", "yuv420p"]


def command(program, audio, encoder):
    selector = f"0:p:{program}" if program else "0"
    video = encoder_options(encoder)
    device = video[:2] if encoder == "h264_vaapi" else []
    return ["ffmpeg", "-loglevel", "error", *device, "-f", "mpegts", "-i", "pipe:0",
            "-map", selector + ":v:0", "-map", selector + f":a:{audio}?",
            *video[len(device):], "-g", "25", "-c:a", "aac", "-f", "mp4",
            "-movflags", "frag_keyframe+empty_moov+default_base_moof", "pipe:1"]


def fragments(stream):
    # Only complete fragments may be sent to a late subscriber.
    pending = bytearray()
    while header := stream.read(8):
        if len(header) != 8:
            break
        size = int.from_bytes(header[:4], "big")
        if size < 8 or size > 64 * 1024 * 1024:
            raise ValueError("Invalid MP4 box size")
        payload = stream.read(size - 8)
        if len(payload) != size - 8:
            break
        pending.extend(header)
        pending.extend(payload)
        if header[4:] in (b"moov", b"mdat"):
            yield bytes(pending)
            pending.clear()


class ProgramStream:
    def __init__(self, program, audio):
        self.program = program
        self.audio = audio
        self.init = None
        self.clients = set()
        self.stop = Event()

    def distribute(self, fragment):
        with guard:
            if self.init is None:
                self.init = fragment
                return
            for client in list(self.clients):
                try:
                    client.put_nowait(fragment)
                except Full:
                    self.clients.remove(client)

    def feed(self, pipe, mux, source):
        try:
            while not self.stop.is_set() and not mux.stop.is_set() and source in mux.clients:
                packet = source.get(timeout=10)
                if not packet:
                    break
                pipe.write(packet)
        except (OSError, Empty):
            pass
        finally:
            try:
                pipe.close()
            except OSError:
                pass

    def run(self, subscription):
        encoder = os.getenv("OWRX_DTMB_ENCODER", "libx264")
        try:
            with subscription as (mux, source):
                for name in dict.fromkeys([encoder, "libx264"]):
                    args = command(self.program, self.audio, name)
                    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
                        writer = Thread(target=self.feed, args=(proc.stdin, mux, source), daemon=True)
                        writer.start()
                        try:
                            for fragment in fragments(proc.stdout):
                                if self.stop.is_set():
                                    break
                                self.distribute(fragment)
                        finally:
                            proc.terminate()
                            writer.join()
                    if self.init or self.stop.is_set() or mux.stop.is_set():
                        break
        finally:
            self.stop.set()


guard = Lock()
programs = {}


@contextmanager
def watch(key, program, audio, subscription):
    identity = key, program, audio
    client = Queue(8)
    with guard:
        stream = programs.get(identity)
        if stream is None or stream.stop.is_set():
            stream = programs[identity] = ProgramStream(program, audio)
            Thread(target=stream.run, args=(subscription,), daemon=True).start()
        stream.clients.add(client)
    try:
        yield stream, client
    finally:
        with guard:
            stream.clients.discard(client)
            if not stream.clients and programs.get(identity) is stream:
                del programs[identity]
                stream.stop.set()
