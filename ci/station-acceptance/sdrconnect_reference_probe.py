"""SDRconnect v1.0.3 read-only reference discovery; never retunes or starts a device."""
import argparse
import json
import math
import time


PROPERTIES = ("api_version","active_device","started","overload","device_center_frequency",
              "device_sample_rate","device_vfo_frequency","filter_bandwidth","demodulator",
              "active_antenna","lna_state","signal_power","signal_snr")


def query(socket, prop, device="primary", timeout=3):
    request = dict(event_type="get_property",property=prop,value="",device=device)
    socket.send(json.dumps(request))
    deadline = time.monotonic()+timeout
    while time.monotonic()<deadline:
        message = socket.recv(timeout=max(.001,deadline-time.monotonic()))
        if not isinstance(message,str):
            continue
        data = json.loads(message)
        if (data.get("event_type")=="get_property_response" and data.get("property")==prop
                and data.get("device","primary")==device):
            return data["value"]
    raise TimeoutError(prop)


def snapshot(socket, device):
    before = {prop:query(socket,prop,device) for prop in PROPERTIES if prop not in ("signal_power","signal_snr")}
    power = float(query(socket,"signal_power",device))
    snr = float(query(socket,"signal_snr",device))
    after = {prop:query(socket,prop,device) for prop in before}
    if not all(math.isfinite(v) for v in (power,snr)):
        raise ValueError("Nonfinite vendor measurement")
    stable = before==after and str(before["started"]).lower()=="true" and str(before["overload"]).lower()=="false"
    return dict(kind="sdrconnect_vendor_measurement",device=device,properties=before,
                stable_control_snapshot=stable,signal_power_reported_db=power,
                signal_snr_db=snr,eligible_for_live_rf_reference=False,
                boundary="API 1.0.3 calls signal_power dB, not explicitly dBm; not sample-aligned IQ calibration.")


def main():
    from websockets.sync.client import connect
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--device",choices=("primary","secondary"),default="primary")
    args=parser.parse_args()
    with connect(args.url,open_timeout=5,close_timeout=2) as socket:
        print(json.dumps(snapshot(socket,args.device),indent=2))


if __name__=="__main__":
    main()
