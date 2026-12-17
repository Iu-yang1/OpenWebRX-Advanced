"""Exercise PID-based live playback with actual MPEG-TS and synthetic AVS signalling."""
from pathlib import Path
import subprocess

from owrx.dtmb_guide import inspect_packets, probe_programs
from owrx.dtmb_video import select_tracks, track_command


def packet(pid, data, flags=0):
    return bytes([0x47, pid >> 8, pid & 255, 16 | flags]) + data.ljust(184, b'\xff')


sample = packet(512, b'x' * 182 + b'\0\0') + packet(650, b'\1\xb0\x20')
sample += packet(512, b'\1\xb0\x48') + packet(513, b'\0\0\1\xb0\x20') + packet(660, b'x', 128)
assert inspect_packets(sample) == ({660}, {512: 72, 513: 32})
source = Path("fixture.ts").read_bytes()
for kind, mapping, expected in [("av", ["-map", "0:v", "-map", "0:a"], {"h264", "aac"}),
                                ("video", ["-map", "0:v"], {"h264"}),
                                ("audio", ["-map", "0:a"], {"aac"})]:
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", "pipe:0", *mapping, "-c", "copy",
                                   "-mpegts_service_id", "201", "-f", "mpegts", "pipe:1"], input=source)
    services = probe_programs(raw)
    v, a, notice = select_tracks(services, 201, 0)
    assert not notice
    media = subprocess.check_output(track_command(v, a, "libx264"), input=raw, timeout=15)
    assert b"moof" in media and b"mdat" in media
    Path(kind + ".mp4").write_bytes(media)
    names = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
                                     "-of", "csv=p=0", "pipe:0"], input=media).decode().splitlines()
    assert set(names) == expected, names
    print(kind, names)
    if v and a:
        v["encrypted"] = True
        assert select_tracks(services, 201, 0) == (None, a, "Scrambled video")
        a["encrypted"] = True
        try:
            select_tracks(services, 201, 0)
        except ValueError as error:
            assert "Scrambled" in str(error)
        else:
            raise AssertionError("Scrambled tracks selected")
