# Revision Bridge（实验分支）

本轮继承 Fact Bridge，新增显式修订链、历史证明快照复查及独立语义挑战接口。目标是支持证据变化后的结论撤回、可追溯的局部争点复查，而非自动判断真实案件。没有数据库迁移；旧任务和旧手工 contract 接口继续兼容。

## 1. 修订链

`lex_harness/revision.py`：调用者先为新的案件材料完成 Fact Bridge 联合审核，再通过下列命令创建后继任务（不会启动模型）：

```sh
python -m lex_harness --data-dir ./lex-data case-revise revision.json
python -m lex_harness --data-dir ./lex-data run NEW_TASK_ID
python -m lex_harness --data-dir ./lex-data proof-current OLD_TASK_ID
```

`revision.json` 必须包含 `parent_id`（已有 formal 任务且程序审查已执行）、`case`（完整 `case-compile` 输入，而非仅有编译后的 contract）、`question`（本轮问题）、`reason`（修订理由）、`share_remote`（显式布尔值）。沿用原项目与推理方法，要求相同完整章节，不沿用旧草稿、旧检索结果、旧审核、旧模型配置或旧远程授权。重新编译规则与事实联合审核，检查新的法源范围，写入新任务及本地修订日志；在写事务内再次核对上游审查指纹及当前法源。修订记录包含事实、规则指纹、义务、适用日期、结构化法律效果及上游快照状态的变化。按同名命题和规则 ID 比较，不能认定名称相同就语义等价。旧任务不被覆盖；未自动标记所有后代为失效。完整联合审核原始材料仍由调用者保存，哈希不构成签名、身份验证或完整的审核注册表。

`proof-current` 在本地按原适用日期及当前项目授权重算形式化效果，区分未审查、匹配历史证明、源失效或证明差异。Markdown 导出在历史证明与当前状态不匹配时附加复查警告；任务状态仍表示历史审核记录，不是现时有效性保证。它不会自动把规则不适用推导为相反法律效果成立；没有自动选择优先法、处理循环规范、同步撤销所有衍生任务，也未全面处理非绑定引文的历史失效展示。

## 2. 语义挑战

`lex_harness/semantic_challenge.py` 提供两个明确的 CLI 入口：

```sh
python -m lex_harness --data-dir ./lex-data proof-review-packet TASK_ID > packet.json
python -m lex_harness --data-dir ./lex-data proof-challenge challenge.json > challenge-result.json
```

`challenge.json` 形如 `{"task_id":"实际任务ID","share_remote":false}`。先核验当前法源、引文、草稿和证明义务，未通过则禁止模型调用。模型设置使用当前配置，允许调用者另行选择评审模型；不保证评审模型一定与生成模型不同。程序生成只读审查包，包括结构化规则、假设事实、推导状态、已核验引文、草稿论点及反方，不包含原始案件材料、整份法源、历史候选、审核私有说明、修订日志或凭据（草稿内容本身可能包含敏感信息，必须由调用者明确授权）。输入最多60000字符，不截断。一次调用；按每个证明义务给出 `possible_conflict`、`uncertain`、`no_issue_found` 之一。每个疑点引用唯一连续的论点原文，并提供类型与理由。程序拒绝虚构或歧义引用、未知或遗漏义务、重复条目、无疑点的矛盾判断等。前后审查包不同则丢弃结果；不能撤回已经发出的远程请求。结果绑定草稿、规则包、当前审查包及审核报告指纹。结果为 `advisory_only`，不会改写任务、自动批准、或算作证明通过。输出 JSON 需调用者本地保存。对反方/假设文字的疑点仍必须指向相关论点原文；尚未实现任意字段的锚定及自动反馈进搜索循环。

## 3. 实测与限制

- 新增 21 项合成/模拟测试全部通过；全量 141/142；同环境未改动 Fact Bridge 120/121。共同错误为 `test_text_word_pdf_and_provenance`（资源限制下的 Word 解析）；没有降低原安全限制。
- 原有十项程序对抗核验全部通过；`compileall` 与 `node --check` 通过。CLI 注册核查通过。
- 例外事实加入后，原来支持的效果退回不确定；原任务保持原状。撤销法源授权会导致复查警告，并阻止新的语义挑战发送。模拟模型只用于协议测试，不能证明真实语义挑战准确率或法学能力提升。
- 没有真实模型请求、真实法律数据语义审核、DSH 实机或 APK 复验。自动规范优先级、可撤销规则语义、独立评审准确率、失效传播、搜索反馈和评测均仍待开发。
- 原始日志：`docs/evidence/revision-bridge/`。
