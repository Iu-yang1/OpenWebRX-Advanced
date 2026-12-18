"""Share one fragmented MP4 encoder per multiplex, service and audio track."""
from contextlib import contextmanager
import logging
import os
from queue import Empty, Full, Queue
import subprocess
from time import monotonic
from threading import Event, Lock, Thread

from owrx.dtmb_guide import PRIVATE, probe_programs


def encoder_options(name):
    if name == "h264_vaapi":
        return ["-vaapi_device", os.getenv("OWRX_VAAPI_DEVICE", "/dev/dri/renderD128"),
                "-vf", "format=nv12,hwupload", "-c:v", name]
    if name in ("h264_qsv", "h264_nvenc"):
        return ["-c:v", name, "-pix_fmt", "nv12", "-bf", "0"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
            "-pix_fmt", "yuv420p"]


def select_tracks(services, program, audio):
    available = [s for s in services if s["tracks"] and (not program or s["id"] == program)]
    if not available:
        raise ValueError("No audio or video tracks found · rescan channel")
    service = next((s for s in available if any(not t["encrypted"] for t in s["tracks"])), available[0])
    tracks = service["tracks"]
    video = next((t for t in tracks if t["kind"] == "video"), None)
    sounds = [t for t in tracks if t["kind"] == "audio"]
    sound = sounds[audio] if audio < len(sounds) else None
    private = PRIVATE / "ffmpeg"
    messages = []

    def usable(track):
        if not track:
            return False
        if track["encrypted"]:
            messages.append("Scrambled " + track["kind"])
            return False
        if track["codec"] in ("AVS+", "DRA") and not private.exists():
            messages.append(track["codec"] + " decoder missing · update openwebrx-dtmb")
            return False
        return True

    video = video if usable(video) else None
    sound = sound if usable(sound) else None
    if not video and not sound:
        raise ValueError(" · ".join(messages) or "No playable track")
    return video, sound, " · ".join(messages)


