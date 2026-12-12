# DSH-first 5A — 专业发行版架构纠偏

## 不可变更的产品要求
Lex Harness 是基于完整 DSH 原生运行时的独立法学专用 Harness 发行版，不是独立 Python 工作台加一个可选插件。关闭法学增强后应能按同版本 DSH 的实际功能工作；不能以插件注册成功替代该验收。内部利用 Cordis 插件组合不与独立发行版定位冲突。固定基线 DSH 0.2.3-alpha.4，沿用锁定的 npm 依赖和既有 Python 领域内核。上游固定提交与历史真实宿主证据见 DSH.md；当前上游主分支文档 https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/architecture.md 仅供架构参考，不作为固定版本的接口兼容证据。

## 本轮真实变更
- `lex_harness/distribution.py` 是原生发行启动器；`lex-harness` 安装命令、桌面 `start.sh` / `start.cmd`、源码根 `launch.sh` / `launch.cmd` 均指向它。旧内核 `lex-kernel` / `python -m lex_harness` 继续可用；旧 Web 工作台明确作为 `start-workbench` 辅助工具，绝非默认应用。
- 默认法学 web profile，使用锁定安装的 DSH `lib/bin.js`；原生 Agent Loop、模型、会话、工具均不由 Python 模拟。生成附加 Cordis patch，不重写用户原生配置；`--` 后的原生 CLI 参数原样透传，包括追加 patch。通用模式不挂载 Lex，不自动安装 Lex 技能。默认法学模式不全局限制原生工具；严格模式 `--legal-only` 是显式选择，启用后按原插件工具白名单限制，其他工具不可用。
- 独立 DSH home 和默认的通用/法学工作区；两种模式默认共用同一 Lex DSH home 的原生配置和账号，若已有原生配置中手动启用了 Lex 或其他插件，通用模式不会擅自清除用户配置。自定义工作区可能自带法学技能。默认 Lex DSH home 不复用外部 DSH_HOME，可用 `--dsh-home` 指定；可传 `LEX_HOME` 或 `--data`。任务 scope 绑定数据目录与工作区；来源仍仅允许明确指定的 `LEX_DSH_SOURCE_IDS`，默认空，不自动授权任何私人资料。原生其他工具仍由 DSH 自身权限策略控制，不能宣称受到 Lex 的资料白名单全面限制。自定义工作区默认不修改技能，显式 `--seed-skills` 方复制且不覆盖不同内容。
- `doctor` 检查 Node 版本、锁定宿主版本、入口文件存在性。该检查不是宿主完整性或安全认证。`install-runtime` 使用固定 npm 锁安装；无宿主或版本不合格时启动失败，绝不回退到旧工作台。真实 Node/npm 运行依赖仍须准备，不将仅含 Python wheel 的安装包称为完整原生发行版。

## 使用
源码根：先创建 `.venv`，安装 `pip install .`，使用 `.venv/bin/python -m lex_harness.distribution doctor`。便携包先执行 install.sh/install.cmd（仅安装 Python 领域内核），再 `sh start.sh install-runtime` 或 `start.cmd install-runtime`（Node 24.22.3+ 24.x 或 >=26.13.1，匹配的 npm、网络/离线 npm 缓存）。随后运行 `sh start.sh` / `start.cmd`。如在非标准路径安装 wheel，设置 `LEX_DIST_ROOT` 指向含 dsh-runtime、dsh-plugin、skills 的发行根。例：
```
sh start.sh doctor
sh start.sh --mode general --profile headless -- "整理此工作区的文件"
sh start.sh --profile headless --workspace ./case --seed-skills -- --json "分析案件"
sh start.sh -- --patch /absolute/path/to/native-plugin.json --no-open
sh start.sh --legal-only
```
显式工作区应先存在。来源 ID 从 `lex-kernel sources` 或 `python -m lex_harness sources` 查询并由用户授权；请确保辅助内核使用相同 LEX_HOME。新旧命令迁移：之前的 `lex-harness sources/serve/...` 改为 `lex-kernel sources/serve/...`。Python 模块 CLI 保持向后兼容。Android Termux/PWA 仍是旧辅助内核入口，不是完整独立手机版。本轮没有完成 APK。

## 验证与未验收项
新增9项启动器契约测试（mock 进程，不是完整原生宿主）与原295项回归均通过，合计304/304。实际 doctor 报 Node v22.16.0，固定宿主未安装；npm 域名解析失败。真实 DSH 启动、插件生态/原生能力完整性、MCP、Goal、账号登录、所有高级法学能力接合、Windows/Android 安装均未验收。固定锁文件中的宿主和插件源未修改。实际 Python wheel 已构建并在包含空格的全新 Linux 路径离线安装；安装后的两个入口分别报告新发行入口和旧内核版本；默认启动/doctor 在缺宿主时均退出2且不创建旧工作台数据库，显式 start-workbench 冒烟通过。该 bootstrap 包不包含 DSH node_modules，不能称作完整离线原生发行版。

## 后续强制顺序
5B：在真实固定宿主上验证通用模式对照原版 DSH（web/headless、原生文件与终端、会话持久化、工具审批、Skills、第三方原生 Cordis 插件与 MCP、模型适配器、取消/恢复以及上游实际支持的 Goal/子代理能力）。没有上游支持的能力不得假称已继承；不得通过全局白名单使普通工具不可用。对 npm CLI 不支持的插件管理操作，应按官方同版本接口提供合法的完整发行能力并验证。5C：将既有图搜索、形式化证明、语义修正、预算及调度接入原生 Agent 执行链；目前仅五工具桥接，不能宣称已完成。测量原生模型调用与 Lex 专业增强的增益、计量、权限、取消和恢复，不另建隐形第二个 Agent。5D：完整独立发行封装，真实 Windows/Android ARM64 安装，无 Termux 或持续远程后端；普通与专业模式对照、插件生态兼容、离线能力及授权测试。只有真实宿主和交付验收通过才能宣布专业 Harness 完成。实证计划、独立专家盲评和法学增益门槛保留。
