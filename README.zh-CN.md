# OpenWebRX-Advanced 中文说明

适用于 Linux amd64 的 Full-local 镜像。使用命名卷保留台站数据，升级前请先备份。

```bash
docker pull ghcr.io/iu-yang1/openwebrx-advanced:2.2.1
docker run -d --name openwebrx --restart unless-stopped --shm-size=256m \
  -p 8073:8073 -v station-data:/var/lib/openwebrx ghcr.io/iu-yang1/openwebrx-advanced:2.2.1
docker exec -it openwebrx openwebrx admin adduser admin
```

[http://localhost:8073/](http://localhost:8073/) · [Docker Compose / USB](docker/advanced/README.md)

[English README](README.md) · [版本发布](https://github.com/Iu-yang1/OpenWebRX-Advanced/releases)

OpenWebRX-Advanced 是基于 OpenWebRX+ 的独立社区分支，面向业余无线电、弱信号收听和无线电观测，重点建设专业接收 DSP、原生解码器、网络接收机界面与可复现的台站升级流程。

## 特色功能

- **RF 与硬件控制**：SDRplay RFGR/IFGR、Hardware AGC、驱动报告的状态与动态增益范围，保留共享硬件控制权限。
- **IF/IQ**：宽带和通道 NB、复数 IF Notch、IF Shift、独立高低截止频率、DC Removal、手动及可选统计式 IQ 校正。
- **解调和增益**：原生 AGC OFF/Custom、Attack/Release/Hang、增益读回、SAM 载波跟踪与包络回退。
- **音频 DSP**：Spectral NR、Adaptive NLMS、ANF、多陷波、CW APF、音频高低通、三段 EQ、AF Leveler、立体声处理。
- **神经网络降噪**：RNNoise 与 DeepFilterNet3 原生推理，支持可调强度、重采样和延迟对齐；不依赖运行时 PyTorch。
- **接收机 UI**：WebGL/Worker 瀑布图、可滚动侧栏、固定 Collapse all、悬浮帮助、保留插件入口及实时诊断。
- **原生优化和解码**：C++ Scalar/AVX2/NEON IQ 校正、缓冲区生命周期优化、JS8/CW Skimmer、SatDump 气象卫星及多类数字解码器的固定版本构建与测试。

音频增强不进入数字解码器的专用输入；解调前 IF 处理会影响对应信号。神经降噪主要面向语音而非 CW/数字模式。新功能可选，不默认改变既有接收链路。

## Docker 部署（发行候选）

以包含 TetraRX、软件 AMBE 及完整原生解码器的 Ubuntu 26.04 amd64 Full 预配置容器为主要镜像发行目标，详见 [Docker 构建、USB 与部署说明](docker/advanced/README.md)。配置与录制保存在独立数据卷；SDRplay 专有 API 由用户自行提供。镜像验收和再分发审查完成前不宣称公开 Registry 镜像已发布。

## 安装与升级

完整台站包面向 Ubuntu 26.04 AMD64、Python 3.14、已有 CSDR/PyCSDR 0.18.45 台站。它不是全新系统的一键离线安装器；ARM64 仅验证原生算法，不代表提供 ARM64 台站包。

从 [Release](https://github.com/Iu-yang1/OpenWebRX-Advanced/releases) 的对应版本说明取得完整 Actions 安装包（可能需要登录，有保留期限）。应用 DEB 不是完整安装包。解压后在 bundle 目录执行：

```bash
sha256sum -c SHA256SUMS
sudo bash install.sh
sudo /usr/bin/python3 verify_station.py manifest.json
```

建议安装前制作 VM 快照或备份。安装器保留配置、处理 SatDump 配对迁移、保留满足版本要求的 Hold 包。私有 DRM/FDK 运行环境继续保留，不随本仓库公开分发。依赖软件仍需要可访问的 APT 源。

## 验收与边界

Test 7.4 已完成 600/3600 秒多客户端 CI、双架构语音回放、安装迁移与原生推理测试；RSP1 台站确认侧栏八项实机验收通过。详细结果见 [验收历史](docs/advanced/test6-acceptance.zh-CN.md) 与 [公开信号覆盖矩阵](docs/advanced/public-signal-coverage.zh-CN.md)。模拟录音/软件闭环不等于每个协议真实 RF 验收，驱动读回不等于硬件独立测量。TETRA 对应源码与软件 AMBE 再分发审核尚未闭环，Whisper 需要外部服务。

本项目继承 OpenWebRX 的 AGPL-3.0 许可，第三方组件与模型保留各自许可及声明。感谢 OpenWebRX、OpenWebRX+ 及各依赖项目维护者。
