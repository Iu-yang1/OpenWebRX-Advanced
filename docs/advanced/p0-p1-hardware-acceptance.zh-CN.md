# P0/P1 跨硬件测量验收台账

基线：4518e6f8dfc6df202e927ad9ecb3382b55da8342。
本台账将自动化验收与真实硬件测量依据分离。无可信参考时继续接收并显示 dBFS；
不需要用户增加人工测试。

| 项目 | 验收依据 | 状态 |
| --- | --- | --- |
| P0 SDRplay 固定参考匹配 | test_power_calibration | 基线回归通过 |
| P0 Airspy R2/Mini 参考匹配、HF+ 回退 | test_airspy_reference | 基线回归通过 |
| P0 频率响应与线性功率积分 | test_spectrum_measurement | 基线 PR 原生集成通过 |
| P0 原厂绝对参考 | 各型号已验证的 IQ 标度及 RF 输入功率对应关系 | 未闭合 |
| P1 增益跨度、FFT 前补偿、独立 VBW、回退恢复 | test_spectrum_measurement | 基线 PR 原生集成通过 |
| P1 观测队列、协议及硬件 epoch | test_observation | 基线回归通过 |
| P1 SigMF 元数据保存、浏览器关联、原始 IQ 不变 | test_observation / receiver-rendering | 新增，待 CI |
| P1 实时观测任务至补偿频谱端到端回放 | test_spectrum_measurement | 新增，待 CI |
| P1 SDRplay 原生事件到 IQ 样本关联 | API 3.x 驱动端及元数据传输验证 | 未闭合 |
| P1 Airspy 原生实际增益和 HF+ 数字 AGC | 原厂接口或可复现实测证据 | 未闭合 |
| P1 主接收机 S-meter/硬件控制 UI 联动 | 原生驱动数据、浏览器回归 | 未闭合 |

基线 CI：Receiver PR 49785219334（回归、差分质量、WebGL、原生集成、
原生观测、DSP 对照、Decoder Soak 已通过；核对时 TCP Soak 仍在运行），
Debian station test package 49785210902 通过。
本轮新增测试尚未执行完成；以最新提交 GitHub Actions 为准。

SigMF owrx 扩展为本项目定义的可选元数据约定，见 observation-api.md，
不是已注册的官方 SigMF 扩展。不得将合成参考写入实际生产校准库。


## 验收补丁 2

2efd7f3 基线：两套 Receiver regression 的 regression、quality、native-dsp 通过，
Chromium / WebGL 均在 integration/webgl-waterfall.cjs:270 的普通 IF 录制完成断言失败。
根因：该浏览器初始化路径没有 gainEpoch，undefined !== null 被误判为已有增益元数据流。
在 started 描述符接收时初始化记录状态，保留原始浏览器回归。
新增 Airspy R2/Mini 与 HF+ 按驱动公布档位进行整组手动增益/AGC 控制，复用现有权限与
私有 Connector 命名增益契约；不将控制档位或 HF+ 数字补偿视作真实逐采样 RF 增益。
新增纯 Python、原生属性接线及 Chromium 用例，待最新 CI。
原厂绝对参考、真实采样级增益关联以及主 S-meter 绝对参考仍未闭合。
