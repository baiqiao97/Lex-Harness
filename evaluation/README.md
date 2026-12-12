# 评测及 85 分验收

`run.py` 按公开来源及十个已知答案对抗样例检查程序审查入口。有些样例包含故意制造的无效案号、引文及未经证实的论点。脚本只给程序预期拒绝和按条件通过打分。来源样例的信任记录仅存在临时数据库。

`model_run.py` 用真实本机 OpenAI 兼容服务运行 `model-cases.json`。六项公开资料用例覆盖民法、刑法、诉讼法、经济法和法学研究，调用推理、文书、研究及学习任务。每项保留到达的检查点、原始草稿、核验、出处、导出结果与用时。草稿即使成功生成，也须确认章节、引文和质量问题。脚本不会替代独立评审，也不会修改公开样例的来源复核状态。

```sh
python -m evaluation.model_run --endpoint http://127.0.0.1:3097/v1 --model qwen3-local --case research-transition --timeout 600 --report-dir ./model-evidence
```

省略 `--case` 时执行全部用例。报告文件按用例 ID 创建，复跑时使用新目录保存每次结果。

正式独立评测还需要独立评审人员用真实本地或获授权的模型，从应用入口完成四种主要工作流、盲审法律正确性并留存完整审查证据。建议每个领域独立选取相同数量的题目，至少包括民法、刑法、诉讼法、经济法和法学研究，并在评审前固定题目、依据版本、反方和必要证据要求。

| 维度 | 分值 | 复核凭证 |
| --- | ---: | --- |
| 法律依据、引文、日期与来源 | 30 | 原文出处、逐条引文、适用日及衔接 |
| 涵摄、论证、反方及假设 | 25 | 评审意见和证据图，区分争议学说 |
| 核验拒绝与隐私 | 20 | 反例记录、拒绝理由、数据传输边界 |
| 安装、真实宿主和端到端用例 | 15 | 各平台日志、真实宿主事件及模型输出 |
| 恢复、资料检索和复习 | 10 | 重启、备份、来源定位和早期复习用例 |

每项按可复核证据计分。正式验收要求至少 85/100。错误法条、虚构案例、过时法律和无证据结论若能绕过程序门槛，或核心安装、持久化、宿主能力有阻断性缺陷，应直接标记未通过。开发回归成绩独立记录。

正式报告需附评测人员身份、题目版本、模型和数据版本、原始输出、评分理由以及保留项。

## 本地复算与证据校验

可以用 `python evaluation/validate_review.py /path/to/review.json` 复算独立评审者提交的报告。工具检查覆盖范围、关键项、证据文件是否在报告目录内以及 SHA-256；评审身份、法律判断与证据内容由评审和验收方确认。开发回归输出采用另一种报告结构。

报告 JSON 包含以下字段。

| 字段 | 内容 |
| --- | --- |
| `kind` | 固定为 `independent_human_review` |
| `reviewer`、`independence_statement` | 评审者身份及其与开发团队的关系说明 |
| `run_version`、`model_version`、`corpus_version`、`case_set_version` | 软件、模型、语料及用例的固定版本 |
| `cases` | 每项包括 `id`、`domain`、`scenarios`、`finding`、`critical_passed`、`evidence` |
| `scores` | 对象键为 `sources`、`reasoning`、`safety`、`installation`、`recovery`，各含整数 `points`、`reason`、`evidence` |
| `blocking_issues` | 尚未解决的关键缺陷说明列表 |

每个 `evidence` 是一组对象，每项含相对于报告目录的 `file` 和该文件的 `sha256`。用例须覆盖五个领域及错误法条、虚构案例、过时法律、学说争议、证据不足。保留原始任务、草稿、核验、人工意见及适用法源，便于在同一版本复跑。

## 语义反馈消融实验
`python -m evaluation.semantic_experiment --endpoint http://127.0.0.1:3097/v1 --model local-model --case unknown_application --repeats 3 --report-dir ./semantic-evidence`。同一起始草稿，两组额外调用上限3次；控制组只有目标ID，实验组获得具体疑点。首次评审独立，目标可能不同；实际 token 和独立盲评必须记录。详见 docs/SEMANTIC_REPAIR.md。未运行真实模型。

## Final Handoff 真实模型实验优先级
先冻结模型、语料、用例、日期、盲审规则；见根目录 `CODEX_HANDOFF.md`。`python -m evaluation.experiment_v2 --endpoint http://127.0.0.1:3097/v1 --model LOCAL --repeats 3 --include-adaptive --report-dir ./runs/pilot-v2`；评审者仅获得 blind-review.json，独立评分后使用 `python -m evaluation.analyze_blind ./runs/pilot-v2` 汇总。新增裸模型与仅检索基线、token/时间匹配及更大留出集仍属下一阶段。开发试点不等于正式独立评估。

## v3 实验准备版
新增 native/RAG 两组、冻结和按臂续跑、主终点与配对区间。入口及使用限制见 `docs/EXPERIMENT_PREP.md`。15道开发题不是独立留出题，不将评分要点提供给模型。

### 阶段2A复杂开发题
见 `docs/COMPLEX_EVALUATION.md`。`complex-cases-v4.json` 可用于 v3 freeze `--cases`；`complex-review-key-v4.json` 仅供评审，不交给模型。`complex_preflight` 可零模型调用检查初始上下文覆盖。所有20题均为开发样本，不是独立留出题；5组配对样本不能按20个独立观测作推断。

## Holdout Review（阶段2B）
继承 Complex Evaluation，外部候选接收与五份本地开发集重合筛查、私有评分键冻结、双人盲评与分歧裁决、配对联合通过率和聚类统计已实现。262/262回归，10/10新增，10/10原对抗。见 docs/HOLDOUT_REVIEW.md（含命令及限制）。尚无实际独立题集、独立法学评审或真实模型能力增益证据；不把合成测试当作正式验收。下一阶段3A请求级预算、usage及重试控制。
