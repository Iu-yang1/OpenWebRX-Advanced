// Synthetic Soapy driver used only by native readback integration tests.
#include <SoapySDR/Device.hpp>
#include <SoapySDR/Registry.hpp>
#include <SoapySDR/Formats.hpp>
#include <SoapySDR/Version.hpp>
#include <algorithm>
#include <chrono>
#include <thread>
#include <mutex>
#include <stdexcept>

class TestDevice : public SoapySDR::Device {
    mutable std::mutex lock;
    double frequency=145000000, rate=250000, rf=0, gain=40;
    bool agc=false;
    std::string target="-30";
public:
    std::string getDriverKey() const override {return "owrxgain_test";}
    std::string getHardwareKey() const override {return "Synthetic-RSP1";}
    size_t getNumChannels(int) const override {return 1;}
    std::vector<std::string> getStreamFormats(int,size_t) const override {return {SOAPY_SDR_CF32};}
    std::string getNativeStreamFormat(int,size_t,double& scale) const override {scale=1.;return SOAPY_SDR_CF32;}
    SoapySDR::Stream* setupStream(int,const std::string&,const std::vector<size_t>&,const SoapySDR::Kwargs&) override {
        return reinterpret_cast<SoapySDR::Stream*>(this);
    }
    void closeStream(SoapySDR::Stream*) override {}
    int activateStream(SoapySDR::Stream*,int,long long,size_t) override {return 0;}
    int deactivateStream(SoapySDR::Stream*,int,long long) override {return 0;}
    int readStream(SoapySDR::Stream*,void* const* buffs,size_t n,int& flags,long long&,long) override {
        size_t count=std::min<size_t>(n,2500);
        std::fill_n(static_cast<float*>(buffs[0]),count*2,.01f);
        flags=0;
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
        return static_cast<int>(count);
    }
    void setFrequency(int,size_t,double f,const SoapySDR::Kwargs&) override {std::lock_guard<std::mutex> l(lock);frequency=f;}
    double getFrequency(int,size_t) const override {std::lock_guard<std::mutex> l(lock);return frequency;}
    void setSampleRate(int,size_t,double r) override {std::lock_guard<std::mutex> l(lock);rate=r;}
    double getSampleRate(int,size_t) const override {std::lock_guard<std::mutex> l(lock);return rate;}
    void setFrequencyCorrection(int,size_t,double) override {}
    std::vector<std::string> listGains(int,size_t) const override {return {"RFGR","IFGR"};}
    bool hasGainMode(int,size_t) const override {return true;}
    void setGainMode(int,size_t,bool a) override {std::lock_guard<std::mutex> l(lock);agc=a;}
    bool getGainMode(int,size_t) const override {std::lock_guard<std::mutex> l(lock);return agc;}
    void setGain(int,size_t,const std::string& name,double v) override {
        std::lock_guard<std::mutex> l(lock);
        if(name=="RFGR") rf=v;
        else if(name=="IFGR") gain=v;
        else throw std::runtime_error("unknown gain");
    }
    double getGain(int,size_t,const std::string& name) const override {
        std::lock_guard<std::mutex> l(lock);return name=="RFGR"?rf:gain;
    }
    SoapySDR::Range getGainRange(int,size_t,const std::string& name) const override {
        std::lock_guard<std::mutex> l(lock);
        return name=="RFGR"?SoapySDR::Range(0,frequency<100e6?4:3,1):SoapySDR::Range(20,59,1);
    }
    SoapySDR::ArgInfoList getSettingInfo() const override {
        SoapySDR::ArgInfo t;t.key="agc_setpoint";t.type=SoapySDR::ArgInfo::INT;t.range=SoapySDR::Range(-60,0,1);
        return {t};
    }
    void writeSetting(const std::string& k,const std::string& v) override {
        std::lock_guard<std::mutex> l(lock);
        if(k=="agc_setpoint") target=v;
    }
    std::string readSetting(const std::string& k) const override {
        std::lock_guard<std::mutex> l(lock);return k=="agc_setpoint"?target:"";
    }
};

static SoapySDR::KwargsList findTest(const SoapySDR::Kwargs& args) {
    auto it=args.find("driver");
    if(it!=args.end() && it->second!="owrxgain_test") return {};
    return {{{"driver","owrxgain_test"},{"label","Synthetic RSP1 gain test"}}};
}
static SoapySDR::Device* makeTest(const SoapySDR::Kwargs&) {return new TestDevice();}
static SoapySDR::Registry registration("owrxgain_test",&findTest,&makeTest,SOAPY_SDR_ABI_VERSION);
