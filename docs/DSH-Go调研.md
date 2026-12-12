# DSH Go 手机端调研

核对日期为 2026-12-10 UTC。DSH Go 是基于 DeepSeek Harness 的第三方项目，采用 AGPL-3.0。其 v1.8.1 提供 arm64 Android APK，并列出未签名的 iOS IPA 和鸿蒙 HAP。项目 iOS 安装说明仍要求原生签名。 [仓库](https://github.com/ccch1mneyyy/dsh-Go) · [v1.8.1 发布](https://github.com/ccch1mneyyy/dsh-Go/releases/tag/v1.8.1) · [iOS 工程](https://github.com/ccch1mneyyy/dsh-Go/blob/v1.8.1/app/ios/README.md)

| 方面 | DSH Go 的实现 | Lex 0.1.3 的处理 |
| --- | --- | --- |
| Android 本机运行 | Flutter 界面与 Kotlin 运行时控制，在 PRoot Ubuntu 中启动 Node 和 DSH | Android 通过 Termux 在手机运行 Python 与 Lex，后续原生包须验证私有资料目录、引擎升级和后台生命周期 |
| 手机连接主机 | 手机端复用同一客户端，经 SSH 或加密中继访问远程宿主 | PWA 复用 Lex 的任务和核验 API，使用私人 HTTPS 和配对码 |
| iOS 本机引擎 | Swift 管理 NodeMobile 及签名运行时，另有可选的 iSH guest | iPhone 通过 PWA 连接主机。原生独立运行需要 Xcode、签名和设备验证 |
| 模型账号 | 本机引擎通过系统浏览器授权，API Key 可选 | 复用官方 DSH `deepseek-account` 模型路由及官方凭据服务。同时保留兼容 API 与 API Key 路径 |

本次参考使用公开架构及配置文档，Lex 自行实现了手机界面、资料访问与启动封装。下一阶段 Android 原生包可参考 DSH Go 的分层运行时与数据迁移验证，先确认 Python 和 SQLite FTS5 在目标 ABI 下可运行，再验证 APK 的签名升级、后台恢复和私有目录。 [架构](https://github.com/ccch1mneyyy/dsh-Go/blob/v1.8.1/docs/architecture.md) · [账号使用说明](https://github.com/ccch1mneyyy/dsh-Go/blob/v1.8.1/docs/guide/zh/02-models.md)
