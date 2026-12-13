# Lex Harness — DSH-first 研发候选

**产品目标：基于完整 DeepSeek Harness 的独立法学专业发行版，不是可选法律插件或单纯工作台。** DSH 原生运行时是主程序；Python 是专业推理和资料内核。5B、5C.1、5C.2 的固定真实宿主合成模型 CI 已通过；5C.3/5C.4 的 CI 暴露了未计入的 DSH 会话标题请求；已区分标题请求与 Agent 请求并修正合成适配器。5C.4 实现程序生成的争点/证明依赖执行 DAG，修复后的真实宿主验收仍待 CI。见 [DSH-first 5C.4](docs/DSH_FIRST_5C4.md)。

## 启动

先阅读 [DSH-first 5A](docs/DSH_FIRST_5A.md)。桌面便携候选需要 Python 3.11+，以及匹配的 Node/npm 和固定 DSH 依赖。执行 install.cmd / sh install.sh 安装 Python 内核，然后 start.cmd install-runtime / sh start.sh install-runtime 安装固定原生宿主；start.cmd / sh start.sh 默认启动 DSH 法学模式。源码根使用 launch.sh / launch.cmd（先在根目录建 .venv 并安装项目）。`doctor` 检查准备情况。5B 已在 Linux CI 实装 DSH；本版新策略和各平台发行仍须独立验收。默认法学模式允许有界自动修正，可用 `--no-auto-repair` 关闭；它不是最终输出审核门。

`lex-harness` 指向原生发行启动器，`lex-kernel` 或 `python -m lex_harness` 保留旧内核 CLI；`start-workbench` 是辅助工作台而非主程序。旧手机入口仍为辅助功能，不是独立 Android APK。以下旧文档中的启动命令如有冲突，以 DSH-first 5A 为准。

## 使用与验证

- [中文安装、便携和模型设置](docs/安装.md)
- [Android、iPhone 便携入口与官方 DeepSeek API](docs/手机安装.md)
- [资料、任务、研究、学习和文书](docs/使用.md)
- [维护、备份、测试与安全边界](docs/维护.md)
- [原生 DSH 接入与审查记录](docs/DSH.md)
- [实测记录](TEST_REPORT.md) · [验收状态](STATUS.md) · [阻碍](BLOCKERS.md)

## 实验性搜索式推理内核

本源码为 0.1.3 的推理增强预览分支。`reasoning_mode=search` 可通过任务 JSON 启用，保留线性默认模式。见 [CODEX_HANDOFF.md](CODEX_HANDOFF.md)，其中含运行、真实模型评测、限制和接续要求。

### 推理增强实验分支 reasoning-next
使用 `graph` 模式开展依赖闭合的章节组合搜索；独立 `formal-check` 进行四态形式化与反事实检验；使用 v2 真实模型对照实验与盲审汇总。详细限制、运行命令及示例见 [REASONING_NEXT](docs/REASONING_NEXT.md)，继续开发见 [CODEX_HANDOFF](CODEX_HANDOFF.md)。

实验性推理研发：见 [Revision Bridge](docs/REVISION_BRIDGE.md)，包含后继任务修订、历史证明复查及独立语义挑战 CLI。结果不是实质法律核验或能力提升证明。

### Conflict Bridge 实验扩展
详见 [显式竞争规范与优先关系](docs/CONFLICT_BRIDGE.md)。此版本只执行外部复核的直接优先关系，不自动判断规范位阶或适用法，也未完成真实模型能力测量。接续开发见 `CODEX_HANDOFF.md`。

### Semantic Repair 实验分支
`formal` 模式可显式开启 `semantic_repair: true`。在现有程序核验后，执行至多三次额外模型调用的建议性语义挑战与局部修正；保留人工审批门槛。参见 [设计与限制](docs/SEMANTIC_REPAIR.md)。

### Error Learning 实验分支
显式选择历史任务并重新核验后，可通过本地 CLI 审批及撤回预防策略。仅复用固定的结构错误预防提示，不自动修改法律规则，不增加模型调用上限。详见 [ERROR_LEARNING](docs/ERROR_LEARNING.md)。

### Adaptive Dispatch 实验分支
`search`、`graph`、`formal` 模式可显式启用 `adaptive_search: true`，`search_call_budget` 可选 2、4、6（默认6），语义修正另计最多3次。针对程序核验缺口选择本地检索、保留绑定证据并记录预算，详见 [ADAPTIVE_DISPATCH](docs/ADAPTIVE_DISPATCH.md)。

### Final Handoff（当前）
本地三轮收尾已完成；从 [CODEX_HANDOFF](CODEX_HANDOFF.md) 开始接手，以真实模型受控实验决定后续优化。见 [最终审查与验证](docs/FINAL_HANDOFF.md)。旧解析失败已经修复（资源限制未放宽）。实验功能仍需显式启用，正式能力验收未完成。

### Integration Release（最新接续基线）
四阶段实证准备工作包已完成。见 [工程整合、复跑及下一步](docs/INTEGRATION_RELEASE.md)；真实模型实验及原生软件验收尚未完成。便携包请使用 Python 3.11+ 的安装脚本，安装完成后从解压目录使用其虚拟环境运行 `python -m evaluation.experiment_v3 --help`。


## DSH-first 5C.2 — 原生动态上下文
基于 5C.1（真实固定宿主 CI 48977473175 通过），在原生会话事件上建立当前轮检索、审查与剩余步骤投影，通过 systemPrompt.context 随请求更新。保留工具生态；不增加模型调用或法律工具，不跨轮自动恢复，不自动判定法律实质正确。312/312 Python、11/11 Node 本地通过，真实新宿主 CI 待验。后续接入确定性规划、独立验证和修正，不另建 Agent。见 docs/DSH_FIRST_5C2.md。
