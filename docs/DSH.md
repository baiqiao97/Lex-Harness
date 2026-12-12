# DeepSeek Harness 接入

官方仓库为 `deepseek-ai/deepseek-harness`。审查的提交是 `da0d9842537f4ce472691d53ad9467eaa5a0b0a8`，与官方 npm `0.2.3-alpha.4` 对应。上游许可为 MIT，当前是可能发生不兼容变更的开发预览。随包 npm 锁文件在固定上游版本下覆盖了 MCP 客户端、MCP 服务端、tar、fflate，共四项传递依赖。安装时请使用该锁文件。Lex 使用 Cordis 导出的 `apply(ctx)` 和依赖注入、原生 `ctx.tools.register()` 及配置覆盖。上游 CLI、Tools、Agent Loop、会话持久化和模型管线照常工作。 [官方源码](https://github.com/deepseek-ai/deepseek-harness/tree/da0d9842537f4ce472691d53ad9467eaa5a0b0a8)

## 安装

使用与 DSH npm 清单匹配的 Node.js，实测版本为 24.22.3。将 Lex 安装到可独立运行的 Python 虚拟环境。从 Lex 源码或便携包根目录执行下面命令。Windows 用 PowerShell 的 `$env:名称` 形式设置环境变量，并传入 `.venv\Scripts\python.exe` 的绝对路径。

```sh
npm ci --prefix ./dsh-runtime
python scripts/dsh_patch.py lex-dsh.json --workspace ./law-workspace
export LEX_PYTHON="/absolute/path/to/lex/.venv/bin/python"
export DSH_HOME="/absolute/path/to/your/dsh/profile"
export LEX_HOME="/absolute/path/to/your/lex/data"
export LEX_DSH_LEGAL_ONLY=1
./dsh-runtime/node_modules/.bin/dsh web --patch ./lex-dsh.json --no-open
```

选择某个法学工作区目录启动 DSH 后，DSH 将扫描该项目的 `.agents/skills`。上例中的补丁路径需相对启动目录可解析。也可在该目录运行 DSH headless 并使用同一个补丁。模型连接按 DSH 自身的账户设置使用。 [官方扩展说明](https://github.com/deepseek-ai/deepseek-harness/blob/da0d9842537f4ce472691d53ad9467eaa5a0b0a8/docs/user/develop/basic/tool.md)

## 范围与工具

- `LEX_DSH_SOURCE_IDS` 保存空格分隔的来源 ID。默认列表为空，可通过 `lex-harness sources` 获取所选资料的 ID。DSH 的模型可能读取工具返回内容，只授权你允许该宿主处理的来源。
- 设置一个区别于其他工作区的 `LEX_DSH_TASK_SCOPE` 字符串以启用写入任务能力。使用 12 至 128 个字母、数字、下划线或连字符。访问任务时要求工作区标记与资料范围均匹配。
- `lex_search` 返回资料及版本信息，可验证指定日期、限制返回条数。`lex_check_citation` 只检查用户授权范围内的引文。
- `lex_start_task` 建立可在 Lex 工作台查看的任务。`lex_submit_draft` 提交草稿并触发程序审查。`lex_resume_task` 读回已持久化的任务或续作。
- `LEX_DSH_LEGAL_ONLY=1` 用 Cordis 在代理创建时限制可见工具，同时用调用守卫仅允许上述 Lex 工具执行。DSH 模型连接和本机权限仍由既有宿主设置管理。
- Lex 对最终完成状态的写入由人工复核入口执行。DSH 插件无法确认来源信任、改变审查结果或替用户签审。

## 本次上游审查

上游文档推荐使用绝对插件文件路径通过 `--patch` 插入。真实宿主第一次激活发现当前 Tools 的 JSON Schema 验证器拒绝 `type` 数组，因此可选字段改为单一类型及缺省字段。兼容验证以 npm 宿主的 JSON 事件为证据。
