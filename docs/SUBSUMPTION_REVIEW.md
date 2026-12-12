# Subsumption Review（阶段3B）

## 范围
继承 Token Budget。新增可选语义疑点本地检索及逐要件联合审核报告和第三人复核；默认任务行为不变。不增加任何逻辑模型调用，不改变规则、假设事实、引文、证明义务或审批状态。此阶段完成的是工程工作包，不是独立实证验收。

## 本地语义缺口
新建 formal 模型任务的 JSON 中，已有 `semantic_repair: true` 时可显式设置 `semantic_gap_search: true`。兼容 adaptive_search 与 token_budget。初次语义挑战完成后，按 condition/exception/time/actor/causation/certainty 类别选择最多两次全文检索；对无法锚定的判断，如条件化引擎仍报告未决事实，也可检索举证责任相关线索。检索词仅使用既定任务检索词及固定类别词汇，不使用评审者生成的自由文字或引用。纯逻辑矛盾通常无须额外查找；当前类别路由是启发式，不保证相关性。

- 最多两次本地检索、每次保留最多四条未进入原候选证据集的线索，按ID去重。当前日期、来源范围、替换状态及原文指纹均核对；只保留日期适用的规范，证据类材料必须有明确来源范围。未经核对的法源仍只能当作线索。
- 持久化 `reasoning_search.semantic_repair.gap_status` 和 `gap_report`，保留来源、片段定位及指纹，不保存新片段原文、不发送新线索给模型。检索意图先落盘；语义修正中断后原机制禁止重复执行，不自动继续未完成的检索。
- 导出时检查当前草稿的语义快照及线索快照；来源或授权变化则不展示旧线索。报告是初次评审后的历史线索，即便后续文字修正成功仍须区分。历史任务内部记录不是撤权删除机制。
- 线索不能自动进入规则/事实合同；如需采用，请用已有规则候选、事实候选、联合审核及 `case-revise` 创建后继任务。当前不自动从外网检索、不自动重编译合同，不将搜索相关性当证据方向，也不处理无明确授权的跨案件私人证据。只有明确授权的使用者才能访问本地任务记录。

## 逐要件涵摄报告
`python -m lex_harness --data-dir ./data case-subsume joint-case.json`

输入与 `case-compile` 相同：完整规则候选、事实候选、事实审核、绑定该审核的规则审核、章节和证明义务（可选优先关系审核）。重新运行全部原审核门槛，不信任调用者伪造的已编译合同。报告逐规则展开必要条件 all、备选条件 any、例外 exceptions，显示规范原文锚点、四态事实状态、接受的事实映射（原文锚点、材料类别、方向）、拒绝理由、上游派生规则、待查条件、效果推导和单因素反事实；保留未解决规则材料。报告为本地敏感材料，不能直接上传第三方模型。回传报告 hash 仅绑定字节，非身份签名。

`python -m lex_harness --data-dir ./data case-subsume-review condition-review.json`

输入格式：`{"case": <与上述 joint-case.json 完全相同的对象>, "review": {"report_hash": "报告中的 report_hash", "reviewer": "另一评审者标识", "conditions": {"R1": {"all": {"条件名称": {"verdict": "aligned", "note": "逐要件审核理由"}}, "any": {}, "exceptions": {"例外名称": {"verdict": "uncertain", "note": "事实不足"}}}}}}`。规则和条件必须逐一覆盖，无条件的组为空对象。verdict 可为 aligned、challenged、uncertain。第三评审者标识不能与事实、规则审核者相同，但无法认证真实身份/独立性。aligned 仅表示当前映射未被该评审者质疑，绝非事实已知或实质正确；报告保留原未知条件。不改变任务状态、不自动批准、不自动接受任何新事实。修正需重新联合审核。

## 验证与消融
```
python -m unittest discover -s tests -p test_subsumption.py -v
python -m unittest discover -s tests -q
python -m evaluation.run --output ./adversarial.json
```
16/16 新增；292/292 全量；10/10 原程序对抗。合成案件、替身模型及真实本地 SQLite FTS。一个配对开关测试固定同一草稿/合同/模型响应和相同调用预算，检验开启检索不会改变三次语义调用输入或最终草稿；它只证明隔离，不测法学正确率。CLI 帮助及原始日志见 `docs/evidence/subsumption/`。继承上一阶段预算约束，未使用真实模型或额外付费。当前第三人审核是本地接口，未新增图形界面；尚无实际法学专家评分、实质涵摄自动验证或能力提升证据。

下一步：阶段4 整体工程复查、压力及离线安装、实验复跑入口、交付封装；不再扩大功能范围。真实模型、独立留出题和评审、严格供应商 Token 计量及真实 DSH/移动端构建仍须另行验收。
