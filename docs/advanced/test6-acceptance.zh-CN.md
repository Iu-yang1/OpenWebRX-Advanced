# Test6 安装迁移与回放验收

- 用户确认 DRM 无压缩 PCM 实机通过；保留现有 Rafael。
- b59c065: 28/28 CI jobs 成功（aislop 允许失败）。JS8 A/B/C/E 原生噪声周期测试通过，不等同于有效报文解码。
- 使用已完成的 Test5/6 和 CSDR artifacts 进行独立验收，不重复构建整个矩阵。
- JS8: 上游 WAV 的文件名给出模式、深度及预期解码数，校验 Git blob 与 SHA256，核对实际数量及 JS8Py 解析。仅 A/E 有已定位样本；B/C 真实信号仍待补充。样本是否来自真实 RF 未确认。
- ACARS: 上游 test.wav 经 SoX 归一化到生产 12 kHz float32 PCM 管道，要求有效 JSON 报文。
- POCSAG: 512/1200/2400 上游 FLAC 样本，核对上游指定地址。
- 迁移: 实际 Ubuntu 26.04 DEB 安装 Test5 再升级 Test6，重复安装，校验配置和模拟私有 Dream 路径不变。不启动 systemd 或连接物理 SDR；模拟 Dream 仅用于路径保持验证，不是解码测试。
- 安装器备份配置，服务功能检测继承真实运行进程 PATH/LD_LIBRARY_PATH；--packages-only 仅跳过服务重启及运行时验收。
- 完成真实服务运行验证、剩余模式录音、许可证与质量审查之前不发布正式版。

## 2026-12-14 P0–P2 追加验收

| 项目 | 结果 / 证据 |
|---|---|
| JS8 A/E depth 3 + timing retry | 已知录音 25/25；A_2_1 恢复 MSG ID 416；静音/噪声无误报。整机迁移 replay 改为实际生产入口，仍保留原始 depth 基线结果；新 CI 待确认。 |
| HFDL / VDL2 | [公开 RF 回放通过](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49227156739/job/151442196791)：HFDL 已知 SPDU 1/1、VDL2 AVLC 5 帧。尚非 UI / LPDU 全路径。 |
| RADE / UAT | [RADE](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49227753135/job/151444100271) 311760 PCM 样本；[UAT](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49227753073/job/151444100127) 实验室已知 RF 帧 1/1。 |
| 其余公开回放 | [扩展矩阵 5/5](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49227753073)。 |
| DAB / LoRa | [首次 CI](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49228220780) 在下载时 HTTP 403/404，未进行解码；新增公开镜像 / 作者备用归档，LoRa 保留 LFS SHA256 校验。 |
| 整机长时稳定性 | [600 秒 CI](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49226350070/job/151439575376) 四路音频/FFT 连续，但稳态 PSS 增长 57564 KiB、断开后仍净增 221618 KiB，失败。不得放宽 32 MiB 稳态预算来掩盖增长。 |
| 原生缓冲修复 | ea164f5：释放 Squelch powerWriter 引用，保持镜像 mmap 目标区间所有权并清理失败路径；新增引用计数、跨环读写、映射释放回归与 /proc 映射统计。整机根因尚未完全证明。 |
| aislop | [差分报告](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49227753118/job/151444099679)：相对于基线 1451 errors / 736 warnings，1446 errors / 736 warnings；历史债务尚未清零。 |
| SatDump | [Ubuntu 源码修复与回放](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49226870026)；仍须实际构建、验证退出状态及产物。 |
| TETRA、当前 Meteor、Elektro-L | 尚缺可验证的对应样本 / 完整源代码与再分发依据，不将已有其他卫星或实验信号冒充目标验收。 |

发布条件：新原生核心构建与回归、四客户端 3600 秒压力测试、SatDump 回放、未覆盖信号的验证及 TETRA 许可证审查。保留现有 Rafael DRM 配置；不修改线上站点，不提前合并或发布。

