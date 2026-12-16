# P0/P1 验收台账（范围调整 2026-12-16）

用户决定移除 SDRplay/Airspy 多设备绝对 RF 功率测量，保留 OpenWebRX 原有 S-meter、
瀑布图数值及独立相对分析。原厂免校准、手工参考 JSON、逐采样绝对功率增益补偿、
RF 专用 SigMF 扩展、绝对 S-meter 联动不再属于 P0/P1。不是将未实现功能改记通过。
已有录制、外部 JSON 文件和旧发行版不删除。新版本忽略旧参考配置。

## 已有证据

| 优先级 | 项目 | 基线证据及状态 |
| --- | --- | --- |
| P0 | OpenWebRX 原始 S-meter/瀑布标度 | 保持原路径，不做 RF 换算；用户已确认瀑布/频谱流畅 |
| P0 | 数字 FFT、ENBW、PSD、积分、VBW、标记 | 基线原生/浏览器通过；范围调整后复测 |
| P0 | SDRplay Hardware AGC、RFGR/IFGR、原厂状态读取 | 原生模拟命令通过；RSP1 实机控制此前未确认 |
| P0 | Airspy R2/Mini/HF+ 命名增益与 AGC | 基线 native-dsp / browser-webgl 通过；依驱动能力，未连接物理设备 |
| P1 | DFN3/RNNoise、IF NB、Audio ANF、Digital AGC、SAM、AFC、DRM | 用户此前实机验收通过；保留回归 |
| P1 | IQ/IF/PCM、标准 SigMF/WAV、后台录制 | 基线原生观测/120s TCP soak 通过；实机录制此前未确认 |
| P1 | 多客户端稳定性 | 用户实机通过，基线原生 soak 通过；最新版本复测 |
| P1 | 后台集中配置、外部控制 | 基线浏览器/原生 TCP 通过；后台自动启用实机未确认 |
| P1 | Debian 构建 | 基线 49789413821 通过；范围调整后复测 |
| P0/P1 | 差分质量门禁 | 基线 49789414117 / 49789423143 失败，新增测试 UI 未定义变量修复；最新 CI 决定最终结果 |
| P0/P1 | 原厂绝对功率参考及增益补偿 | 移出范围，不计入完成率 |

基线 cb53e38 两套 Receiver 的 regression、native-dsp、browser-webgl 均通过，
quality 未通过。新提交的 CI 未完成前不宣称最终验收通过，不合并或发布。
未覆盖的真实设备和解码信号不冒充实机通过。无需用户进行绝对功率校准。
