// Only translate receiver chrome. Station labels, mode identifiers and user data stay intact.
(() => {
    const zh = new Map(Object.entries({
        ...globalThis.SettingsLocale,
        "Save manual preset":"保存手动预设", "Use mine":"应用个人预设", "Clear preset":"清除预设",
        "Personal gain preset cleared":"已清除个人增益预设", "Gain preset saved in this browser":"增益预设已保存在当前浏览器",
        "No personal gain preset":"尚未保存个人增益预设",
        "Fully automatic":"全自动", "Automatic IF":"中频自动",
        "Strong signals":"强信号", "Weak signals":"弱信号", "Advanced gain":"高级增益设置",
        "IF presets leave the RF / LNA state unchanged.":"预设仅调整中频，保留射频和 LNA 档位。",
        "LNA index":"低噪声放大器档位", "MIX index":"混频器档位", "VGA index":"可变增益放大器档位",
        "LNA nominal dB":"低噪声放大器（dB）", "RF nominal dB":"射频增益（dB）",
        linearity:"线性优先", sensitivity:"灵敏度优先", "Apply manual gain":"应用手动增益",
        "Shared hardware · magic key required if configured":"共享接收机，如已配置请填写授权密钥",
        "Sending request...":"正在发送请求…", "Gain command sent. Check driver readback.":"已发送增益指令，请核对驱动回读。",
        "Selected SDR does not advertise live gain control":"当前设备不支持实时增益控制",
        "Driver does not expose adjustable gain stages":"驱动未提供可调增益级",
        "Legacy connector: no driver readback":"旧版连接器不支持驱动回读", "SDR not running":"接收机未运行",
        "Invalid SDRplay gain request":"SDRplay 增益参数无效", "RFGR outside driver-advertised range":"射频档位超出驱动范围",
        "Airspy driver gain readback unavailable":"无法读取 Airspy 增益", "Invalid Airspy preset or level":"Airspy 预设或档位无效",
        "Driver exposes no adjustable Airspy gain stages":"驱动未提供可调 Airspy 增益级",
        "Driver does not advertise adjustable AGC":"驱动不支持调节 AGC",
        "⌫ TRANSMIT":"⌫ 发射", MAP:"地图", SUN:"太阳", "Solar Weather":"太阳活动与传播", Rig:"电台控制", Key:"授权密钥",
        Close:"关闭", Start:"开始", Save:"保存", Clear:"清空", Enable:"启用", Disable:"禁用", Connect:"连接", Disconnect:"断开连接",
        "This receiver is currently unavailable due to technical issues.":"接收机当前不可用，请检查下方错误信息。",
        "Error Message:":"错误信息", Error:"错误", "Your settings could not be saved due to an error:":"设置保存失败，原因如下。",
        "No SDR Devices available":"没有可用的 SDR 设备", "Too many clients":"客户端连接数已达上限",
        "Client address banned":"当前客户端地址已被封禁", "Unsupported SDR source":"不支持此 SDR 信号源",
        "Hardware gain disabled in receiver settings":"接收机设置未启用硬件增益控制", "Magic Key required or incorrect":"缺少授权密钥或密钥错误",
        "Saved for next SDR start":"已保存，下次启动 SDR 时生效", "Gain request not accepted":"增益请求未获接受",
        "Driver readback unavailable":"无法回读驱动状态", "connector closed control socket":"连接器已关闭控制套接字",
        "connector gain query timed out":"连接器增益查询超时", "connector gain response too large":"连接器增益响应过大",
        "invalid gain response":"增益响应无效", "Receiver DSP is not active":"接收机 DSP 未运行",
        "low_cut must be below high_cut":"通带下限必须低于上限", "secondary and primary demodulator chain audio rates do not match!":"主、辅解调链的音频采样率不一致",
        "Field is required":"此项必填", "Latitude out of range (-90 to 90)":"纬度须在 −90° 至 90° 之间",
        "Longitude out of range (-180 to 180)":"经度须在 −180° 至 180° 之间", "Value contains too many colons":"冒号数量过多",
        "Port number must be numeric":"端口号必须为数字", "Port number out of range":"端口号超出范围",
        "Value is not a valid URL":"网址格式无效", "Value is not a valid ALSA device name":"ALSA 设备名称无效",
        "Value is not a valid device name or IP address:port":"设备名称或 IP 地址与端口格式无效",
        "WiFi SSID must have length of 1..32 characters":"无线网络名称长度须为 1 至 32 个字符",
        "WiFi password must have length of 8..63 characters":"无线网络密码长度须为 8 至 63 个字符",
        "WiFi password is limited to printable characters":"无线网络密码仅能包含可打印字符",
        "Analysis-only stream requires analyzer parameters":"仅分析模式需要分析仪参数", "Analyzer frame rate must be 1–30 Hz":"分析仪帧率须为 1–30 Hz",
        "Broadcast FM audio rate must be 32000–48000 Hz":"调频广播音频采样率须为 32000–48000 Hz",
        "Channel outside current profile":"频道超出当前配置范围", "Configured observation concurrency limit reached":"并发观测数已达上限",
        "Current receiver tap is a foreground stream":"当前接收机采集点使用前台数据流", "Custom audio AGC unavailable in native library":"原生库不支持自定义音频 AGC",
        "DTMB channel outside active SDR passband":"DTMB 频道超出当前 SDR 通带", "Digital voice audio rate must be 8000–48000 Hz":"数字语音采样率须为 8000–48000 Hz",
        "Expected JSON object":"需要 JSON 对象", "Expected a JSON object":"需要 JSON 对象", "FFT size must be a power of two from 256 to 65536":"FFT 点数须为 256 至 65536 之间的 2 的幂",
        "Frequency, rate, cuts and byte limit must be integers":"频率、采样率、截止频率和字节上限均须为整数",
        "Invalid AGC or SAM snapshot":"AGC 或 SAM 参数快照无效", "Invalid DSP snapshot":"DSP 参数快照无效",
        "Invalid DTMB source, width or output":"DTMB 信号源、带宽或输出参数无效", "Invalid FFT window or bin export flag":"FFT 窗函数或频点导出标记无效",
        "Invalid IF enhancement":"中频增强设置无效", "Invalid LDPC settings":"LDPC 译码设置无效", "Invalid audio enhancement":"音频增强设置无效",
        "Invalid channel measurement bound":"通道测量边界无效", "Invalid duration or recording size":"录制时长或文件大小无效",
        "Invalid duration":"时长无效", "Invalid frequency/rate or station byte limit exceeded":"频率或采样率无效，或超过台站字节上限",
        "Invalid interference snapshot":"抗干扰参数快照无效", "Invalid program or audio index":"节目或音轨索引无效",
        "Invalid receive AFC snapshot":"接收 AFC 参数快照无效", "Invalid recording container":"录制封装格式无效",
        "Invalid source or capture kind":"信号源或采集类型无效", "Invalid video bandwidth":"视频带宽无效",
        "Missing openwebrx-dtmb or FFmpeg":"缺少 openwebrx-dtmb 或 FFmpeg", "Native buffer returned partial sample":"原生缓冲区返回了不完整的采样值",
        "Normalized analyzer requires complex IQ/IF":"归一化分析仪需要复数 IQ 或中频信号", "Observation cancelled":"观测已取消",
        "Observation token required":"需要观测访问令牌", "Observation websocket disconnected":"观测 WebSocket 连接已断开",
        "POST required":"需要 POST 请求", "Passband outside requested channel sample rate":"通带超出请求采样率支持的范围",
        "Receiver source changed":"接收机信号源已切换", "Recording disk reserve reached":"已达到录制磁盘预留空间阈值",
        "Requested channel outside active SDR spectrum; no automatic retune":"请求的频道超出当前 SDR 频谱范围，不会自动重新调谐",
        "SDR configuration changed; capture stopped":"SDR 配置已变更，采集已停止", "SDR did not become available":"SDR 设备未就绪",
        "Stop the active recording first":"请先停止当前录制", "Stop the existing observation first":"请先停止当前观测",
        "Unknown observation command":"未知观测命令", "Unknown observation job":"未知观测任务", "Unknown or unavailable SDR source":"SDR 信号源未知或不可用",
        "Unknown radio or DTMB width":"接收机或 DTMB 带宽未知", "WAV RIFF size limit exceeded; use SigMF for larger recordings":"超出 WAV RIFF 大小限制，长时间录制请使用 SigMF",
        "No signal lock":"信号未锁定", "No playable track":"无可播放的音视频轨道", "No audio or video tracks found":"未发现音视频轨道",
        "DTMB transport stream timeout":"DTMB 传输流超时", "DTMB source stopped or recorder overrun":"DTMB 信号源已停止或录制缓冲区溢出",
        "Failed to identify MPEG-TS programs":"无法识别 MPEG-TS 节目", "Invalid MP4 box size":"MP4 数据块长度无效",
        "Scrambled audio":"音频已加扰", "Scrambled video":"视频已加扰", "rescan channel":"请重新扫描频道",
        "Transport stream acquired":"已捕获传输流", "check program and codecs":"请检查节目和编解码器", "Decoder failed":"解码器运行失败",
        "update openwebrx-dtmb":"请更新 openwebrx-dtmb", "Select a DTMB profile":"请选择 DTMB 接收配置",
        "Waiting for observation access":"等待观测访问授权", "FEC failing":"前向纠错失败", "waiting for TS":"等待传输流",
        "Scanning channel":"正在扫描频道", "No programs found":"未发现节目", "Select a program":"请选择节目",
        "No lock":"未锁定", "check frequency":"请检查频率", "check frequency and bandwidth":"请检查频率和带宽",
        "Waiting for DTMB lock…":"等待 DTMB 锁定…", "Live stream interrupted":"直播流中断", reconnecting:"正在重连",
        "Video decode failed":"视频解码失败", Buffering:"正在缓冲", "Waiting for live stream":"等待直播流", retrying:"正在重试",
        Radio:"广播", "audio only":"仅音频", "SDR unavailable":"SDR 不可用", "Select a wider SDR profile":"请选择带宽更大的 SDR 配置",
        "Observation connection failed":"观测连接失败", "Observation request failed":"观测请求失败", "Truncated signal frame":"信号帧不完整",
        "Unknown signal protocol":"未知信号协议", "Invalid or discontinuous signal frame":"信号帧无效或不连续",
        "Select IF/AF on an active receiver":"请在运行中的接收机上选择中频或音频", "Select IF or IQ for the normalized analyzer":"归一化分析请选择中频或 IQ",
        "Unsupported signal version":"不支持此信号协议版本", "Missing descriptor":"缺少数据描述符", "No captured data":"没有已采集的数据",
        "Check FFT size, frame rate and VBW":"请检查 FFT 点数、帧率和视频带宽", "Failed to fetch":"网络请求失败",
        "Local memory limit exceeded":"超出本地内存上限", "Invalid WAV recording limit or duration":"WAV 录制上限或时长无效",
        "Use Server TS for this browser or HTTP connection":"当前浏览器或 HTTP 连接请使用服务端 TS 录制",
        "Waiting for current receiver PCM…":"等待当前接收机 PCM 数据…", "Opening local capture…":"正在启动本地采集…",
        "WebSocket error.":"WebSocket 连接错误", "Recording current PCM":"正在录制当前 PCM 数据",
        "Additional optional settings":"添加可选设置", "OpenWebRX+ Map":"OpenWebRX+ 地图",
        Colors:"着色方式", "By Band":"按频段", "By Mode":"按模式", Features:"地图要素",
        Stations:"电台", Repeaters:"中继台", SONDE:"无线电探空仪", "WeatherRadar-USA":"美国气象雷达",
        "Maidenhead-QTH":"梅登黑德网格", "Waiting for DSP confirmation…":"等待 DSP 确认…",
        "Waiting for DSP status…":"等待 DSP 状态…", "Check parameters":"请检查参数",
        "Check parameter ranges":"请检查参数范围", "Edited — Apply to use":"已编辑，应用后生效",
        "Applied · modified from preset":"已应用 · 已微调预设", "Read current passband or enter valid cutoffs":"请读取当前通带或输入有效截止频率",
        "High-pass must be below low-pass":"高通截止频率必须低于低通截止频率",
        "NR requested; mono audio only":"已请求降噪，仅支持单声道", "NR requested; not active":"已请求降噪，尚未启用",
        "NR off":"降噪已关闭", "NR active":"降噪已启用", "IF NB requested; not active":"已请求中频消噪，尚未启用",
        "IF NB off":"中频消噪已关闭", "Audio notch requested; not active":"已请求音频陷波，尚未启用",
        "Audio notch: mono audio only":"音频陷波仅支持单声道", "Audio notch off":"音频陷波已关闭",
        "ANF searching":"自动陷波搜索中", "initializing model":"正在初始化模型", relative:"相对偏移",
        "Digital broadcast":"数字广播", "Digital signals / data":"数字信号与数据", Help:"帮助", Status:"状态", Chat:"聊天", Receiver:"接收机", Map:"地图", Files:"文件", Settings:"设置",
        "Receiver controls":"接收机控制", "Collapse all":"全部收起", "Collapse all receiver sections and return to the top":"收起所有分区并返回顶部",
        Modes:"解调模式", Controls:"接收控制", "RF hardware / demodulator AGC":"射频前端与解调 AGC",
        "IF / IQ processing":"中频与 IQ 处理", "Audio DSP / enhancement":"音频处理与增强",
        "DSP diagnostics":"DSP 诊断", "Observation / recording":"观测与录制", "Station controls":"台站控制",
        "Spectrum measurements":"频谱测量", Display:"显示", "Add bookmark...":"添加书签…",
        "DTMB · Digital TV":"DTMB · 数字电视", Idle:"空闲", Searching:"搜索中", "TS locked":"TS 已锁定",
        "PN sync":"PN 同步", "FEC retry":"FEC 重试", Plan:"频道表", Manual:"手动", Saved:"已保存",
        "No saved services":"暂无已保存节目", "Select saved…":"选择已保存节目…", "Center (Hz)":"中心频率 Hz",
        "0 follows the SDR center":"填 0 跟随 SDR 中心频率", Bandwidth:"带宽", Automatic:"自动",
        "LDPC decoder":"LDPC 译码器", Compute:"计算后端", Auto:"自动", "GPU preferred":"优先使用 GPU",
        Threads:"线程数", "Station default":"台站默认", "Scan channel":"扫描本频道", "Search band":"搜索通带",
        Program:"节目", Audio:"音频", Default:"默认", Watch:"播放", Stop:"停止", "Save TS locally":"下载 TS",
        "Record on server":"服务端录制", "Signal analysis":"信号分析", "Manual · SDR center":"手动 · SDR 中心",
        "Auto · after lock":"锁定后自动选择", Decoding:"解码中", Tracking:"跟踪中", "Searching · no lock":"搜索中 · 未锁定",
        "No decodable video for this service":"当前节目无可解码视频", "Mute on/off":"静音开关", Volume:"音量",
        "Tuning step":"调谐步进", Squelch:"静噪", "Auto-set squelch level (right-click for scanner)":"自动静噪（右键扫描）",
        "Auto-adjust waterfall colors (right-click for continuous)":"自动调整瀑布图（右键连续调整）",
        Waterfall:"瀑布图", "Waterfall maximum level":"瀑布图电平上限", "Waterfall minimum level":"瀑布图电平下限",
        "Noise reduction level":"降噪强度", "Native demod AGC":"解调器自动增益", "Receiver default":"接收机默认",
        "Waiting for AGC profiles":"等待 AGC 配置", "Native gain unavailable":"原生增益不可用", "Native AGC Custom":"自定义解调 AGC",
        "Gain ramp timing":"增益响应时间", "Attack e-fold ms":"起控常数 ms", "Release e-fold ms":"释放常数 ms",
        "Hang ms":"保持 ms", "Reference dBFS":"参考 dBFS", "Maximum gain dB":"最大增益 dB",
        "Apply Custom AGC":"应用自定义 AGC", Reset:"重置", "Magic key (if configured)":"授权密钥（如已设置）",
        "RF / LNA state":"射频 / LNA 档位", Apply:"应用", "IF reduction dB":"中频增益衰减量 dB", "Hardware AGC":"硬件 AGC",
        "Manual IF":"手动中频增益", "Hardware AGC target dBFS":"硬件 AGC 目标 dBFS",
        "Waiting for SDR capabilities":"等待 SDR 能力信息", "Waiting for driver readback":"等待驱动回读",
        "Passband (current channel)":"当前通道通带", "Low cut Hz":"下限 Hz", "High cut Hz":"上限 Hz", "Shift Hz (relative)":"相对偏移 Hz",
        "Read current":"读取当前值", "Channel noise blanker":"通道脉冲消噪", Preset:"预设", "Current settings":"当前设置",
        "Parameters / fine tuning":"参数微调", "Channel IF NB":"中频消噪", "Threshold dB":"阈值 dB", "Save my preset":"保存个人预设",
        "Wideband noise blanker":"宽带脉冲消噪", "Wideband NB (before DDC)":"宽带消噪（DDC 前）",
        "Wide NB threshold dB":"宽带阈值 dB", "DC removal":"去除直流", "IQ correction":"IQ 校正",
        "Auto IQ (circular input)":"自动 IQ（圆对称输入）", "Q gain error dB":"Q 增益误差 dB", "Phase error degrees":"相位误差 °",
        "Complex IF notch":"复数中频陷波", "Enable IF notch":"启用中频陷波", "Signed offset Hz":"频偏 ±Hz", "Width Hz":"宽度 Hz",
        "Enhanced synchronous detection (AM / SAM)":"增强同步检波（AM / SAM）", "Enhanced SYNC":"增强同步",
        "Carrier bandwidth Hz":"载波带宽 Hz", "SYNC sideband":"同步边带", "DSB (both)":"双边带", "Automatic sideband":"自动边带",
        "Adaptive FLL/PLL":"自适应 FLL/PLL", "Native AFC / inactive":"原生 AFC 未激活", "Receiver AFC (per client)":"客户端自动频率控制",
        "Enable AFC":"启用 AFC", "Capture range ±Hz":"捕获范围 ±Hz", "SSB known pilot":"SSB 已知导频",
        "SSB relative drift (experimental)":"SSB 相对漂移（实验）", "SSB pilot pitch Hz":"SSB 导频 Hz", "Apply AFC":"应用 AFC",
        "Off / unsupported mode":"已关闭或模式不支持", "Legacy audio NR":"传统音频降噪", "Audio NR":"音频降噪", "Waiting for DSP":"等待 DSP",
        "Advanced noise reduction":"高级降噪", "Additional NR algorithm":"附加降噪算法", Off:"关闭", "Spectral Wiener":"频谱维纳滤波",
        "Adaptive block NLMS":"自适应分块 NLMS", "RNNoise (speech)":"RNNoise（语音）", "DeepFilterNet3 (speech)":"DeepFilterNet3（语音）",
        "NR strength":"降噪强度", "Audio notch / persistent-tone ANF":"音频陷波与持续音抑制", "Persistent-tone ANF":"持续单音自动陷波",
        "Manual notch Hz":"手动陷波 Hz", "Adaptive predictor ANF":"自适应预测陷波", "Adaptive ANF strength":"自适应陷波强度",
        "Audio passband":"音频通带", "High-pass Hz (0 off)":"高通 Hz（0 关闭）", "Low-pass Hz (0 off)":"低通 Hz（0 关闭）",
        "CW audio peak filter":"CW 音频峰值滤波", "CW peak Hz (0 off)":"CW 峰值 Hz（0 关闭）", "APF bandwidth Hz":"APF 带宽 Hz",
        "Audio equalizer":"音频均衡器", "AF leveler":"音频电平稳定器", "Enable AF leveler":"启用电平控制", "Target dBFS":"目标 dBFS",
        "Attack ms":"起控 ms", "Release ms":"释放 ms", "Max gain dB":"增益上限 dB", "Waiting for receiver":"等待接收机",
        "Waiting for DSP telemetry":"等待 DSP 遥测", Theme:"主题", "Waterfall theme":"瀑布图配色", "Reset theme":"重置主题",
        "Reset waterfall theme":"重置瀑布图配色", "Set waterfall colors to default":"恢复默认瀑布图配色", Opacity:"不透明度",
        "Toggle opacity bump":"切换不透明度增强", "Draw white frame around panels":"显示面板白色边框",
        "Hold mouse wheel down to tune":"按住鼠标滚轮调谐", "Show pointer frequency":"显示指针频率", "Show band plan ribbon":"显示频段规划条",
        "Capture preset":"采集预设", "Channel IF · SigMF":"通道中频 · SigMF", "Audio AF · WAV":"音频 · WAV", "Wideband IQ · SigMF":"宽带 IQ · SigMF",
        "Channel rate Hz":"通道采样率 Hz", "Duration s (0 manual)":"时长 s（0 手动）", "Limit MiB":"上限 MiB",
        "Local record":"本地录制", "Exact current IF/PCM":"当前 IF/PCM 原始数据", "Browser PCM WAV":"浏览器 PCM WAV",
        "Stop local":"停止本地录制", "Download data":"下载数据", "SigMF meta":"SigMF 元数据", "Background record":"后台录制",
        Refresh:"刷新", "Server tasks":"服务端任务", "Stop task":"停止任务", Recordings:"录制文件", "Download file":"下载文件",
        "Uses current channel; IQ uses entire active SDR bandwidth.":"使用当前通道，IQ 录制覆盖 SDR 的全部工作带宽。",
        "Normalized IQ / IF analyzer":"归一化 IQ / IF 分析仪", "Measurement preset":"测量预设", "FFT size":"FFT 点数",
        Window:"窗函数", Hann:"汉宁窗", Rectangular:"矩形窗", Blackman:"布莱克曼窗", "Flat top":"平顶窗", "Frames/s":"帧率",
        "VBW Hz (0 off)":"VBW Hz（0 关闭）", "Save preset":"保存预设", "Analyze live":"实时分析", "Waiting for FFT":"等待 FFT",
        "Station controls disabled":"台站控制未启用", "Authorize HID access":"授权 HID 访问", "Authorize serial access":"授权串口访问",
        "Remote control disabled":"远程控制未启用", "Trace preset":"曲线预设", Live:"实时", "Max hold":"最大保持", "Min hold":"最小保持",
        "Power average":"功率平均", "Peak search":"峰值搜索", "Set Δ ref":"设置 Δ 参考", "Zoom in one step":"放大一级",
        "Zoom out one step":"缩小一级", "Zoom in totally":"最大放大", "Zoom out totally":"全景显示", "Toggle spectrum display":"切换频谱显示",
        "Record audio":"录制音频", Gray:"灰色", Brown:"棕色", Red:"红色", Green:"绿色", Khaki:"卡其色", Blue:"蓝色",
        Navy:"藏青色", Black:"黑色", Night:"夜间", Legacy:"经典", Ocean:"海洋", Eclipse:"日食", Wave:"波浪",
        Video:"视频", "Waiting for signal":"等待信号", "Waiting for IQ":"等待 IQ", "Searching · no signal lock":"搜索中 · 信号未锁定",
        "PN sync · acquiring TS":"PN 同步 · 正在捕获 TS", "Decoding · buffering":"解码中 · 缓冲", Stopped:"已停止",
        "Searching · waiting for DTMB lock":"搜索中 · 等待 DTMB 锁定", "Transport stream":"传输流",
        "Current / custom":"当前 / 自定义", "My saved preset":"我的预设", "Apply preset":"应用预设",
        "My preset":"我的预设", Fast:"快速", Balanced:"均衡", "Fine resolution":"高分辨率", "Flat-top amplitude":"平顶窗测幅",
        Light:"弱", Moderate:"中", Strong:"强", "Remove DC spike":"消除直流尖峰", "Off / uncorrected":"关闭 / 不校正",
        "Automatic (circular noise)":"自动（圆对称噪声）", "Manual calibration":"手动校准", "Native detector":"原生检波",
        "Flat / off":"平坦 / 关闭", "Bright / presence":"明亮突出", "Broadcast listening":"广播收听", "Warm voice":"温暖人声",
        "Midrange focus":"突出中频", "Speech clarity":"清晰语音", "Off / original":"关闭 / 原始", "Hiss reduction":"降低嘶声",
        "Normal speech":"常规语音", "DX / weak speech":"远距离 / 弱语音", "Slow / stable":"慢速稳定",
        "Fast response":"快速响应", "Gentle leveling":"柔和均衡",
        "Auto sideband":"自动边带", Spectral:"频谱", "Adaptive NLMS":"自适应 NLMS", Standard:"标准",
        Narrow:"窄", Wide:"宽", "Narrow speech":"窄带语音", "Wide speech":"宽带语音", Speech:"语音",
        "Hiss cut":"抑制嘶声", "Rumble cut":"抑制低频噪声", light:"弱", moderate:"中", strong:"强",
        "Independent per-client AGC":"各客户端独立控制 AGC", "Shared SDR gain authorization; not saved":"共享 SDR 增益授权，不保存密钥",
        "IF processing affects the selected channel and decoder input.":"中频处理影响所选通道和解码器输入。",
        "Listening audio only; digital decoder input is unchanged.":"仅影响监听音频，不改变数字解码器输入。",
        "Independent foreground and server recording on the active source profile.":"使用当前信号源配置独立进行前台和服务端录制。",
        "Automatic IQ estimation requires circular noise/calibration input.":"自动 IQ 估计需要圆对称噪声或校准输入。",
        "CW presets start at 600 Hz; adjust to the received pitch.":"CW 预设从 600 Hz 开始，请按接收音调调整。",
        "Effective in AM and SAM; select clean AM sideband.":"适用于 AM 和 SAM，请选择干扰较少的边带。",
        "Legacy noise reduction supports mono audio only.":"传统降噪仅支持单声道。",
        "Manual and automatic notches share width. Enter unwanted tone frequencies; avoid suppressing desired CW.":"手动和自动陷波共用宽度。请输入干扰音频率，避免抑制目标 CW 信号。",
        "Mono legacy NR; threshold is adjustable.":"传统单声道降噪，阈值可调。",
        "Neural models are for speech; availability depends on the server.":"神经网络模型适用于语音，可用性取决于服务端。",
        "Post-demodulation audio gain; independent of RF and native AGC.":"解调后的音频增益，独立于射频和原生 AGC。",
        "Set the signed interference offset in Parameters; width presets retain that offset.":"在参数中设置带符号的干扰偏移量。切换宽度预设时保留偏移量。",
        "Spectral and adaptive NR support stereo. RNNoise and DeepFilterNet3 are for speech, not CW or digital modulation.":"频谱和自适应降噪支持立体声。RNNoise 和 DeepFilterNet3 适用于语音，不适用于 CW 或数字调制。",
        "Three peaking bands at 250 Hz, 1 kHz and 3 kHz; not shelving filters.":"三个峰值滤波频段为 250 Hz、1 kHz 和 3 kHz。",
        "Use on circular noise/calibration input; coherent signals can bias estimates":"使用圆对称噪声或校准输入，相干信号可能引入估计偏差。",
        "Relative FFT measurements; bin spacing is not calibrated RBW.":"FFT 相对测量，频点间隔不等于校准后的分辨率带宽。"
    }));

    const metrics = new Map(Object.entries({
        "IF NB":"中频消噪", "Audio notch":"音频陷波", "samples blanked":"个采样点已消隐",
        "samples processed":"个采样点已处理", "ANF locked":"自动陷波已锁定", threshold:"阈值",
        front:"前端", audio:"音频", bypassed:"已旁路", samples:"个采样点", "AF gain":"音频增益",
        latency:"延迟", frames:"帧数", "speech probability":"语音概率", kernel:"计算内核",
        interpolated:"已插值", "DSP/real-time":"处理耗时占比", "model SNR":"模型信噪比", tracks:"跟踪数"
    }));
    const metricPattern = new RegExp("\\b(" + [...metrics.keys()].join("|") + ")\\b", "g");

    const patterns = [
        [/^Value must be between (.+) and (.+)$/, "数值须在 $1 至 $2 之间"],
        [/^Value is outside of the allowed range\(s\) (.+)$/, "超出允许范围 $1"],
        [/^WiFi SSID cannot contain '(.+)' character$/, "无线网络名称不能包含字符“$1”"],
        [/^IP address error: (.+)$/, "IP 地址错误：$1"],
        [/^Digital voice decoder unavailable: (.+)$/, "数字语音解码器不可用：$1"],
        [/^Digital voice initialization failed: (.+)$/, "数字语音初始化失败：$1"],
        [/^Unsupported independent AF mode: (.+)$/, "独立音频模式不受支持：$1"],
        [/^unsupported demodulator: (.+)$/, "不支持的解调器：$1"],
        [/^Server: (\d+) active tasks$/, "服务端：$1 个运行中任务"],
        [/^Background task (.+) created$/, "已创建后台任务 $1"],
        [/^Recording ([0-9.]+ MiB)$/, "正在录制 $1"],
        [/^Scanning (.+)…$/, "正在扫描 $1…"],
        [/^(\d+) programs$/, "$1 个节目"],
        [/^Connector command sent: (.+) \(see driver status\)$/, "已发送连接器命令 $1（请查看驱动状态）"],
        [/^WebSocket has closed unexpectedly. Attempting to reconnect in ([0-9.]+) seconds\.\.\.$/, "WebSocket 意外断开，$1 秒后重连…"]
    ];

    function translate(text, diagnostic) {
        const normalized = text.replace(/\s+/g, " ");
        if (zh.has(normalized)) return zh.get(normalized);
        if (normalized.startsWith("Driver-reported · ")) return normalized
            .replace("Driver-reported", "驱动回读").replace("AGC Auto","自动增益").replace("AGC Manual","手动增益")
            .replace("AGC unknown","AGC 状态未知").replace("Cached control state; not sample-aligned","驱动缓存值，未与采样同步")
            .replace("Internal digital AGC not observable","无法读取内部数字 AGC")
            .replace("LNA/MIX/VGA Auto","LNA/MIX/VGA 联动自动增益")
            .replace("LNA/MIX AGC + adaptive VGA","LNA/MIX 自动增益，VGA 自适应")
            .replace("LNA/MIX AGC; VGA fixed","LNA/MIX 自动增益，VGA 固定")
            .replace(/ index/g," 档").replace(/ nominal dB/g," 标称 dB").replace("Nominal GR","标称增益衰减")
            .replace("API CURRENT","API 当前增益").replace("Target","目标").replace("linearity","线性优先").replace("sensitivity","灵敏度优先");
        const busy = "Server is currently busy: ";
        if (text.startsWith(busy)) {
            const reason = text.slice(busy.length);
            return "服务端拒绝连接：" + (zh.get(reason) || reason);
        }
        for (const [pattern, replacement] of patterns) {
            if (pattern.test(text)) return text.replace(pattern, replacement);
        }
        return text.split(" | ").map(field => field.split(" · ").map(part => {
            if (zh.has(part)) return zh.get(part);
            if (part.endsWith(" decoder missing")) return part.replace(/ decoder missing$/, " 解码器缺失");
            if (diagnostic) return part.replace(metricPattern, match => metrics.get(match));
            return part.replace(/ Hz width$/, " Hz 带宽");
        }).join(" · ")).join(" | ");
    }

    document.addEventListener("DOMContentLoaded", () => {
        let picker = document.getElementById("receiver-language");
        if (!picker) {
            const host = document.querySelector("#openwebrx-map-selectors, body > .container, .login-container .login");
            if (!host) return;
            picker = document.createElement("select");
            picker.id = "receiver-language";
            picker.setAttribute("aria-label", "Language / 语言");
            picker.add(new Option("English", "en"));
            picker.add(new Option("简体中文", "zh-CN"));
            host.prepend(picker);
        }
        const key = "openwebrx.receiver.language";
        let language = /^zh\b/i.test(navigator.language) ? "zh-CN" : "en";
        try {
            const saved = localStorage.getItem(key);
            if (saved === "en" || saved === "zh-CN") language = saved;
        } catch { /* Private sessions can still switch language. */ }
        const diagnostics = "#dsp-advanced-status, #openwebrx-interference-status, #openwebrx-nr-status, #dsp-afc-status";
        const serverErrors = ".webrx-error, .errormessage, .invalid-feedback, .card.bg-danger .card-body > div:last-child";
        const admin = [
            ".form-group small", ".form-group input[placeholder]", ".invalid-feedback", ".card.bg-danger",
            "#direct_sampling", "#if_mode", "#rf_gain-select", "#scheduler-select", "[data-field='rx_mode'] select",
            ".ban-duration", ".settings-grid a", ".settings-header", ".container label", ".container th", ".container button",
            ".container .btn", ".optional-select", ".modal h5", ".modal p", ".modal .btn", ".emptytext td",
            ".login label", ".login button", ".login .alert-primary", ".login input", "#broadcast-text",
            ".bookmarks-help", ".breadcrumb-item:first-child", ".breadcrumb-item:nth-child(2)", ".nav-link[href$='/newprofile']"
        ];
        if (!document.querySelector(".nav-tabs")) admin.push("body > .container h1");
        const roots = document.querySelectorAll([
            "#openwebrx-error-overlay", ".openwebrx-main-buttons", ".openwebrx-receiver-toolbar", "#openwebrx-receiver-scroll", "#obs-tv-window",
            "#openwebrx-map-selectors h3", "#openwebrx-map-colormode", "#openwebrx-map-extralayers", ".openwebrx-map-legend .features",
            ...(globalThis.SettingsLocale ? admin : [])
        ].join(", "));
        const originals = new WeakMap();

        function render(node) {
            const parent = node.parentElement;
            if (!parent || (parent.closest("#openwebrx-messages") && !parent.matches(".webrx-error")) || parent.closest("#receiver-language, #openwebrx-sdr-profiles-listbox, .frequencies, .openwebrx-modes, #obs-files, #obs-jobs, #obs-tv-service, #obs-tv-guide")) return;
            if (parent.matches("option:not([value])")) return;
            if (parent.matches("option") && parent.value && parent.closest("#obs-tv-channels, #obs-tv-plan")) return;
            if (parent.matches("option") && parent.value !== "0" && parent.closest("#obs-tv-program, #obs-tv-audio")) return;
            if (parent.matches(".openwebrx-section-divider")) {
                const label = parent.dataset.label ??= node.data.slice(2);
                const title = language === "en" ? label : translate(label);
                const heading = node.data.slice(0, 2) + title;
                if (node.data !== heading) node.data = heading;
                return;
            }
            const saved = originals.get(node);
            const source = saved && node.data === saved.output ? saved.source : node.data;
            const label = source.replace(/^[\s▴▾]+/, "").trimEnd();
            if (!label) return;
            let translation = parent.dataset.zhCn || translate(label, parent.matches(diagnostics));
            if (label === "Audio" && parent.closest(".dtmb-panel")) translation = "音轨";
            if (parent.matches(serverErrors)) {
                parent.title = source;
                if (translation === label) translation = "错误详情：" + label;
            }
            const output = language === "en" ? source : source.replace(label, () => translation);
            if (output === source && !saved) return;
            originals.set(node, {source, output});
            if (node.data !== output) node.data = output;
        }

        function modeGroups() {
            document.querySelectorAll(".openwebrx-secondary-demod-listbox optgroup").forEach(group => {
                const label = group.dataset.originalLabel ??= group.label;
                group.label = language === "en" ? label : translate(label);
            });
        }

        function visit(root) {
            if (root.nodeType === Node.TEXT_NODE) return render(root);
            const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
            while (walker.nextNode()) render(walker.currentNode);
        }

        document.querySelectorAll(".form-group[data-field] > label").forEach(label => {
            label.dataset.sourceLabel = label.textContent.trim();
        });
        const attributes = [];
        for (const root of roots) {
            for (const element of [root, ...root.querySelectorAll("[title],[aria-label],[placeholder]")]) {
                for (const name of ["title","aria-label","placeholder"]) {
                    const source = element.getAttribute(name);
                    if (zh.has(source)) attributes.push({element, name, source});
                }
            }
        }
        const pluginLabels = ".openwebrx-plugin-button, .openwebrx-plugin-header span, [data-zh-cn], label[for=magic-key-input], [id^=plugin-section-].openwebrx-section-divider, .openwebrx-plugin-body :is(button,label,summary)";
        function localizePlugin(host) {
            if (host !== document && host.matches(pluginLabels)) visit(host);
            host.querySelectorAll(pluginLabels).forEach(visit);
            host.querySelectorAll("input[type=button][data-zh-value]").forEach(el => {
                el.dataset.enValue ??= el.value;
                el.value = language === "en" ? el.dataset.enValue : el.dataset.zhValue;
            });
        }
        function apply() {
            picker.value = language;
            document.documentElement.lang = language;
            roots.forEach(visit);
            document.querySelectorAll(".webrx-error").forEach(visit);
            localizePlugin(document);
            if (document.title) visit(document.querySelector("title"));
            modeGroups();
            for (const {element, name, source} of attributes)
                element.setAttribute(name, language === "en" ? source : zh.get(source));
        }
        picker.addEventListener("change", () => {
            language = picker.value;
            apply();
            try { localStorage.setItem(key, language); } catch { /* Session only. */ }
        });
        apply();

        // Observe only regenerated labels, never the waterfall or live measurement streams.
        const observer = new MutationObserver(records => {
            for (const record of records) {
                if (record.type === "characterData") render(record.target);
                else record.addedNodes.forEach(visit);
            }
        });
        const modes = document.querySelector(".openwebrx-modes");
        if (modes) new MutationObserver(modeGroups).observe(modes, {childList:true});
        document.addEventListener("owrx-plugin-mounted", event => localizePlugin(event.target));
        const dynamic = diagnostics + ", #openwebrx-airspy-gain-controls, #openwebrx-error-overlay .errormessage, #openwebrx-messages, #obs-tv-notice, .optional-select, .advanced-control-status, #openwebrx-agc-status, .openwebrx-map-legend .features, #openwebrx-map-extralayers, .openwebrx-section-divider, select[id^='dsp-function-'], #obs-analysis-preset, #obs-tv-lock, #obs-tv-status, #obs-tv-message, #obs-tv-channels, #obs-tv-plan, #obs-tv-audio, #obs-tv-program";
        document.querySelectorAll(dynamic).forEach(el => observer.observe(el, {childList:true, subtree:true, characterData:true}));
    });
})();
