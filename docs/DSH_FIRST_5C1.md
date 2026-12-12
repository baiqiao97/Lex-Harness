# DSH-first 5C.1 — 原生法学执行策略

Lex 是独立专业 Harness 发行版，不是一个法律工具插件。上游 DSH 0.2.3-alpha.4 仍然拥有 Agent Loop、工具派发、模型请求、会话日志与取消恢复。此阶段开始改变原生执行链本身，而非增加工具数量。

## 已实现
- 默认法学模式将 `dsh-plugin/runtime-policy.mjs` 与已有工具桥接作为两个内部组件组合到 DSH。原生 `systemPrompt.section` 自动给模型提供法学工作协议：争点与请求、适用法及日期、事实与假设、必要及例外条件、证据核验、反论证与修正。没有自动授权私人资料，也不自动把资料认定为可信指令。
- 原生 `agent/pre-step` 准入在每个代理的每轮运行中按上游一基步骤编号控制。默认上限 24，`--max-steps 1..64` 自定义，`--max-steps 0` 关闭上限但保留法学工作协议。达到上限后若继续请求下一步，调用原生 `agent.cancel`，使用 `keepInbox:true` 与可审计的 `LEX_NATIVE_STEP_BUDGET_EXHAUSTED` 原因。保留其他插件的准入决定，取消后不发出额外一步。此上限不代表 token、金额、模型重试、全局多代理或长期 Goal 总预算；达到上限也不保证模型给出完整答复。
- 通用模式不主动加载本组件、不注入法学提示、不接受法学步骤参数，原生工具与插件仍由上游配置管理。外部配置可以主动修改或关闭策略；本组件不是安全隔离边界。

## 固定接口证据
上游固定提交 `da0d9842537f4ce472691d53ad9467eaa5a0b0a8` 的 `packages/core/system-prompt/README.md`、`packages/core/agent/src/runtime-types.ts` 与 `packages/core/agent-loop/src/agent.ts` 已核对：section 注册、pre-step waterfall、从 1 开始的 step、native cancel 与 returnClaims 路径。未直接改写上游源代码。

## 验证
5B 基线 `46d992bab0e3b0ee2655b5624be2fe887c8d9b09` 的实际 GitHub Actions run 48971202750 成功：固定 DSH/npm 安装、310项回归、三组原生工具清单、独立 Cordis 夹具、五工具守卫及 Web 401/200 均通过（合成模型）。此结果不涵盖后续5C代码。

5C.1 本地：312/312 Python 回归、5/5 Node 策略契约测试通过。新增真实宿主 CI 验收：三组首次模型请求中仅法学模式包含策略标记；强制两步预算的合成模型持续请求原生读取工具，必须仅调用两次模型并记录原生取消原因。本地 Node22 无法执行固定 DSH；须读取本次提交 CI 的实际结论，不以模拟测试代替宿主验收。

下一工作包：法学任务状态和审查结果驱动的自动上下文/续作，统一原生模型执行与既有法学规划、图搜索、形式化和验证逻辑；之后做同模型同资源对照。当前新增的是原生上下文策略与步骤准入，不是已完成自动图搜索、正式实质法律验证或已证明模型能力提升。MCP、Skills、长期 Goal、原生账号和移动端发行仍需独立验收。
