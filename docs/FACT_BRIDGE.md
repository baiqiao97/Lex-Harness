# Fact Bridge（实验分支）

继承 Rule Proposal，增加案件材料到事实命题的候选映射与独立审核。`lex_harness/fact_proposal.py` 实现，现有任务及数据库无需迁移。不是自动事实认定、证据法判断或自由文本语义验证器。

1. 调用者提供完整 rule proposal，以及 1–12 份明确选择的案件原文（每份最多6000字符，总计18000）。材料由调用者标明 `stipulated`（约定/给定事实）、`evidence`（证据材料）、`allegation`（单方陈述）、`background`（背景）。标签本身不是对真实性或证明力的证明。远程发送材料必须显式授权。
2. 从已核对的规则候选提取外部事实命题，排除由规则推导的法律效果。模型只可建议命题与案件原文的支持/反对映射、唯一连续引文、语义说明和未解决项。独立程序计算原文偏移与内容指纹，拒绝虚构引文、未知命题、遗漏、重复及歧义引文。模型不决定事实状态。
3. 外部审核者逐命题选择四态假设，每条映射须接受或附理由拒绝。`true/false` 需要相应方向的已接受 `stipulated` 或 `evidence` 映射，且不存在被接受的反向映射；单方陈述和背景不能单独支持确定性状态。`disputed` 需要已接受双向映射；未满足时可保留 `unknown`。这是保守的实验约束，不是所有法律场景的证明标准。可接受/拒绝的实质判断、角色真实性、完整证据范围、证据能力与证明力仍由外部人员判断。
4. 审核重新构建候选并比对快照，绑定原文、映射、审核和规则版本。规则审核还须绑定本次事实审核哈希，并用最终事实四态、章节、义务计算原有 `review_context_hash`。联合编译产出已有 `formal_contract`，其备注包含联合审核记录指纹。原文与审核说明不进入 model context；保存联合包供本地复核。旧手工 contract 接口仍可用，不构成全局认证、权限控制或防篡改签名。

## CLI 操作

以下使用同一 data-dir：

```sh
python -m lex_harness --data-dir ./lex-data facts-propose fact-input.json > facts.json
python -m lex_harness --data-dir ./lex-data facts-review fact-review.json > reviewed.json
python -m lex_harness --data-dir ./lex-data case-compile case-input.json > compiled.json
```

`fact-input.json` 为对象，键为 `rule_proposal`（完整先前规则候选）、`materials`（数组，元素 `id`, `role`, `text`）、`share_remote`（布尔）。

`fact-review.json` 为对象，键为 `rule_proposal`、`fact_proposal`（完整 facts.json）、`review`。实际复核后设置 `review.proposal_hash`、`review.reviewer`、`review.semantics_checked`、`review.material_roles_checked`，以及 `review.decisions`。后者按命题名称索引，每项形如：

```json
{"state":"unknown","accepted":[],"rejected":{"实际映射ID":"实际拒绝理由"},"note":"实际事实审核说明"}
```

上例仅是数据结构示意，不是完成的审核；所有映射必须处置，不能填虚构 ID。

`case-input.json`：`fact_request` 为完整 fact-review.json；`rule_review` 为对象，键为 `fact_review_hash`（reviewed.json 中的指纹）、`review`（既有规则审核结构，按 `docs/RULE_PROPOSAL.md` 用 reviewed.json 的 `facts` 计算审核上下文指纹）；`obligations`、`sections` 使用实际任务章节及义务。规则审核者独立确认两份候选。`compiled.json` 中的 `formal_contract`、`source_ids`、`on_date` 可用作既有 formal 模式的任务输入；远程任务仍需单独共享许可。保留原始材料和完整联合审核记录，不能仅靠输出哈希推断身份或语义有效性。

## 测试与局限

新增20项自动测试，均使用合成规则与模拟模型，覆盖远程许可、原文偏移、虚构/重复/歧义引用、命题遗漏、单方陈述、缺证、相反方向、冲突、审查快照及编译进入任务。完整回归120/121，原有 Word 提取资源限制失败仍存在；未改动解析限制。真实模型提取正确率、规则与事实的实质语义涵摄、证据能力及证明力、自然语言答案与结构结论的一致性、真实 DSH/Android 尚未复验。暂无独立专家签名或全局持久化审核注册表。
