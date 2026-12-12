# Complex Evaluation — 阶段2A

继承 Source Quality II。目标是让七臂实验可实际运行多法源、可变日期、竞争解释和事实变动的合成开发案例，而不是扩大推理内核。无真实模型调用。

## 改动
- `evaluation/case_scope.py` 是统一的案件日期、法源范围和任务参数入口；原 `source` 单法源格式仍兼容，新增 `sources` 列表（互斥）及 `date`。旧题未指定日期时保留原默认 2026-12-10。七臂 v3 的结构化工作流及 RAG 初始检索使用同一范围和日期；裸模型仅取得同样题干和日期、不取得法源原文。新题题干明确列出限定法源名称，不把名称当作已提供原文。旧v2单法源入口不用于新版复杂题。
- 冻结清单保留每题日期和法源范围，盲审包及汇总校验采用每题参数而非统一日期；保留 `source` 旧报告字段，同时输出完整 `sources` 和检索片段的 identifier，避免同名条文混淆。冻结的旧运行不跨代码指纹续跑。
- `evaluation/complex-cases-v4.json`：20道原创合成开发题，民法、刑法、诉讼法、经济法、法学研究各4道。包含多法源、日期边界、规范竞争、事实不确定、虚假法条解释和未核实裁判。其中5组成对案例用于验证相同规则下事实或时点变化所致结论变化。它们不是独立留出题，近似配对题也不是独立统计观测。
- `evaluation/complex-review-key-v4.json`：另存暂定评分要点、必要条文（法源+定位）、关键错误示例、场景标签、配对标识。绝不将此文件交给被测模型。新题采用已收录局部快照的给定假设，不声称覆盖完整现行法或所有学说。仍需独立人员复核各题答案和评分点。
- `evaluation/complex_preflight.py`：实际创建任务，执行初始检索检查点，使用真实 `_excerpts` 返回的引用映射检查必要片段的定位、全文字符覆盖以及漏检，不调用模型；私有参考键只用于计算指标，不作为任务输入。

## 结果
20道题中18道全部必要条文已进入初始模型可见上下文，且这18道的预设必要条文均完整可见。保留两道跨法源漏检：`complex-venue-contract` 缺民法典第四百六十五条；`complex-cross-border` 缺民事诉讼法第六十七条。未改变排名或减少评分要求来消除漏检。结果为首轮可见性，不是最终推理效果；适用日期是题设指定的规范评估日期，不是通用跨期法律适用裁决。

环境：Linux/Python 3.13.5，原便携包指定依赖 pypdf 6.21.4 / defusedxml 0.7.1。新增9项测试；完整回归252/252；旧10项程序对抗核验通过。见 `docs/evidence/complex-evaluation/`。不消耗真实模型费用、不重新编译 APK。

## 复跑
```sh
python -m unittest discover -s tests -q
python -m evaluation.run --output audit-new.json
python -m evaluation.complex_preflight --cases evaluation/complex-cases-v4.json --key evaluation/complex-review-key-v4.json --output preflight-new.json
python -m evaluation.experiment_v3 freeze --help
```
使用 v3 freeze 的 `--cases` 参数选择复杂题集，在获授权的本地真实模型上先单题试验；参考键文件仅供独立评审。正式留出题不能来自开发集或相近改写。

## 下一阶段 2B
接收独立人员提供的留出题与参考键，设置隔离目录、精确及近似重复检测、冻结和评分复核机制；对成对案例分组，避免把近似题当独立样本。任何泄漏检测均只提供风险信号，不自动证明无泄漏或独立性。没有独立题集时只能验收入口和合成测试，不宣称留出实证已完成。之后按计划进入3A请求级预算计量。
