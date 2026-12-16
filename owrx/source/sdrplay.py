from owrx.source.soapy import SoapyConnectorSource, SoapyConnectorDeviceDescription
from owrx.form.input import Input, CheckboxInput, DropdownInput, NumberInput, DropdownEnum
from owrx.form.input.device import BiasTeeInput, GainInput
from owrx.form.input.validator import Range, RangeValidator
from typing import List
from owrx.property import PropertyLayer
from owrx.source.gain_query import GainQuery
from owrx.power_calibration import rsp1_gain_reduction, sdrplay_model, load_sdrplay_reference
import os
import time
import math


class SdrplaySource(SoapyConnectorSource):
    runtimeGainFamily = "sdrplay"
    ADVANCED_CONNECTOR = "/usr/lib/openwebrx-advanced/soapy_connector_advanced"

    def __init__(self, id, props):
        self.advancedConnector = os.access(self.ADVANCED_CONNECTOR, os.X_OK)
        self.gainQuery = GainQuery()
        self.gainStatus = {}
        self.gainStatusTime = 0.
        self.gainEpoch = 0
        super().__init__(id, props)
        self.deviceGainDefaults = props
        self.runtimeGains = PropertyLayer()
        self.props.addLayer(-1, self.runtimeGains)

    def getCommandMapper(self):
        mapper = super().getCommandMapper()
        if getattr(self, "advancedConnector", False):
            mapper.setBase(self.ADVANCED_CONNECTOR)
        return mapper

    def postStart(self):
        super().postStart()
        self.gainQuery = GainQuery()
        self.gainStatus = {}
        self.gainStatusTime = 0.
        self.gainEpoch += 1

    def getRuntimeGainStatus(self, fresh=False):
        if not getattr(self, "advancedConnector", False):
            return {"supported": False, "reason": "Legacy connector: no driver readback"}
        with self.modificationLock:
            if self.controlSocket is None or self.monitor is None:
                return {"supported": False, "reason": "SDR not running"}
            now = time.monotonic()
            if not fresh and self.gainStatusTime and now-self.gainStatusTime < 1.5:
                return self.gainStatus
            try:
                state = self.gainQuery.read(self.controlSocket)
            except (OSError, ValueError) as exc:
                state = {"supported": False, "reason": str(exc)}
            current = state.get("gains", {}).get("CURRENT", {}).get("value")
            if state.get("supported") and isinstance(current, (int, float)) and math.isfinite(current):
                state["driver_current_gain_db"] = current
            if state.get("supported") and str(state.get("hardware", "")).upper() == "RSP1":
                try:
                    state["nominal_gain_reduction_db"] = rsp1_gain_reduction(
                        state["frequency"], state["gains"]["RFGR"]["value"], state["gains"]["IFGR"]["value"])
                    state["gain_reduction_reference"] = "SDRplay API 3.07 table; not absolute RF power"
                except (KeyError, TypeError, ValueError):
                    pass
            self.gainStatus = state
            self.gainStatusTime = time.monotonic()
            return state

    def getRfPowerReference(self, profile, rate):
        from owrx.config import Config
        path = Config.get()["sdrplay_rf_reference_file"] or os.environ.get("OWRX_RF_REFERENCE_FILE", "")
        if not path:
            return None
        state = self.getRuntimeGainStatus(fresh=True)
        if sdrplay_model(state.get("hardware")) is None:
            return None
        return load_sdrplay_reference(path,self.getId(),profile,rate,state)

    def setRuntimeGain(self, name, value):
        # RFGR is a state index; IFGR is a named gain reduction in dB.
        with self.modificationLock:
            if name == "rfgain_sel" and type(value) is int and 0 <= value <= 27:
                status = getattr(self, "gainStatus", {})
                gains = status.get("gains") or {}
                settings = status.get("settings") or {}
                limits = gains.get("RFGR") or {}
                if limits and not limits["min"] <= value <= limits["max"]:
                    raise ValueError("RFGR outside driver-advertised range")
                command = {"rfgr": value} if limits and "rfgain_sel" not in settings else {
                    "settings": "rfgain_sel={}".format(value)}
            elif name == "agc_setpoint" and type(value) is int and -60 <= value <= 0:
                command = {"settings": "agc_setpoint={}".format(value)}
            elif name == "rf_gain" and (value == "auto" or type(value) is int and 20 <= value <= 59):
                command = {"rf_gain": "auto" if value == "auto" else "IFGR={}".format(value)}
            else:
                raise ValueError("Invalid SDRplay gain request")

            # Property callbacks catch exceptions internally. Send explicitly so
            # a failed socket write is not acknowledged as a successful request.
            sent = self.monitor is not None and self.controlSocket is not None
            if sent:
                self.sendControlMessage(command)
            self.gainStatusTime = 0.
            self.gainEpoch += 1
            self._runtimeGainDispatch = name
            try:
                self.runtimeGains[name] = value
            finally:
                self._runtimeGainDispatch = None
            self.logger.info("SDRplay runtime gain %s=%s (%s)", name, value,
                             "connector command sent" if sent else "pending source start")
            return "sent" if sent else "pending"

    def onPropertyChange(self, changes):
        # The explicit runtime request already dispatched its own command.
        changes = {k: v for k, v in changes.items() if k != getattr(self, "_runtimeGainDispatch", None)}
        if changes:
            self.gainEpoch += 1
            self.gainStatusTime = 0.
            super().onPropertyChange(changes)

    def getCommandValues(self):
        values = super().getCommandValues()
        if type(values.get("rf_gain")) in (int, float):
            values["rf_gain"] = "IFGR={}".format(values["rf_gain"])
        return values

    def activateProfile(self, profile_id):
        with self.modificationLock:
            valid = profile_id in self.getProfiles()
            super().activateProfile(profile_id)
            if not valid:
                return
            # Restore configured values from the new profile/device only.
            # If no value exists, retain the live override rather than send
            # a nonexistent gain to the connector as "None".
            for name in list(self.runtimeGains.keys()):
                if name in self.profileCarousel or name in self.deviceGainDefaults:
                    del self.runtimeGains[name]

    def getSoapySettingsMappings(self):
        mappings = super().getSoapySettingsMappings()
        mappings.update(
            {
                "bias_tee": "biasT_ctrl",
                "rf_notch": "rfnotch_ctrl",
                "dab_notch": "dabnotch_ctrl",
                "external_reference": "extref_ctrl",
                "hdr_ctrl": "hdr_ctrl",
                "if_mode": "if_mode",
                "rfgain_sel": "rfgain_sel",
                "agc_setpoint": "agc_setpoint",
            }
        )
        return mappings

    def getDriver(self):
        return "sdrplay"


