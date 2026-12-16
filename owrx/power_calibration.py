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


# API 3.x hardware identities. RSP2pro is reported as RSP2 by Soapy;
# the source/profile identity still separates individually supplied references.
SDRPLAY_MODELS = frozenset(("RSP1","RSP1A","RSP1B","RSP2","RSP2PRO","RSPDUO","RSPDX","RSPDXR2"))
FRONTEND_FIELDS = ("antenna","channel","bandwidth_hz")


def frequency_correction(reference, center, rate):
    """Validated optional RF correction knots (Hz, dB) covering the whole IQ span.

    The provider establishes that interpolation is valid within each segment.
    No extrapolation or implicit transfer between receiver configurations.
    """
    points = reference.get("frequency_correction_db")
    if points is None:
        return None
    if not isinstance(points, (list, tuple)) or len(points) < 2:
        raise ValueError("RF frequency correction needs at least two knots")
    previous = -math.inf
    for point in points:
        if (not isinstance(point, (list, tuple)) or len(point) != 2
                or not all(type(v) in (int, float) and math.isfinite(v) for v in point)
                or point[0] <= previous):
            raise ValueError("Invalid RF frequency correction knots")
        previous = point[0]
    if points[0][0] > center-rate/2 or points[-1][0] < center+rate/2:
        raise ValueError("RF frequency correction does not cover sampled band")
    return points


def _with_frequency_correction(result, record, center, rate):
    points = frequency_correction(record, center, rate)
    if points is not None:
        result["frequency_correction_db"] = points
    return result


def sdrplay_model(value):
    model = str(value).upper().replace("-","").replace(" ","").replace("_","")
    return model if model in SDRPLAY_MODELS else None


def load_sdrplay_reference(path, source, profile, rate, state):
    """Select a vendor reference for the actual receiver frontend, without calibration.

    No gain-reduction table establishes an ADC-to-RF absolute reference.
    A supplied record must identify the source/profile, model, rate and actual
    antenna/channel/bandwidth/settings. Never transfer a reference between
    models, tuner paths or incompatible sample normalization.
    """
    model = sdrplay_model(state.get("hardware"))
    if not path or model is None or state.get("supported") is not True or state.get("agc") is not False:
        return None
    gain,frequency = state.get("driver_current_gain_db"),state.get("frequency")
    if type(frequency) not in (int,float) or not math.isfinite(frequency):
        return None
    current_gain_available = type(gain) in (int,float) and math.isfinite(gain)
    if state.get("sample_rate_hz") != rate:
        return None
    if any(state.get(k) is None for k in FRONTEND_FIELDS):
        return None
    if not isinstance(state.get("frontend_settings"),dict) or any(v is None for v in state["frontend_settings"].values()):
        return None
    records = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(records,list):
        raise ValueError("RF reference file must be a list")
    matches = []
    for record in records:
        if not isinstance(record,dict):
            raise ValueError("RF reference entry must be an object")
        if (sdrplay_model(record.get("hardware")),record.get("source_id"),record.get("profile_id"),record.get("sample_rate")) != (model,source,profile,rate):
            continue
        if record.get("normalization") != "connector_cf32_complex_magnitude":
            continue
        frontend = record.get("frontend")
        if not isinstance(frontend,dict) or any(k not in frontend or frontend[k]!=state[k] for k in FRONTEND_FIELDS):
            continue
        if frontend.get("settings") != state["frontend_settings"]:
            continue
        lo,hi = record["frequency_min_hz"],record["frequency_max_hz"]
        if not all(type(v) in (int,float) and math.isfinite(v) for v in (lo,hi)) or lo>hi:
            raise ValueError("Invalid RF reference frequency range")
        # The whole IQ passband must be covered, not merely its center.
        if not lo <= frequency-rate/2 <= frequency+rate/2 <= hi:
            continue
        scale = record["full_scale_reference_dbm"]
        external,uncertainty = record.get("external_gain_db",0),record["uncertainty_db"]
        provenance = record["provenance"]
        if not all(type(v) in (int,float) and math.isfinite(v) for v in (scale,external,uncertainty)) or uncertainty<0:
            raise ValueError("Invalid RF reference values")
        if "fixed_gain_state" in record:
            # Direct reference at a documented hardware gain state also works
            # with stock drivers that do not expose CURRENT. No gain extrapolation.
            fixed = record["fixed_gain_state"]
            gains = state.get("gains",{})
            if not isinstance(fixed,dict) or set(fixed)!={"RFGR","IFGR"}:
                raise ValueError("Fixed RF reference requires RFGR and IFGR")
            if any(type(v) not in (int,float) or not math.isfinite(v) for v in fixed.values()):
                raise ValueError("Invalid fixed gain reference")
            if any(gains.get(k,{}).get("value")!=v for k,v in fixed.items()):
                continue
            offset = scale-external
            method = "supplied_reference_exact_gain_state"
        else:
            if not current_gain_available:
                continue
            ref_gain = record["reference_gain_db"]
            if type(ref_gain) not in (int,float) or not math.isfinite(ref_gain):
                raise ValueError("Invalid reference gain")
            offset = input_referred_dbm(0,scale,ref_gain,gain,external)
            method = "supplied_reference_fixed_gain_estimate"
        if not isinstance(provenance,str) or not provenance.strip():
            raise ValueError("RF reference provenance is required")
        matches.append(_with_frequency_correction(
            {"method":method,"hardware":model,"offset_db":offset,
             "gain_db":gain if current_gain_available else None,
             "uncertainty_db":uncertainty,"provenance":provenance,"frequency_hz":frequency},
            record, frequency, rate))
    # Ambiguous overlapping reference records are not silently selected.
    return matches[0] if len(matches)==1 else None



