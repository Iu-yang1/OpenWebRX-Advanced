# P0–P2 公开信号验收矩阵

## 已有证据
- DRM Rafael 真正 xHE-AAC IQ 回放、ADPCM/PCM 台站用户验收。
- Test5 → Test6 实际 45 包迁移，重复安装和配置保护通过。
- ACARS 12 kHz float PCM 录音回放 2 JSON；POCSAG 512/1200/2400 已知地址全部通过。
- JS8 A/B/C/E 原生噪声测试通过；上游 A/E 六个已知答案样本 4/6 通过（22/24），深度 2 两例未达预期。保持原始验收门槛，比较隔离工作目录和深度 1/3。不得按缺失消息重写预期值。

## 新增可执行样本
- FT8 / FT4 / WSPR: https://sourceforge.net/projects/wsjt/files/samples/ 官方 WAV；下载后记录 SHA256，必须输出有效消息。首轮未固定 SHA256 的样本需要在取得报告后固定。
- MSK144: openwebrx/msk144decoder-debian 固定 commit demo WAV。
- RDS: redsea 的 Git LFS MPX 样本，固定 SHA256；171 kHz signed PCM。
- HD Radio: nrsc5 上游 IQ capture，固定 blob；要求非零音频 PCM。
- ADS-B: antirez/dump1090 2 MS/s IQ，重采样至生产 2.4 MS/s。
- ISM: rtl_433_tests Acurite 固定 blob，转为 float32 IQ。
- AIS: pyAIS 公开音频，固定 blob；Direwolf AIVDM。
- APRS: SDRangel NO-84 24 kHz IQ，FM 鉴频后重采样至 48 kHz，测试 Direwolf。首次下载记录 SHA256。
- 以上为解码器边界测试，不等同完整 KISS、Web UI、物理射频链路或灵敏度验证。

## 已找到但尚待适配的公开源
- https://www.sdrangel.org/iq-files/ : YSF、DAB、NOAA APT、ISS SSTV、RS41、NAVTEX、RTTY、AIS、ADS-B、NO-84 IQ。大文件需按正确中心频率、采样率、位宽和模式适配；不能直接喂音频 CLI。
- https://github.com/ta2ldv/sstv-decoder : misc/sstv_sample.wav / sstv_sample_2.wav，commit 28a44e4d0b7f70c193d712a2c23ccb629ab68f8f。
- https://github.com/zacstewart/apt-decoder : examples/example2.wav，commit 342a8bfcd5998733024c9132ca44fba1015c6f47；APT 解调后音频，不等同 SatDump IQ。
- https://github.com/drowe67/codec2 : 原始语音及 testframes，可做 FreeDV 发收闭环，不能声称真实 RF。
- https://github.com/mobilinkd/m17-cxx-demod : M17 已知语音调制/解调闭环示例，独立样本仍待选。
- DMR/D-STAR、LoRa、RADE、TETRA、UAT、VDL2/HFDL、气象卫星 LRPT 和其他协议：尚缺满足生产接口与已知答案的样本或适配。

## P2
新增 4 路并行 native ExecModule PCM 循环压力测试（120 秒），检查位精确、子进程回收、线程和文件描述符增长。它不是多浏览器用户长时在线测试。aislop 现有报告仍需逐项归类和解决；正式发布仍需真实台站全功能、许可与剩余 P1/P2 验收，不以绿色任务替代证据。

## 第二轮补充
- SSTV：固定 QO-100 Martin 1 音频，调用安装后的 PyCSDR 原生解码器，要求完整 320×256 非纯色 BMP 和 VIS 44。
- M17、FreeDV：使用上游公开语音进行纯软件调制/解调闭环，分别要求源呼号和有效音频、调制解调同步及有效音频；不等同独立实收 RF。
- 首轮 FT8 21、WSPR 9（原生报文，脚本漏 drift 字段）、MSK144 1、RDS 2、AIS 98、ISM Acurite、HD Radio 11.42 秒均有实测输出。FT4 旧样本零报文、ADS-B EOF 非零、SDRangel APRS 下载 403，保留首轮失败记录并补测。
- 4 路原生 PCM 压力测试 120 秒：4,258 次循环，FD 6→6，线程 7→1，无残留子进程（49218036764）。
