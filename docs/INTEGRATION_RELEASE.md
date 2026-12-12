# Integration Release — 阶段4工程整合（2026-12-12）

本次从 Subsumption Review 包接续；原包清单301个文件逐一 SHA-256 校验一致，正式依赖环境基线292/292通过。以当前发布清单及源码包指纹识别版本，兼容版本号仍为0.1.3。

## 实际修复
- 评测运行时路径统一到实际导入的 lex_harness 包，而不是假定评测目录旁有源码。适用于源码与离线 wheel 安装。v3及同预算试验的代码指纹覆盖实际导入的 Python 和 MJS 内核及评测 Python 文件，按相对逻辑路径稳定计算；缺少关键内核或语料时拒绝冻结。旧实验不跨新指纹续跑。SHA-256是本地一致性检查，不是签名或防恶意篡改的信任根。
- Linux/macOS 与 Windows 安装脚本从包内 wheel 强制重装，避免兼容版本号不变时 pip 保留旧内核。Linux 旧0.1.3到新0.1.3的替换已实测；Windows脚本未实测。
- 增加安装后的七臂及同预算实验冒烟程序，使用真实本机 HTTP 和合成响应；不需要真实模型、不提供任何真实法学正确率结论。

## 复跑与结果
源码目录，依赖 pypdf 6.21.4、defusedxml 0.7.1，从继承便携包离线安装：
```
python -m unittest discover -s tests -q
python -m evaluation.run --output ./audit-new.json
python -c "from evaluation.runtime_paths import code_digest;print(code_digest())"
```
新增3项、完整295/295，十项程序对抗10/10。全量包括既有250组检索组合、48项并发独立任务、32次租约竞争及请求预算并发预留；并非大规模负载或外部安全审计。Node语法检查通过，非真实宿主集成。实际 wheel 构建、Linux x86_64 新路径离线安装、首页/会话/数据库启动通过。

安装后实验：在解压目录安装后，用安装目录的 Python 执行 `python -m scripts.installed_experiment_smoke --expected-digest <源码运行时指纹>`。真实回环 HTTP：七组28次合成请求，分段2+5组执行，重复续跑零请求；预算两组共12次请求，模拟用量各300 tokens；20道复杂开发题预检18/20完整，零模型调用。上述用量来自合成服务器，不是真实模型用量。证据见 `docs/evidence/integration-release/`。独立留出和专家评审仍未取得。

## 给 Codex：节约额度的下一步
1. 使用本次发布源码，不再重复基础功能开发；校验清单，复跑回归。既有评测入口与使用说明见 EXPERIMENT_PREP、COMPLEX_EVALUATION、HOLDOUT_REVIEW、TOKEN_BUDGET、SUBSUMPTION_REVIEW。
2. 仅使用合法授权且无新增费用的本地模型服务。先检查单请求结构化输出、真实 usage、max_tokens 语义；用 `evaluation.experiment_v3 freeze` 冻结单题试点，`run --max-arms 1` 逐组推进，记录账目。28是逻辑请求上限而非严格实际token上限。不得将已知合成用例评分当能力验收。旧七臂不共用预算账本；两臂同预估预算试点单独运行。真实调用失败/用量不明时停止，不盲目重试。
3. 独立人员选定留出题并复核法源及答案，走 holdout freeze、双人盲评、第三人裁决。保留缺失、争议、成本及所有负结果。扩大样本以实际结果为依据，避免为开发集硬编码。两处跨法源漏检仍保留；未补齐全部现行法、自动涵摄语义认证、严格供应商Token硬上限、全链路预算与第三方安全审计。
4. 原生交付单独验收：固定 DSH 宿主及官方账号授权；Android ARM64 独立APK（不得要求Termux或持续远程后端）、Windows实际安装与签名/回归。当前Node v22不满足项目固定宿主所需版本，未安装DSH；无Android SDK/Gradle/adb，未生成新版APK。Linux便携包不是安卓包。未经授权不得上传个人资料、公开源码或产生额外费用。

四阶段工程准备范围已经收束；不表示能力提升、独立审核、原生平台或最终产品通过验收。
