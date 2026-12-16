"""Read-only experiments for SDRplay's vendor power reference.

No RF generator, no changes to live device or station settings. Results are
evidence of vendor SOFTWARE playback behavior, not a production RF reference.
"""
import argparse
from array import array
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import struct
import sys
import time


FREQUENCIES = (7100000, 145000000, 435000000)
GAINS = (20, 40, 60)
LEVELS = (-40, -50, -60)
TONE_HZ = 1000
# Compatibility value seen in fventuri/rsp-recorder's SDRuno auxi writer.
# This is an opaque file-format field, NOT a known dBm conversion constant.
AUXI_DB_OFFSET = 0xe49b72a9


def chunk(tag, data):
    return tag + struct.pack("<I", len(data)) + data + bytes(len(data) % 2)


def systemtime(value):
    return struct.pack("<8H", value.year, value.month, (value.weekday()+1)%7,
                       value.day, value.hour, value.minute, value.second,
                       value.microsecond//1000)


def wav_fixture(center, gain, level, rate, seconds):
    if rate <= 2*TONE_HZ or rate % TONE_HZ or seconds < 1:
        raise ValueError("Use an integer number of samples per tone period")
    period = rate // TONE_HZ
    amplitude = 32768 * 10**(level/20)
    samples = array("h")
    for n in range(period):
        phase = 2*math.pi*n/period
        samples.extend((round(amplitude*math.cos(phase)), round(amplitude*math.sin(phase))))
    actual_dbfs = 10*math.log10(sum(x*x for x in samples)/period/32768**2)
    if sys.byteorder != "little":
        samples.byteswap()
    raw = samples.tobytes() * (TONE_HZ*seconds)
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    aux = systemtime(start)+systemtime(start+timedelta(seconds=seconds))
    aux += struct.pack("<9I24I", center, 0, 0, 0, 0, AUXI_DB_OFFSET, 0,
                       round(gain*1000), 0, *([0]*24))
    fmt = struct.pack("<HHIIHH", 1, 2, rate, rate*4, 4, 16)
    body = b"WAVE"+chunk(b"fmt ",fmt)+chunk(b"auxi",aux)+chunk(b"data",raw)
    return b"RIFF"+struct.pack("<I",len(body))+body, actual_dbfs


def generate(directory, rate=192000, seconds=15, frequencies=FREQUENCIES):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    cases = []
    for frequency in frequencies:
        for gain in GAINS:
            for level in LEVELS:
                name = f"f{frequency}-g{gain}-p{abs(level)}"
                raw, actual = wav_fixture(frequency,gain,level,rate,seconds)
                file = name+".wav"
                (directory/file).write_bytes(raw)
                cases.append(dict(id=name,file=file,center_hz=frequency,tone_hz=TONE_HZ,
                                  gain_db=gain,nominal_dbfs=level,actual_dbfs=actual,
                                  sha256=hashlib.sha256(raw).hexdigest()))
    manifest = dict(schema=1,kind="synthetic_sdruno_playback",rate=rate,seconds=seconds,
                    normalization="complex_cs16_div32768",cases=cases)
    (directory/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    return manifest


def parse_sm2(response):
    # SDRuno release notes 1.33: SM00668; = -66.8 dBm.
    match = re.fullmatch(rb"SM0([0-9]{4});",response)
    if match is None:
        raise ValueError("Invalid SM2 response: "+repr(response))
    return -int(match.group(1))/10


def cat_query(port, command):
    port.write(command)
    reply = port.read_until(b";",64)
    if not reply.endswith(b";"):
        raise ValueError("Incomplete CAT response")
    return reply


def read_frequency(port):
    match = re.fullmatch(rb"FA([0-9]{11});",cat_query(port,b"FA;"))
    if match is None:
        raise ValueError("Invalid VFO A response")
    return int(match.group(1))


def collect(directory, case_id, port_name, baud, count):
    import serial  # optional dependency only for real SDRuno CAT acquisition
    directory = Path(directory)
    manifest = json.loads((directory/"manifest.json").read_text(encoding="utf-8"))
    case = next(c for c in manifest["cases"] if c["id"]==case_id)
    if hashlib.sha256((directory/case["file"]).read_bytes()).hexdigest()!=case["sha256"]:
        raise ValueError("Fixture hash mismatch")
    readings = []
    raw = []
    with serial.Serial(port_name,baud,timeout=1,write_timeout=1) as port:
        port.reset_input_buffer()
        before = read_frequency(port)
        if before != case["center_hz"]:
            raise ValueError("Tune VFO A to fixture center frequency")
        for _ in range(count):
            reply = cat_query(port,b"SM2;")
            raw.append(reply.decode("ascii"))
            readings.append(parse_sm2(reply))
            time.sleep(.2)
        after = read_frequency(port)
        if after != before:
            raise ValueError("VFO changed during measurement")
    result = dict(id=case_id,fixture_sha256=case["sha256"],vfo_hz=before,
                  readings_dbm=readings,raw_cat=raw,utc=datetime.now(timezone.utc).isoformat())
    with (directory/"readings.jsonl").open("a",encoding="utf-8") as file:
        file.write(json.dumps(result)+"\n")
    return result


def evaluate(manifest, readings, tolerance=1.0):
    if not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("Invalid tolerance")
    cases = {c["id"]:c for c in manifest["cases"]}
    values = {}
    for row in readings:
        c = cases[row["id"]]
        if row["fixture_sha256"]!=c["sha256"] or row["vfo_hz"]!=c["center_hz"]:
            raise ValueError("Measurement does not identify the expected fixture")
        samples = row["readings_dbm"]
        if len(samples)<3 or not all(type(v) in (float,int) and math.isfinite(v) for v in samples):
            raise ValueError("At least three finite readings required")
        if max(samples)-min(samples)>tolerance:
            raise ValueError("Unstable meter readings for "+c["id"])
        values.setdefault(c["id"],[]).append(statistics.median(samples))
    missing = sorted(set(cases)-set(values))
    bands = []
    for frequency in sorted({c["center_hz"] for c in cases.values()}):
        band = [c for c in cases.values() if c["center_hz"]==frequency]
        if any(c["id"] not in values for c in band):
            continue
        offsets = []
        repeat_spread = []
        for c in band:
            samples = values[c["id"]]
            repeat_spread.append(max(samples)-min(samples))
            # Candidate law P_dBm = P_dBFS + C - G.
            offsets.append(statistics.median(samples)-c["actual_dbfs"]+c["gain_db"])
        intercept = statistics.mean(offsets)
        max_error = max(abs(x-intercept) for x in offsets)
        amp_errors = []
        gain_errors = []
        for a in band:
            for b in band:
                pa = statistics.median(values[a["id"]])
                pb = statistics.median(values[b["id"]])
                if a["gain_db"]==b["gain_db"]:
                    amp_errors.append(abs((pa-pb)-(a["actual_dbfs"]-b["actual_dbfs"])))
                if a["nominal_dbfs"]==b["nominal_dbfs"]:
                    gain_errors.append(abs((pa-pb)+(a["gain_db"]-b["gain_db"])))
        passed = max([max_error,*amp_errors,*gain_errors,*repeat_spread]) <= tolerance
        bands.append(dict(center_hz=frequency,candidate_intercept_db=intercept,
                          max_residual_db=max_error,max_amplitude_difference_error_db=max(amp_errors),
                          max_gain_difference_error_db=max(gain_errors),
                          max_repeat_spread_db=max(repeat_spread),consistent=passed))
    return dict(kind="vendor_playback_evidence_only",missing=missing,bands=bands,
                consistent=bool(bands) and not missing and all(b["consistent"] for b in bands),
                eligible_for_live_rf_reference=False,
                boundary="Playback consistency cannot establish hardware model, RF path, or live ADC scaling.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action",required=True)
    make = sub.add_parser("generate")
    make.add_argument("directory")
    make.add_argument("--rate",type=int,default=192000)
    make.add_argument("--seconds",type=int,default=15)
    make.add_argument("--center",type=int,action="append")
    acquire = sub.add_parser("collect")
    acquire.add_argument("directory")
    acquire.add_argument("case_id")
    acquire.add_argument("--port",required=True)
    acquire.add_argument("--baud",type=int,default=9600)
    acquire.add_argument("--count",type=int,default=5)
    analyze = sub.add_parser("evaluate")
    analyze.add_argument("directory")
    args = parser.parse_args()
    directory = Path(args.directory)
    if args.action=="generate":
        result = generate(directory,args.rate,args.seconds,args.center or FREQUENCIES)
    elif args.action=="collect":
        if args.count<3:
            parser.error("--count must be at least 3")
        result = collect(directory,args.case_id,args.port,args.baud,args.count)
    else:
        manifest = json.loads((directory/"manifest.json").read_text(encoding="utf-8"))
        readings = [json.loads(line) for line in (directory/"readings.jsonl").read_text(encoding="utf-8").splitlines() if line]
        result = evaluate(manifest,readings)
        (directory/"report.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))
    if args.action=="evaluate" and not result["consistent"]:
        return 1
    return 0


if __name__=="__main__":
    sys.exit(main())