def track_command(video, sound, encoder, remux=True):
    private = PRIVATE / "ffmpeg"
    extended = private.exists() and any(t and t["codec"] in ("AVS+", "AVS1", "cavs", "avs2", "avs3", "DRA")
                                        for t in (video, sound))
    args = [str(private) if extended else "ffmpeg", "-loglevel", "error"]
    options = encoder_options("libx264" if extended else encoder)
    copy_video = remux and video and video.get("remux")
    copy_audio = remux and sound and sound.get("remux")
    if video and not copy_video and options[0] == "-vaapi_device":
        args.extend(options[:2])
        options = options[2:]
    # The first burst must yield a fragment without waiting for more TS or EOF.
    args.extend(["-analyzeduration", "1500000", "-probesize", "1048576", "-f", "mpegts", "-i", "pipe:0"])
    if video:
        args.extend(["-map", f"0:i:{video['pid']}"])
        args.extend(["-c:v", "copy"] if copy_video else [*options, "-fps_mode", "passthrough", "-g", "25"])
    if sound:
        args.extend(["-map", f"0:i:{sound['pid']}"])
        args.extend(["-c:a", "copy", "-bsf:a", "aac_adtstoasc"] if copy_audio else
                    ["-af", "aresample=async=1000:min_hard_comp=0.100", "-c:a", "aac", "-ac", "2"])
    return args + ["-f", "mp4", "-movflags", "frag_keyframe+delay_moov+default_base_moof",
                   "-frag_duration", "1000000", "pipe:1"]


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
        self.ready = False
        self.error = None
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

    def feed(self, pipe, mux, source, sample, eof=False):
        try:
            pipe.write(sample)
            if eof:
                return
            last = monotonic()
            while not self.stop.is_set() and not mux.stop.is_set() and source in mux.clients:
                try:
                    packet = source.get(timeout=0.5)
                except Empty:
                    if monotonic() - last < 14:
                        continue
                    logging.warning("DTMB SID %s: TS stalled for 14s", self.program)
                    break
                last = monotonic()
                if not packet:
                    break
                pipe.write(packet)
        except OSError as exc:
            logging.debug("DTMB SID %s input closed: %s", self.program, exc)
        finally:
            try:
                pipe.close()
            except OSError as exc:
                logging.debug("DTMB pipe closed: %s", exc)

    def monitor(self, proc, done):
        while not done.wait(0.5):
            if self.stop.is_set() or monotonic() - self.last_output > 30:
                proc.kill()
                return

    def run(self, subscription, remux=True):
        encoder = os.getenv("OWRX_DTMB_ENCODER", "libx264")
        try:
            with subscription as (mux, source):
                sample = bytearray(source.get(timeout=24) or b"")
                eof = not sample
                while not eof and len(sample) < 4 * 1024 * 1024 and not self.stop.is_set():
                    try:
                        data = source.get(timeout=0.4)
                    except Empty:
                        break
                    if not data:
                        eof = True
                        break
                    sample.extend(data)
                if not sample or self.stop.is_set():
                    return
                self.error = "Transport stream acquired · check program and codecs"
                video, sound, self.notice = select_tracks(probe_programs(sample), self.program, self.audio)
                attempts = [(video, sound, encoder)]
                if video and encoder != "libx264":
                    attempts.append((video, sound, "libx264"))
                if video and sound:
                    attempts.extend([(video, None, "libx264"), (None, sound, "libx264")])
                copy = remux and any(t and t.get("remux") for t in (video, sound))
                if copy:
                    attempts.insert(0, (video, sound, encoder))
                for index, (picture, audio, name) in enumerate(attempts):
                    self.media = "av" if picture and audio else "video" if picture else "audio"
                    if picture != video:
                        self.notice = "Video unavailable · audio only"
                    elif audio != sound:
                        self.notice = "Audio unavailable · video only"
                    args = track_command(picture, audio, name, copy and index == 0)
                    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
                        writer = Thread(target=self.feed, args=(proc.stdin, mux, source, sample, eof), daemon=True)
                        writer.start()
                        done = Event()
                        self.last_output = monotonic()
                        monitor = Thread(target=self.monitor, args=(proc, done), daemon=True)
                        monitor.start()
                        try:
                            for fragment in fragments(proc.stdout):
                                if self.stop.is_set():
                                    break
                                if self.init:
                                    self.last_output = monotonic()
                                    self.ready = True
                                self.distribute(fragment)
                        finally:
                            done.set()
                            monitor.join()
                            if proc.poll() is None:
                                proc.terminate()
                                try:
                                    proc.wait(timeout=2)
                                except subprocess.TimeoutExpired:
                                    proc.kill()
                                    proc.wait()
                            writer.join(timeout=2)
                    if not self.stop.is_set():
                        logging.warning("DTMB SID %s %s encoder ended, exit %s", self.program, self.media, proc.returncode)
                    if self.ready or self.stop.is_set() or mux.stop.is_set():
                        break
                    self.init = None
                if not self.ready:
                    self.error = "Decoder failed · " + " / ".join(t["codec"] for t in (video, sound) if t)
        except Empty:
            logging.info("DTMB SID %s: no TS during acquisition", self.program)
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            self.error = str(exc)
        finally:
            self.stop.set()
            with guard:
                for client in self.clients:
                    try:
                        client.put_nowait(None)
                    except Full:
                        pass


guard = Lock()
programs = {}


@contextmanager
def watch(key, program, audio, subscription, remux=True):
    identity = key, program, audio, remux
    client = Queue(16)
    with guard:
        stream = programs.get(identity)
        if stream is None or stream.stop.is_set():
            stream = programs[identity] = ProgramStream(program, audio)
            Thread(target=stream.run, args=(subscription, remux), daemon=True).start()
        stream.clients.add(client)
    try:
        yield stream, client
    finally:
        with guard:
            stream.clients.discard(client)
            if not stream.clients and programs.get(identity) is stream:
                del programs[identity]
                stream.stop.set()
