## 当前接续：DSH-first 5C.4 — 必须先修宿主回归

当前正式开发基线为 GitHub `main` 的 5C.3 + 5C.4 工作包。5C.3 run `49080303061` 与 5C.4 run `49085659404` 均因请求数断言失败。逐请求 trace 证明 baseline 总数 4 包含 1 次 DSH `dsh-session-title-llm` 请求和 3 次 Agent 请求；不是多出 Agent step。5C.4 已增加正确响应标题请求、分开统计 title/Agent 请求，并实现 Python 确定性任务 DAG、formal proof 依赖投影、原生动态上下文和按图约束的单次续作门槛。先跑本提交 CI，检查 baseline/general/legal 三种请求轨迹及标题调用，再完整验收；不能通过放宽为“至少 N 次”掩盖异常。随后继续 Goal 跨轮恢复、真实模型受控实验。产品仍必须是完整 DSH 原生专业 Harness，不是插件集合。见 [docs/DSH_FIRST_5C4.md](docs/DSH_FIRST_5C4.md)。

---

## 当前接续：DSH-first 5C.1

5B 基线 GitHub Actions run 48971202750 已通过固定宿主、310项回归、三组工具清单及 Web 验证。5C.1 原生上下文与步骤准入已实现，312/312 Python、5/5 Node 本地契约测试通过；本版真实宿主 CI 待核验。后续优先深度专业执行链，不能以插件工具数量代替专业 Harness。详见 [5C.1](docs/DSH_FIRST_5C1.md)。历史记录保留如下。

---

## 最高优先级更新：DSH-first 5A
本包是最新接续基线。完整读取 docs/DSH_FIRST_5A.md，先完成5B、5C、5D；之前的四阶段和三轮计划只代表领域内核/评测基础设施，不代表完整 Harness。禁止退回独立工作台加可选插件。使用 DSH 原生执行循环及生态作为主体，真实宿主验证后再推进能力评测、独立发行与 Android/Windows。不要伪造宿主测试，不公开源码，不额外付费。

---

# Lex Harness 长期 Goal：Final Handoff

## 项目目标（不可退回普通法学工作台）
以同一底层大模型在受控计算预算下的实质法学推理能力增益为目标。继承此完整源码和原有功能，不从零重建。三轮本地收尾已完成；进入实证与工程验证阶段，而非继续无限叠加模块。当前发行号仍为 0.1.3，使用本源码包 SHA-256 或 Git commit 区分 Final Handoff 和旧版本。禁止公开源码、额外付费或擅自发送私人资料；不利用不合规抓取或绕过访问控制。

## 1. 当前可复跑事实
见 `docs/FINAL_HANDOFF.md` 和 `docs/evidence/final-handoff/`。干净 Linux x86_64 / Python 3.13，使用用户既有便携包中 pypdf 6.21.4、defusedxml 0.7.1，222/222 单元/集成测试通过，另十项程序对抗回归通过。修复旧版文档隔离解析启动和动态检索前六片段可见性问题；保留 384 MiB/CPU/超时约束及原有模型预算。包含合成并发、租约和检索边界压力测试。Linux 离线 wheel 构建与便携包启动实测见安装报告。未完成真实模型能力增益、完整外部安全审计、最新版真实 DSH 宿主、Windows/Android 真机和 APK 编译。现有公开语料与规则编码均不能自动当成权威、完整现行法。

## 2. 接手第一件事：固定实验协议与环境
- 解压源码，校验发布清单，建立私有本地 Git 基线；按 pyproject 安装依赖，先复跑 `python -m unittest discover -s tests -q` 与 `python -m evaluation.run --output audit.json`。不要覆写历史证据；按新运行目录保留结果。
- 明确可免费使用且获授权的真实模型、服务端版本、量化、解码参数、上下文窗口；只使用本机 API 或经用户授权的合法模式。实验脚本默认只接受回环 HTTP API，不要为了运行实验绕开此边界。若暂不可用，明确阻碍，优先推进独立资料复核、评测准备和构建验证，不伪造结果。
- 把既有五组公开小样本视为开发集，独立收集经允许的法考/考研题、复杂案例、学说争议、法律研究问题，区分训练/开发与留出评测。事先固定法源版本、案情日期、参考答案、多个可接受解释、关键错误和盲评规则；同一个测试题不得同时用于经验学习。

