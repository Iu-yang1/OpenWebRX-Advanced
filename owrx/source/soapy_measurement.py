"""Optional hardware telemetry for Soapy receivers; no guessed RF calibration."""
import os
import time

from owrx.source.gain_query import GainQuery
from owrx.source.soapy import SoapyConnectorSource
from owrx.power_calibration import airspy_gain_status, load_airspy_reference
from owrx.soapy import SoapySettings


class AirspyMeasurementSource(SoapyConnectorSource):
    ADVANCED_CONNECTOR = "/usr/lib/openwebrx-advanced/soapy_connector_advanced"

    def __init__(self, id, props):
        self.advancedConnector = os.access(self.ADVANCED_CONNECTOR, os.X_OK)
        self.gainQuery = GainQuery()
        self.gainStatus = {}
        self.gainStatusTime = 0.
        self.gainEpoch = 0
        super().__init__(id, props)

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
        self.gainEpoch += 1

    def onPropertyChange(self, changes):
        with self.modificationLock:
            if changes:
                self.gainEpoch += 1
                self.gainStatusTime = 0.
            super().onPropertyChange(changes)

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
            except (OSError, ValueError) as exc:
                state = {"supported": False, "reason": str(exc)}
            self.gainStatus = state
            self.gainStatusTime = time.monotonic()
            return state

    def getRfPowerReference(self, profile, rate):
        from owrx.config import Config
        # HF+ internal digital AGC is not reported by the stock Soapy driver.
        if self.getDriver() != "airspy":
            return None
        path = Config.get()["airspy_rf_reference_file"] or os.environ.get("OWRX_AIRSPY_RF_REFERENCE_FILE", "")
        if not path:
            return None
        # Stock SoapyAirspy only reliably initializes its serial member when
        # a serial is supplied at device opening. Do not infer the model.
        params = SoapySettings.parse((self.props["device"] if "device" in self.props else "") or "")
        serials = [part["serial"] for part in params if isinstance(part, dict) and "serial" in part]
        if len(serials) != 1:
            return None
        state = self.getRuntimeGainStatus(fresh=True)
        return load_airspy_reference(path, self.getId(), profile, rate, state, serials[0])