## Test7 收敛：2026-12-14
- [JS8 生产回放与 Test5→Test6 迁移](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49228913121) 两项通过；六个 A/E 录音 25/25，保留原始 depth 对照失败项。
- [DAB 实收回放](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49229150797/job/151448703728)：BBC National DAB，11 个业务，9,854,976 字节 ETI，3,585,024 PCM 样本；镜像 SHA256 固定。
- [LoRa 实验室 RF](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49236009446/job/151470896091)：4/4 CRC 正确且目标载荷匹配。修复全部相关生产调用的 -H 参数（锁定版本为无参数开关）；上层 Mesh/APRS 业务验收另计。
- [SatDump 源码重建](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49226870026)：构建和 APT IQ / APT audio / legacy LRPT 全部通过，正常退出码 0。短 IQ 不覆盖辐射校准；现代 M2-x、Elektro-L、实时管道及地理投影仍独立验收。
- [原生集成](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49229150914/job/151448704918)：14 项通过（含 Squelch 引用计数、环形缓冲映射释放）；4 路 120 秒共 4315 循环，FD 6→6、线程 7→1。
- Test7 app 1.2.133+advanced.test7；CSDR / PyCSDR 0.18.45+advanced.resolute2（避免相同版本导致升级遗漏）；SatDump 1.2.2+gb79af48-2+owrx1 取已验证构建。新包纳入 core-hotfix、libcsdr-dev 及 SatDump；同一构建的实际 Test5→Test7 升级和重复安装必须通过。
- [质量差分](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49236009410) 通过；不等同历史债务清零。
- 整机 3600 秒验收仍待完成；TETRA 对应源码和公开/获授权测试信号、现代 Meteor M2-x 和 Elektro-L 原始 IQ 尚未确认。未触碰现有 Rafael DRM 站点，未发布正式版。

