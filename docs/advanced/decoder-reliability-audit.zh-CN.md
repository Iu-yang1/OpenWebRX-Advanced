# 全解码器可靠性审计与修复验收方案

日期：2026-12-13。基线：OpenWebRX-Advanced e83ae2f066998e4db34e85b3fecee05a92f4fcce；测试分支 feature/p0-p2-receiver。本文为初步源码/测试覆盖审计与后续工作台账，不表示已修复或已实机验收。保持现有配置和 master 不变。

## 1. DRM 结论与优先级

Rafael 候选专项 CI [49095858502](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49095858502) 已完成成功：上游 Qt xHE-AAC 测试 13 passed、0 failed、0 skipped；匿名 IQ 管道接受 2,035,712 bytes，19 条状态 JSON；FM Gold xHE-AAC stereo 12.2 kbps 实际回放输出 1,958,400 个 int16 样本（20.4 s @48k stereo），20 个完整一秒窗均 RMS≥100，RMS 1659–3344，peak 18135。[报告](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions/runs/49095858502/artifacts/16668128397)。这是原生文件回放与独立匿名管道验证，不是同一真实信号经完整 CSDR/WebSocket/browser 路径的验证。CNR-1 32 kHz mono →48 kHz stereo 尚待台站测试。Rafael vendored FDK 上游提示组合二进制再分发许可证问题，先本机构建、隔离安装；不公开发布该组合二进制，待许可证复核。旧 Dream 包和 wrapper 保留回滚。

## 2. 已核对的源码缺陷与测试盲区

| ID | 等级 | 状态/证据 | 修复与最小验收 |
|---|---|---|---|
| CORE-01 | P0 | 确定源码缺陷：固定 CSDR 2684a5c 的 src/lib/exec.cpp:62–66，char* c_args[s] 后写 c_args[s]=NULL，越过数组末尾。尚未证明造成站上某次崩溃。 | 改为 s+1 的 vector；ASan/UBSan 子进程 argv、空参数/长参数、exec 失败。 |
| CORE-02 | P0 | 潜在生命周期故障：csdr/module/__init__.py AutoStartModule 在 reader/writer 已存在时再次 start；PopenModule 每次 start 覆盖 process、启动无引用的两个 pump 线程，stop kill 后未 wait、未 join；切换和重接可能残留进程。 | 明确单实例状态机、正常退出/kill+wait、解除阻塞并回收线程，验证 30 次切换/重连、双会话、EOF/异常退出。不要把正常并发会话当泄漏。 |
| CORE-03 | P0 | CSDR exec.cpp closePipes/stopChild/readLoop 的并发、写端背压和线程 join 路径需动态验证；不是已证实的根因。 | 真实 native CSDR/pycsdr runner + 短写、慢消费者、异常退出、重复 stop/restart；用 ASan/UBSan 和可执行测试，不用功能锁定替代。 |
| CORE-04 | P1 | csdr/module/__init__.py PickleModule 每次读建 BytesIO，EOFError 即丢弃尾部；需验证 CSDR Buffer 是否保证 pickle 对象边界；LineBasedModule 有残留行，但 JsonParser 对合法非对象 JSON 未处理。 | 对实际 Buffer 切分/粘包、UTF-8、EOF/非法对象执行测试，仅修已复现问题；验证所有依赖 JSON/pickle 的解码器。 |
| ACARS-01 | P0 | 站上 feature 不可用；owrx/feature.py _has_acarsdec_version 仅查 stderr 前三行、readline 在 wait(1) 前无独立超时，异常吞掉；不代表核心坏。固定上游 acarsdec soundfile.c 与 acarsdec.h 确认 subtype=6 raw float、INTRATE=12000，生产默认 12 kHz 一致；现 CI 用 full:file，生产用 json:file，未测试实际 JSON。 | 先采集实际版本输出/退出码，使用有总超时的 subprocess.run；实测 12 kHz float32 已知 ACARS 消息、JSON 解析及前端。 |
| JS8-01 | P0 | 站上 feature 不可用；has_js8 检查 js8，包安装并不证明 CLI 在 PATH，现 CI 仅 import js8py、安装 js8call。 | 核对 dpkg -L、真实 CLI 和版本，若缺命令则构建/提供正确 CLI；验证原生时间窗、实际 JS8 帧与 js8py，禁止用空壳命令通过 feature。 |
| HDR-01 | P1 | csdr/module/hdradio.py 原生 NRSC5 事件链及程序选择未在 smoke 中触发；AM set_mode 被注释且存在 Crashes things?，不能宣称 AM HD Radio 支持；nrsc5 ctypes 结构/回调 ABI 尚未对照头文件。 | 按固定头文件生成 C 布局/sizeof/offsetof 检查，验证 FM IQ→HDC→PCM、SIS/ID3/LOT、程序切换、关闭/失锁；AM 能力单独评估。 |
| DAB-01 | P1 | csdr/chain/dablin.py 声明 outputRate=48000，DablinModule 命令未声明输出率；需验证 DAB/DAB+ 实际输出率及服务变化。现 CI ETI import/空输入，不含有效节目。 | 真实 DAB/DAB+ IQ→ETI→dablin，核对 PCM 通道/采样率、音频频谱、服务选择与 metadata。 |
| ADSB-01 | P1 | csdr/module/aircraft.py Dump1090Module JSON 目录创建失败时 self.jsonFolder=None 但局部 jsonFolder 未改，可能仍禁用 raw；实际生产 JSON 文件路径未被 raw smoke 覆盖。 | 明确目录失败回退和独立会话路径，验证 aircraft.json 更新、CRC、位置及两个会话不互相覆盖。 |
| UAT-01 | P1 | build.py smoke 喂 2,000,000 B/s，而生产 2,083,334 complex float32/s（约16.67 MB/s）；压力不足且只测 raw，生产为 JSON。 | 按真实速率、CF32H、JSON 测试合法 UAT 报文、FEC、异常恢复与吞吐。 |
| RADE-01 | P1 | 上游 webrx_rade_decode.c 与生产均为 8 kHz S16 mono，现 smoke 16000 B/s 合理；但未验证神经模型、FARGAN 有效语音，仅进程存活。 | 使用 upstream tests/demo_webrx.sh 及授权语音/已知信号，检查同步、语音时长、有效频谱及失锁后 vocoder warm-up。 |
| PKG-01 | P0 | Test5 台站存在 DragonOS freedv-rx/dump1090-fa/dump978-fa 文件冲突、SatDump 2.0 与旧 satdump-data 冲突；台站曾手动解决，未闭合自动安装。 | 洁净安装及真实旧包升级两条路径；精确版本 Breaks/Replaces 或显式迁移，保留配置/新 SatDump，不盲目降级；dpkg --audit、服务用户 feature、真实路径/库加载；回滚。 |
| LIC-01 | P2 | FDK 组合二进制、mbelib/AMBE、Tetra 上游二进制与模型/测试数据再分发待核查。 | 保留源码、版本、许可证和数据授权；没有依据不发布组合二进制。 |

