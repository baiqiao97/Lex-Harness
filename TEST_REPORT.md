## 当前接续：DSH-first 5C.1

5B 基线 GitHub Actions run 48971202750 已通过固定宿主、310项回归、三组工具清单及 Web 验证。5C.1 原生上下文与步骤准入已实现，312/312 Python、5/5 Node 本地契约测试通过；本版真实宿主 CI 待核验。后续优先深度专业执行链，不能以插件工具数量代替专业 Harness。详见 [5C.1](docs/DSH_FIRST_5C1.md)。历史记录保留如下。

---

## DSH-first 5A
新增9项启动器契约测试，完整304/304通过。测试使用模拟的宿主调用，不是 DSH 真实宿主测试。doctor 实际返回不就绪，未安装 DSH。10/10旧程序对抗回归通过；wheel实际构建，Linux bootstrap离线安装及入口切换、缺宿主明确退出、显式辅助工作台冒烟通过。详细日志 docs/evidence/dsh-first-5a/。

---

# 测试记录

实测日期为 2026-12-09 UTC。环境 Linux x86-64，Python 3.12.14、Node.js 24.22.3，SQLite FTS5 可用。真实云预览、模型和资料均使用临时或公开数据，未使用个人资料和付费 API。

| 测试 | 结果与边界 |
| --- | --- |
| Python 回归 | 16 项。覆盖真实回环 HTTP、中文资料导入、PDF 与 Word 的独立进程、来源准入、旧法日期、任务恢复及后台并发租约、配置、研究缓存、备份、独立练习、复核及作用域。 |
| 浏览器 | Chromium 在 1440、768、390 px 调用基线流程。资料检索与导入、研究项目、任务审查、独立作答及反馈、设置均已实际操作，无页面脚本错误。 |
| DSH 官方宿主 | npm `0.2.3-alpha.4` headless 运行五个 Lex 工具，观察到匹配和拒绝引文、创建任务、提交草稿、读回任务以及拒绝非 Lex 读文件。修复锁树下重复通过。测试模型传输确定性，不作为真实模型质量证据。 |
| 核验对抗回归 | 覆盖民法、刑法、诉讼法、经济法、法学研究。10/10 通过预期，按此回归评分为 100/100。独立交付评分仍未取得。 |
| 真实语义检索 | llama.cpp b13104、本机 BGE small zh v1.5 Q8。公开资料库 54 个片段，重跑新增 0。民法典第 577 条排在违约责任用例的第 1 名。 |
| 真实对话模型 | llama.cpp b13104，Qwen2.5-1.5B-Instruct 与 Qwen3-4B-Instruct-2507，两者均以 Q4_K_M 本机运行。Qwen2.5 完成 3 个检查点后因引文、反方与章节不足保持未核验。Qwen3 在首次 185 秒超时后调至 360 秒，完成 3 个检查点。7 条引文中 1 条匹配、6 条不一致，7 条论点缺少反方，仍为未核验。 |
| 依赖审计 | PyPI 对便携包两个随包依赖版本的发布元数据均未列出漏洞。官方原始 DSH npm 树审计列出 6 个高危及 14 个中危受影响包节点；通过四项传递依赖覆盖后，锁树 npm 审计返回 0 项，真实 headless 宿主回归通过。 |
| Linux 便携与 DSH Web | 从候选 ZIP 解压至含空格的全新路径，离线安装启动并读取中文页面。修复版 DSH Web 实测匿名请求 401、授权请求 200。 |
| 真实 DOI 书目 | 通过产品请求路径向 Crossref 查询 10.1086/466560，返回标题匹配，核对结果可追溯。该记录只证明书目登记。 |
| Windows 与 macOS 真机 | 本环境没有对应系统，未实测。 |
| 正式独立验收 | 缺少独立法律评审签署及完整真实模型工作流覆盖，保持未通过。 |

## 可复核数据

- [程序核验已知答案与实际结果](docs/evidence/audit-regression.json)
- [真实 Qwen2.5 草稿与核验记录](docs/evidence/qwen2.5-workflow.json)
- [真实 Qwen3 草稿与核验记录](docs/evidence/qwen3-workflow.json) · [初次超时记录](docs/evidence/qwen3-timeout.json)
- [真实 BGE 语义检索](docs/evidence/bge-semantic.json)
- [真实 Crossref DOI 书目核对](docs/evidence/crossref-doi.json)
- [官方默认与修复锁树的 npm 审计](docs/evidence/dsh-npm-audit.json)
- [验收规则与重跑方式](evaluation/README.md)

