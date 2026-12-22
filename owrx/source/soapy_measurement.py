"""Hardware gain controls and telemetry for Airspy Soapy receivers."""
import os
import time
import json
import hashlib
import tempfile
from pathlib import Path
from owrx.config.core import CoreConfig

from owrx.source.gain_query import GainQuery
from owrx.source.soapy import SoapyConnectorSource
from owrx.hardware_gain import airspy_gain_status, encode_airspy_runtime_gain
from owrx.property import PropertyLayer


class AirspyMeasurementSource(SoapyConnectorSource):
    runtimeGainFamily = "airspy"
    ADVANCED_CONNECTOR = "/usr/lib/openwebrx-advanced/soapy_connector_advanced"

    def __init__(self, id, props):
        self.advancedConnector = os.access(self.ADVANCED_CONNECTOR, os.X_OK)
        self.gainQuery = GainQuery()
        self.gainStatus = {}
        self.gainStatusTime = 0.
        self.backgroundGains = PropertyLayer()
        self.savedGain = None
        self.gainFile = None
        if self.getDriver() == "airspy":
            key = hashlib.sha256(str(id).encode()).hexdigest()
            self.gainFile = Path(CoreConfig().get_data_directory()) / ("airspy-gain-" + key + ".json")
            try:
                self.savedGain = json.loads(self.gainFile.read_text())
            except FileNotFoundError:
                pass
        super().__init__(id, props)
        self.deviceGainDefaults = props
        self.runtimeGains = PropertyLayer()
        if self.savedGain is not None:
            self.runtimeGains["rf_gain"] = self.savedGain["command"]
        self.props.addLayer(-1, self.runtimeGains)
        self.props.addLayer(-2, self.backgroundGains)

    def setPacketBackground(self, active):
        if self.getDriver() != "airspy":
            return
        with self.modificationLock:
            if active:
                # Respect explicit station gains. A viewer's manual preset
                # must not silently replace the unattended packet profile.
                settings = self.profileCarousel if "rf_gain" in self.profileCarousel else self.deviceGainDefaults
                self.backgroundGains["rf_gain"] = settings["rf_gain"] if "rf_gain" in settings else "auto"
            elif "rf_gain" in self.backgroundGains:
                del self.backgroundGains["rf_gain"]

    def getCommandValues(self):
        values = super().getCommandValues()
        if "rf_gain" in self.backgroundGains:
            values["rf_gain"] = self.backgroundGains["rf_gain"]
        elif self.savedGain is not None:
            values["rf_gain"] = self.savedGain["command"]
        return values

    def saveGain(self, command, value):
        if self.gainFile is None:
            return
        record = {"command": command, "selection": value}
        with tempfile.NamedTemporaryFile(mode="w", dir=self.gainFile.parent, delete=False) as f:
            json.dump(record, f)
            name = f.name
        os.replace(name, self.gainFile)
        self.savedGain = record

    def getCommandMapper(self):
        mapper = super().getCommandMapper()
        if self.advancedConnector:
            mapper.setBase(self.ADVANCED_CONNECTOR)
        return mapper

    def postStart(self):
        super().postStart()
        self.gainQuery = GainQuery()
        self.gainStatus = {}
        self.gainStatusTime = 0.

    def onPropertyChange(self, changes):
        with self.modificationLock:
            if getattr(self, "_runtimeGainDispatch", False):
                changes = {k: v for k, v in changes.items() if k != "rf_gain"}
            if changes:
                self.gainStatusTime = 0.
                super().onPropertyChange(changes)

    def setRuntimeGain(self, name, value):
        if name != "rf_gain":
            raise ValueError("Unsupported Airspy gain request")
        with self.modificationLock:
            state = self.getRuntimeGainStatus(fresh=True)
            command = encode_airspy_runtime_gain(state, value)
            self.sendControlMessage({"rf_gain": command})
            self.saveGain(command, value)
            self.gainStatusTime = 0.
            self._runtimeGainDispatch = True
            try:
                self.runtimeGains["rf_gain"] = command
            finally:
                self._runtimeGainDispatch = False
            return "sent"

    def activateProfile(self, profile_id):
        with self.modificationLock:
            valid = profile_id in self.getProfiles()
            super().activateProfile(profile_id)
            if valid and "rf_gain" in self.backgroundGains:
                self.setPacketBackground(True)
            if self.gainFile is None and valid and "rf_gain" in self.runtimeGains and ("rf_gain" in self.profileCarousel or "rf_gain" in self.deviceGainDefaults):
                del self.runtimeGains["rf_gain"]

    def getRuntimeGainStatus(self, fresh=False):
        if not self.advancedConnector:
            return {"supported": False, "reason": "Legacy connector: no driver readback"}
        with self.modificationLock:
            if self.controlSocket is None or self.monitor is None:
                return {"supported": False, "reason": "SDR not running"}
            now = time.monotonic()
            if not fresh and self.gainStatusTime and now-self.gainStatusTime < 1.5:
                return self.gainStatus
            try:
                state = self.gainQuery.read(self.controlSocket)
                state = airspy_gain_status(self.getDriver(), state)
                if self.savedGain is not None and "rf_gain" not in self.backgroundGains:
                    state["requested_gain"] = self.savedGain["selection"]
            except (OSError, ValueError) as exc:
                state = {"supported": False, "reason": str(exc)}
            self.gainStatus = state
            self.gainStatusTime = time.monotonic()
            return state
