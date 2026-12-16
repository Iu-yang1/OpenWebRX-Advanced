"""Offline RF power calibration; never substitutes assumed gain for measured gain."""
from dataclasses import dataclass
import math
from statistics import fmean
import json
from pathlib import Path


@dataclass(frozen=True)
class CalibrationKey:
    source_id: str
    profile_id: str
    frequency_hz: int
    sample_rate: int
    gain_state: str


@dataclass(frozen=True)
class PowerCalibration:
    key: CalibrationKey
    offset_db: float
    min_dbfs: float
    max_dbfs: float
    residual_rms_db: float
    uncertainty_db: float

    @classmethod
    def fit(cls, key, points, reference_uncertainty_db, *, max_residual_db=1.0):
        """Fit unit-slope response from (measured dBFS, reference dBm) pairs.

        The key must describe a fixed, documented gain and receiver configuration.
        Reference uncertainty is a standard uncertainty, not a confidence interval.
        """
        points = list(points)
        if len(points) < 3 or not all(math.isfinite(x) and math.isfinite(y) for x, y in points):
            raise ValueError("Three or more finite measured calibration points required")
        if not math.isfinite(reference_uncertainty_db) or reference_uncertainty_db < 0:
            raise ValueError("Invalid reference uncertainty")
        if not math.isfinite(max_residual_db) or max_residual_db <= 0:
            raise ValueError("Invalid residual tolerance")
        low, high = min(x for x, _ in points), max(x for x, _ in points)
        if high - low < 10:
            raise ValueError("Calibration requires at least 10 dB measured span")
        offsets = [y-x for x,y in points]
        offset = fmean(offsets)
        residuals = [v-offset for v in offsets]
        if max(map(abs,residuals)) > max_residual_db:
            raise ValueError("Response is not linear within requested tolerance")
        rms = math.sqrt(fmean(v*v for v in residuals))
        return cls(key,offset,low,high,rms,math.hypot(reference_uncertainty_db,rms))

    def convert(self, key, dbfs):
        if key != self.key:
            raise ValueError("Calibration configuration mismatch")
        if not math.isfinite(dbfs) or not self.min_dbfs <= dbfs <= self.max_dbfs:
            raise ValueError("Outside measured calibration range")
        return dbfs + self.offset_db


# SDRplay API Specification v3.07, section 5, RSP1 (not RSP1A).
# https://www.sdrplay.com/docs/SDRplay_API_Specification_v3.07.pdf
# Values are nominal reductions from maximum gain, not absolute gain.
def rsp1_gain_reduction(frequency_hz, lna_state, ifgr_db):
    if not math.isfinite(frequency_hz) or not 0 <= frequency_hz <= 2e9:
        raise ValueError("Frequency outside RSP1 table")
    if isinstance(lna_state, bool) or lna_state not in (0, 1, 2, 3):
        raise ValueError("Invalid RSP1 LNA state")
    if not math.isfinite(ifgr_db) or not 0 <= ifgr_db <= 59:
        raise ValueError("Invalid IF gain reduction")
    rf = (0, 24, 19, 43) if frequency_hz < 420e6 else (0, 7, 19, 26) if frequency_hz < 1e9 else (0, 5, 19, 24)
    return rf[int(lna_state)] + ifgr_db


def input_referred_dbm(dbfs, full_scale_reference_dbm, reference_gain_db, current_gain_db, external_gain_db=0):
    """Gain-transfer model for an explicitly supplied RF full-scale reference.

    Reference and current gain must describe the same sample normalization and
    signal path. Gain must apply to the actual samples, not a cached UI poll.
    A nominal model is an estimate, not a traceable calibration.
    """
    values = (dbfs, full_scale_reference_dbm, reference_gain_db, current_gain_db, external_gain_db)
    if not all(math.isfinite(v) for v in values):
        raise ValueError("Finite power reference and gain required")
    return dbfs + full_scale_reference_dbm + reference_gain_db - current_gain_db - external_gain_db


def load_rsp1_reference(path, source, profile, rate, state):
    """Optional factory/vendor-supplied scale; no active user calibration.

    An ADC-equivalent reference MUST include the connector's complex sample
    normalization and gainVals.curr convention. No default constant guessed.
    """
    if not path or state.get("hardware") != "RSP1" or state.get("agc") is not False:
        return None
    if not state.get("supported"):
        return None
    gain = state.get("driver_current_gain_db")
    frequency = state.get("frequency")
    if type(gain) not in (int,float) or not math.isfinite(gain) or type(frequency) not in (int,float):
        return None
    records = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(records,list):
        raise ValueError("RF reference file must be a list")
    for record in records:
        if not isinstance(record,dict):
            raise ValueError("RF reference entry must be an object")
        if (record.get("hardware"),record.get("source_id"),record.get("profile_id"),record.get("sample_rate")) != ("RSP1",source,profile,rate):
            continue
        lo,hi = record["frequency_min_hz"],record["frequency_max_hz"]
        if not lo <= frequency <= hi:
            continue
        scale,ref_gain = record["full_scale_reference_dbm"],record["reference_gain_db"]
        external,uncertainty = record.get("external_gain_db",0),record["uncertainty_db"]
        provenance = record["provenance"]
        if not all(type(v) in (int,float) and math.isfinite(v) for v in (lo,hi,scale,ref_gain,external,uncertainty)) or uncertainty < 0:
            raise ValueError("Invalid RF reference values")
        if not isinstance(provenance,str) or not provenance.strip():
            raise ValueError("RF reference provenance is required")
        if record.get("normalization") != "connector_cf32_complex_magnitude":
            raise ValueError("Unsupported RF reference normalization")
        return {"method":"supplied_reference_fixed_gain_estimate","offset_db":input_referred_dbm(0,scale,ref_gain,gain,external),
                "gain_db":gain,"uncertainty_db":uncertainty,"provenance":provenance,"frequency_hz":frequency}
    return None
