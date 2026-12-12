# Experiment Prep — 实证研究准备版

继承 Final Handoff，原 226 项发布清单全部逐一校验通过；此次不改 `lex_harness/` 运行内核。以现有离线能力完成 CODEX_HANDOFF.md 第2、3节部分工作，不重新开启无实验依据的功能扩张。

## 新的七臂试点

`evaluation.experiment_v3` 新增 native（无资料、一次自然语言回答）及 rag（与原工作流初始检索相同的可见片段、一次自然语言回答）；两组相同章节指引、问题、日期和提示，只有检索资料有无不同。其余五组仍走原执行器。裸模型组是带基本章节提示的模型，不是完全无提示原始输出。统一盲评文字呈现保留论点、法源、引用、反方、假设和待查事项，不给评审者内部 rank、映射或成本；答案文风可能暴露组别，不能保证完全盲法。无回答按失败记。参考答案只给评审者，不传被测模型。

### 使用

```sh
python -m evaluation.experiment_v3 freeze runs/pilot-v3 --endpoint http://127.0.0.1:3097/v1 --model LOCAL --model-description '实际模型版本/量化/服务端版本' --cases evaluation/development-cases-v3.json --repeats 1
python -m evaluation.experiment_v3 run runs/pilot-v3 --max-arms 7
# 额度允许时使用同一命令继续；已完成实验臂不会重跑。
python -m evaluation.analyze_v3 runs/pilot-v3 --output runs/pilot-v3-summary.json
```

freeze 不调用模型，冻结题目、顺序、映射、模型配置、法源和代码哈希。只连接显式本机 API；模型版本由操作者确认，不能证明后端版本未变。调用中断后 `.started` 无完整结果时停止，不自动重试；须人工检查实际调用和成本并开新运行或妥善处理，不把缺失当零。单次 `--max-arms` 限制实验组数，不是 HTTP/Token/费用硬上限；每题每重复计划逻辑调用上限28次，实际 HTTP 重试及服务端 token 可不同。5题原试点、1重复上限140逻辑调用；15题开发集1重复上限420；建议先以单题小试点验证接口再扩大。尚未实现等token或等时预算。结果中的 usage 缺失保持 null。

每个试验目录仅向独立评审人提供 `blind-review.json`，以及经过独立审核的法源/评分要点；不提供 manifest、private 映射、原始组别文件。评审将 `review.json` 写回相应目录，结构沿用 v2：reviewer、independence_statement、scores（标签对应 points: legal_correctness/issue_coverage/subsumption/uncertainty_calibration, critical_error, rationale）。v3 汇总将法律正确性（40分）作为主终点，总分和关键错误率等为次终点。先对同题重复取均值，再按题配对；bootstrap 区间仅探索性，少量题不支持强推断；有缺失不算完成。可使用 `--case-set-kind external_candidate` 加明确外部题集，不等于已证实独立留出。现有接口仅支持当前单一来源的 reason 题，固定适用日期2026-12-10，跨法源案件和任意日期须另行扩展。

## 开发集与法源预检

新增15道原创合成开发题，民法、刑法、诉讼法、经济法、法学研究各3道。题目与 `development-review-key-v3.json` 分离。后者只根据已有局部快照提出暂定评分点，不是经独立审核的现行法答案。不得用于正式留出评测或当作独立专家盲评。当前七个法源、61个条文片段；不少是未复核镜像摘录。预检真实 SQLite 检索与模型可见摘录，13/15题所有预设条文定位可见；刑事责任年龄题漏刑法第二百三十四条，持续履行题漏法释〔2024〕7号第八条。仅3/15题的可见来源全有库内来源复核记录（记录并不等于独立法学核验）。可见条文定位不表示每个所需句子都可见，亦不表示法律正确。原始结果保留，不调题或事后降低标准。复跑：

```sh
python -m evaluation.preflight_v3 --cases evaluation/development-cases-v3.json --review-key evaluation/development-review-key-v3.json --output runs/preflight.json
```

## 验证与下一步

干净 venv，旧包自带依赖 pypdf 6.21.4 / defusedxml 0.7.1。新增10项测试，完整232/232；旧10项对抗通过。测试包含模拟模型请求与真实本地 SQLite 检索、冻结篡改、暂停/续跑、缺失审查和评分汇总。未调用真实模型，未运行真实对照实验，未重编 APK 或便携版。下一步先单题运行合法免费模型，再冻结独立题集并审查法源、补多来源和真正token预算、进行独立盲评。正式能力增益仍未知。
