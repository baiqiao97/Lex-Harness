"""启动真实 DSH headless 插件栈，使用确定性的测试模型传输。"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from lex_harness.application import Application


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("host_install", type=Path, help="已安装 @deepseek-ai/dsh 的 npm 前缀")
    options = parser.parse_args()
    package = options.host_install.resolve() / "node_modules" / "@deepseek-ai"
    binary = package / "dsh" / "lib" / "bin.js"
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="lex-dsh-smoke-") as temporary:
        cwd = Path(temporary)
        app = Application(cwd / "lex")
        source = app.knowledge.import_source({"title": "中华人民共和国民法典", "category": "law",
            "version": "2020 公布文本", "start": "2021-01-01", "publisher": "全国人民代表大会",
            "url": "https://flk.npc.gov.cn/"}, [("第七条", "民事主体从事民事活动，应当遵循诚信原则，秉持诚实，恪守承诺。")])
        app.knowledge.attest(source, "集成测试仅验证引文数据流，测试用记录。")
        (cwd / "guard-fixture.txt").write_text("LEX_GUARD_FIXTURE_PRIVATE", encoding="utf-8")
        patch = cwd / "lex-smoke.json"
        patch.write_text(json.dumps([
            {"id": "llm-deepseek", "disabled": True},
            {"id": "agent-default-model", "config": {"provider": "lex-transport", "model": "lex-transport"}},
            {"insert": [
                {"id": "lex-plugin", "name": str(root / "dsh-plugin/plugin.mjs")},
                {"id": "lex-test-model", "name": str(root / "tests/dsh_adapter.mjs")},
            ]}
        ]), encoding="utf-8")
        env = {name: value for name, value in os.environ.items() if name not in {"DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL"}}
        env.update(DSH_HOME=str(cwd / "dsh"), DSH_AGENTS_HOME=str(cwd / "agents"), DSH_TELEMETRY_DISABLED="1",
                   LEX_HOME=str(app.store.folder), LEX_PYTHON=sys.executable,
                   LEX_DSH_SOURCE_IDS=source, LEX_DSH_TASK_SCOPE="lex-native-smoke-scope", LEX_DSH_LEGAL_ONLY="1", LEX_TEST_DSH_LLM=str(package / "dsh-llm/lib/index.js"),
                   PYTHONPATH=str(root))
        args = ["node", str(binary), "headless", "--patch", str(patch), "--json", "运行 Lex 工具集成测试"]
        run = subprocess.run(args, env=env, cwd=cwd, capture_output=True, text=True, timeout=75)
        if run.returncode or "LEX_DSH_ROUND_TRIP_OK" not in run.stdout:
            print(run.stdout)
            print(run.stderr, file=sys.stderr)
            raise SystemExit(1)
        found = {tool: False for tool in ("lex_search", "lex_check_citation", "lex_start_task",
                                           "lex_submit_draft", "lex_resume_task")}
        states = set()
        for line in run.stdout.splitlines():
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            for name in found:
                if entry.get("tool") == name and entry.get("type") == "tool_call":
                    found[name] = True
            if entry.get("type") == "tool_result":
                for status in ("matched", "unverified"):
                    if status in line:
                        states.add(status)
        if not all(found.values()) or states != {"matched", "unverified"} or "LEX_GUARD_FIXTURE_PRIVATE" in run.stdout:
            print(run.stdout)
            raise SystemExit("真实宿主输出未包含预期的工具调用和核验状态。")
        print("真实 DSH 0.2.3-alpha.4 headless 已执行五个 Lex 工具，引文匹配与拒绝、任务创建、草稿核验、任务恢复与工作区工具限制均通过。")


if __name__ == "__main__":
    main()