Qwen2.5-1.5B 量化文件 SHA-256 为 `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`。BGE 量化文件 SHA-256 为 `5a88d266870fbd27c6f329df60de80e2d4cf3bbd5e6f080bd5c1b2e5abb12039`。权重和系统运行时未纳入 Lex 便携包。 [llama.cpp b13104](https://github.com/ggml-org/llama.cpp/releases/tag/b13104) · [Qwen 模型](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) · [BGE 量化模型](https://huggingface.co/CompendiumLabs/bge-small-zh-v1.5-gguf)

Qwen3-4B-Instruct-2507 量化文件的 SHA-256 为 `8cdb57cbb880d313736a9bc4e3d3d2485f145b5e19cf33783746e753e82641fc`。 [固定修订的 Qwen3 量化页](https://huggingface.co/lmstudio-community/Qwen3-4B-Instruct-2507-GGUF/tree/4edb920b6f14e3b9284d4502a6485103d72cde05)

## 0.1.1 续验

续验使用相同 Linux 环境。真实模型起草及资料升级在 2026-12-09 UTC 运行，DSH 真实模型日期与排序测试延续至 2026-12-10 UTC。

| 测试 | 结果与边界 |
| --- | --- |
| Linux 回归 | 23 项 Python 回归，包括反方续作、原文编号与篡改、语料修订、反方引用、重复结论及评审报告失效。10/10 项已知答案对抗回归。 |
| Chromium | 1440、768、390 px 流程复验通过，涵盖资料、研究、任务审查、复习与设置。 |
| DSH 与真实本机模型 | Qwen3 通过官方 DSH pi-ai 适配器调用 Lex 原生检索。在 2024-08-01 适用日返回法释〔2024〕7号第一条，宿主本轮正常完成。初期流超时、小模型输出达限、早于施行日无结果以及第六条排序过高均保留记录。 |
| Linux 便携包 | 新目录中的候选包已离线安装，中文页面、会话接口和 SQLite 初始化通过。 |
| Qwen3 同题复跑 | 原文选择、反方生成和程序核验均已实际运行。最终程序对 14/14 条引文给出原文匹配，审查 7 条候选反方时标记其中 5 条重复。未找到的直接法条、缺失章节及待查事项仍使草稿保持未核验。 |
| 本机 BGE 续验 | 新语料索引 61 个片段，重复运行新增 0 条。违约责任查询的首项仍为《民法典》第五百七十七条。 |
| 已安装数据升级 | 从 0.1.0 便携包实装并生成数据库，迁移 v4 至 v5 后，两份校订版取代旧摘录的检索位置，同时保留全部旧证据片段及指纹。 |
| 中国政府网语料 | 核对著作权法第三次修正刊载正文并保存选取条文指纹。修正决定的施行日期保留为待核。 |
| 第三方评审 | 证据篡改与关键项失败的报告校验回归通过。仍待独立评审及真实评分。 |

- [Qwen3 复跑及发布门槛复算](docs/evidence/qwen3-v011-workflow.json)
- [已安装数据库升级](docs/evidence/starter-v011-upgrade.json)
- [本轮开发对抗回归](docs/evidence/audit-regression-v011.json)
- [中国政府网转载正文证据](docs/evidence/copyright-official-excerpts.json)

- [0.1.1 本机 BGE 续验证据](docs/evidence/bge-semantic-v011.json)
- [真实 DSH 与 Qwen3 最终检索](docs/evidence/dsh-v011-real-model-search.json) · [此前流超时](docs/evidence/dsh-v011-model-timeout.json) · [小模型输出达限](docs/evidence/dsh-v011-small-model-limit.json) · [生效前查询](docs/evidence/dsh-v011-search-before-effective.json) · [此前排序偏差](docs/evidence/dsh-v011-related-article-ranking.json)

## 0.1.2 续验

2026-12-10 UTC，Linux x86-64，Python 3.12。真实模型仍用 llama.cpp b13104 和前述权重。测试材料为公开摘录及明确标示的练习题。

| 测试 | 实际结果 |
| --- | --- |
| 自动化回归 | 26 项通过，含同号异法、案号常见格式、旧法明示条件矛盾、项目排除和断点后材料范围。10/10 对抗用例得到预期审查结果。 |
| 真实 DSH 宿主 | 0.2.3-alpha.4 headless 五工具通过。Web 启动，匿名访问 401，授权访问 200。另用真实 Qwen3 通过同一宿主调用 Lex 原生检索，按 2024-08-01 返回有效的法释〔2024〕7号第一条，宿主退出码 0。 |
| Chromium | 1440、768 和 390 px。知识库、导入、项目、任务核验、练习及设置流程通过，未观察到页面脚本错误。 |
| 依赖审计 | 修复版 DSH 生产锁树的 npm 审计返回 0 项已披露漏洞。 |
| 本机 BGE | 索引 61 项，重复运行新增 0 项。违约责任查询首项为民法典第五百七十七条。限定来源的研究任务检出该来源 12 项，项目排除它之后为 0 项。 |
| Linux 便携与升级 | 在带空格的路径解包，离线安装后读取中文首页和会话接口并初始化 SQLite。两版便携包的升级验证保留项目、个人测试笔记和草稿前检索结果，从检查点 1 续至 3，只检索一次。 |
| 原生平台验证流程 | 本地解析工作流 YAML，并核对三平台矩阵与单一构建依赖。Windows 与 macOS 的原生运行尚无证据。 |
| 独立验收 | 正式独立评分尚未取得。 |

| 真实模型用例 | 检查点 | 实际结果 |
| --- | ---: | --- |
| 民法违约，Qwen2.5 | 3 | 只返回待查事项，空草稿被标记未核验。 |
| 刑法故意，Qwen2.5 | 3 | 只返回待查事项，空草稿被标记未核验。 |
| 诉讼举证意见书，Qwen2.5 | 3 | 覆盖 4/5 章，24 条引文未核验。发现法源待复核、论点类型错误及重复反方。 |
| 经济法市场支配，Qwen2.5 | 3 | 覆盖 2/5 章，12 条引文未核验，并出现前提关系缺失。 |
| 著作权学习，Qwen2.5 | 3 | 只返回待查事项，空草稿被标记未核验。 |
| 时间效力研究，首次 Qwen3 | 1 | 检索与项目上下文已保存，起草调用在 360 秒超时。 |
| 时间效力研究，Qwen3 复跑 | 3 | 559.05 秒覆盖 5/5 章，13 条引文匹配，7 个证据索引。在反方直接条号、论点支撑及待查问题上仍有拦截，最终为未核验。 |

Qwen2.5 和首次 Qwen3 使用早期章节指令。复跑调整了提示词，区分已给出的规范、仅供起草的未复核来源和待查事实。来源复核规则和审查门槛均继续生效。

开发复核发现，复跑草稿 C3 把法释〔2024〕7号第三条中施行后履行行为的列举情形扩大成一般规则。C4 同时把第五条的「已有原则性规定」写成「无规定」。新增程序检查识别这两类旧法明示条件的对调，按原草稿指纹复算时标出 C4。列举范围的完整性和解释的正确性仍须人工复核。

- [本轮十项程序对抗结果](docs/evidence/audit-regression-v012.json)
- [本轮 DSH 依赖审计](docs/evidence/dsh-npm-audit-v012.json)
- [本轮 DSH 与真实 Qwen3 检索](docs/evidence/dsh-v012-real-model-search.json)
- [本机 BGE 与来源范围](docs/evidence/bge-semantic-v012.json) · [已安装版本的任务恢复](docs/evidence/starter-v012-upgrade.json)
- [民法输出](docs/evidence/model-v012/civil-contract.json) · [刑法输出](docs/evidence/model-v012/criminal-intent.json) · [诉讼法输出](docs/evidence/model-v012/procedure-evidence.json) · [经济法输出](docs/evidence/model-v012/economic-dominance.json) · [学习输出](docs/evidence/model-v012/study-copyright.json) · [研究首次超时](docs/evidence/model-v012/research-transition-initial-timeout.json)
- [研究复跑输出](docs/evidence/model-v012/research-transition.json) · [同一草稿的程序核验复算](docs/evidence/model-v012/research-transition-audit-replay.json)

## 0.1.3 手机续验

2026-12-10 UTC，Linux x86-64。27 项自动化回归及 10 项程序对抗用例通过，Chromium 多尺寸工作台流程及原生 DSH 五工具回归通过。

| 测试 | 实际结果 |
| --- | --- |
| Android Termux 便携 ZIP | 从独立路径离线安装，使用包内 Android Bash 启动器在 Linux 验证本机页面、会话和 SQLite。仓库中的包指纹为构建预验候选，最终交付包另附校验文件。尚待 Android 真机。 |
| iPhone、Android PWA ZIP | 从独立路径离线安装，在 Chromium 手机视口和私人 HTTPS 跑通配对、撤销和账号配置。浏览器的 PWA 安装条件检查无错误。离线只命中提示页和样式缓存。未测手机真机及 iOS Safari。 |
| 官方 DSH 账号模型路由 | 真实 DSH 0.2.3-alpha.4 组件读取隔离测试资料目录。无授权得到账号登录提示；使用合成授权和模拟推理响应时，官方路由返回模型文本。测试检查请求地址、账号授权请求头与无工具声明。未使用个人账号或产生付费请求。 |

- [PWA 真实浏览器证据](docs/evidence/mobile-v013-pwa.json) · [Android 启动器安装证据](docs/evidence/mobile-v013-android-linux.json)
- [DSH 账号模型路由证据](docs/evidence/mobile-v013-dsh-account.json) · [本轮程序对抗回归](docs/evidence/audit-regression-v013.json)

## 推理预览本地复验

- 新增合成测试 9/9，全部 35/36；原始基线 26/27，同一旧测试 `test_text_word_pdf_and_provenance` 在当前 Python 环境子进程受限时出现 MemoryError。没有修改资源限制来让测试通过。
- 已知答案程序审查对抗测试 10/10（100/100）。不代表真实模型法律正确率。
- 真实模型能力提升、形式化规范、原生 DSH 搜索模式、Android APK 均未验证/完成。
- 日志见 docs/evidence/reasoning-preview；真实模型试点评测入口见 CODEX_HANDOFF.md。

## reasoning-next
- 未修改 reasoning-preview：35/36；本版 62/63，新增 27 项全部通过。共同失败为 Word/PDF 导入子进程内存上限下 pypdf 导入错误；保留限制。日志见 `docs/evidence/reasoning-next/`。
- 10 项对抗结构核验均通过（100/100 是测试权重，不是法学正确率）。
- 端到端合成模型测试：两份各含不同引文错误的候选，经图组合通过结构门槛；两次生成、两次反方挑战，未自动批准。
- `compileall` 与 `node --check lex_harness/web/app.js` 通过。未跑真实浏览器交互、模型、Android 和 DSH 实机测试。
- 形式化示范输出及原始日志保留。正式能力评测仍待执行。

### Rule Proposal
实测日志：docs/evidence/rule-proposal/。新增17/17，完整100/101；唯一错误 test_text_word_pdf_and_provenance，原有资源限制。evaluation.run 10/10。模拟模型与合成规范仅验证程序行为，非真实法律准确性。未测 APK/DSH。

## Fact Bridge 本地续验
新增20/20；完整120/121，失败为 `test_text_word_pdf_and_provenance` 的既有文档解析资源限制。原始输出见 `docs/evidence/fact-bridge/full-tests.log`；旧核验对抗结果见同目录 JSON。合成材料、模拟模型；无真实模型增益或新版 APK 测试。

## Revision Bridge 本地续验
新增21/21；完整141/142；未修改 Fact Bridge 在同一环境120/121。共同错误 `test_text_word_pdf_and_provenance`，不降低解析限制。旧对抗核验10/10；Python编译、JS语法及CLI注册检查通过。日志见 `docs/evidence/revision-bridge/`。无真实模型、专家语义评审、DSH或Android复验。模拟测试只验证程序协议与合成规则下的修订行为。

## Conflict Bridge 本地续验
新增22/22；完整163/164；未修改 Revision Bridge 同环境141/142，均仅 `test_text_word_pdf_and_provenance` 错误。不放宽文档资源限制。原十项对抗核验10/10。编译、JS语法、CLI注册通过。`docs/evidence/conflict-bridge/` 保留日志。合成材料和模拟模型只证明程序行为；没有实际模型增益、独立专家、DSH或APK验证。

## Semantic Repair 回归
- `python -m unittest discover -s tests -p test_semantic_repair.py -v`：19/19。
- `python -m unittest discover -s tests -v`：182/183；唯一失败为 Word 解析资源限制。未修改 Conflict Bridge 同环境163/164，失败项相同。
- `python -m evaluation.run --output docs/evidence/semantic-repair/audit-regression.json`：10/10程序门槛对抗回归，100/100（不是法学能力分数）。
- `python -m compileall -q lex_harness evaluation tests`：通过。
- 消融试验入口 --help、本机端点限制、共享基线/替身端到端测试通过；未取得真实模型 token 或独立评审分数。
- 原始记录 docs/evidence/semantic-repair/。

## Error Learning
- `python -m unittest discover -s tests -p 'test_learning.py' -v`：16/16。
- `python -m unittest discover -s tests -v`：198/199；原版 Semantic Repair：182/183。同一 Word 隔离解析异常，未降低安全限制。
- `python -m evaluation.run --output docs/evidence/error-learning/audit-regression.json`：10/10（100/100 仅程序对抗回归）。
- 日志及 CLI 帮助见 `docs/evidence/error-learning/`。合成测试不证明真实模型能力增益；未验证宿主或 APK。

## Adaptive Dispatch
新测试17/17；全量215/216；同环境未修改基线198/199；失败项均为 `test_text_word_pdf_and_provenance`。程序对抗10/10。原始记录：`docs/evidence/adaptive-dispatch/`。生成测试为模拟模型，不代表真实法学能力。实际 FTS 用例验证检索通路而非真实法律检索质量。

## Final Handoff
原 Adaptive Dispatch 复跑 215/216。修复后原216/216。新增六项测试，干净环境 pypdf==6.21.4、defusedxml==0.7.1 全部222/222；原对抗10/10。原始日志、实验入口帮助及 Linux 安装证据见 `docs/evidence/final-handoff/`。250 组检索、48 并行任务、32 次租约竞争为合成压力测试。真实模型/独立盲评/最新真实 DSH/Android/Windows 未完成，不能由开发回归代替。

## Experiment Prep（2026-12-11）
七臂实验、冻结及续跑、主终点汇总、15题合成开发集及检索预检已实现。232/232回归、10/10对抗。13/15题预设条文全部可见，2题有缺口；仅3/15可见来源全部有复核记录。未运行真实模型，未完成独立留出集、等token预算和原生构建。详见 docs/EXPERIMENT_PREP.md 和 docs/evidence/experiment-prep/。

## Source Quality（阶段1A，2026-12-11）
新增离线检索可见性及RRF候选比较，236/236回归、10/10原对抗；原13/15，候选14/15，片段全文字符覆盖11/15→12/15。候选未进入正式执行器，未更新法源attestation，未真实模型实测。见 docs/SOURCE_QUALITY.md、docs/POST_HANDOFF_PLAN.md 和 docs/evidence/source-quality/。

## Source Quality II
新增7项，完整243/243；10/10旧对抗核验。Python 3.13.5，正式依赖 pypdf 6.21.4、defusedxml 0.7.1 离线干净环境复验。两套检索探针均未调用模型，报告见 docs/evidence/source-quality-v2/。

## Complex Evaluation（阶段2A）
Python 3.13.5，pypdf 6.21.4、defusedxml 0.7.1。`python -m unittest discover -s tests -q`：252/252（新增9项）；`python -m evaluation.run --output ...`：10/10程序对抗。`python -m evaluation.complex_preflight --cases evaluation/complex-cases-v4.json --key evaluation/complex-review-key-v4.json --output ...`：18/20初始必要条文定位且全文可见。证据见 docs/evidence/complex-evaluation/。真实模型0次，非实质法律准确率。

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


## DSH-first 5C.4 本地回归（2026-12-13）

- Python：`python -m unittest discover -s tests -q`，320/320 通过。新增 7 项 `dsh_planning` 测试，覆盖阶段 DAG、自动/人工动作隔离、混合阻碍、未知 issue、证明依赖、完成状态及输入上限。
- Node：`node --test tests/dsh_runtime_policy.test.mjs tests/dsh_runtime_context.test.mjs`，17/17 通过。新增执行图环路/未识别枚举拒绝测试。
- `node --check`：Lex 插件、runtime-context、runtime-policy、合成适配器通过；Python `py_compile` 通过。
- 环境：当前容器 Python 3.13.5、Node 22.16.0，pypdf 5.9.0（锁定依赖 6.21.4 无网络安装条件）；固定 DSH 要求 Node 24，因此本地未运行真实宿主。GitHub Actions 是宿主验收来源。
- 5C.3 run `49080303061` 与 5C.4 run `49085659404`：依赖安装、doctor、Python/Node 回归均通过；真实宿主 smoke 的 trace 显示 baseline 4 次请求包含 3 次 Agent 请求与 1 次 `dsh-session-title-llm` 标题请求，旧断言漏算标题调用。当前适配器已响应标题请求，并分别统计标题与 Agent 请求；修复后完整宿主结果待 CI。
- 合成模型只证明接口与调度契约，不证明真实法学能力提升。
