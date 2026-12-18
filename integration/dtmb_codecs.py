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

# Keep intentional PES offsets in either direction through fragmented MP4.
for delay in (0.44, -0.36):
    ts = subprocess.check_output(["ffmpeg", "-v", "error", "-i", "fixture.ts", "-itsoffset",
                                  str(delay), "-i", "fixture.ts", "-map", "0:v", "-map", "1:a",
                                  "-c", "copy", "-f", "mpegts", "pipe:1"])
    v, a, _ = select_tracks(probe_programs(ts), 0, 0)
    media = subprocess.check_output(track_command(v, a, "libx264"), input=ts, timeout=15)
    def offset(data):
        import json
        streams = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
            "stream=start_time", "-of", "json", "pipe:0"], input=data))["streams"]
        return float(streams[1]["start_time"]) - float(streams[0]["start_time"])
    print("A/V offset", offset(ts), offset(media))
    assert abs(offset(ts) - offset(media)) < 0.05

# Confirm the copy path preserves the decoded pictures, including B-frame order.
avc = subprocess.check_output(["ffmpeg", "-v", "error", "-i", "fixture.ts", "-c:v", "libx264",
                               "-pix_fmt", "yuv420p", "-g", "25", "-c:a", "aac", "-f", "mpegts", "pipe:1"])
v, a, _ = select_tracks(probe_programs(avc), 0, 0)
assert v["remux"] and a["remux"], (v, a)
cmd = track_command(v, a, "libx264")
assert cmd.count("copy") == 2 and "copy" not in track_command(v, a, "libx264", False)
remuxed = subprocess.check_output(cmd, input=avc, timeout=20)


def picture_hash(data):
    return subprocess.check_output(["ffmpeg", "-v", "error", "-i", "pipe:0", "-map", "0:v",
                                    "-fps_mode", "passthrough", "-f", "hash", "pipe:1"], input=data)


assert picture_hash(avc) == picture_hash(remuxed)

# Exercise real transport encapsulation and decode, including LATM signalling.
for picture, audio_codec, flags in [
    ("mpeg1video", "mp3", []),
    ("mpeg4", "ac3", []),
    ("mpeg2video", "eac3", []),
    ("h264", "aac", ["-mpegts_flags", "+latm"]),
    ("hevc", "aac", ["-x265-params", "pools=1:log-level=error"]),
]:
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", "fixture.ts", "-t", "2",
        "-c:v", picture, "-c:a", audio_codec, *flags, "-f", "mpegts", "pipe:1"])
    video, audio_track, _ = select_tracks(probe_programs(raw), 0, 0)
    assert video["codec"] == picture, video
    assert audio_track["codec"] == ("aac_latm" if picture == "h264" else audio_codec), audio_track
    converted = subprocess.check_output(track_command(video, audio_track, "libx264"), input=raw, timeout=30)
    counts = subprocess.check_output([
        "ffprobe", "-v", "error", "-count_frames", "-show_entries", "stream=nb_read_frames",
        "-of", "csv=p=0", "pipe:0"], input=converted).splitlines()
    assert len(counts) == 2 and min(map(int, counts)) >= 40, (picture, audio_codec, counts)
