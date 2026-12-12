"""使用真实本机模型运行公开法源工作流，逐项保存可复跑的开发证据。"""

import argparse
import json
import tempfile
import time
from collections import Counter
from pathlib import Path

from lex_harness.application import Application
from lex_harness.model import configuration
from evaluation.case_scope import case_options


def run_case(case, settings, *, reasoning_mode="linear", adaptive_search=False, token_budget=None):
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="lex-live-workflow-") as folder:
        app = Application(folder)
        app.load_public_starter()
        app.configure({"model": settings})
        options, sources = case_options(app, case)
        options.update(reasoning_mode=reasoning_mode)
        if token_budget is not None:
            options["token_budget"] = token_budget
        if adaptive_search:
            options.update(adaptive_search=True, search_call_budget=6)
        if case["kind"] == "research":
            options["project_id"] = app.research.create("真实模型开发验证", case["question"])
        key = app.tasks.create(options)
        finished = app.tasks.run(key)
        draft = finished["draft"] or {}
        audit = finished["audit"] or {}
        research = app.research.detail(options["project_id"]) if "project_id" in options else None
        workflow = {"kind": case["kind"], "on_date": finished["on_date"],
                    "sections": finished["sections"], "step": finished["stage"], "status": finished["state"],
                    "error": finished["error"], "source": {name: sources[0][name] for name in
                    ("identifier", "version", "url", "fingerprint", "attestation", "start", "end")},
                    "sources": [{name: source[name] for name in ("identifier", "version", "url", "fingerprint", "attestation", "start", "end")} for source in sources],
                    "retrieved": [{name: item[name] for name in ("identifier", "locator", "date_state", "passage_hash")}
                                  for item in (finished["context"] or {}).get("evidence", [])],
                    "timeline": [item["event"] for item in finished["log"]],
                    "draft": finished["draft"], "audit": finished["audit"],
                    "reasoning_mode": reasoning_mode, "adaptive_search": adaptive_search,
                    "search_trace": (finished["context"] or {}).get("reasoning_search"),
                    "covered_sections": sorted({item["section"] for item in draft.get("claims", [])}),
                    "citations": dict(Counter(item["status"] for item in audit.get("citations", []))),
                    "issue_counts": dict(Counter(item["code"] for item in audit.get("issues", []))),
                    "export": app.tasks.render(key) if finished["draft"] else None,
                    "research_evidence_count": len(research["evidence"]) if research else None}
        if token_budget is not None:
            workflow["token_accounting"] = finished["token_accounting"]
    return {"case": case, "model": settings["name"], "scope": "真实模型开发验证",
            "seconds": round(time.monotonic() - started, 2), **workflow}


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--endpoint", required=True)
    cli.add_argument("--model", required=True)
    cli.add_argument("--case", action="append", help="可重复；未指定时执行全部")
    cli.add_argument("--timeout", type=int, default=300)
    cli.add_argument("--report-dir", type=Path, required=True)
    args = cli.parse_args()
    settings = configuration({"endpoint": args.endpoint, "name": args.model, "json_schema": True,
                              "timeout_seconds": args.timeout})
    if not settings["local"] or not settings["endpoint"]:
        raise SystemExit("真实模型开发评测只连接当前计算机的回环地址。")
    cases = json.loads(Path(__file__).with_name("model-cases.json").read_text(encoding="utf-8"))
    chosen = set(args.case or (row["id"] for row in cases))
    if chosen - {row["id"] for row in cases}:
        raise SystemExit("包含未知用例。")
    args.report_dir.mkdir(parents=True, exist_ok=True)
    incomplete = []
    for case in cases:
        if case["id"] not in chosen:
            continue
        report = run_case(case, settings)
        path = args.report_dir / (case["id"] + ".json")
        with path.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        print(json.dumps({key: report[key] for key in ("status", "step", "covered_sections", "citations", "issue_counts")},
                         ensure_ascii=False), flush=True)
        if report["step"] != 3 or not report["draft"]:
            incomplete.append(case["id"])
    if incomplete:
        raise SystemExit("有任务未跑完三个检查点 · " + ", ".join(incomplete))


if __name__ == "__main__":
    main()
