"""Versioned observation stream and bounded on-disk recording primitives."""
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import struct
import wave


FRAME = struct.Struct("!4sQQI")
MAGIC = b"OWS1"
SAMPLE_BYTES = {"cf32_le": 8, "ri16_le": 2}
DIGITAL_VOICE_IF_RATES = {"dmr": 48000, "dstar": 48000, "ysf": 48000, "nxdn": 48000, "p25": 48000, "m17": 48000, "freedv": 8000, "radel": 8000, "radeu": 8000, "tetra": 96000}
AF_MODES = ("am", "nfm", "usb", "lsb", "sam", "cw", "wfm", "bcfm", *DIGITAL_VOICE_IF_RATES)


@dataclass(frozen=True)
class SignalDescriptor:
    kind: str
    datatype: str
    sample_rate: int
    frequency: int
    source_id: str
    mode: str = ""
    channels: int = 1

    def __post_init__(self):
        if self.kind not in ("iq", "if", "af") or self.datatype != ("ri16_le" if self.kind == "af" else "cf32_le"):
            raise ValueError("Invalid signal datatype")
        if type(self.channels) is not int or self.channels not in ((1, 2) if self.kind == "af" else (1,)):
            raise ValueError("Invalid channel count")
        if type(self.sample_rate) is not int or self.sample_rate <= 0 or type(self.frequency) is not int:
            raise ValueError("Invalid signal rate/frequency")

    @property
    def frame_bytes(self):
        return SAMPLE_BYTES[self.datatype] * self.channels

    def as_dict(self):
        result = {"protocol": 1, "kind": self.kind, "datatype": self.datatype,
                "sample_rate": self.sample_rate, "frequency": self.frequency,
                "source_id": self.source_id, "mode": self.mode, "channels": self.channels,
                "timestamp_basis": "host_receive_not_hardware"}
        return result

    def metadata(self, timestamp, reason):
        global_info = {"core:datatype": self.datatype, "core:sample_rate": self.sample_rate,
                       "core:version": "1.2.5", "core:num_channels": self.channels,
                       "core:recorder": "OpenWebRX-Advanced observation",
                       "core:description": f"{self.kind} source={self.source_id} mode={self.mode} RF tuned={self.frequency} Hz; host receive timestamp; end={reason}"}
        capture = {"core:sample_start": 0, "core:datetime": timestamp}
        if self.kind != "af":
            capture["core:frequency"] = self.frequency
        return {"global": global_info, "captures": [capture], "annotations": []}


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def pack_frame(descriptor, sequence, sample_start, payload):
    if not payload or len(payload) % descriptor.frame_bytes:
        raise ValueError("Incomplete signal sample")
    return FRAME.pack(MAGIC, sequence, sample_start, len(payload) // descriptor.frame_bytes) + payload


def unpack_frame(descriptor, frame):
    if len(frame) < FRAME.size:
        raise ValueError("Truncated header")
    magic, sequence, sample_start, count = FRAME.unpack_from(frame)
    payload = frame[FRAME.size:]
    if magic != MAGIC or not count or len(payload) != count * descriptor.frame_bytes:
        raise ValueError("Invalid observation frame")
    return sequence, sample_start, count, payload


class RecordingWriter:
    """One immutable-format capture; final files appear only after closure."""

    def __init__(self, directory, recording_id, descriptor, container):
        if (container == "ts") != (descriptor.kind == "ts"):
            raise ValueError("TS requires MPEG transport packets")
        if container not in ("sigmf", "wav", "ts") or container == "wav" and descriptor.kind != "af":
            raise ValueError("WAV requires real PCM AF")
        self.descriptor = descriptor
        self.container = container
        self.directory = Path(directory)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        extension = {"wav": ".wav", "ts": ".ts", "sigmf": ".sigmf-data"}[container]
        self.path = self.directory / (recording_id + extension)
        self.partial = self.path.with_suffix(self.path.suffix + ".part")
        self.raw = self.partial.open("xb")
        self.wav = None
        self.timestamp = None
        self.samples = 0
        if container == "wav":
            self.wav = wave.open(self.raw, "wb")
            self.wav.setnchannels(descriptor.channels)
            self.wav.setsampwidth(2)
            self.wav.setframerate(descriptor.sample_rate)

    def write(self, data, sample_start):
        if sample_start != self.samples or len(data) % self.descriptor.frame_bytes:
            raise ValueError("Discontinuous or incomplete samples")
        if self.timestamp is None:
            self.timestamp = utc_now()
        if self.wav is None:
            self.raw.write(data)
        else:
            self.wav.writeframesraw(data)
        self.samples += len(data) // self.descriptor.frame_bytes

    def close(self, reason):
        try:
            if self.wav is not None:
                self.wav.close()
            self.raw.flush()
            os.fsync(self.raw.fileno())
        finally:
            self.raw.close()
        if not self.samples:
            self.partial.unlink(missing_ok=True)
            return []
        self.partial.replace(self.path)
        files = [self.path.name]
        if self.container == "sigmf":
            meta = self.path.with_suffix(".sigmf-meta")
            partial = meta.with_suffix(".sigmf-meta.part")
            partial.write_text(json.dumps(self.descriptor.metadata(self.timestamp, reason), indent=2) + "\n",
                               encoding="utf-8")
            partial.replace(meta)
            files.append(meta.name)
        return files