def airspy_gain_status(driver, state):
    """Describe stock Soapy readback without treating setting indices as dB."""
    family = str(driver).lower()
    if family not in ("airspy", "airspyhf") or state.get("supported") is not True:
        return state
    if str(state.get("driver", "")).lower() != family or str(state.get("hardware", "")).lower() != family:
        return {"supported": False, "reason": "Unexpected Airspy driver identity"}
    return {
        **state, "gain_family": family,
        "gain_semantics": "stage_indices" if family == "airspy" else "nominal_hf_attenuation_lna",
        "gain_readback_kind": "driver_cached_control_state",
        "sample_aligned_gain": False,
        "internal_digital_agc": None if family == "airspy" else "not_observable",
    }


def encode_airspy_runtime_gain(state, value):
    """Use the live advertised stage names/ranges, not another radio's controls."""
    family = state.get("gain_family")
    if state.get("supported") is not True or family not in ("airspy", "airspyhf"):
        raise ValueError("Airspy driver gain readback unavailable")
    stages = state.get("gains", {})
    if not stages:
        raise ValueError("Driver exposes no adjustable Airspy gain stages")
    if value == "auto":
        if state.get("agc_supported") is not True:
            raise ValueError("Driver does not advertise adjustable AGC")
        return "auto"
    expected = ("LNA", "MIX", "VGA") if family == "airspy" else ("LNA", "RF")
    if not isinstance(value, dict) or set(value) != set(expected) or not all(k in stages for k in expected):
        raise ValueError("Supply the complete driver-advertised Airspy gain state")
    encoded = []
    for name in expected:
        control = stages[name]
        number = value[name]
        lo, hi, step = (control.get(k) for k in ("min", "max", "step"))
        if (control.get("read_only") or not all(type(v) in (int, float) and math.isfinite(v)
                for v in (number, lo, hi)) or not lo <= number <= hi):
            raise ValueError("Gain outside driver range: " + name)
        # A driver may omit the step (zero). The Airspy R2/Mini interface
        # nevertheless takes integer indices, and HF+ takes 6 dB steps.
        if not isinstance(step, (int, float)) or not math.isfinite(step) or step <= 0:
            step = 1 if family == "airspy" else 6
        delta = (number-lo)/step
        if not math.isclose(delta, round(delta), rel_tol=0, abs_tol=1e-8):
            raise ValueError("Gain outside driver step: " + name)
        encoded.append(f"{name}={number:g}")
    return ",".join(encoded)


def _airspy_serial(value):
    if not isinstance(value, str):
        return None
    try:
        serial = int(value, 16)
    except ValueError:
        return None
    return serial if 0 < serial < 2**64 else None


def load_airspy_reference(path, source, profile, rate, state, configured_serial):
    """Optional exact-state R2/Mini reference; no transfer between units or stages.

    Stock drivers expose cached stage indices, not calibrated gain. HF+ digital
    AGC is deliberately not treated as a fixed gain even when analog AGC is off.
    """
    serial = _airspy_serial(configured_serial)
    if (not path or serial is None or _airspy_serial(state.get("serial")) != serial
            or state.get("supported") is not True or state.get("gain_family") != "airspy"
            or state.get("agc") is not False or state.get("sample_rate_hz") != rate):
        return None
    frequency = state.get("frequency")
    if type(frequency) not in (int, float) or not math.isfinite(frequency):
        return None
    frontend = state.get("frontend_settings")
    if (any(state.get(k) is None for k in FRONTEND_FIELDS) or not isinstance(frontend, dict)
            or not {"biastee", "bitpack"} <= set(frontend) or any(v is None for v in frontend.values())):
        return None
    gains = state.get("gains", {})
    stages = ("LNA", "MIX", "VGA")
    actual = {k: gains.get(k, {}).get("value") for k in stages}
    if any(type(v) not in (int, float) or not math.isfinite(v) or v != int(v) or not 0 <= v <= 15
           for v in actual.values()):
        return None
    records = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise ValueError("Airspy reference file must be a list")
    matches = []
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("RF reference entry must be an object")
        if (record.get("driver"), _airspy_serial(record.get("serial")), record.get("source_id"),
                record.get("profile_id"), record.get("sample_rate")) != ("airspy", serial, source, profile, rate):
            continue
        if record.get("normalization") != "connector_cf32_complex_magnitude":
            continue
        if record.get("hardware") not in ("Airspy R2", "Airspy Mini"):
            continue
        expected = record.get("frontend")
        if (not isinstance(expected, dict) or any(expected.get(k) != state[k] for k in FRONTEND_FIELDS)
                or expected.get("settings") != frontend or record.get("fixed_gain_state") != actual):
            continue
        lo, hi = record["frequency_min_hz"], record["frequency_max_hz"]
        scale, external = record["full_scale_reference_dbm"], record.get("external_gain_db", 0)
        uncertainty, provenance = record["uncertainty_db"], record["provenance"]
        if (not all(type(v) in (int, float) and math.isfinite(v) for v in (lo, hi, scale, external, uncertainty))
                or lo > hi or uncertainty < 0 or not isinstance(provenance, str) or not provenance.strip()):
            raise ValueError("Invalid Airspy reference")
        if not lo <= frequency-rate/2 <= frequency+rate/2 <= hi:
            continue
        matches.append(_with_frequency_correction(
            {"method": "supplied_reference_exact_gain_state", "hardware": record["hardware"],
             "offset_db": scale-external, "gain_db": None, "uncertainty_db": uncertainty,
             "provenance": provenance, "frequency_hz": frequency}, record, frequency, rate))
    return matches[0] if len(matches) == 1 else None
