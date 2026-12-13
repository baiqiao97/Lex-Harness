"""中文命令行和 DSH 插件使用的受限桥接。"""

import argparse
import json
import logging
import os
import re
import ssl
import sys
import tempfile
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path

from .application import Application
from .mobile import MobileAccess
from .model import ModelError
from .server import ApiServer
from .store import default_data
from .tasks import BusyTask
from .validation import day, digest, obj, text, today


VERSION = "0.1.3"


def _read_json(filename):
    stream = sys.stdin if filename == "-" else None
    if stream:
        return json.loads(stream.read(4_000_001))
    with Path(filename).open(encoding="utf-8-sig") as source:
        return json.loads(source.read(4_000_001))


def _output(value):
    if isinstance(value, str):
        print(value)
    else:
        print(json.dumps(value, ensure_ascii=False, indent=2))


def _serve(args):
    if args.preview_host:
        if not re.fullmatch(r"[a-z0-9-]+--\d+--preview\.chatgpt\.site", args.preview_host):
            raise ValueError("仅支持 Cloud 提供的预览主机名。")
        with tempfile.TemporaryDirectory(prefix="lex-preview-") as directory:
            app = Application(directory)
            app.load_public_starter()
            _listen("0.0.0.0", args.port, app, args.preview_host)
    else:
        _listen("127.0.0.1", args.port, Application(args.data_dir))


def _serve_mobile(args):
    address = IPv4Address(args.bind)
    if address.is_unspecified or address.is_multicast or not (address.is_private or address in IPv4Network("100.64.0.0/10")):
        raise ValueError("手机入口须监听一个具体的本机或私网 IPv4 地址。")
    mobile = MobileAccess(args.host)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(args.cert, args.key)
    _listen(args.bind, args.port, Application(args.data_dir), mobile=mobile, tls=tls)


