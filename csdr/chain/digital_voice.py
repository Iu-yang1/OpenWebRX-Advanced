"""Shared digital voice factory for listening and independent observation."""
from owrx.signal_stream import DIGITAL_VOICE_IF_RATES


def build_digital_voice(mode, codecserver=""):
    if mode not in DIGITAL_VOICE_IF_RATES:
        raise ValueError("Unsupported digital voice mode")
    if mode in ("dmr", "dstar", "ysf", "nxdn", "p25"):
        from csdr.chain.digiham import Dmr, Dstar, Ysf, Nxdn, P25
        return {"dmr":Dmr,"dstar":Dstar,"ysf":Ysf,"nxdn":Nxdn,"p25":P25}[mode](codecserver)
    if mode == "m17":
        from csdr.chain.m17 import M17
        return M17()
    if mode == "tetra":
        from csdr.chain.tetra import Tetra
        return Tetra()
    from csdr.chain.freedv import FreeDV, RADE
    return FreeDV() if mode == "freedv" else RADE()
