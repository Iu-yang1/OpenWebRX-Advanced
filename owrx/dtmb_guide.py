"""Read actual-multiplex DVB EIT present/following from packet-aligned TS."""
import json
import subprocess
from datetime import date, timedelta


def sections(data):
    pending = bytearray()
    previous = None
    for pos in range(0, len(data) - 187, 188):
        packet = data[pos:pos + 188]
        if packet[0] != 0x47 or (packet[1] & 0x9f) or packet[2] != 0x12:
            continue
        if not packet[3] & 16:
            continue
        counter = packet[3] & 15
        if previous is not None and counter != (previous + 1) % 16:
            pending.clear()
        previous = counter
        start = 5 + packet[4] if packet[3] & 32 else 4
        if start >= 188:
            continue
        if packet[1] & 64:
            pointer = packet[start]
            start += 1
            if pending:
                pending.extend(packet[start:start + pointer])
                if len(pending) >= 3:
                    length = 3 + (int.from_bytes(pending[1:3], "big") & 4095)
                    if len(pending) >= length:
                        yield pending[:length]
                pending.clear()
            start += pointer
        elif not pending:
            continue
        pending.extend(packet[start:])
        while len(pending) >= 3:
            if pending[0] == 255:
                pending.clear()
                break
            size = 3 + (int.from_bytes(pending[1:3], "big") & 4095)
            if len(pending) < size:
                break
            yield pending[:size]
            del pending[:size]


def event_names(descriptors):
    while len(descriptors) >= 2:
        tag, length = descriptors[:2]
        value = descriptors[2:2 + length]
        descriptors = descriptors[2 + length:]
        if tag != 0x4d or len(value) < 4:
            continue
        title = value[4:4 + value[3]]
        if not title:
            continue
        charset = {0x13: "gb18030", 0x14: "big5", 0x15: "utf-8"}.get(title[0])
        if charset:
            return title[1:].decode(charset, errors="replace")
        return title.decode("gb18030", errors="replace")
    return ""


def guide(data):
    services = {}
    for section in sections(data):
        if len(section) < 30 or section[0] != 0x4e or not section[5] & 1:
            continue
        service = int.from_bytes(section[3:5], "big")
        pos = 14
        while pos + 12 <= len(section) - 4:
            mjd = int.from_bytes(section[pos + 2:pos + 4], "big")
            day = date(1858, 11, 17) + timedelta(days=mjd)
            clock = section[pos + 4:pos + 6].hex(":")
            length = int.from_bytes(section[pos + 10:pos + 12], "big") & 4095
            pos += 12
            if pos + length > len(section) - 4:
                break
            title = event_names(section[pos:pos + length])
            if title:
                services.setdefault(service, set()).add(f"{day} {clock} {title}")
            pos += length
    return {key: sorted(values)[:2] for key, values in services.items()}


def probe_programs(sample):
    probe = subprocess.run(
        ["ffprobe", "-loglevel", "error", "-f", "mpegts", "-show_programs",
         "-of", "json", "pipe:0"], input=sample, stdout=subprocess.PIPE, timeout=10)
    if probe.returncode:
        raise ValueError("Failed to identify MPEG-TS programs")
    events = guide(sample)
    programs = []
    for item in json.loads(probe.stdout)["programs"]:
        programs.append({
            "id": item["program_id"],
            "name": item.get("tags", {}).get("service_name", ""),
            "events": events.get(item["program_id"], []),
            "audio": [stream.get("tags", {}).get("language", "Audio") + " · " +
                      stream.get("codec_name", "?") for stream in item["streams"]
                      if stream.get("codec_type") == "audio"],
            "codecs": [stream.get("codec_name", "?") for stream in item["streams"]]
        })
    return programs
