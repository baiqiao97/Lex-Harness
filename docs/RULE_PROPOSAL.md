# Rule Proposal：法源到候选规则的提取与审核（实验原型）

继承 Proof Bridge。新模块 `lex_harness/rule_proposal.py` 把规则编码前置为独立的、显式授权的提取工作流，不将模型生成的规则自动认定为法律依据。现有任务与数据库不迁移。

## 流程

1. 调用者从本地知识库选择 1–4 个已人工核对且在指定日期有效的法律法规/司法解释片段，显式指定来源范围。每片段最多 2500 字，总共 8000 字，不静默截断。仅选择的原文和日期交给模型；远程模型（包括 DSH 账号模式）必须显式同意共享。
2. 模型一次调用提出候选规则：法律效果及极性、合取、析取、例外、解释说明、逐要件与效果的原文连续引文，以及无法处理的问题。不允许生成事实、批准记录或 proof contract。程序从本地快照补充来源标识，而非相信模型提供的元数据。
3. 原文锚点必须准确且唯一，程序产生 Unicode 字符偏移；未覆盖的选定片段必须有未处理说明。检查重复、循环、结构、预算与来源状态。候选仍是 `candidate_only`。锚点命中不等于语义蕴涵，片段覆盖不等于每项法律内容覆盖。
4. 外部调用者逐规则复核效果、极性、要件、例外、语义及遗漏，明确列出未处理争议、假设事实和义务，提供对应候选哈希、审核上下文哈希和复核说明。程序独立重建候选，与原件完整比较，并重新校验当前来源；有效期间、核对记录或快照发生变化使旧候选不可编译。哈希是内容绑定，不是签名、身份认证或专家资格证明。不得让提取模型调用审核命令。
5. 输出与既有 `formal_contract` 兼容的 JSON，可供 formal 模式使用；保留候选和审核记录的完整原始文件。已有任务创建与最终审核还会检查来源、范围、规则、义务。审核工具是独立的建议入口，并未取消原有调用者手工提供 contract 的路径；不是对所有客户端的全局强制授权系统。

## CLI

先配置本机模型并导入已人工核对的法源，使用 `search` 获取片段 ID。以下命令均使用同一 `--data-dir`（实际路径自行替换）。

```sh
python -m lex_harness --data-dir ./lex-data rules-propose request.json > proposal.json
python -m lex_harness --data-dir ./lex-data rules-review-context review-input.json > hashes.json
python -m lex_harness --data-dir ./lex-data rules-compile compile-input.json > compiled.json
```

`request.json`：

```json
{"selection":{"source_ids":["实际来源ID"],"passage_ids":["实际片段ID"]},"on_date":"2024-07-01","share_remote":false}
```

`review-input.json` 含 `proposal`（完整 proposal.json 对象）、`facts`（外部给定四态假设）、`obligations`（每个规则效果到任务章节的映射）、`sections`（实际任务章节键到名称的映射）。`rules-review-context` 仅生成指纹，不负责审核。审核后在该对象增加 `review` 字段，形成 `compile-input.json`：

```json
{"proposal_hash":"hashes.json中的候选哈希","review_context_hash":"hashes.json中的上下文哈希","reviewer":"实际复核者","rule_notes":{"R1":"逐条复核后的具体判断"},"unresolved_note":"实际遗漏与争议的处理及边界","semantics_checked":true,"coverage_checked":true,"fact_assumptions_checked":true}
```

上例仅说明 review 字段结构，不是已经完成的审核。必须在实际确认后设置 true。若候选有语义错误，应拒绝、修订并重新生成候选和指纹，而不是批准。编译后，将 `compiled.json` 的 `formal_contract`、`source_ids`、`on_date` 加入现有 `create-task` JSON，指定 `reasoning_mode: formal`、`backend: model` 和实际工作流，随后运行 `run`。不向模型自动发送审核备注或未选法源。

## 实际验证与限制

`python -m unittest discover -s tests -p 'test_rule_proposal.py' -v` 17/17；完整测试 100/101（原有 Word 解析资源上限错误），十项既有核验对抗用例全部通过。测试使用合成规范及模拟模型输出，没有真实提取准确率数据。未新建 APK，未做真实 DSH 集成。未建立数据库级规则注册表、身份签名或自动语义审核；没有真实模型服务可用。规则编码目前仍是合取/析取/例外的有限表示，不支持所有真实法律规范；审核者需确认解释、冲突、权威层级、遗漏和不当抽象。自然语言事实抽取与独立涵摄验证仍待开发。