来源：固定 CSDR [exec.cpp](https://github.com/luarvique/csdr/blob/2684a5cc3301edb17d5f0f38fc0be52653494167/src/lib/exec.cpp)；固定 ACARS [soundfile.c](https://github.com/luarvique/acarsdec/blob/dfd62e2c1a3c12866c9bb5d8c51437a5589dbb9d/soundfile.c)；固定 RADE [webrx_rade_decode.c](https://github.com/peterbmarks/radae_decoder/blob/869759b72e7bb649b8846850ea87ac6b0b6085c0/src/tools/webrx_rade_decode.c)。应用路径以 e83ae2f 为准。

## 3. 全功能族测试矩阵

现状依据 ci/native-decoders/sources.json、build.py::smoke、stream_probe.py、verify_station.py、owrx/modes.py。当前多数 smoke 为零流、CLI 或 import，不是功能验收。以下是待实施计划，未声称测试样本已取得。每种实际启用子模式、参数和协议均登记，不将单个成功样本扩展为整个族通过。

| 功能族/构建组 | 当前证据 | P0/P1 正向测试及判据 |
|---|---|---|
| DRM / dream | Rafael 独立真实 xHE 通过 | CNR-1 mono 32k/48k；AAC/HE-AAC v2、失锁重获、服务信息、Journaline/EPG/Slideshow 各独立样本，完整浏览器音频与状态。 |
| DAB / DAB+ | ETI import、dablin 空流 | IQ→ETI→MP2/AAC，节目选择、DLS/MOT，声道/采样率、时长与可听音频。 |
| DMR/D-Star/NXDN/YSF/P25 / voice | digiham import、软件 AMBE 注册 | 每种公开未加密 IQ、已知呼号/ID/时隙及实际 PCM；CodecServer 重启恢复、硬/软 AMBE 独立验证；不绕过加密。 |
| M17 / m17 | 静音管道 | 已知 Codec2 语音/链路帧，呼号/CRC/音频、同步恢复。 |
| TETRA / tetra | 固定外部 DEB、ldd/零 IQ + FIFO | 获授权未加密公开测试向量，语音、网络/时隙元数据，实际 Unix 状态路径、重复会话；不尝试破解加密。 |
| FreeDV / freedv | 1600/700D/700E 零流；应用当前固定 1600 | 1600 已知语音向量与 8k PCM，额外 CLI 模式独立验证，不将 CLI 支持误报成 UI 支持。 |
| RADEL/RADEU / rade | 8 kHz 零流 | 两侧带已知语音、模型加载、同步/失锁、时长与频谱。 |
| HD Radio / hd-radio | libnrsc5 符号/零 IQ | FM 实际 IQ，HDC 音频、HD1/HD2、ID3/SIS/LOT、切换；AM 单独验证后决定支持状态。 |
| FT8/FT4/JT65/JT9/WSPR/FST4/FST4W/Q65 / system | 包/feature；实际生产时间窗待验 | 对应 WSJT-X 公开 WAV/合成已知消息、每个支持子模式时间周期和 UTC 边界、正确呼号/消息/SNR/DT；AWGN/CFO/漂移测试。 |
| MSK144 | 零流 | 已知 meteor scatter 帧、短 burst 和频偏，呼号/报告。 |
| JS8Call / system+data | js8py import，站上 JS8 不可用 | 真实 js8 CLI、各支持速度/时间窗及二进制消息组装、前端文本。 |
| BPSK31/63、RTTY170/450/85、CW decoder、SITOR-B/NAVTEX/DSC | 内置 DSP/应用回归不等于内容测试 | 合成已知文本、反转/侧带、定时与速率变化，文本/字段逐字对照。 |
| CW/RTTY Skimmer | 双 CLI 零流 | 同时多个已知频率和速度的信号，呼号、频率、重复抑制；负载与重调谐。 |
| Packet/APRS/AIS / system+aprs | 包、符号表 | AX.25 1200/9600 等实际支持配置、CRC/呼号/APRS 坐标；AIS 已知报文类型/MMSI/经纬度与地图；合成或脱敏数据。 |
| Page/POCSAG/FLEX/SelCall/ZVEI/EAS / data、voice | multimon POCSAG512 零流 | POCSAG 512/1200/2400、FLEX 各实际支持配置、音调序列、EAS 已知头部；地址/内容完整，坏帧不冒报。 |
| SSTV/FAX | 内置解码路径 | VIS、行同步、不同支持模式、图像像素/尺寸，失锁重捕；气象传真测试图。 |
| ISM/WMBus / system | rtl_433 包/CLI | 上游公开测试样本及自有设备合成数据，协议、温度/计量字段/CRC；未加密或授权测试。 |
| HFDL/VDL2/ACARS / aviation | 零流 text/full 路径 | 按生产 JSON、准确格式/速率、已知帧和字段；HFDL/VDL2 分片与异常恢复。 |
| ADS-B / adsb | raw 零流 | SC16 2.4Msps、Mode S/ADS-B CRC 与 CPR、生产 JSON 文件、多会话。 |
| UAT / uat | raw CLI/不足速率零流 | CF32H 2.083334Msps 全速、JSON 与 FEC、合法向量。 |
| RDS / rds | redsea 171 kHz MPX 零流 | 已知 PS/PI/RT/组数据及 CRC；BCFM 真实 MPX 输出链。 |
| LoRaWAN/APRS/FANET/Meshtastic/Meshcore/MeshCom / lora | lorarx 零 IQ、JSON 参数 | 1Msps 正确 IQ、SF/BW/CR、各协议已知 payload/CRC；自有密钥或公开明文样本，正常/异常帧与 UI。 |
| RS41/DFM09/DFM17/MTS01/M10/M20 / sonde | 五个 CLI 零流 | 每种型号真样本和生产附加参数（DFM17 反相，RS41 PTU2 等），位置、PTU、序号、CRC、地图。 |
| SatDump / wxsat | 包/CLI，站上版本冲突 | 实际启用 NOAA APT / Meteor LRPT 等 pipeline，正确采样率和 IQ 格式、CADU 或图像产物、路径隔离、停止后 flush；不把退役卫星历史录音当实时可接收。 |
| Speech / external | 外部 Whisper 未配置 | 外部服务正常/超时/断连、公开语音转写，作为明确的外部能力。 |
| MP3/PNG/MQTT/rigcontrol 等依赖 | feature 检查 | lame PCM→MP3 可解码与时长；图像转换；MQTT/rigctl mock/本地端点；不误列为 RF 解码器。 |
| 模拟 FM/AM/SSB/CW/SAM/BCFM/IQ | 基础应用回归 | 合成载波、调制信号与音频频率、幅度、增益、滤波与采样率基准，作为数字链共同对照。 |

## 4. 测试平台与完成定义

- L0 安装/加载：DEB 来源、版本、真实服务账户 PATH、动态链接、可执行文件及模型资源、退出码。
- L1 传输/生命周期：严格匹配生产 argv、格式、采样率、通道及输出类型；短读/短写、EOF、背压、重启、双会话；长时吞吐不得以发送少量数据代替。
- L2 已知输入→已知输出：合成标准帧和真实授权录音各至少一类；测试向量 manifest 记录 URL、固定版本/hash、许可、中心频率、采样率、IQ 格式、预期消息/频谱。拒绝仅以非零 PCM 或进程存活标记功能通过。
- L3 性能/错误恢复：以干净信号为基准，再做 AWGN、频偏、时钟误差、损坏帧、失锁重获；各协议设合理阈值，不统一硬套 SNR。测试记录成功率、漏报/误报、PCM RMS/频率/时长、峰值内存与进程数。
- L4 集成：实际 OpenWebRX chain→解析器→WebSocket/浏览器，用相同输入对比 native direct 与应用链；服务账号测试、版本安装迁移、SDR 实机有条件验收。明确区分无信号、无样本、未执行与失败。
- 自动输出 machine-readable JSON/JUnit；每个模式分开记录 build/stream/decode/chain/station，不把绿色构建当功能证明。
- 只为已证实缺陷或可复现失败修改生产代码；优先上游已修版本；每组独立验证，不因缺少实机就擅自禁用模式。
- 在功能验收后执行 aislop、完整安装包 CI；保留已验证功能。实际硬件/真实广播未验证如实标注。

## 5. 下一轮执行顺序

P0：Rafael candidate 本机隔离编译与实机验收 → CORE-01/02/03 共用进程链 → ACARS、JS8 两个已知 feature 缺口 → PKG-01 安装兼容。
P1：DAB/HD Radio/数字语音/FreeDV/RADE 等真实音频；航空与数据协议 golden vectors；弱信号模式及图像遥测；逐模式完善生产链及前端验收。
P2：性能矩阵、长稳/并发、许可证与完整发布验收。
当前仅完成审计及计划；除 DRM 候选已通过上述独立 CI 外，未运行新矩阵、未修改其他解码器、未合并或发布。

## 2026-12-14: live DRM audio transport

Station Rafael real xHE replay matches CI; live CNR-1 stdout 960,000 int16 samples in 10 s, peak 6279, RMS 1334.446, 99.9348% nonzero; socket RX_OK (0) on IO/time/frame/FAC/SDC/MSC. Browser pushHdStereo observed zero calls over 10 s. Confirmed independent defects: equal-rate uncompressed PCM creates an empty ClientAudioChain with no forwarding; MetaPanel interprets RX_OK=0 as off. Add bit-exact PCM relay and native external-pipe stereo tests with both none/ADPCM; correct status enum. Stop stale output pump on type changes. Current station compression is not yet confirmed, and this does not prove the empty chain is the sole cause. Full browser and live station retest pending.

实机 A/B：用户确认开启 ADPCM 即恢复正常广播声音，证实故障与无压缩音频路径有关，Rafael 实际 SDR→浏览器音频闭环通过（ADPCM）。提交 23fb21c 原生 DSP 9/9（含 PCM 逐样本及外部进程双声道两种压缩路径），Debian 构建通过；前端测试因测试 VM 未提供 jQuery 插件注册桩而失败，本次补齐该桩。无压缩修复仍需安装后实机确认，长时稳定性待验收。

## P0 进程与功能探测修复

CSDR 固定源码通过 csdr_exec.py 修补 argv 越界、pipe/fork 失败回收、非阻塞背压、EOF/EINTR 处理及退出时读线程和描述符顺序，原生 CI 使用相同补丁。PopenModule 使用独立进程代际、重绑时回收旧进程与线程、按 PCM 格式对齐输出，M17 元数据线程纳入回收，WAV 头先于输入泵写入。ACARS feature 读取完整有界 stdout/stderr，不再阻塞 readline。增加原生 cat 重绑和 argv 长/空参数测试，ACARS 探测测试。当前未发布 CSDR 安装包；JS8 真实 CLI、安装迁移、全模式真实回放仍待完成。

P0 独立核心安装包：增加 core-hotfix 构建目标，输出成套 0.18.45+advanced.resolute1 CSDR 与 Python 绑定 DEB、源码、校验值；在 Ubuntu 26.04 原生安装后运行 integration 测试，避免在普通解码器 ABI fixture 中误发包。ACARS smoke 使用生产 JSON 参数；不代表已收到有效 ACARS 消息。JS8 仍须核对真实 CLI。

Rafael 自动化：acceptance 绑定二进制 SHA256；新增显式 verify/activate/rollback，按 hash 版本隔离安装，独立 91-drm-rafael.conf，不覆盖 90 号既有配置和系统 DEB；服务启动失败恢复原选择。CI 仅上传报告/补丁；不公开发布组合 FDK 二进制。已有正常台站无需重新激活。新增报告校验及回滚测试，实际 systemd 安装待台站验证。
