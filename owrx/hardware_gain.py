"""Driver gain controls and nominal gain readback; independent of spectrum power."""
import math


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
    if family == "airspy" and value == "hardware" and "auto_level" in state and state.get("agc_supported"):
        return "HWAGC=1"
    if value == "auto":
        if state.get("agc_supported") is not True:
            raise ValueError("Driver does not advertise adjustable AGC")
        return "auto"
    if family == "airspy" and isinstance(value, dict) and set(value) == {"mode", "level"}:
        value = airspy_preset(value["mode"], value["level"])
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

# libairspy airspy.c: official 22-step tables, highest gain first.
# https://github.com/airspy/airspyone_host/blob/master/libairspy/src/airspy.c
_AIRSPY_TABLES = {
    "linearity": (
        (14,14,14,13,12,10,9,9,8,9,8,6,5,3,1,0,0,0,0,0,0,0),
        (12,12,11,9,8,7,6,6,5,0,0,1,0,0,2,2,1,1,1,1,0,0),
        (13,12,11,11,11,11,11,10,10,10,10,10,10,10,10,10,9,8,7,6,5,4)),
    "sensitivity": (
        (14,14,14,14,14,14,14,14,14,13,12,12,9,9,8,7,6,5,3,2,1,0),
        (12,12,12,12,11,10,10,9,9,8,7,4,4,4,3,2,2,1,0,0,0,0),
        (13,12,11,10,9,8,7,6,5,5,5,5,5,4,4,4,4,4,4,4,4,4)),
}


def airspy_preset(mode, level):
    if mode not in _AIRSPY_TABLES or type(level) is not int or not 0 <= level <= 21:
        raise ValueError("Invalid Airspy preset or level")
    return dict(zip(("LNA", "MIX", "VGA"), (row[21-level] for row in _AIRSPY_TABLES[mode])))
