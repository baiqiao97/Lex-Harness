# Source Quality — 阶段1A

基线 Experiment Prep 发布清单239项逐一核验相符。此次不改变运行内核、原法源库、历史题集、答案或 attestation；新增离线审计工具及候选检索策略，不改变已有七组实验默认配置。原15道开发题并非留出题，不能用其结果证明模型性能。

## 实际检索诊断

`evaluation.retrieval_quality` 在真实 SQLite 库上比较同一显式法源和日期的三种检索：原显式查询、案件问题（前500字符）、二者的 reciprocal rank fusion（RRF，k=60，稳定去重）。每种检索最多12条候选，最终通过真实 `_excerpts` 序列化保留最多6条、每条最多8个摘录。融合策略读取查询和案件，不读取答案键；答案键只用于比较。候选策略未进入正式任务执行器。结果详见 `docs/evidence/source-quality/retrieval-comparison.json`。

|策略|全部必要定位可见|全部必要片段字符覆盖为1|可见摘录字符总数（含重叠）|
|---|---:|---:|---:|
|原策略|13/15|11/15|11643|
|只用问题|12/15|10/15|13267|
|RRF候选|14/15|12/15|12180|

字符覆盖是对局部库内片段去空白后、逐个摘录首次匹配区间的保守覆盖率，不等同于法条完整性、法律语义召回或 token 消耗。融合恢复年龄题的刑法第二百三十四条；持续履行题仍漏法释〔2024〕7号第八条。第一百八十八条和法释〔2024〕7号第一条即使定位可见，也分别仅覆盖库内片段90.14%和89.11%。下一轮优先检查篇幅、短条文时间效力和真实跨法源检索，不针对开发集答案进行硬编码。

```sh
python -m evaluation.retrieval_quality --cases evaluation/development-cases-v3.json --review-key evaluation/development-review-key-v3.json --output runs/retrieval-comparison.json
python -m unittest discover -s tests -q
python -m evaluation.run --output runs/audit.json
```

## 法源核查登记（2026-12-11，公开页面候选定位）

以下是本次实际公开网页搜索发现的候选核查入口，非逐条全文复核或现行有效性证明；不自动替换原镜像或授予 attestation。日期冲突以正式公布文本而非网页索引元数据为核对对象。保存原快照、版本、出处及指纹，待逐条对照后建立独立新版本或明确修订记录。

|现有法源|候选官方页面及待办|
|---|---|
|民法典|生态环境部转载全国人大网全文：https://www.mee.gov.cn/home/ztbd/2022/sthjpf/fgbzjd/202405/t20240513_1073122.shtml ；待逐条核对12片段及后续版本。|
|合同法|历史镜像6片段；本次未取得正式历史全文候选，待核原公布文本及废止日期；民法典正式文本可供复核废止规定，不能用来替代旧合同法原文。|
|民事诉讼法|最高人民法院国际商事法庭转载国家法律法规数据库2023修正文本：https://cicc.court.gov.cn/html/1/218/62/83/443.html ；商务部法规网版本登记：https://policy.mofcom.gov.cn/claw/clawContent.shtml?id=98636 ；待逐条核对8片段及后续修订。|
|刑法|国家税务总局政策法规库含修正案十二的汇编候选：https://fgk.chinatax.gov.cn/zcfgk/c100009/c5212248/content.html ；待逐条核对10片段及以后修订。|
|反垄断法|国家税务总局政策法规库：https://fgk.chinatax.gov.cn/zcfgk/c100009/c5211771/content.html ；发现市场监管库索引https://sjfg.samr.gov.cn/law/pageInfo/law_search_new.law_details?label=1&lawId=02e6c96b7a4af88a1737de674fe87eeb 所显示日期与正式主席令转载https://www.sdcourt.gov.cn/jningweisfy/385991/385992/8592187/index.html 不一致。主席令所示施行日2022-08-01与库内一致；不按索引改成2022-07-31。待逐条复核10片段。|
|法释〔2024〕7号|既有官方来源重新打开：https://www.court.gov.cn/fabu/xiangqing/436481.html ，确认页面公布解释并注明2024-07-01施行；本轮不重复声称八条逐字核验。|
|著作权法|国家版权局2020修正全文候选：https://www.ncac.gov.cn/xxfb/flfg/flfg_532/202103/t20210309_50530.html ；主席令：https://www.ncac.gov.cn/xxfb/ywxx/202011/t20201112_47359.html 明确2021-06-01施行，原库start为空。登记候选修订，待核7片段和版本后再按现有 revise_period/attest 机制处理，不静默改原数据。|

## 结果

新增4项测试全部通过，完整236/236（Python 3.13原依赖环境），原10项对抗核验全通过。真实模型调用0次，不重编 APK。正式运行策略未变。下一轮：完成1B；优先逐条法源核查/时效、短条文及引用链完整性、在独立开发样本上比较候选策略；无独立验证不直接默认启用融合策略。
