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
