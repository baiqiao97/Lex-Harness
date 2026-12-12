"""用官方 DSH 模型适配器和本机模型运行真实 Lex 工具调用。"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from lex_harness.application import Application
from lex_harness.model import configuration


def run(host_install, endpoint, model, timeout):
    backend = configuration({"endpoint": endpoint, "name": model})
    if not backend["local"] or not backend["endpoint"]:
        raise ValueError("宿主验收脚本只连接本机模型。")
    root = Path(__file__).resolve().parents[1]
    binary = host_install.resolve() / "node_modules/@deepseek-ai/dsh/lib/bin.js"
    with tempfile.TemporaryDirectory(prefix="lex-dsh-real-model-") as folder:
        cwd = Path(folder)
        app = Application(cwd / "lex")
        app.load_public_starter()
        source = next(entry for entry in app.knowledge.list_sources() if entry["identifier"] == "法释〔2024〕7号")
        patch = cwd / "lex-live.json"
        patch.write_text(json.dumps([
            {"id": "llm-deepseek", "disabled": True},
            {"id": "llm-pi-ai", "config": {"providers": {"lex-live": {
                "api": "openai-completions", "baseURL": backend["endpoint"], "apiKeyEnv": "LEX_DSH_MODEL_KEY",
                "models": [{"id": model, "contextWindow": 8192, "maxTokens": 512}],
                "retryPolicy": {"mode": "normal", "maxRetries": 0},
            }}}},
            {"id": "agent-default-model", "config": {"provider": "lex-live", "model": model}},
            {"insert": [{"id": "lex-plugin", "name": str(root / "dsh-plugin/plugin.mjs")}]},
        ]), encoding="utf-8")
        env = dict(os.environ, DSH_HOME=str(cwd / "dsh"), DSH_AGENTS_HOME=str(cwd / "agents"),
                   DSH_TELEMETRY_DISABLED="1", LEX_HOME=str(app.store.folder), LEX_PYTHON=sys.executable,
                   LEX_DSH_SOURCE_IDS=source["id"], LEX_DSH_LEGAL_ONLY="1", PYTHONPATH=str(root),
                   LEX_DSH_MODEL_KEY=os.environ.get("LEX_DSH_MODEL_KEY") or "local-smoke")
        env.pop("LEX_DSH_TASK_SCOPE", None)
        applicable_date = "2024-08-01"
        question = (f"适用日期是 {applicable_date}。必须实际调用 lex_search，"
                    f"参数 query 设为「公司法施行后的法律事实」，date 设为 {applicable_date}，limit 设为 1。"
                    "根据工具返回内容用一句中文概括。")
        args = ["node", str(binary), "headless", "--patch", str(patch), "--json", question]
        try:
            proc = subprocess.run(args, cwd=cwd, env=env, capture_output=True, encoding="utf-8", timeout=timeout)
            code, out, err = proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as error:
            code = 124
            out = (error.stdout or b"").decode("utf-8", errors="replace")
            err = (error.stderr or b"").decode("utf-8", errors="replace") + "\n宿主测试等待超时。"
        secret = env["LEX_DSH_MODEL_KEY"]
        events = []
        for line in out.replace(secret, "[已去除凭据]").splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        call_ids = {entry["callId"] for entry in events
                    if entry.get("type") == "tool_call" and entry.get("tool") == "lex_search"
                    and (entry.get("input") or {}).get("date") == applicable_date}
        verified = False
        for entry in events:
            if entry.get("type") != "tool_result" or entry.get("callId") not in call_ids or entry.get("status") != "completed":
                continue
            try:
                items = json.loads(entry["result"])["items"]
            except (KeyError, TypeError, ValueError):
                continue
            if (len(items) == 1 and items[0]["identifier"] == "法释〔2024〕7号"
                    and items[0]["locator"] == "第一条" and items[0]["date_state"] == "effective"):
                verified = True
        return {"model": model, "returncode": code, "tool_search_real_result": verified,
                "events": events, "stderr": err.replace(secret, "[已去除凭据]")}


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("host_install", type=Path)
    cli.add_argument("--endpoint", required=True)
    cli.add_argument("--model", required=True)
    cli.add_argument("--report", required=True, type=Path)
    cli.add_argument("--timeout", type=int, default=480)
    options = cli.parse_args()
    result = run(options.host_install, options.endpoint, options.model, options.timeout)
    options.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("model", "returncode", "tool_search_real_result")}, ensure_ascii=False))
    if result["returncode"] or not result["tool_search_real_result"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
