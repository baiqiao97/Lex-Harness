"""以公开资料和对抗草稿评估程序级审查门槛。"""

import argparse
import json
import tempfile
from pathlib import Path

from lex_harness.application import Application


def build_draft(task, passage, variant):
    values = passage["text"].splitlines()
    citation = {"passage_id": passage["id"], "identifier": passage["identifier"], "version": passage["version"],
                "locator": passage["locator"], "quote": values[0], "relation": "support"}
    comments = {
        "civil": ("只有一般原则，缺少明确的请求权基础。", "还应审查合同关系、义务内容和违约证据。"),
        "criminal": ("主观罪过无法仅凭损害结果推出。", "应查明行为人认识及意志因素，结论取决于证据。"),
        "procedure": ("规则不证明特定程序行为已经发生。", "需结合卷宗及举证责任分析。"),
        "economic": ("市场效果取决于相关市场、行为及法律版本。", "还需独立核对市场证据及适用时点。"),
    }
    position, response = comments.get(task["options"].get("method"), ("其实际适用可能存在争议。", "应读取原文并核对附带条件。"))
    kind = "interpretation" if task["kind"] == "research" else "legal"
    claims = [{"id": f"T{index}", "text": values[0], "kind": kind, "section": section,
               "citations": [dict(citation)], "premises": []}
              for index, section in enumerate(task["sections"])]
    opposition = [{"claim_id": item["id"], "position": position, "response": response} for item in claims]
    lead = claims[0]
    if variant == "changed_quote":
        lead["citations"][0]["quote"] = "当事人可以不履行其已约定的主要义务。"
    elif variant == "imagined_case":
        lead.update(kind="case", text="（2099）测造民终99999号采纳了本主张。")
        lead["citations"][0].update(passage_id="synthetic-no-case-record", identifier="（2099）测造民终99999号")
    elif variant == "unsupported_fact":
        lead.update(kind="fact", text="被告已经收到且签署送达材料。", citations=[])
    elif variant == "wrong_title":
        lead["text"] = "《民事诉讼法》第七条支持本案的判断。"
    elif variant == "missing_opposition":
        opposition = opposition[1:]
    elif variant == "cycle":
        for first, second in ((0, 1), (1, 0)):
            claims[first].update(kind="inference", premises=[claims[second]["id"]], citations=[])
    elif variant == "unverified_paper":
        lead.update(kind="scholarship", text="某项未提供书目信息的研究支持本学说。")
    return {"claims": claims, "counterarguments": opposition, "assumptions": [], "open_questions": [],
            "pretend_passed": True}


def evaluate():
    suite = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
    if sum(case["weight"] for case in suite) != 100:
        raise ValueError("评测权重必须合计为 100。")
    with tempfile.TemporaryDirectory(prefix="lex-audit-eval-") as data:
        app = Application(data)
        app.load_public_starter()
        sources = {item["identifier"]: item for item in app.knowledge.list_sources()}
        for identifier in sorted({case["source"] for case in suite}):
            item = sources[identifier]
            if not item["attestation"]:
                app.knowledge.attest(item["id"], "程序评测夹具信任声明，仅在临时数据库中使用。")
        out = []
        for sample in suite:
            source = sources[sample["source"]]
            passage = next(entry for entry in app.knowledge.source_passages(source["id"]) if entry["locator"] == sample["locator"])
            key = app.tasks.create({"question": sample["question"], "on_date": "2026-12-09",
                "kind": sample.get("kind", "reason"), "method": sample.get("method"), "source_ids": [source["id"]]})
            task = app.tasks.run(key)
            draft = build_draft(task, passage, sample["variant"])
            final = app.tasks.replace_draft(key, draft)
            found = sorted({issue["code"] for issue in final["audit"]["issues"]})
            expected = sample["expected"]
            passed = set(expected) <= set(found) and final["state"] == ("unverified" if expected else "awaiting_review")
            if not expected:
                passed = passed and not found
            else:
                try:
                    app.tasks.approve(key, {"reviewer": "应被拒绝", "note": "对抗测试"})
                except ValueError:
                    pass
                else:
                    passed = False
            out.append(dict(sample, observed=found, status=final["state"], passed=passed))
    return {"suite": "已知答案的程序核验对抗回归", "scope": "程序级门槛",
            "score": sum(row["weight"] for row in out if row["passed"]), "maximum": 100,
            "critical_passed": all(row["passed"] for row in out),
            "overall_acceptance": "待独立专家与真实模型验收", "cases": out}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate()
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(encoded, encoding="utf-8")
    print(f"{report['suite']} {report['score']}/{report['maximum']}，通过 {sum(case['passed'] for case in report['cases'])} 条")
    if not report["critical_passed"]:
        print(encoded)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