## 3. 优先实测而非扩功能
- `python -m evaluation.experiment_v2 --endpoint http://127.0.0.1:3097/v1 --model LOCAL --repeats 3 --include-adaptive --report-dir ./runs/pilot-v2`。五组 linear、best_of_3_linear、search、graph、adaptive_graph；相同调用上限不等于 token 等量。固定题集与模型；真实报告必须记录服务端使用量、失败、延时、缺失、随机顺序及原始输出。若缺 usage，不能补零。此脚本不含裸模型无检索基线；追加无检索原生模型和仅检索基线（保持问题、答案约束、允许资料等可比较），另做 token/时间预算匹配。不得把合成模型当实验数据。
- `python -m evaluation.proof_experiment --endpoint http://127.0.0.1:3097/v1 --model LOCAL --repeats 3 --report-dir ./runs/proof`；`python -m evaluation.semantic_experiment --endpoint http://127.0.0.1:3097/v1 --model LOCAL --repeats 3 --report-dir ./runs/semantic`。分别检验结构化证明反馈与语义挑战反馈；单独计入外部规则/事实编码的人工成本及错误，不能把外部提供的正确判断算作模型增益。
- 仅将 blind-review.json 提供独立评审者；避免泄漏 mapping、结构审查分、实验臂身份、答案长度提示。评审者逐项给出 rubric、critical_error、理由；用 `python -m evaluation.analyze_blind ./runs/pilot-v2 --output ./runs/pilot-summary.json` 汇总。主终点为实质法律正确性，辅助终点为争点覆盖、涵摄、不确定性、关键错误率、token/时间成本；报告按题配对差异及不确定区间，缺失结果视为未完成。现有聚合仅描述性，扩大留出样本后按事先固定统计协议补充分析。
- 根据实际错误归因再改代码。先检查原文到规则和事实的实质一致性、语义疑点到新证据检索的受审查闭环、真实检索召回、隐含依赖、预算匹配与模型失败。保留人工审核门槛，不许模型改变法源、事实、证明义务或审核标准后自证正确。语义评审仍是建议，不是法律正确性认证。

## 4. 工程交付
- 真实 DSH 固定宿主版本与插件/账号接口测试；保留原有账号和 API 连接方式，不索取或暴露凭据，不伪造认证。测试默认授权范围及任务中止恢复。
- 优先 Android ARM64 独立 APK（不依赖 Termux、外部电脑或持续远端后端；模型调用本身仍需要网络或本机模型）；复用已有移动端源代码和成果，实际安装、签名验证、离线内核与账号接入测试。并完成 Windows 原生便携/安装验证。Linux 已测不能代替真机。此源码不含已验证的新 APK。
- 以真实模型受控对照、独立盲评和原生安装测试作为最终验收。保留原项目的 85 分独立评审门槛与关键缺陷一票否决；开发回归分不等于验收分。
- 更新 STATUS/BLOCKERS/TEST_REPORT/ROADMAP 与 Git 记录。遇到非关键障碍继续其他可执行部分；无工具时如实记载，不将计划标记为完成。禁止为了通过测试降低保护或评分标准。

## Experiment Prep 接续更新（2026-12-11）
若使用 experiment-prep 源码，先阅读 `docs/EXPERIMENT_PREP.md`；七臂实验 v3 已实现裸模型及仅RAG基线、实验冻结、按臂续跑、独立评分汇总。保留旧v2及消融入口。232/232回归、10/10旧对抗通过。15题新开发集预检13/15完整可见，仅3/15可见资料均有库内复核记录；优先独立法源审核、补齐真实召回，不把开发题作独立留出题。先单题实测再扩大，防止消耗额度。未获得真实模型能力增益证据，原生构建仍待完成。新增源码版以 RELEASE_MANIFEST.json 区分；旧 portable 不含 v3。

## Source Quality 接续
按 docs/POST_HANDOFF_PLAN.md 四阶段推进；已完成1A，下一步1B。逐条复核来源、独立样本验证候选排序，保持既有实验冻结及权限保护。见 docs/SOURCE_QUALITY.md。

## Source Quality II 接续（最新）
基线使用此包 RELEASE_MANIFEST.json；阶段1B的局部法源与检索工作包完成，下一阶段2A（多法源及案件日期变化的开发题、评分标准）。详见 docs/SOURCE_QUALITY_V2.md。243/243及10/10正式依赖复验通过；旧实验不得跨代码和语料指纹续跑。RRF仅候选，独立样本评估后再决定。无真实模型增益结论。

