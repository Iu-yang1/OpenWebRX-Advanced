"""Check packet identity and the selected audio after actual DTMB and fMP4 decoding."""
import json
from pathlib import Path
import subprocess

from owrx.dtmb_guide import probe_programs
from owrx.dtmb_video import select_tracks, track_command

source = Path("multi.ts").read_bytes()
for width in (8, 6):
    recovered = Path(f"mux{width}.ts").read_bytes()
    assert len(recovered) > 2 ** 20 and len(recovered) % 188 == 0
    offset = (source * 2).index(recovered[:188 * 128])
    assert offset % 188 == 0
    assert (source * (len(recovered) // len(source) + 2))[offset:offset + len(recovered)] == recovered
    services = probe_programs(recovered[:2 ** 21])
    assert [(p["id"], p["name"], len(p["audio"])) for p in services] == [(101, "Motion", 2), (202, "Bars", 1)]
    print(width, "MHz", len(recovered) // 188, "matching packets", services)

Path("services.json").write_text(json.dumps({"programs": services, "frequency": 554000000}))
for service, track, hz in [(101, 0, 440), (101, 1, 880), (202, 0, 660)]:
    picture, audio, _ = select_tracks(services, service, track)
    video = subprocess.run(track_command(picture, audio, "libx264"), input=recovered, stdout=subprocess.PIPE,
                           check=True, timeout=45).stdout
    Path(f"{service}-{track}.mp4").write_bytes(video)
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-vn", "-ac", "1", "-ar", "8000",
                          "-f", "s16le", "pipe:1"], input=video, stdout=subprocess.PIPE, check=True).stdout
    x = memoryview(pcm).cast("h")[2000:10000]
    assert len(x) == 8000
    tone = sum(a < 0 <= b for a, b in zip(x, x[1:]))
    print(service, track, "measured", tone, "Hz")
    assert abs(tone - hz) < 8