def _listen(address, port, app, preview=None, *, mobile=None, tls=None):
    logging.basicConfig(level=logging.INFO)
    with ApiServer((address, port), app, preview, mobile=mobile) as server:
        if mobile:
            server.socket = tls.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
            print(f"Lex Harness · https://{mobile.authority(server.server_port)}/", flush=True)
            print(f"手机配对码 · {mobile.pairing_code}", flush=True)
        else:
            print(f"Lex Harness · http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def _bridge(app, raw):
    raw = obj(raw, "插件调用")
    allowed = list(dict.fromkeys(os.environ.get("LEX_DSH_SOURCE_IDS", "").split()))
    if len(allowed) > 100 or any(not re.fullmatch(r"[a-f0-9]{64}", source) for source in allowed):
        raise ValueError("LEX_DSH_SOURCE_IDS 须为最多 100 个空格分隔的来源 ID。")
    if raw.get("action") == "search":
        query = text(raw.get("query"), "检索词", 500)
        date = day(raw.get("date") or today().isoformat())
        limit = raw.get("limit", 6)
        if type(limit) is not int or not 1 <= limit <= 6:
            raise ValueError("DSH 检索返回条数须为 1 至 6。")
        hits = app.knowledge.search(query, on_date=date, limit=limit, source_ids=allowed)
        return {"items": [{field: item[field] for field in
                           ("id", "title", "identifier", "version", "locator", "text", "date_state", "url", "category")}
                          for item in hits], "scope": "explicit_source_ids"}
    if raw.get("action") == "verify":
        from .quality import verify
        from .workflows import normalize_draft
        date = day(raw.get("date") or today().isoformat())
        citation = obj(raw.get("citation"), "引用")
        passage = app.knowledge.passage(text(citation.get("passage_id"), "片段 ID", 80))
        if not passage or passage["source_id"] not in allowed:
            return {"status": "unverified", "issues": ["source_missing"]}
        kinds = {"law": "legal", "interpretation": "legal", "case": "case", "paper": "scholarship",
                 "book": "scholarship", "evidence": "fact"}
        kind = kinds.get(passage["category"], "fact")
        draft = normalize_draft({"claims": [{"id": "citation", "text": "引文核对", "kind": kind,
                                    "section": "audit", "citations": [citation]}]},
                                {"audit": "引用"})
        report, _ = verify(app.knowledge, draft, date, {"audit": "引用"})
        item = report["citations"][0]
        return {"status": item["status"], "issues": [issue["code"] for issue in report["issues"]
                if issue["code"] not in {"missing_counterargument", "unsupported_claim"}],
                "date": date, "scope": "citation_only", "passage_hash": item["passage_hash"] or ""}
    if raw.get("action") in {"start_task", "read_task", "draft_task"}:
        scope = os.environ.get("LEX_DSH_TASK_SCOPE", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{12,128}", scope):
            raise ValueError("设置 LEX_DSH_TASK_SCOPE 后才可从 DSH 编辑任务。")
        scope_id = digest(scope)
        if raw["action"] == "start_task":
            key = app.tasks.create({"kind": raw.get("kind", "auto"), "question": raw.get("question"),
                                    "on_date": raw.get("date"), "source_ids": allowed}, dsh_scope=scope_id)
            task = app.tasks.run(key)
        else:
            key = text(raw.get("task_id"), "任务 ID", 80)
            task = app.tasks.get(key)
            if task["options"].get("dsh_scope") != scope_id or task["options"]["source_ids"] != allowed:
                raise LookupError("任务不存在或不属于当前 Lex 工作区。")
            if raw["action"] == "draft_task":
                if task["stage"] < 1:
                    task = app.tasks.run(key, 1)
                task = app.tasks.replace_draft(key, obj(raw.get("draft"), "草稿"))
            elif task["stage"] < 3:
                task = app.tasks.run(key)
        from .dsh_planning import build_execution_plan
        return {"task_id": key, "state": task["state"], "sections": task["sections"],
                "evidence": (task["context"] or {}).get("evidence", []),
                "issues": (task["audit"] or {}).get("issues", [])[:40],
                "plan": build_execution_plan(task)}
    raise ValueError("未知的插件操作。")


def parser():
    cli = argparse.ArgumentParser(prog="lex-harness", description="个人法学工作台")
    cli.add_argument("--version", action="version", version=VERSION)
    cli.add_argument("--data-dir", type=Path, default=default_data(), help="本地资料目录")
    commands = cli.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="启动中文工作台")
    serve.add_argument("--port", type=int, default=3090)
    serve.add_argument("--preview-host", help=argparse.SUPPRESS)
    mobile = commands.add_parser("serve-mobile", help="启动需要配对的私人 HTTPS 手机入口")
    mobile.add_argument("--bind", default="127.0.0.1", help="监听 IPv4 地址")
    mobile.add_argument("--port", type=int, default=3443)
    mobile.add_argument("--host", required=True, help="证书匹配的域名或 IPv4 地址")
    mobile.add_argument("--cert", required=True, type=Path, help="PEM 格式的 TLS 证书链")
    mobile.add_argument("--key", required=True, type=Path, help="PEM 格式的 TLS 私钥")
    commands.add_parser("starter", help="载入可选公开资料")
    commands.add_parser("sources", help="列出来源")
    search = commands.add_parser("search", help="全文检索")
    search.add_argument("query")
    search.add_argument("--date")
    search.add_argument("--historical", action="store_true")
    for name in ("import-bundle", "create-task", "settings-import", "formal-check", "rules-propose", "rules-review-context", "rules-compile", "facts-propose", "facts-review", "case-compile", "case-subsume", "case-subsume-review", "case-revise", "proof-challenge", "priority-review-context", "learning-propose", "learning-approve"):
        commands.add_parser(name).add_argument("file", help="JSON 文件或 -")
    run_task = commands.add_parser("run")
    run_task.add_argument("id")
    run_task.add_argument("--steps", type=int)
    for name in ("task", "export", "proof-current", "proof-review-packet", "learning-revoke"):
        commands.add_parser(name).add_argument("id")
    commands.add_parser("settings-export")
    commands.add_parser("backup").add_argument("file")
    commands.add_parser("dsh-bridge", help=argparse.SUPPRESS)
    return cli


def _formal_check(app, raw):
    from .formal import evaluate_graph, check_source
    raw = obj(raw, "形式化规则输入")
    if not {"rules", "facts", "on_date"} <= set(raw) <= {"rules", "facts", "on_date", "sensitivity_limit", "priorities"}:
        raise ValueError("须明确提供规则、假设事实和适用日期。")
    if "priorities" in raw and not isinstance(raw["priorities"],list):
        raise ValueError("优先关系须为明确列表。")
    return evaluate_graph(raw["rules"], raw["facts"], on_date=raw["on_date"], sensitivity_limit=raw.get("sensitivity_limit", 16),
                     source_check=lambda source, date: check_source(app.knowledge, source, date), priorities=raw.get("priorities"))


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "serve":
            return _serve(args)
        if args.command == "serve-mobile":
            return _serve_mobile(args)
        app = Application(args.data_dir)
        from .rule_proposal import propose, compile_review, review_context
        from .fact_proposal import propose as facts_propose, review_facts, compile_case
        from .subsumption import report as subsumption_report, review as subsumption_review
        from .revision import create_revision, snapshot
        from .semantic_challenge import challenge, packet
        from .conflict import prepare_review
        from .learning import propose as learning_propose, approve as learning_approve, revoke as learning_revoke
        actions = {
            "learning-propose": lambda: learning_propose(app.tasks, _read_json(args.file)),
            "learning-approve": lambda: learning_approve(app.tasks, _read_json(args.file)),
            "learning-revoke": lambda: learning_revoke(app.tasks, args.id),
            "priority-review-context": lambda: prepare_review(app.knowledge, _read_json(args.file)),
            "facts-propose": lambda: facts_propose(app.knowledge, app.settings()["model"], _read_json(args.file)),
            "facts-review": lambda: review_facts(app.knowledge, _read_json(args.file)),
            "proof-challenge": lambda: challenge(app.tasks, app.settings()["model"], _read_json(args.file)),
            "proof-review-packet": lambda: packet(app.tasks, args.id),
            "case-revise": lambda: create_revision(app.tasks, _read_json(args.file)),
            "proof-current": lambda: snapshot(app.tasks, app.tasks.get(args.id)),
            "case-subsume-review": lambda: subsumption_review(app.knowledge, _read_json(args.file)),
            "case-subsume": lambda: subsumption_report(app.knowledge, _read_json(args.file)),
            "case-compile": lambda: compile_case(app.knowledge, _read_json(args.file)),
            "rules-propose": lambda: propose(app.knowledge, app.settings()["model"], _read_json(args.file)),
            "rules-review-context": lambda: review_context(_read_json(args.file)),
            "rules-compile": lambda: compile_review(app.knowledge, _read_json(args.file)),
            "formal-check": lambda: _formal_check(app, _read_json(args.file)),
            "starter": lambda: {"ids": app.load_public_starter()},
            "sources": app.knowledge.list_sources,
            "search": lambda: app.knowledge.search(args.query, on_date=args.date, historical=args.historical),
            "import-bundle": lambda: {"id": app.knowledge.import_bundle(_read_json(args.file))},
            "create-task": lambda: {"id": app.tasks.create(_read_json(args.file))},
            "run": lambda: app.tasks.run(args.id, args.steps),
            "task": lambda: app.tasks.get(args.id),
            "export": lambda: app.tasks.render(args.id),
            "settings-import": lambda: app.configure(_read_json(args.file)),
            "settings-export": app.settings,
            "backup": lambda: str(app.store.backup(args.file)),
            "dsh-bridge": lambda: _bridge(app, _read_json("-")),
        }
        _output(actions[args.command]())
    except (ValueError, ModelError, BusyTask, LookupError, OSError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(2) from None
