"""Generate an unencrypted AVS+ gray picture and DRA silence multiplex without RF data."""
from pathlib import Path
import subprocess

from owrx.dtmb_guide import probe_programs
from owrx.dtmb_video import select_tracks, track_command


def bits(value, length):
    return format(value, f"0{length}b")


def packed(data):
    data += "0" * (-len(data) % 8)
    return int(data, 2).to_bytes(len(data) // 8, "big")


def gray(index):
    # Guangdian profile, progressive 320x240 4:2:0, 25 fps, low delay.
    seq = "1" + bits(320, 14) + bits(240, 14) + "0100100010011"
    seq += bits(25000, 18) + "1" + bits(0, 12) + "11" + bits(512, 18) + "000"
    picture = "1" * 24 + "01" + bits(index, 8) + "11001" + bits(24, 6) + "00001001"
    # Intra luma predicted modes, DC chroma, CBP code 4 (no residual).
    slices = b"".join(b"\0\0\1" + bytes([row]) + packed("1111100101" * 20 + "1") for row in range(15))
    return bytes.fromhex("000001b04842") + packed(seq) + bytes.fromhex("000001b3") + packed(picture) + slices


def section(raw):
    crc = 0xffffffff
    for byte in raw:
        crc ^= byte << 24
        for _ in range(8):
            crc = ((crc << 1) ^ (0x04c11db7 if crc >> 31 else 0)) & 0xffffffff
    return b"\0" + raw + crc.to_bytes(4, "big")


def broadcast(frames=100):
    counters = {}
    result = bytearray()

    def emit(pid, data):
        start = 64
        while data:
            part, data = data[:184], data[184:]
            pad = 184 - len(part)
            cc = counters.get(pid, 0)
            result.extend([71, start | (pid >> 8), pid & 255, (48 if pad else 16) | cc])
            if pad:
                result.extend(bytes([pad-1]) + bytes(pad-1))
            result.extend(part)
            counters[pid] = (cc + 1) % 16
            start = 0

    def pes(pid, stream, pts, body):
        stamp = packed("0010" + bits(pts >> 30, 3) + "1" + bits((pts >> 15) & 32767, 15) + "1" + bits(pts & 32767, 15) + "1")
        emit(pid, b"\0\0\1" + bytes([stream]) + (len(body)+8).to_bytes(2, "big") + b"\x80\x80\5" + stamp + body)

    audio = 0
    for frame in range(frames):
        if frame % 5 == 0:
            emit(0, section(bytes.fromhex("00b00d0001c1000000c9f000")))
            emit(4096, section(bytes.fromhex("02b01d00c9c10000e200f00042e200f00006e28af006050444524131")))
        pes(512, 224, frame * 3600, gray(frame % 256))
        while audio < (frame + 1) * 3600:
            # DRA type 0, 16 words, 8 blocks, 48 kHz, stereo, zero spectral bands.
            pes(650, 189, audio, bytes.fromhex("7fff021c10") + bytes(59))
            audio += 1920
    return bytes(result)


if __name__ == "__main__":
    data = broadcast()
    Path("broadcast.ts").write_bytes(data)
    programs = probe_programs(data)
    print(programs, flush=True)
    video, sound, _ = select_tracks(programs, 201, 0)
    assert video["codec"] == "AVS+" and sound["codec"] == "DRA"
    media = subprocess.check_output(track_command(video, sound, "libx264"), input=data, timeout=25)
    Path("broadcast.mp4").write_bytes(media)
    for kind in ("a", "v"):
        count = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", kind, "-count_frames",
                                         "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", "broadcast.mp4"])
        print(kind, count)
        assert int(count) >= 80

    # Stream three groups across a pause, using the same producer as a live viewer.
    from contextlib import contextmanager
    from queue import Queue
    from threading import Event
    from time import sleep
    from types import SimpleNamespace
    from owrx.dtmb_video import watch

    source = Queue()

    @contextmanager
    def subscription():
        yield SimpleNamespace(stop=Event(), clients={source}), source

    live = broadcast(300)
    with watch(("live", 8, 538000000), 201, 0, subscription()) as (stream, client):
        # Pad probe input with TS null packets as on a constant-rate multiplex.
        cut = len(live) // (3 * 188) * 188
        source.put(live[:cut] + bytes.fromhex("471fff10" + "ff" * 184) * 8500)
        first = client.get(timeout=15)
        assert first and stream.media == "av", stream.error
        fragments = [stream.init, first]
        sleep(1.6)
        for offset in range(cut, len(live), 188 * 100):
            source.put(live[offset:offset + 188 * 100])
        source.put(b"")
        while not stream.stop.is_set() or not client.empty():
            part = client.get(timeout=15)
            if not part:
                break
            fragments.append(part)
    Path("live.mp4").write_bytes(b"".join(fragments))
    decoded = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v", "-count_frames",
                                       "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", "live.mp4"])
    print("Live AVS+ frames after interruption", decoded)
    assert int(decoded) >= 290

    # Exercise the live producer with MPEG-2/MP2 and a radio-only service.
    for radio in (False, True):
        args = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=48000"]
        if not radio:
            args += ["-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25", "-c:v", "mpeg2video", "-g", "50"]
        args += ["-t", "12", "-c:a", "mp2", "-mpegts_service_id", "201", "-f", "mpegts", "pipe:1"]
        raw = subprocess.check_output(args)
        source = Queue()
        with watch(("radio" if radio else "mpeg2", 8, 658000000), 201, 0, subscription()) as (stream, client):
            source.put(raw + bytes.fromhex("471fff10" + "ff" * 184) * 8500)
            source.put(b"")
            first = client.get(timeout=30)
            assert first, stream.error
            fragments = [stream.init, first]
            while not stream.stop.is_set() or not client.empty():
                part = client.get(timeout=30)
                if not part:
                    break
                fragments.append(part)
        media = b"".join(fragments)
        names = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
                                         "-of", "csv=p=0", "pipe:0"], input=media).decode().splitlines()
        assert set(names) == ({"aac"} if radio else {"aac", "h264"}), names