class IfModeOptions(DropdownEnum):
    IFMODE_ZERO_IF = "Zero-IF"
    IFMODE_450 = "450kHz"
    IFMODE_1620 = "1620kHz"
    IFMODE_2048 = "2048kHz"

    def __str__(self):
        return self.value


class SdrplayDeviceDescription(SoapyConnectorDeviceDescription):
    def getName(self):
        return "SDRplay RSP series (RSP1/1A/1B, RSP2/pro, RSPduo, RSPdx/R2)"

    def getInputs(self) -> List[Input]:
        return super().getInputs() + [
            BiasTeeInput(),
            CheckboxInput(
                "rf_notch",
                "Enable RF notch filter",
            ),
            CheckboxInput(
                "dab_notch",
                "Enable DAB notch filter",
            ),
            CheckboxInput(
                "external_reference",
                "Enable external reference clock",
            ),
            CheckboxInput(
                "hdr_ctrl",
                "Enable HDR mode (RSPdx only)",
                infotext = "The high dynamic resolution (HDR) mode will "
                + "only work when the center frequency is set to 135kHz, "
                + "175kHz, 220kHz, 250kHz, 340kHz, 475kHz, 516kHz, 875kHz, "
                + "1.125MHz, or 1.9MHz. It will not work on devices other "
                + "than RSPdx or at other center frequencies."
            ),
            DropdownInput(
                "if_mode",
                "IF Mode",
                IfModeOptions,
            ),
            NumberInput(
                "rfgain_sel",
                "RF gain reduction",
                validator=RangeValidator(0, 27),
            ),
            NumberInput(
                "agc_setpoint",
                "AGC setpoint",
                append="dBFS",
                validator=RangeValidator(-60, 0),
            ),
            GainInput(
                "rf_gain",
                "IF gain reduction",
                has_agc=self.hasAgc(),
            ),
        ]

    def getDeviceOptionalKeys(self):
        return super().getDeviceOptionalKeys() + [
            "bias_tee", "rf_notch", "dab_notch", "external_reference", "hdr_ctrl",
            "if_mode", "rfgain_sel", "agc_setpoint"
        ]

    def getProfileOptionalKeys(self):
        return super().getProfileOptionalKeys() + [
            "bias_tee", "rf_notch", "dab_notch", "external_reference", "hdr_ctrl",
            "if_mode", "rfgain_sel", "agc_setpoint"
        ]

    def getSampleRateRanges(self) -> List[Range]:
        # this is from SoapySDRPlay3's implementation of listSampleRates().
        # i don't think it's accurate, but this is the limitation we'd be running into if we had proper soapy
        # integration.
        return [
            Range(62500),
            Range(96000),
            Range(125000),
            Range(192000),
            Range(250000),
            Range(384000),
            Range(500000),
            Range(768000),
            Range(1000000),
            Range(1536000),
            Range(2000000, 10660000),
        ]
