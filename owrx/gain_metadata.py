"""Hardware-independent gain metadata in capture-relative sample coordinates."""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class GainSpan:
    """Gain metadata for an exact interval in one contiguous IQ stream epoch.

    settled is explicitly asserted by the producer only when gain association,
    analog settling and overload status are known for all covered samples.
    """
    first_sample: int
    count: int
    gain_db: float
    settled: bool


def slice_gain_spans(spans, first_sample, count):
    """Intersect ordered gain blocks with an FFT frame in the same stream epoch.

    Do not synthesize gain across gaps or merge different epochs. The caller
    resets the block list on a hardware reset, loss, or frontend reconfiguration.
    """
    if type(first_sample) is not int or type(count) is not int or first_sample < 0 or count <= 0:
        raise ValueError("Invalid frame interval")
    end = first_sample + count
    cursor = first_sample
    result = []
    for span in spans:
        if type(span.first_sample) is not int or type(span.count) is not int or span.count <= 0:
            raise ValueError("Invalid gain block")
        start = max(first_sample, span.first_sample)
        stop = min(end, span.first_sample + span.count)
        if start >= stop:
            continue
        if start != cursor:
            raise ValueError("Gain block gap or overlap")
        result.append(GainSpan(start, stop-start, span.gain_db, span.settled))
        cursor = stop
    if cursor != end:
        raise ValueError("Incomplete gain block coverage")
    return result


@dataclass(frozen=True)
class MeasuredIQBlock:
    """Raw CF32 bytes plus gain spans from one uninterrupted hardware epoch.

    Sample starts are rebased to the capture origin by the hardware adapter.
    Empty spans mean no reliable gain metadata. Nonempty spans cover the block
    exactly. A settled span carries effective gain, not a register index.
    """
    payload: bytes
    sample_start: int
    epoch: int
    spans: tuple[GainSpan, ...] = ()

    def __post_init__(self):
        if (not isinstance(self.payload, bytes) or not self.payload or len(self.payload) % 8
                or type(self.sample_start) is not int or self.sample_start < 0
                or type(self.epoch) is not int or self.epoch < 0):
            raise ValueError("Invalid measured IQ block")
        cursor = self.sample_start
        for span in self.spans:
            if (type(span.first_sample) is not int or span.first_sample != cursor
                    or type(span.count) is not int or span.count <= 0
                    or type(span.settled) is not bool
                    or type(span.gain_db) not in (int, float) or not math.isfinite(span.gain_db)):
                raise ValueError("Invalid measured IQ gain span")
            cursor += span.count
        if self.spans and cursor != self.sample_start + self.count:
            raise ValueError("Gain spans do not cover the IQ block")

    @property
    def count(self):
        return len(self.payload) // 8

    def prefix(self, count):
        if type(count) is not int or not 0 < count <= self.count:
            raise ValueError("Invalid IQ block prefix")
        if count == self.count:
            return self
        spans = tuple(slice_gain_spans(self.spans, self.sample_start, count)) if self.spans else ()
        return MeasuredIQBlock(self.payload[:count*8], self.sample_start, self.epoch, spans)

    def metadata(self):
        return {"type": "gain_metadata", "sample_start": self.sample_start,
                "sample_count": self.count, "epoch": self.epoch,
                "spans": [{"sample_start": s.first_sample, "sample_count": s.count,
                           "gain_db": s.gain_db, "settled": s.settled} for s in self.spans]}


def sample_aligned_reference_gain(reference):
    """Validate the adapter's explicit common-gain RF reference contract."""
    if reference is None or reference.get("method") != "sample_aligned_gain_reference":
        return None
    gain = reference.get("reference_gain_db")
    offset = reference.get("offset_db")
    uncertainty = reference.get("uncertainty_db")
    provenance = reference.get("provenance")
    if (not all(type(v) in (int, float) and math.isfinite(v) for v in (gain, offset, uncertainty))
            or uncertainty < 0 or not isinstance(provenance, str) or not provenance.strip()):
        raise ValueError("Invalid sample-aligned RF reference")
    return gain
