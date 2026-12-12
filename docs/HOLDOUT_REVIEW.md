# 阶段2B：独立留出候选接收及盲评复核

## 范围和验收
继承 Complex Evaluation；不修改法学推理内核。实现候选接收、已知题库重合预检、双人独立评分、分歧裁决、配对案例统计。未取得实际外部题集、独立评审、真实模型实验，不能将工程验收当作能力增益。所有测试使用合成材料；现有35道原创开发题不升级为留出题。

## 1. 接收外部候选
外部人员在独立目录维护三个 JSON 文件。`cases.json` 为 v3 case list（参照 evaluation/complex-cases-v4.json，仅题目、日期、法源、方法、检索词等字段）；在题干中明确规范适用日期及限定法源名称，使各实验臂获得相同的问题限制。`private-key.json` 为对象 `{"scope":"来源与评分范围说明","cases":[...]}`，每个条目含 id、required（[法源名称,条文定位]列表）、points（评分要点字符串列表）、critical_errors（关键错误字符串列表），可选 pair（两题共用标识）及 pair_criterion（每题必须满足的不同条件判断）。现阶段仅支持现有冻结语料的条文定位，其他法源先完成导入与版本核对。`attestation.json` 含 submitter、independence_statement、origin_statement、no_training_use_statement 四个非空字符串，说明身份、独立性、来源和未用于调优的承诺。程序无法鉴别真实性。

```
python -m evaluation.holdout intake --cases external/cases.json --key external/private-key.json --attestation external/attestation.json --output intake.json
python -m evaluation.holdout freeze runs/external --cases external/cases.json --key external/private-key.json --attestation external/attestation.json --endpoint http://127.0.0.1:3097/v1 --model LOCAL --model-description '实际版本、量化与配置' --repeats 1
python -m evaluation.experiment_v3 run runs/external --max-arms 1
```
接收程序检查五份现有开发集；NFKC、去空白标点、字符三元组 Jaccard >= 0.72 标记为近似重合。外部批次的近似重合仅允许显式登记的成对题；完全重复一律阻止。长度至少16个归一化字符的评分要点若逐字出现在题目或检索词中则阻止。阈值是开发者选择的启发式，不具备经过标定的检测率；同义改写、外部材料、模型预训练污染无法排除。误报应独立复核、修改候选并重新冻结，不可静默绕过。报告不包含私有评分要点。manifest 记录候选集、法源、已知开发集、私有答案指纹和自述声明，不存私有评分文字；评分键必须存放于模型任务目录之外，不提供给模型，也不进入经验学习。指纹校验不是密码学身份认证或访问控制。公开题干中的内容仍需人工排查泄漏。

## 2. 评分
每个 trial 文件夹生成 blind-review.json。向两个相互独立、看不到模型臂映射和彼此评分的评审者分别提供该文件和对应私有评分键。不得发送 unblind-private.json、运行日志或其他组身份信息。文风仍可能泄漏组别。两份评分分别保存 review-a.json、review-b.json。格式沿用 v3：reviewer、independence_statement、scores（盲标签映射到 points、critical_error、rationale；配对题另加 pair_pass 布尔值）。新增顶层 packet_sha256（blind-review.json 文件字节SHA256）及 private_key_sha256（冻结 manifest 中 external_intake.private_key_sha256，规范 JSON 哈希）。评审身份和法学判断由验收方核实。

若同一候选的分项分数、严重错误标记或 pair_pass 存在差异，第三名评审者必须给出明确裁决：adjudication.json 含 reviewer、independence_statement、packet_sha256、private_key_sha256、review_sha256（按 A、B 顺序的两个文件字节 SHA256）、scores（恰好覆盖所有发生分歧的候选，字段同上）。不选最高分、不自动平均。无答案必须为零分、关键错误且配对不通过。缺少裁决或评分时结果标记未完成。评分材料由人工分发；本模块没有独立身份认证、签名、远程审批或物理隔离。

```
python -m evaluation.holdout analyze runs/external --key external/private-key.json --output external-summary.json
```
分析入口重新检查冻结记录、评分键、盲材料与原始输出对应关系。单独统计双方评分分歧数量及严重错误分歧。配对题只有同一重复中两道题都达到各自事先声明的 pair_criterion 且无关键错误，才记为联合通过。各重复平均、再按完整配对平均。另将每组近似题视作一个聚类，计算等聚类权重差异和描述性 bootstrap 区间；仅有一个完整聚类则不给区间。原按题均分仍保留，外部分析不输出假设题独立的区间；缺失数据不作验收。小样本、评审自述、非等token等限制依旧。冻结之后不可跨代码版本续跑。

## 3. 证据和下一步
干净 Python 3.13.5 环境，pypdf 6.21.4、defusedxml 0.7.1（来自既有便携包），262/262 回归，新增10/10，另10/10原程序对抗。证据见 docs/evidence/holdout-review。没有调用真实模型，没有重编 APK。下一阶段3A：请求级预算计量、缺失 usage、重试处理。原计划保持不变。