## Complex Evaluation（最新）
以本包 RELEASE_MANIFEST.json 为基线。阶段2A完成，阅读 docs/COMPLEX_EVALUATION.md；七臂 v3 支持多法源与逐题日期，20道复杂合成开发题及私有参考键、5组成对案例、18/20完整可见。252/252回归和10/10旧程序对抗核验通过。阶段2B优先独立留出接收、泄漏检测、评分复核和近似题分组统计；不把开发题当独立留出证据、不把参考键传给模型、不跨版本续跑实验。随后按 POST_HANDOFF_PLAN.md 执行，不新增付费。

## Holdout Review（阶段2B）
继承 Complex Evaluation，外部候选接收与五份本地开发集重合筛查、私有评分键冻结、双人盲评与分歧裁决、配对联合通过率和聚类统计已实现。262/262回归，10/10新增，10/10原对抗。见 docs/HOLDOUT_REVIEW.md（含命令及限制）。尚无实际独立题集、独立法学评审或真实模型能力增益证据；不把合成测试当作正式验收。下一阶段3A请求级预算、usage及重试控制。

## Token Budget（阶段3A，2026-12-12）
请求级持久预留、HTTP usage结算、不明确计费及超额时停止、租约隔离；同任务模型执行链可选共用预算，另建两组同预估预算试点。14/14新增、276/276全量、10/10原对抗，实际本机HTTP合成响应验证。UTF-8字节+512不是经过供应商认证的Token硬上界；旧七臂未统一接入，DSH/嵌入/独立提取及跨任务总预算未覆盖。无真实模型及APK实测。见 docs/TOKEN_BUDGET.md；下一步3B语义缺口到证据检索与受审核涵摄验证，再进行阶段4工程整合。

## Subsumption Review（阶段3B，2026-12-12）
可选语义缺口本地检索，最多两次全文检索、每次四条新线索，固定类别词汇、来源授权及快照检查；不向模型发送新线索或改变已审核合同。`case-subsume` 展开逐要件规范与事实证据链，`case-subsume-review` 提供绑定报告的第三人逐要件审核。16/16新增、292/292全量、10/10原对抗；同预算开关合成测试验证输入与草稿隔离，未测真实法学正确率。详见 docs/SUBSUMPTION_REVIEW.md 和 docs/evidence/subsumption/。阶段3工程工作包收束，下一步阶段4整体工程审查与交接；独立专家/真实模型/严格Token/真实DSH与APK仍待验。

## Integration Release（阶段4，2026-12-12）
四阶段工程准备收束。修复已安装 wheel 的实验语料路径与实际内核指纹、同版本离线安装替换。原包301项文件清单一致；295/295全量、3/3新增、10/10程序对抗通过。Linux便携实际安装及七组真实回环HTTP合成实验28次请求、续跑无重复请求；两组同预算试点12次合成请求；复杂开发题预检18/20。详见 `docs/INTEGRATION_RELEASE.md` 与 `docs/evidence/integration-release/`。当前接续以本包为准；真实模型增益、独立留出盲评、供应商严格Token预算、真实DSH和Android/Windows原生验收仍待完成。不将工程回归当能力评分。未产生新增模型费用。


## DSH-first 5B 原生生态验收第一轮
新增原生/通用/法学三组真实宿主验收入口及 CI；310/310 本地回归、两个 JS 语法检查通过。本地固定宿主未就绪，真实验收失败且未执行模型请求。5B 未结项，完整继承和专业执行链仍是强制条件。详见 docs/DSH_FIRST_5B.md。


## DSH-first 5C.2 — 原生动态上下文
基于 5C.1（真实固定宿主 CI 48977473175 通过），在原生会话事件上建立当前轮检索、审查与剩余步骤投影，通过 systemPrompt.context 随请求更新。保留工具生态；不增加模型调用或法律工具，不跨轮自动恢复，不自动判定法律实质正确。312/312 Python、11/11 Node 本地通过，真实新宿主 CI 待验。后续接入确定性规划、独立验证和修正，不另建 Agent。见 docs/DSH_FIRST_5C2.md。


## DSH-first 5C.3 — 原生停止边界与有界自动修正
5C.2 真实 DSH 合成模型 CI run 48978242998 已通过。5C.3 在原生 `agent/turn-stopping` 依据当前轮单一已提交草稿、已知审查缺口、正常停止、用户输入及预算预约一次原生 steering 续作；法学模式默认启用，`--no-auto-repair` 关闭。313/313 Python、16/16 Node 本地回归通过。新版真实宿主验收待 CI；8/6 次模型请求对照是测试预期，非实测。未实现强制最终输出验证、完整争点图调度、跨轮复原或真实能力增益。见 [5C.3](docs/DSH_FIRST_5C3.md)。
