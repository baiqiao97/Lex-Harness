"""以真实本机模型对公开法源运行任务，记录草稿与核验状态。"""

import argparse
import json
import tempfile
from pathlib import Path

from lex_harness.application import Application


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--timeout", type=int, default=185)
    parser.add_argument("--json-schema", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="lex-real-model-") as folder:
        app = Application(folder)
        app.load_public_starter()
        official = [entry for entry in app.knowledge.list_sources() if entry["category"] == "interpretation"]
        app.configure({"model": {"endpoint": args.endpoint, "name": args.model, "json_schema": args.json_schema, "timeout_seconds": args.timeout}})
        key = app.tasks.create({
            "question": "根据提供的司法解释，分析2024年7月1日之后发生的公司法法律事实如何选择规范，区分已知材料和假设。",
            "query": "公司法施行后的法律事实", "kind": "reason", "method": "interpretation",
            "on_date": "2024-08-01", "backend": "model", "source_ids": [official[0]["id"]],
        })
        task = app.tasks.run(key)
        result = {"endpoint": args.endpoint, "model": args.model, "state": task["state"], "step": task["stage"],
                  "error": task["error"], "sources": [item["url"] for item in task["context"]["evidence"]],
                  "draft": task["draft"], "audit": task["audit"]}
        if args.report:
            args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({key: result[key] for key in ("model", "state", "step", "error")}, ensure_ascii=False))
        if task["stage"] != 3 or not task["draft"]:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
