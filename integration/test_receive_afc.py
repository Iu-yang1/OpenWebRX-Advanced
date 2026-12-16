import unittest
import numpy as np
from csdr.module.receive_afc import ReceiveAfc
from owrx.advanced_dsp import DEFAULT_AFC, valid_afc, valid_sam


class ReceiveAfcTest(unittest.TestCase):
    def test_signed_cw_am_pilot_and_chunking(self):
        rate = 12000
        t = np.arange(2*rate)/rate
        for mode, target, offset in (("am",0,130),("cw",800,-90),("usb",800,150),("lsb",-800,-170)):
            config = {**DEFAULT_AFC,"mode":mode,"target_hz":target,"channel_hz":3000}
            x = np.exp(2j*np.pi*(target+offset)*t).astype(np.complex64)
            one = ReceiveAfc(rate,config)
            y = one.process(x)
            split = ReceiveAfc(rate,config)
            z = np.concatenate([split.process(b) for b in np.array_split(x,139)])
            np.testing.assert_allclose(y,z,atol=2e-5)
            self.assertTrue(one.locked)
            self.assertAlmostEqual(one.offset,offset,delta=2)
            freq = np.angle(np.sum(y[-4000:][1:]*np.conj(y[-4000:][:-1])))*rate/(2*np.pi)
            self.assertAlmostEqual(freq,target,delta=2)
            one.process(np.zeros(rate,np.complex64))
            self.assertFalse(one.locked)
            self.assertAlmostEqual(one.offset,offset,delta=2)

    def test_fm_modulation_and_noise(self):
        rate = 12000
        t = np.arange(3*rate)/rate
        config = {**DEFAULT_AFC,"mode":"nfm","target_hz":0,"channel_hz":8000}
        tracker = ReceiveAfc(rate,config)
        x = np.exp(1j*(2*np.pi*180*t+2*np.sin(2*np.pi*400*t))).astype(np.complex64)
        tracker.process(x)
        self.assertTrue(tracker.locked)
        self.assertAlmostEqual(tracker.offset,180,delta=10)
        noise = ReceiveAfc(rate,config)
        rng = np.random.default_rng(73)
        noise.process((rng.normal(size=len(t))+1j*rng.normal(size=len(t))).astype(np.complex64))
        self.assertFalse(noise.locked)
        self.assertEqual(noise.offset,0)

    def test_config(self):
        self.assertTrue(valid_afc(DEFAULT_AFC))
        self.assertFalse(valid_afc({**DEFAULT_AFC,"range_hz":0}))
        self.assertTrue(valid_sam({"enabled":True,"bandwidth_hz":100}))
        self.assertFalse(valid_sam({"enabled":True,"bandwidth_hz":100,"sideband":"bad"}))

    def test_selector_order_reset_and_bypass(self):
        from csdr.chain.selector import Selector
        from pycsdr.modules import Bandpass
        selector = Selector(48000,12000,withSquelch=False)
        try:
            selector.setBandpass(700,900)
            config = {**DEFAULT_AFC,"enabled":True}
            selector.setAfc("cw",config)
            worker = selector.receiveAfc
            self.assertLess(selector.indexOf(worker),selector.indexOf(lambda w:isinstance(w,Bandpass)))
            self.assertEqual(worker.config["target_hz"],800)
            epoch = worker.config["epoch"]
            selector.setLowCut(600)
            self.assertEqual(worker.config["target_hz"],750)
            self.assertGreater(worker.config["epoch"],epoch)
            selector.setFrequencyOffset(1000)
            self.assertGreater(worker.config["epoch"],epoch+1)
            selector.setAfc("usb",config)
            self.assertIsNone(selector.receiveAfc)
            selector.setAfc("lsb",{**config,"ssb_pilot":True})
            self.assertEqual(selector.receiveAfc.config["target_hz"],-800)
            selector.setAfc("ft8",config)
            self.assertIsNone(selector.receiveAfc)
        finally:
            selector.stop()


    def test_cw_two_carrier_association_and_hold(self):
        rate = 12000
        t = np.arange(3*rate)/rate
        config = {**DEFAULT_AFC,"mode":"cw","target_hz":800,"channel_hz":200}
        tracker = ReceiveAfc(rate,config)
        rng = np.random.default_rng(617)
        desired = .10*np.exp(2j*np.pi*835*t)
        other = .23*np.exp(2j*np.pi*1030*t)
        noise = .08*(rng.normal(size=len(t))+1j*rng.normal(size=len(t)))
        tracker.process((desired+other+noise).astype(np.complex64))
        self.assertTrue(tracker.locked)
        self.assertGreaterEqual(len(tracker.tracks),2)
        self.assertAlmostEqual(tracker.offset,35,delta=4)
        tracker.process(other[:rate//2].astype(np.complex64))
        self.assertFalse(tracker.locked)
        self.assertAlmostEqual(tracker.offset,35,delta=4)

    def test_ssb_relative_never_claims_absolute(self):
        rate = 12000
        config = {**DEFAULT_AFC,"mode":"usb","target_hz":800,"channel_hz":2800,"ssb_relative":True}
        tracker = ReceiveAfc(rate,config)
        t = np.arange(rate)/rate
        base = sum((1/i)*np.exp(2j*np.pi*(i*173+60)*t) for i in range(2,13))
        tracker.process(base.astype(np.complex64))
        self.assertTrue(tracker.relative)
        self.assertAlmostEqual(tracker.offset,0,delta=4)
        shifted = base*np.exp(2j*np.pi*24*t)
        tracker.process(np.tile(shifted,3).astype(np.complex64))
        self.assertAlmostEqual(tracker.offset,24,delta=6)
        self.assertTrue(tracker.stats()["relative"])

    def test_fm_strong_out_of_channel_station(self):
        rate = 48000
        t = np.arange(3*rate)/rate
        desired = np.exp(1j*(2*np.pi*180*t+2*np.sin(2*np.pi*400*t)))
        neighbor = 2*np.exp(1j*(2*np.pi*14000*t+3*np.sin(2*np.pi*650*t)))
        tracker = ReceiveAfc(rate,{**DEFAULT_AFC,"mode":"nfm","target_hz":0,"channel_hz":8000})
        tracker.process((desired+neighbor).astype(np.complex64))
        self.assertTrue(tracker.locked)
        self.assertAlmostEqual(tracker.offset,180,delta=15)

    def test_ssb_voiced_pitch_change_and_signed_offset(self):
        from csdr.module.ssb_voiced import VoicedReference
        rate = 12000
        t = np.arange(3000)/rate
        for side in (1,-1):
            reference = VoicedReference(rate,side)
            for i,(pitch,cfo) in enumerate(((145,12),(190,19),(160,26),(210,33))):
                signal = sum((1/k)*np.exp(2j*np.pi*(side*k*pitch+cfo)*t) for k in range(3,12))
                estimate,confidence = reference.estimate(signal,0 if i==0 else cfo-19)
                if i==0:
                    self.assertIsNone(estimate)
                else:
                    self.assertIsNotNone(estimate,(side,pitch,cfo))
                    self.assertAlmostEqual(estimate,cfo-12,delta=3)
                    self.assertGreaterEqual(confidence,.6)
            rng = np.random.default_rng(271)
            estimate,_ = reference.estimate(rng.normal(size=len(t))+1j*rng.normal(size=len(t)),21)
            self.assertIsNone(estimate)