## Test7 完整包与内存复验
- [Test7 构建及迁移](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49236375846) 25/25；[Receiver Regression](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49236375768) 4/4；迁移检查实际安装版本（app test7、core resolute2、SatDump owrx1）及保留配置。
- [原生修复后 3600 秒](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49228913095/job/151447944880) 失败：PSS 53762→967502 KiB，稳态增加 314342 KiB，断开后 1634 个 /dev/zero 映射共 2062336 KiB，匿名内存 83104 KiB。单模块测试通过不代表整机释放，原先修复不足。
- Test7.1: PyCSDR resolute3 增加 releaseBindings，修复 None 解绑参数契约、释放 setter 返回引用；Chain 替换/移除/停止时显式释放绑定，ClientDemodulatorChain 清除所有权并停止旧 secondary selector。新增直接引用计数、活对象解绑、96 次模式切换（保留退役 wrapper）映射回归及 64 MiB 断开后环形虚拟映射验收；32 MiB PSS 稳态限制不变。自动执行 600 / 3600 秒独立运行，手动默认仍为 3600 秒。
- [原生修复提交](https://github.com/Iu-yang1/OpenWebRX-Advanced/commit/2f176a325e73170c7f391e3a9721e34cd30cbbb3) 的 CI 尚待完成，Test7.1 不作为已验收正式发行。

## Test7.1 卫星输入链路
- [17 项原生集成](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49241375285/job/151488466091) 通过，96 次模式切换保留旧 wrapper 仍释放映射；64 次显式解绑、32 次析构引用计数通过。完整整机 600/3600 秒仍需实测。
- SatDump b79af48 FileSource 对 FIFO 重读且 BasebandReader 返回请求长度而非实际 gcount。限制修复为生产 CF32 管道；EOF 后不伪造样本，正常文件行为保留。包版本 owrx2；生产命令明确 baseband_type=cf32。增加真实 APT 管道两种 EOF 空闲时长、像素 SHA256 相等验收。
- Meteor 80 ksym/s 服务独立入口，200 kS/s；Elektro LRIT 上游 294 ksym/s BPSK、RRC alpha=0.5，441 kHz 信号带宽大于原 400 kS/s，修正为 1 MS/s、±250 kHz 通带。无真实 M2-x/Elektro IQ 仍不宣称实收通过。
- 新增独立 Rust 编码器固定源码的现代 Meteor 72k 软件回环（非实际卫星接收），比对 3 个图像通道相关性及 CADU。SatDump 新版必须由同次构建的回放工作流通过后才能进入 Test7.1 完整包，不能沿用已过期或不匹配的旧二进制。

## 2026-12-14 Test7.1 复验与 CI 修正
- [独立卫星工作流](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49242879607) 6/6 通过。APT 实时管道回放 205000 个复数样本，2/7 秒 EOF 空闲后均输出 2080×8 原始图及 909×8 双通道，三张图像像素哈希一致。独立现代 Meteor 72k OQPSK 软件回环恢复 315392 字节 CADU（308 帧），3 通道 1568×760，相关系数 0.99998879/0.99998674/0.99989607；不是实际卫星 RF。
- 600 秒整机压力测试四次独立通过，稳态 PSS 增长 92/72/76/380 KiB，断开后均仅保留 2 个映射、4096 KiB 虚拟环形空间；3600 秒最终结果待核验。
- 三个 core/native job 同因新增测试未加载 CoreConfig 而失败，补齐临时真实配置并隔离全局状态；生产 UTC 时间戳改用 timezone-aware datetime，避免非 UTC 主机错误解释时间。
- 完整包的 APT live 在 CelesTrak 下载阶段卡住（而独立工作流已成功），所有卫星回放通过本地 TLE override 隔离联网、明确不验收地理投影，生产 TLE 更新行为不改。未放宽 IQ、图像、内存阈值。完整包必须重新通过验收。

## 台站 Test7.1 安装反馈与迁移修复
- 用户确认安装完成。原始安装器独立保留 SatDump 2.0 Alpha，却安装 1.2.2 satdump-data，导致 audio_sink.h 文件所有权冲突；随后 libarmadillo15 未安装使 satdump 留在 iU。手动先解包主程序、再解包数据包并通过 APT 修复依赖后恢复。
- 安装器固定同一构建的 SatDump 主/数据版本，先模拟依赖事务，再有序解包较新的主程序，最后用 APT 安装匹配版本及依赖；其余软件包仍保留原有较新版本策略。接受可恢复的 CSDR 解包/配置状态，安装后检查包数据库与精确 SatDump 版本，服务重启前 daemon-reload。
- 增加真实 dpkg 事务回归：以合成 monolithic 2.0 DEB 重现同一头文件所有权（不冒充真实 2.0 二进制），同时预置未配置的 CSDR/OpenWebRX，检查迁移、配置保持及重复安装。新 CI 结果待确认；本次不改台站、不合并 master。
- 3230906 的 [600/3600 秒整机压力测试](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49250396549) 均已通过。

## Test7.1 实机 DSP 反馈
- 用户确认频谱/瀑布、HTTPS、WebGL/Canvas、模拟模式、FT8/FT4、CW Skimmer、多客户端及插件正常。DRM/JS8 无信号暂缓。
- Hardware AGC 触发 Magic Key 拒绝：原权限机制保留，新增不持久化的密码输入；不声称硬件读回。Digital AGC 仅确认 native profile 选择，实际增益动态仍待验证。
- 将 NR 从无文字图标移到明确的 Interference DSP 面板，显示阈值与实际链路状态。修正同采样率 int16 音频经 NR/notch 转为 float 后缺少返回 int16 的路径。
- 新增按需、每两秒的 DSP 状态读取，报告 IF NB 实际处理/置零采样计数、音频 notch 处理计数、ANF 锁定频率及 mono 支持状态。计数是算法活动证据，不等于信噪比改善。
- 原 NB/ANF 算法和插件不替换；新增真实 RF/复杂干扰性能、数字 AGC 增益回读、RF/IF 硬件读回、多种 DSP 算法与立体声支持仍待进一步实现和验收。

## DSP 专项实施第一轮（P0–P2）
- RF、IF/IQ、AF、Diagnostics 按信号处理范围拆分面板；原插件入口及接收模式保留。SDRplay AGC setpoint 使用现有 connector settings 命令，仍无真实硬件寄存器读回。
- Native demod AGC 增加真实 unity-gain bypass (Off)，恢复时重建模式对应的 Agc；AF leveler 是独立后处理，具有 target、attack、release、hang、max gain 和实际增益统计，不冒充原生 AGC 的读回。
- AF 增加固定延迟 WOLA 频谱降噪、块 NLMS 预测降噪、HPF/LPF、CW APF、三段 EQ、独立立体声滤波与联动增益；默认旁路。旧 NR/ANF 仍为 mono。数字解码器输入位于 client audio converter 上游。
- IF 增加可选前置宽带插值 NB、DC blocking、手动 IQ 幅相校正，以及 decimation 后的有符号复数 notch。前置阶段每客户端执行，会增加宽带 CPU 开销；不声称是物理 ADC 校准。IF/PBT 使用现有通带控制。
- 增加实际样本统计和增益、算法延迟显示；合成信号及 native chain 测试已编写，CI 尚未确认。保留默认关闭，不改变现有接收/解码预设。
- 尚待：硬件读回及设备/频段动态增益表；原生 AGC 自定义时间常数及读回；自适应 ANF 与多干扰真实录音评估；自动 IQ 估计、SNR/噪声底测量、神经降噪、显式 SIMD 后端及性能验证。不将这些事项计为完成。

### DSP 专项第二批
- 增加可选自适应预测 ANF、双声道 persistent-tone ANF/手动陷波、基于圆对称输入协方差的 IQ 自动估计。自动 IQ 默认关闭，只适合满足圆对称假设的噪声/校准输入，不能把业务信号的非圆对称特征当成硬件误差。
- 诊断报告处理耗时与实时系数、数字 RMS、频谱降噪模型 SNR/噪声估计及 IQ 估计。数字 RMS 未经硬件校准，不是绝对 RF dBm；模型 SNR 不是通用仪表测量。原生 AGC 自定义时间常数/读回、真实硬件回读、神经降噪、独立手写 SIMD 后端仍未完成。

- 第一批原生 CI 暴露频谱 NR 对持续窄带信号估计偏差（误差标准差 0.123211，输入噪声 0.119690）。改用局部中位 PSD 与时间平滑，保留信号峰；独立 Python 复现实验得到误差 0.057692、信号增益 0.976594、误差功率改善约 6.34 dB。CI 的原验收不放宽，增加幅度保持约束及更严格误差阈值。新版本 test7.2 保证已装 test7.1 的 APT 能执行升级；尚需新 CI 和真实台站验证。

## Test7.3 原生 AGC / SAM
- Test7.2 的 push/PR receiver regression、native bundle、Debian 打包及 aislop 已通过；查询时 3600 秒 soak 未结束。
- 增加原生 libcsdr AGC 的互斥保护、原子参数设置和实际 gain 读回，不新增数据成员或虚函数；PyCSDR 公开 configure/getGain，绑定包依赖新 libcsdr0。自定义时间为每采样增益指数 ramp 的 e-fold 常数，而非 RF AGC 瞬态的精确 settling time。
- 原生 Custom 设置单独保存，切换回 native profile 时恢复模式初始化；旧版 native 库不宣称支持 Custom。新增独立 AF Leveler 不变。
- SAM 增加可选复数载波跟踪、低通相位补偿及弱载波包络回退；默认仍为原生 AFC。新增偏频、fade 有限性、模式/采样率切换测试。
- 多客户端 soak 增加真实启用 spectral/adaptive NR、IF/IQ、native AGC、SAM、AF leveler 的状态采样，保留之前 PSS/ring/FD/thread 阈值。尚待本次 CI 确认。

## Test7.3 原生 DSP 扩展
- 新增隔离包 openwebrx-dsp-native：RNNoise v0.1（固定 cdf196b1，含原始模型）、私有 Soapy connector（固定 luarvique/owrx_connector 5b014234）、IQ 校正 C++ scalar/AVX2/NEON 自动分派。二进制与 upstream license 隔离安装，不覆盖现有 Soapy 驱动或系统 connector；对应源码归档随 core artifact。
- 私有 connector 新增带请求编号的 gain_query，修复 TCP 分段，直接调用当前设备的 Soapy getGain/getGainRange/getGainMode/getSettingInfo/readSetting；UI 显示 driver-reported 值及范围。驱动报告可能是缓存参数，不能等同于独立 RF 硬件测量。RFGR named gain 更新不改变 AGC，若驱动仍提供 rfgain_sel 保留旧路径。动态范围以 driver API 为准，尚未验证所有型号/频段。
- RNNoise 使用 10 ms 帧、浮点 PCM 缩放、双向有上下文的多相重采样、对齐干湿混合和每声道独立状态。默认关闭，缺库或非整数 10ms 帧显示不可用，不影响其他算法；仅听音后处理。神经降噪选 RNNoise 而非同时集成 DeepFilterNet。
- 原生测试覆盖请求碎片/过期回复、Soapy 合成设备的实际控制 socket + driver 状态回读、IQ SIMD/标量等价性与实时吞吐、RNNoise 多采样率和任意 block 分割。ARM NEON 代码仍需独立 ARM CI，真实台站与复杂语音性能仍待验证。 

## Test7.4 DeepFilterNet3
- 保留 RNNoise、Spectral、Adaptive 等后端，新增 deepfilternet，默认关闭；只用于听音后处理，不改变数字解码输入。
- 固定 Rikorose/DeepFilterNet v0.5.6（978576aa8400552a4ce9730838c635aa30db5e61），使用 Rust/Tract、内嵌标准 DFN3 ONNX 模型。独立 openwebrx-deepfilternet 包，不依赖 Python torch/onnxruntime 或运行时下载；构建固定 Rust 1.75.0 和 upstream Cargo.lock。
- 每个客户端/声道独立推理状态；首次在音频工作线程初始化。C ABI 捕获 Rust panic/错误、明确报告不可用，运行中失败保持延迟并回退 dry audio。保留真实 strength 混合，延迟由模型 STFT/Lookahead、重采样及队列共同计算；支持 11025/22050 非整数 10ms 采样率。
- CI 新增实际模型推理、分块不变性、静音状态推进、干湿对齐、独立声道、配置变化不重建模型、安装后服务账号推理。四客户端压力测试必须收到 neural_active 和 DeepFilterNet inference_frames，不能把 bypass 当成成功。保留原有内存增长门限。
- 语音评估使用公开语音记录 + 可复现的 300–2700 Hz AWGN/单音/脉冲混合，比较 RNNoise、DFN3 在 -5/0/+5 dB 的 SNR、SI-SDR、RTF；并非真实短波空口录音。所有新测试结果需等待对应 CI，不提前宣称通过。
- 上游代码双许可 MIT/Apache-2.0；权重来自上游固定源，发布前核对模型与 Rust 依赖再分发要求。

## Test7.4 发布前复核（2026-12-15）
- 74ac831 的 11 个工作流 9 通过、2 失败；Push 同提交全量安装迁移通过，PR Meteor legacy 回放 1626 CADU，原始基准 1628，三通道 1568×1328 均正常。源码发现 SatDump 文件 EOF 与并行 FIFO 停止存在尾部处理竞态。历史离线回放添加明确记录的 12×8193 零 IQ post-roll、禁用两模块并行文件流水线；原始录音及 SHA256 不变，CADU 恢复下限仍为 1628，增加整帧及 ASM 检查、记录输出 SHA256。未改动实际卫星接收路径或 SatDump 包；此为待 CI 验证的离线回放稳定化，尚不能证明底层通用 EOF 问题已修复。
- 600 s soak PSS 稳态增长 32904 KiB 超原 32768 KiB 门限；3600 s 同提交通过（6310 KiB）。不放宽门限。复用完全相同的 float32 Kaiser FIR 系数，减少每帧滤波器设计分配；在 DeepFilterNet 原生状态销毁后，glibc 环境归还空闲 heap pages（非实时推理路径）。新增逐样本等价性测试，实际内存改善待复测。
- 双架构 DeepFilterNet 已实际推理：0 dB 输入 x86-64 输出 SNR 7.0053 dB / SI-SDR 10.0571 dB / RTF 0.1237，ARM64 RTF 0.0466；12 kHz 延迟 60 ms，补偿后互相关残余偏移 0 样点。RNNoise 同输入 SNR 4.5380 dB / SI-SDR 2.7856 dB / 延迟 40 ms。

### v1.1 候选分支：SatDump 离线 EOF 修复

旧包 `owrx2` 的失败日志显示 APT IQ 恢复 5/6 行，Meteor legacy 恢复 1626/1628 CADU（ASM 错误为 0）。固定源码 b79af48 的文件读取与 APT/PSK 解调结束条件存在 EOF 先于异步缓冲排空的问题。候选 `owrx3` 新增显式 graceful EOF、CF32 实际读取长度、APT 音频 feeder 的实际样本数及末级输出排空判定；实时匿名管道逻辑保留原有修复，不以静默等待时长作为离线结束条件。原 CADU 下限保持 1628，APT IQ 和音频行数下限分别仍为 6、1525；只有实际录音时长允许且三幅图像高度一致时才允许更多恢复行。新增 C++ 流契约测试，候选包仍需完整卫星录音和实时管道专项 CI 验证。历史包迁移支持原 owrx2 与候选 owrx3，不修改旧版本的发行文件。

### Legacy LRPT intermittent replay follow-up

Run 49740404971 recovered 1626 CADUs with all three expected image dimensions and zero ASM errors, versus 1628 and identical CADU hash in runs 49731969554, 49740083474 and 49740697172 using owrx3. This does not prove an EOF race or a particular CPU kernel caused the discrepancy. Candidate owrx4 addresses two inspected defects in the legacy file decoder: short reads could reuse stale symbols, and a Reed-Solomon-rejected marker consumed a full frame-sized interval before searching again. Offline recovery resumes one QPSK symbol after the rejected candidate, with RS acceptance unchanged; live and M2-x paths are unchanged. Replay now records CPU/package/NumPy/SciPy metadata, input IQ hash, soft-symbol hashes and VCDU sequence counters and repeats the same prepared IQ; both outputs must agree and the original 1628-frame floor remains. This correction requires a new real-recording CI result before claiming closure.
