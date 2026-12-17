"""Per-client enhancement configuration, independent of decoder settings."""
import math

DEFAULT_AUDIO = {
    "nr": "off", "strength": 0.6, "adaptive_anf": False, "anf_strength": 0.8,
    "highpass": 0, "lowpass": 0,
    "apf": 0, "apf_width": 100, "eq_low": 0, "eq_mid": 0, "eq_high": 0,
    "leveler": False, "target_db": -18, "attack_ms": 10,
    "release_ms": 500, "hang_ms": 100, "max_gain_db": 24,
}
DEFAULT_IF = {
    "dc": False, "iq_auto": False, "iq_gain_db": 0, "iq_phase_deg": 0,
    "notch": False, "notch_hz": 0, "notch_width": 100,
    "wide_nb": False, "nb_threshold": 20,
}
AUDIO_RANGES = {
    "strength": (0, 1), "anf_strength": (0, 1), "highpass": (0, 20000), "lowpass": (0, 24000),
    "apf": (0, 10000), "apf_width": (20, 2000),
    "eq_low": (-12, 12), "eq_mid": (-12, 12), "eq_high": (-12, 12),
    "target_db": (-40, -3), "attack_ms": (1, 200), "release_ms": (20, 5000),
    "hang_ms": (0, 3000), "max_gain_db": (0, 60),
}
IF_RANGES = {
    "iq_gain_db": (-6, 6), "iq_phase_deg": (-20, 20),
    "notch_hz": (-1000000, 1000000), "notch_width": (10, 5000),
    "nb_threshold": (3, 60),
}


def valid_section(value, defaults, ranges, enums):
    if type(value) is not dict or value.keys() != defaults.keys():
        return False
    for key, val in value.items():
        if key in enums:
            if val not in enums[key]:
                return False
        elif type(defaults[key]) is bool:
            if type(val) is not bool:
                return False
        else:
            lo, hi = ranges[key]
            if type(val) not in (int, float) or not math.isfinite(val) or not lo <= val <= hi:
                return False
    return True


def valid_audio(value):
    return valid_section(value, DEFAULT_AUDIO, AUDIO_RANGES, {"nr": ("off", "spectral", "adaptive", "rnnoise", "deepfilternet")}) and (
        not value["highpass"] or not value["lowpass"] or value["highpass"] < value["lowpass"]
    )


def valid_if(value):
    return valid_section(value, DEFAULT_IF, IF_RANGES, {})


def audio_enabled(c):
    return c["nr"] != "off" or any(c[k] for k in (
        "adaptive_anf", "highpass", "lowpass", "apf", "eq_low", "eq_mid", "eq_high", "leveler"))


def if_enabled(c):
    return any(c[k] for k in ("dc", "iq_auto", "iq_gain_db", "iq_phase_deg", "notch", "wide_nb"))


DEFAULT_AGC = {"attack_ms": 10, "release_ms": 500, "hang_ms": 100, "reference_db": -3, "max_gain_db": 60}
AGC_RANGES = {"attack_ms": (1, 200), "release_ms": (20, 5000), "hang_ms": (0, 3000),
              "reference_db": (-40, 0), "max_gain_db": (0, 96)}
DEFAULT_SAM = {"enabled": False, "bandwidth_hz": 100, "sideband": "both", "adaptive": False}
DEFAULT_AFC = {"enabled": False, "range_hz": 500, "pilot_hz": 800, "ssb_pilot": False, "ssb_relative": False}


def valid_agc(value):
    return valid_section(value, DEFAULT_AGC, AGC_RANGES, {})


def valid_sam(value):
    if type(value) is not dict:
        return False
    return valid_section({"sideband": "both", "adaptive": False, **value}, DEFAULT_SAM, {"bandwidth_hz": (20, 300)}, {"sideband": ("both", "usb", "lsb", "auto")})


def agc_coefficients(config, rate):
    """Native ramp e-fold times, not exact signal-level settling times."""
    attack = -math.expm1(-1000/(rate*config["attack_ms"]))
    decay = math.expm1(1000/(rate*config["release_ms"]))
    hang = round(rate*config["hang_ms"]/1000)
    return attack, decay, hang, 10**(config["reference_db"]/20), 10**(config["max_gain_db"]/20)


def valid_afc(value):
    if type(value) is not dict:
        return False
    return valid_section({"ssb_relative":False,**value}, DEFAULT_AFC, {"range_hz": (25, 3000), "pilot_hz": (100, 3000)}, {})
