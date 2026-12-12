# DSH-first 5B：原生生态兼容验收（第一轮）

产品目标仍是独立的专业 Harness。不是将更多 Lex 工具注册到 DSH 就算完成。新增 `scripts/dsh_ecosystem_smoke.py` 使用固定真实宿主启动三个独立临时环境：直接上游 headless、Lex 通用模式、Lex 法学模式。三组使用同一确定性测试模型与独立 Cordis 工具；原生文件读取、独立扩展调用必须成功，法学组额外完成授权来源检索。验收要求原生工具集合在通用模式完全一致，法学模式恰好增加五个 Lex 工具，不允许丢失或重复注册工具。测试模型不使用真实 API，隔离用户配置及凭据。失败结果和部分运行不得标为通过。

执行：安装固定 Node/npm 及 Python 依赖后，`python -m lex_harness.distribution install-runtime`，`python -m lex_harness.distribution doctor`，`python scripts/dsh_ecosystem_smoke.py --report native-ecosystem.json`。新增 GitHub Actions 工作流 `.github/workflows/native-ecosystem.yml` 供标准公开仓库运行器验证固定真实宿主；包含原有五工具限制和 Web 认证测试。此工作流须实际运行成功才能认定验收通过，不使用账号密钥。仅授权公开源码，不授权公开私人运行记录；历史原始证据保留在资料库，公共仓库只保留必需的公开法源测试夹具和本轮脱敏结果。

本轮实际运行 310 项 Python 回归（新增 6 项），全部通过；两个 JS 夹具通过 Node 语法检查。当前本地 Node v22.16.0，不满足锁定宿主要求，真实宿主运行报告为 failed / real_host=false。未验证原生终端、Skills、MCP、会话持久化、模型账号、审批、取消/恢复、Goal 或子智能体。第三方扩展这里只是独立合成 Cordis 夹具，不是第三方生态的完整测试。原生宿主的接口假设及重复 --patch 的真实行为仍待运行验证。5B 未结项；5C 专业执行链接入、5D 独立发行与真实模型能力评测尚未完成。
