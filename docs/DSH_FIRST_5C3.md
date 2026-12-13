# DSH-first 5C.3 — 原生停止边界与有界自动修正

产品目标是完整的独立法学专业 Harness，DSH 仍是唯一 Agent Loop、会话、模型、权限和工具调度主体。本轮不增加工具数量，也不建立第二个 Agent。5C.2 的上下文反馈从建议推进到一项程序控制的续作决策。

## 实现

- `runtime-context.mjs` 在当前 turn 的会话投影中跟踪实际 `lex_submit_draft` 成功结果、最新任务状态、已完成步骤、正常停止事件、用户输入变化和模型尝试失败。只在单一案件的最新明确提交仍处于 unverified 且包含已知可修正审查代码时预约续作。仅创建/恢复任务、仅有待查问题或人工复核状态、未知代码、多个案件、跟踪异常、Lex 工具失败、异常/截断模型输出或新的人工输入均不触发。
- `runtime-policy.mjs` 在 DSH `agent/turn-stopping` 原生事件上检查当前待处理 inbox、预算及投影；如符合条件，使用 `agent.steer()` 提交一个有独立 `lex-review-continuation` 来源的原生消息，要求修正同一草稿或明确披露缺口。不冒充真实用户，不扩大来源授权，不直接调用工具或模型，不自动审批。允许的修正指令仅由固定审查代码及静态文本构造，不复制私人证据、任务 ID 或自由文本。
- 法学模式默认允许每代理每轮最多一次自动修正续作；可用 `--no-auto-repair` 关闭。步骤上限非零时需至少余下三个原生步骤才预约；这不是三个步骤内成功修正的保证。即使关闭步数上限，仍仅预约一次。普通模式不注册专业策略，不接受法学续作参数。已有 `--max-steps`、原生取消和第三方工具规则继续生效。
- 续作触发后由原生 Agent 执行，先前的模型输出仍可能在 UI 可见；最后一次答复不保证法律正确，也不能保证模型确实重新提交草稿。未实现隐藏或撤回已流式发送的草稿，不能称作最终输出强制验证门。

## 固定接口依据

上游固定提交 `da0d9842537f4ce472691d53ad9467eaa5a0b0a8` 的 `packages/core/agent/src/runtime-types.ts`、`packages/core/agent-loop/src/agent.ts`、`packages/llm/llm/src/message.ts`、`packages/llm/llm/src/assistant-stream.ts`、`docs/subsystems/session.md` 以及 `packages/experimental/hooks-codex/src/index.ts`。原生停止事件会重读 steering inbox，消息来源可扩展，持久化流的 finish 原样保留。实际固定发行包仍以 CI 验收为准。

## 验证

5C.2 提交 `4add49f9ff7cda3c5245b4dd0afddb6464324206` 的 GitHub Actions run `48978242998` 已通过全部真实宿主合成模型测试。本轮本地：313/313 Python 回归、16/16 Node 契约测试，新增 1 Python + 5 Node；新版 CI 将比较同一确定性模型在启用/关闭续作时的 8/6 次请求、原生来源、一次实际重提草稿和无重复续作，并保留原有普通模式、预算取消、第三方扩展及 Web 验收。上述 8/6 是测试预期，不是已测结果。固定宿主需要更高 Node 版本，本地 Node 22 未运行真实宿主。真实模型能力、跨轮计划持久化、完整图搜索接入、全局 Token 计量、MCP/Skills/Goal/原生账号及独立安装尚未验收。

下一步：将可验证争点计划与证据缺口投影接入原生执行链；设计真实同模型对照时分离静态策略、动态上下文和自动修正的贡献，记录额外请求成本。避免将有限自动续作误称为完整自动规划或实质法律验证。
