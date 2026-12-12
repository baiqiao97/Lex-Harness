"""利用本机嵌入模型验证法律语义索引。"""

import argparse
import json
import tempfile
from pathlib import Path

from lex_harness.application import Application


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    query = "合同当事人没有履行约定应该怎样承担责任"
    with tempfile.TemporaryDirectory(prefix="lex-embedding-") as storage:
        app = Application(storage)
        app.load_public_starter()
        app.configure({"model": {"embedding_endpoint": args.endpoint, "embedding": args.model}})
        semantic = app.semantic()
        indexed = semantic.update()
        followup = semantic.update()
        hits = semantic.search(query, "2026-12-09", 5)
        civil_source = next(item["id"] for item in app.knowledge.list_sources()
                            if item["identifier"] == "中华人民共和国民法典")
        project = app.research.create("本机检索范围验证", query)
        task_options = {"kind": "research", "project_id": project, "question": query,
                        "on_date": "2026-12-09", "source_ids": [civil_source], "retrieval": "hybrid"}
        key = app.tasks.create(task_options)
        task = app.tasks.run(key, 1)
        scoped = task["context"]["evidence"]
        app.research.decide(project, civil_source, "exclude", "范围验证中的排除条件")
        excluded_task = app.tasks.run(app.tasks.create(task_options), 1)
        excluded = excluded_task["context"]["evidence"]
    report = {"model": args.model, "query": query, "indexed": indexed, "new_on_retry": followup,
              "results": [{key: row[key] for key in ("title", "locator", "score")} for row in hits],
              "scoped_hybrid": [{key: row[key] for key in ("title", "locator", "passage_hash")} for row in scoped],
              "scoped_source_id": civil_source, "hits_after_project_exclusion": len(excluded)}
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        args.report.write_text(encoded, encoding="utf-8")
    print(encoded, end="")
    if not hits or hits[0]["locator"] != "第五百七十七条" or followup:
        raise SystemExit(1)
    if not scoped or any(row["source_id"] != civil_source for row in scoped) or excluded:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
