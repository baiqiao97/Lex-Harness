# Lex Harness reasoning-next（实验分支）

## 目标与边界
保持同一个底层模型，通过程序级搜索、局部组合、来源审查和显式条件推导提高法律推理能力。现有产品及账号接入保留。本包不声称已经实现法律实质正确性自动验证，也未编译 APK。

## 可运行入口
- 旧模式 `linear`；原预览模式 `search`；本版 `graph`。新建明确为 `reason`、`model`、`fulltext` 的任务时可选择。网页任务表单已加入实验模式选项；CLI/HTTP JSON 可设置 `reasoning_mode: graph`。默认仍是线性。浏览器端仅做 JS 语法检查，未进行浏览器端交互测试。
- `python -m lex_harness --data-dir ./your-data formal-check rule-input.json`：独立的本地规则检查命令。输入 `rules`, `facts`, `on_date`, 可选 `sensitivity_limit`（0..32）。从本地知识库逐条校验引文、版本、定位、指纹、来源核对记录、适用时间；不发模型请求。事实输入是显式假设，而非已证实的案情。规则格式参见 `evaluation/formal_demo.py` 和 `docs/evidence/reasoning-next/formal-demo.json`。规则编码必须经人工实质审核才可用于实际案件；不得把模型提出的编码或事实自动标为可信。形式化独立模块暂未接入搜索草稿的语义验证。
- `python -m evaluation.formal_demo`：读取自带法源快照中的法释〔2024〕7号第七条，运行一条狭窄的开发者规则编码与两种反事实；仅为机制示范，不是法律意见或当前效力证明。

## 搜索机制
`issue_graph.py` 在两个候选间取显式前提依赖的章节并集闭包。只尝试依赖闭合的章节集合，重新编号论点与反方引用；拒绝缺失前提、不同显式假设/待查事项和章节论点数量下降。每个组合运行完整原有核验器，只接受结构排序严格改善的候选。排序优先覆盖、再考虑结构门槛和引文错误等。无新增模型请求；第三次模型生成之前最多尝试 12 个组合，终局最多 24 个组合；单次执行最多 36 个组合尝试，模型总调用预留预算仍为 6。若前两轮组合通过结构门槛，省略第三轮。重启可重算本地组合，模型预算不可重复使用。最终仍进入人工复核，隐含语义依赖、矛盾事实、反方跨章节依赖和真实法学质量并未被完全验证。不是完整争点/规范证明搜索图，仅是显式依赖约束下的章节级原型。

## 形式化
四态 true/false/unknown/disputed；合取、析取、显式例外；规则未适用不能证明相反效果；竞争规则冲突保留不确定性。不允许用输入事实覆盖派生结论；环形依赖拒绝并要求独立解决。可在无环依赖图中多级推导；对未知/争议事实尝试单变量真/假反事实，并记录变化。无自动法源优先级、时际规则解释、量化、完整事实证据认定或一般自然语言涵摄。来源匹配不是规则编码正确性的证明。

## 实验协议 v2
```sh
python -m unittest discover -s tests -v
python -m evaluation.run --output audit-replay.json
python -m evaluation.formal_demo
python -m evaluation.experiment_v2 --endpoint http://127.0.0.1:3097/v1 --model YOUR_LOCAL_MODEL --case civil-contract --repeats 2 --report-dir pilot-v2
python -m evaluation.analyze_blind pilot-v2 --output summary.json
```
四组独立运行（linear、best_of_3_linear、search、graph），随机化试验和组顺序，固定材料快照、模型配置及评分量表。记录 HTTP 调用、服务端报告 token、时间；不提供 usage 时为 null，不能冒充等预算。盲审者只收到 blind-review.json，不得看到顺序、各组原始文件及 unblind-private.json。每个试验目录保存 review.json：
```json
{"reviewer":"实际独立评审者","independence_statement":"实际独立性说明","scores":{"P1":{"points":{"legal_correctness":0,"issue_coverage":0,"subsumption":0,"uncertainty_calibration":0},"critical_error":true,"rationale":"实际逐项理由"}}}
```
P1 示例须按全部四个匿名标签填写；缺失候选不可省略，无草稿按失败/零分处理。汇总按题目等权、配对差值、严重错误率、实际报告 token；缺失试验阻止完整验收。五个试点不能支持泛化或统计显著性。正式研究需要留出集、至少两位独立评审者、事先锁定主要指标、等 token/实际计算成本方案、原生模型与通用 DSH 及只加 RAG 控制组、重复实验及适当统计推断。未接入真实模型服务。
