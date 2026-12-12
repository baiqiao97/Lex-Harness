import base64
import io
import json
import os
import tempfile
import threading
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from zipfile import ZipFile

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from evaluation.validate_review import DOMAINS, SCENARIOS, WEIGHTS, validate
from lex_harness.application import Application
from lex_harness.bibliography import check_publication
from lex_harness.cli import _bridge
from lex_harness.model import Model, ModelError, configuration
from lex_harness.server import ApiServer
from lex_harness.tasks import BusyTask


CIVIL = "民事主体从事民事活动，应当遵循诚信原则，秉持诚实，恪守承诺。"


def packet(passage, **changes):
    return dict({"passage_id": passage["id"], "version": passage["version"], "locator": passage["locator"],
                 "identifier": passage["identifier"], "quote": passage["text"], "relation": "support"}, **changes)


class LexTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.app = Application(self.directory.name)

    def law(self, start="2021-01-01", end=None, version="源记录", attest=True, locator="第七条"):
        key = self.app.knowledge.import_source(
            {"title": "中华人民共和国民法典", "category": "law", "version": version,
             "publisher": "全国人民代表大会", "url": "https://example.org/test-fixture",
             "start": start, "end": end}, [(locator, CIVIL)])
        if attest:
            self.app.knowledge.attest(key, "自动化测试夹具中的审核记录")
        return self.app.knowledge.source_passages(key)[0]

    def draft(self, passage, task, **citation_override):
        claims = []
        for index, section in enumerate(task["sections"]):
            claims.append({"id": f"C{index}", "text": "《民法典》第七条的诚信原则", "kind": "legal",
                           "section": section, "citations": [packet(passage, **citation_override)], "premises": []})
        return {"claims": claims, "counterarguments": [{"claim_id": row["id"],
                "position": "仍需查明当事人之间的合同及交易过程。", "response": "这项法条只能提供一般规则。",
                "citations": []} for row in claims], "assumptions": [], "open_questions": []}

    def task(self, **options):
        key = self.app.tasks.create(dict({"question": "民法典的诚信原则如何适用", "on_date": "2024-08-01"}, **options))
        return self.app.tasks.run(key)

    def test_public_source_seed_idempotent(self):
        ids = self.app.load_public_starter()
        self.assertGreaterEqual(len(ids), 6)
        self.assertEqual(ids, self.app.load_public_starter())
        self.assertGreaterEqual(len(self.app.knowledge.list_sources()), 6)
        hits = self.app.knowledge.search("诚信原则")
        self.assertEqual(hits[0]["locator"], "第七条")
        self.assertIsNone(hits[0]["attestation"])

    def test_starter_correction_preserves_legacy_citations_and_excludes_old_search(self):
        old = self.law()
        task = self.task()
        draft = self.draft(old, task)
        corrected = self.law(version="旧资料校订版", attest=False)
        old_source = self.app.knowledge.source(old["source_id"])
        correction = {"fingerprint": old_source["fingerprint"]}
        correction["source_id"] = old_source["id"]
        self.assertTrue(self.app.knowledge.starter_needs_correction(correction))
        self.app.knowledge.record_starter_correction(correction, corrected["source_id"])
        self.assertFalse(self.app.knowledge.starter_needs_correction(correction))
        self.assertEqual(self.app.knowledge.passage(old["id"])["replacement_id"], corrected["source_id"])
        self.assertEqual([result["id"] for result in self.app.knowledge.search("诚信原则")], [corrected["id"]])
        with self.assertRaises(ValueError):
            self.app.knowledge.attest(old["source_id"], "应禁用旧来源")
        self.app.knowledge.attest(corrected["source_id"], "测试中的修订版已核对")
        result = self.app.tasks.replace_draft(task["id"], draft)
        self.assertEqual(result["state"], "unverified")
        self.assertIn("source_corrected", {entry["code"] for entry in result["audit"]["issues"]})

    def test_external_review_checker_rejects_critical_failures_and_changed_evidence(self):
        root = Path(self.directory.name)
        payload = b"synthetic evidence for validator regression"
        evidence_file = root / "fixture.txt"
        evidence_file.write_bytes(payload)
        evidence = [{"file": "fixture.txt", "sha256": sha256(payload).hexdigest()}]
        report = {field: "synthetic test fixture" for field in
                  ("reviewer", "independence_statement", "run_version", "model_version", "corpus_version", "case_set_version")}
        report.update(kind="independent_human_review", blocking_issues=[],
                      cases=[{"id": f"case-{index}", "domain": domain, "finding": "test fixture", "scenarios": [scenario],
                              "critical_passed": True, "evidence": evidence}
                             for index, (domain, scenario) in enumerate(zip(sorted(DOMAINS), sorted(SCENARIOS), strict=True))],
                      scores={key: {"points": maximum, "reason": "validator regression", "evidence": evidence}
                              for key, maximum in WEIGHTS.items()})
        self.assertTrue(validate(report, root)["meets_reported_threshold"])
        report["cases"][0]["critical_passed"] = False
        self.assertFalse(validate(report, root)["meets_reported_threshold"])
        evidence_file.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            validate(report, root)

    def test_fulltext_ranks_the_exact_legal_rule_before_related_articles(self):
        self.app.load_public_starter()
        source = next(row for row in self.app.knowledge.list_sources() if row["identifier"] == "法释〔2024〕7号")
        hits = self.app.knowledge.search("公司法施行后的法律事实", on_date="2024-08-01",
                                         source_ids=[source["id"]], limit=1)
        self.assertEqual([row["locator"] for row in hits], ["第一条"])

    def test_search_versions_on_boundaries(self):
        past = self.law("1999-10-01", "2021-01-01", "旧")
        current = self.law(version="新")
        both = self.app.knowledge.search("诚信原则", on_date="2021-01-01", historical=True)
        self.assertEqual({item["id"]: item["date_state"] for item in both},
                         {past["id"]: "historical", current["id"]: "effective"})
        hits = self.app.knowledge.search("诚信原则", on_date="2021-01-01")
        self.assertEqual([item["id"] for item in hits], [current["id"]])
        with self.assertRaises(ValueError):
            self.law("2020-01-01", None, "重叠")

    def test_text_word_pdf_and_provenance(self):
        meta = {"title": "民诉学习资料", "category": "book"}
        md = "## 学习\n诚信原则用于课堂讨论。\n\n讨论起诉条件。\n".encode()
        md_id = self.app.knowledge.import_file("example.md", md, meta)
        self.assertEqual(md_id, self.app.knowledge.import_file("example.md", md, meta))
        with self.assertRaises(ValueError):
            self.app.knowledge.import_file("example.md", b"changed", meta)
        word = io.BytesIO()
        with ZipFile(word, "w") as archive:
            archive.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                             '<w:body><w:p><w:r><w:t>请求权基础笔记</w:t></w:r></w:p></w:body></w:document>')
        docx = self.app.knowledge.import_file("notes.docx", word.getvalue(), {"title": "Word 资料", "category": "note"})
        self.assertEqual(self.app.knowledge.source_passages(docx)[0]["text"], "请求权基础笔记")
        pdf = io.BytesIO()
        writer = PdfWriter()
        page = writer.add_blank_page(width=200, height=100)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        contents = DecodedStreamObject()
        contents.set_data(b"BT /F1 12 Tf 8 50 Td (Legal PDF example) Tj ET")
        page[NameObject("/Contents")] = writer._add_object(contents)
        writer.write(pdf)
        pdf_id = self.app.knowledge.import_file("sample.pdf", pdf.getvalue(), {"title": "PDF 资料", "category": "note"})
        self.assertEqual(self.app.knowledge.source_passages(pdf_id)[0]["locator"], "第 1 页")
        self.assertEqual(self.app.knowledge.search("Legal PDF")[0]["text"], "Legal PDF example")

    def test_source_review_policy(self):
        unknown = self.law(attest=False)
        task = self.task()
        audit = self.app.tasks.replace_draft(task["id"], self.draft(unknown, task))["audit"]
        self.assertIn("source_unattested", [issue["code"] for issue in audit["issues"]])
        fake = self.draft(unknown, task, passage_id="false")
        fake["status"], fake["reviewed"] = "complete", True
        result = self.app.tasks.replace_draft(task["id"], fake)
        self.assertEqual(result["state"], "unverified")
        with self.assertRaises(ValueError):
            self.app.tasks.approve(task["id"], {"reviewer": "测试", "note": "测试"})

    def test_task_audit_approval_and_exports(self):
        passage = self.law()
        task = self.task(kind="document")
        valid = self.app.tasks.replace_draft(task["id"], self.draft(passage, task))
        self.assertEqual(valid["state"], "awaiting_review")
        review = {"reviewer": "本地用户", "note": "本测试模拟逐项复核",
                  "claims": {claim["id"]: "人工复核意见" for claim in valid["draft"]["claims"]},
                  "counterarguments_checked": True, "assumptions_checked": True}
        with self.assertRaises(ValueError):
            self.app.tasks.approve(task["id"], review)
        review["draft_hash"] = valid["audit"]["draft_hash"]
        approved = self.app.tasks.approve(task["id"], review)
        self.assertEqual(approved["state"], "complete")
        self.assertIn("人工复核记录", self.app.tasks.render(task["id"]))
        with self.assertRaises(ValueError):
            self.app.tasks.replace_draft(task["id"], self.draft(passage, task))

    def test_opposing_text_requires_verifiable_case_citations_before_review(self):
        passage = self.law()
        task = self.task()
        draft = self.draft(passage, task)
        draft["counterarguments"][0]["position"] += "参照（２０９９）测０１民终 ９９９９９ 号。"
        result = self.app.tasks.replace_draft(task["id"], draft)
        self.assertEqual(result["state"], "unverified")
        self.assertIn("counter_case_identifier_unverified", {item["code"] for item in result["audit"]["issues"]})

    def test_inline_article_numbers_and_unquoted_titles_need_same_source(self):
        passage = self.law(locator="第五百七十七条之一")
        task = self.task()
        draft = self.draft(passage, task)
        for claim in draft["claims"]:
            claim["text"] = "核对《民法典》第５７７条之1的适用范围。"
        draft["counterarguments"][0]["position"] = "民法典第577条之一的适用条件仍有争论。"
        state = self.app.tasks.replace_draft(task["id"], draft)["state"]
        self.assertEqual(state, "awaiting_review")

        draft["claims"][0]["text"] = "根据刑事诉讼法第577条之一核对。"
        draft["counterarguments"][0]["position"] = "根据刑法第577条之一提出异议。"
        result = self.app.tasks.replace_draft(task["id"], draft)
        self.assertEqual(result["state"], "unverified")
        self.assertEqual({item["code"] for item in result["audit"]["issues"]},
                         {"named_article_unverified", "counter_named_article_unverified"})

        draft["claims"][0]["text"] = "根据《某机构关于适用《中华人民共和国民法典》的虚构规定》第577条之一核对。"
        result = self.app.tasks.replace_draft(task["id"], draft)
        self.assertIn("named_article_unverified", {item["code"] for item in result["audit"]["issues"]})

    def test_rephrased_conclusion_is_not_counted_as_opposition(self):
        passage = self.law()
        task = self.task()
        draft = self.draft(passage, task)
        draft["claims"][0]["text"] = "本案适用诚信原则。"
        draft["counterarguments"][0]["position"] = "本案应当适用诚信原则"
        result = self.app.tasks.replace_draft(task["id"], draft)
        self.assertEqual(result["state"], "unverified")
        codes = {item["code"] for item in result["audit"]["issues"]}
        self.assertIn("counterargument_repetition", codes)
        self.assertIn("missing_counterargument", codes)

    def test_matching_quote_cannot_reverse_explicit_prior_law_condition(self):
        self.app.load_public_starter()
        source = next(row for row in self.app.knowledge.list_sources() if row["identifier"] == "法释〔2024〕7号")
        task = self.task(kind="research", source_ids=[source["id"]])
        passages = {row["locator"]: row for row in self.app.knowledge.source_passages(source["id"])}
        for locator, inverted in (("第五条", "旧法无规定"), ("第四条", "旧法已有原则性规定")):
            passage = passages[locator]
            quote = passage["text"].splitlines()[0]
            draft = self.draft(passage, task, quote=quote)
            for claim in draft["claims"]:
                claim.update(kind="interpretation", text="仍需查明当时法律的适用条件。")
            baseline = self.app.tasks.replace_draft(task["id"], draft)
            self.assertEqual(baseline["state"], "awaiting_review")
            draft["claims"][0]["text"] = f"{inverted}时，以所列情形讨论新法是否适用。"
            audit = self.app.tasks.replace_draft(task["id"], draft)["audit"]
            self.assertEqual({issue["code"] for issue in audit["issues"]}, {"prior_law_condition_mismatch"})
            self.assertTrue(all(item["status"] == "matched" for item in audit["citations"]))

    def test_expired_lease_retains_checkpoint(self):
        self.law()
        key = self.app.tasks.create({"question": "诚信原则"})
        self.app.tasks.run(key, 1)
        with self.app.store.session(write=True) as conn:
            conn.execute("UPDATE tasks SET state='running',lease='old',lease_until=9999999999 WHERE id=?", (key,))
        app = Application(self.directory.name)
        with self.assertRaises(BusyTask):
            app.tasks.run(key)
        with app.store.session(write=True) as conn:
            conn.execute("UPDATE tasks SET lease_until=0 WHERE id=?", (key,))
        self.assertEqual(app.tasks.get(key)["state"], "interrupted")
        resumed = app.tasks.run(key)
        self.assertEqual([event["event"] for event in resumed["log"]].count("retrieve"), 1)
        self.assertEqual(resumed["stage"], 3)

    def test_model_failure_after_checkpoint_and_recovery(self):
        self.app.configure({"model": {"endpoint": "http://127.0.0.1:7654/v1", "name": "test"}})
        key = self.app.tasks.create({"question": "诚信原则", "backend": "model"})
        with patch.object(Model, "compose", side_effect=ModelError("测试超时")):
            failed = self.app.tasks.run(key)
        self.assertEqual((failed["state"], failed["stage"]), ("error", 1))
        with patch.object(Model, "compose", return_value={"claims": []}):
            complete = self.app.tasks.run(key)
        self.assertEqual((complete["state"], complete["stage"]), ("unverified", 3))
        self.assertEqual([event["event"] for event in complete["log"]].count("retrieve"), 1)

    def test_model_excerpt_ids_preserve_exact_source_and_reject_altered_quotes(self):
        passage = self.law()
        model = Model({"endpoint": "http://127.0.0.1:7654/v1", "name": "test", "json_schema": True})
        context = {"question": "诚信原则", "sections": {"issues": "争点"},
                   "evidence": [dict(passage, date_state="effective")]}
        content = {"chapters": {"issues": [{"citations": [
            {"excerpt_ref": "E1-1", "relation": "support"},
            {"excerpt_ref": "E1-1", "relation": "support", "quote": "模型改写的错误原文。"},
            {"excerpt_ref": "E1-99", "relation": "support"},
            {"excerpt_ref": "E1-1", "relation": "support", "version": "伪造版本"},
        ]}]}}
        response = {"choices": [{"message": {"content": json.dumps(content)}}]}
        with patch.object(model, "_request", return_value=response) as called:
            claim = model.compose(context)["claims"][0]
        self.assertEqual(claim["section"], "issues")
        grounded = claim["citations"]
        self.assertEqual(grounded[0]["passage_id"], passage["id"])
        self.assertEqual(grounded[0]["quote"], CIVIL)
        self.assertEqual(grounded[1]["passage_id"], "unknown:E1-1")
        self.assertEqual(grounded[1]["quote"], "模型改写的错误原文。")
        self.assertEqual(grounded[2]["passage_id"], "unknown:E1-99")
        self.assertEqual(grounded[3]["passage_id"], "unknown:E1-1")
        payload = called.call_args.args[1]
        self.assertEqual(json.loads(payload["messages"][1]["content"])["evidence"][0]["excerpts"], {"E1-1": CIVIL})
        self.assertNotIn("quote", payload["response_format"]["json_schema"]["schema"]["properties"]["chapters"]
                         ["properties"]["issues"]["items"]["properties"]["citations"]["items"]["properties"])

    def test_model_challenge_resume_uses_saved_draft_and_runs_independent_gate(self):
        passage = self.law()
        self.app.configure({"model": {"endpoint": "http://127.0.0.1:7654/v1", "name": "test"}})
        key = self.app.tasks.create({"question": "诚信原则", "backend": "model"})
        draft = self.draft(passage, self.app.tasks.get(key))
        opposition = [draft["counterarguments"][0]]
        draft["counterarguments"] = []
        with patch.object(Model, "compose", return_value=draft) as compose:
            self.app.tasks.run(key, 2)
        compose.assert_called_once()
        with patch.object(Model, "challenge", side_effect=ModelError("反方生成超时")):
            failed = self.app.tasks.run(key)
        self.assertEqual((failed["state"], failed["stage"]), ("error", 2))
        self.assertEqual(len(failed["draft"]["claims"]), len(draft["claims"]))
        self.assertIsNone(failed["audit"])
        app = Application(self.directory.name)
        with patch.object(Model, "compose") as compose, patch.object(Model, "challenge", return_value=opposition) as counter:
            result = app.tasks.run(key)
        compose.assert_not_called()
        counter.assert_called_once()
        self.assertEqual(result["stage"], 3)
        self.assertEqual(result["state"], "unverified")
        missing = {issue["claim_id"] for issue in result["audit"]["issues"] if issue["code"] == "missing_counterargument"}
        self.assertEqual(missing, {claim["id"] for claim in draft["claims"][1:]})
        self.assertEqual([event["event"] for event in result["log"]].count("counterarguments"), 1)

    def test_research_cache_and_backup(self):
        passage = self.law()
        key = self.app.research.create("诚信研究", "诚信原则的教义")
        first = self.app.research.search(key, "诚信原则", "2024-01-01")
        second = self.app.research.search(key, "诚信原则", "2024-01-01")
        self.assertEqual(first, second)
        state = self.app.research.detail(key)
        self.assertEqual(sum(entry["kind"] == "search" for entry in state["log"]), 1)
        self.app.research.decide(key, passage["source_id"], "exclude", "范围不同")
        self.assertEqual(self.app.research.search(key, "诚信原则", "2024-01-01"), [])
        with self.assertRaises(ValueError):
            self.app.research.add_note(key, "准备归档", "archived")
        with tempfile.TemporaryDirectory() as clone:
            path = Path(clone) / "lex.sqlite3"
            self.app.store.backup(path)
            self.assertEqual(Application(clone).research.detail(key)["question"], "诚信原则的教义")

    def test_scoped_hybrid_respects_research_exclusions_after_checkpoint(self):
        public = self.law()
        private = self.app.knowledge.import_source({"title": "项目私有笔记", "category": "note"},
                                                   [("段落", "诚信原则只用于测试中的私有事实。")])
        project = self.app.research.create("检索范围回归", "何谓诚信原则？")
        self.app.research.decide(project, private, "exclude", "隐私边界")
        self.app.configure({"model": {"endpoint": "https://example.org/v1", "name": "fixture",
                                      "embedding_endpoint": "http://127.0.0.1:7654/v1", "embedding": "fixture"}})
        with patch.object(Model, "embed", side_effect=lambda values: [[1.0, 0.0] for _ in values]):
            self.assertEqual(self.app.semantic().update(), 2)
            key = self.app.tasks.create({"kind": "research", "project_id": project, "question": "诚信原则",
                                        "on_date": "2024-08-01", "source_ids": [public["source_id"], private],
                                        "backend": "model", "retrieval": "hybrid", "share_remote": True})
            checkpoint = self.app.tasks.run(key, 1)
        self.assertEqual([item["source_id"] for item in checkpoint["context"]["evidence"]], [public["source_id"]])
        self.assertIn(public["source_id"], {item["id"] for item in self.app.research.detail(project)["sources"]})

        self.app.research.decide(project, public["source_id"], "exclude", "检查点保存后撤销选材")
        raw = self.draft(public, checkpoint)
        with (patch.object(Model, "compose", return_value=raw) as compose,
              patch.object(Model, "challenge") as challenge):
            result = self.app.tasks.run(key)
        self.assertEqual(compose.call_args.args[0]["evidence"], [])
        challenge.assert_not_called()
        self.assertEqual(result["state"], "unverified")
        self.assertIn("source_missing", {item["code"] for item in result["audit"]["issues"]})

    def test_study_hides_answers_and_early_review_does_not_change_plan(self):
        card = self.app.study.add_card({"question": "何谓诚信原则？", "answer": "单独的参考答案"})
        self.assertNotIn("单独的参考答案", str(self.app.study.cards()))
        review = {"answer": "作答", "reason": "错因", "grade": "good", "review_id": "first"}
        due = self.app.study.review(card, review)["due"]
        self.assertEqual(self.app.study.review(card, review)["due"], due)
        self.app.configure({"study_plan": {"method": "新的学习计划", "intervals": [10, 90],
                                          "levels": {"other": "其他"}}})
        second = self.app.study.review(card, {"answer": "作答2", "grade": "again", "reason": "知识缺口"})
        self.assertEqual(second["due"], due)
        self.assertEqual(self.app.study.diagnosis()["weak"][0]["reason"], "知识缺口")

    def test_attempt_requires_answer_before_reference_and_grading(self):
        card = self.app.study.add_card({"question": "练习题", "answer": "隐藏答案"})
        payload = {"attempt_id": "exercise-one", "grade": "hard", "reason": "需要复习"}
        with self.assertRaises(LookupError):
            self.app.study.grade_attempt(card, payload)
        first = self.app.study.attempt(card, {"attempt_id": "exercise-one", "answer": "独立答案"})
        self.assertEqual(first["reference"], "隐藏答案")
        self.assertEqual(self.app.study.diagnosis()["history"], [])
        self.app.study.grade_attempt(card, payload)
        self.app.study.grade_attempt(card, payload)
        self.assertEqual(len(self.app.study.diagnosis()["history"]), 1)
        with self.assertRaises(ValueError):
            self.app.study.attempt(card, {"attempt_id": "exercise-one", "answer": "覆盖作答"})

    def test_version_comparison_does_not_turn_past_law_into_current_basis(self):
        prior = self.law("1999-10-01", "2021-01-01", "旧")
        current = self.law(version="新")
        task = self.task(method="interpretation")
        draft = self.draft(current, task)
        draft["claims"][0]["citations"].append(packet(prior, relation="context", as_of="2005-01-01"))
        result = self.app.tasks.replace_draft(task["id"], draft)
        self.assertEqual(result["state"], "awaiting_review")
        context = next(x for x in result["audit"]["citations"] if x["citation"]["relation"] == "context")
        self.assertEqual(context["effective_on"], "2005-01-01")
        draft["claims"][0]["citations"][-1]["relation"] = "support"
        result = self.app.tasks.replace_draft(task["id"], draft)
        self.assertEqual(result["state"], "unverified")
        self.assertIn("invalid_comparison_date", {item["code"] for item in result["audit"]["issues"]})

    def test_user_can_close_prior_version_without_losing_original_period(self):
        old = self.law("2021-01-01", None, "早期版本")
        key = old["source_id"]
        self.app.knowledge.revise_period(key, start="2021-01-01", end="2024-01-01", note="夹具中的后续版本")
        changes = self.app.knowledge.periods(key)
        self.assertEqual((changes[0]["previous_end"], changes[0]["next_end"]), (None, "2024-01-01"))
        self.assertIsNone(self.app.knowledge.source(key)["attestation"])
        self.assertEqual(self.law("2021-01-01", None, "早期版本", attest=False)["source_id"], key)
        self.app.knowledge.attest(key, "夹具中已核对新生效区间")
        latest = self.law("2024-01-01", None, "新版本")
        self.assertEqual(self.app.knowledge.search("诚信原则", on_date="2024-01-01")[0]["id"], latest["id"])

    def test_bibliographic_mismatch_remains_unverified(self):
        key = self.app.knowledge.import_source({"title": "测试论文题名", "category": "paper",
               "identifier": "10.1086/466560", "publisher": "测试出版机构", "url": "https://doi.org/10.1086/466560"},
               [("片段", "这是用于验证文献规则的自动化测试文本。")])
        self.app.knowledge.attest(key, "命中反例之前的人工来源复核测试")
        with patch("lex_harness.bibliography._lookup", return_value={"doi": "10.1086/466560", "title": "Different title"}):
            result = check_publication(self.app.knowledge, key)
        self.assertEqual(result["status"], "metadata_mismatch")
        task = self.task(kind="research")
        passage = self.app.knowledge.source_passages(key)[0]
        draft = self.draft(passage, task)
        for item in draft["claims"]:
            item.update(kind="scholarship", text="测试中的论文论点")
        result = self.app.tasks.replace_draft(task["id"], draft)
        self.assertEqual(result["state"], "unverified")
        self.assertIn("publication_unresolved", {item["code"] for item in result["audit"]["issues"]})

    def test_dsh_requires_scoped_allowlist_and_does_not_approve(self):
        p = self.law()
        with patch.dict(os.environ, {"LEX_DSH_SOURCE_IDS": "", "LEX_DSH_TASK_SCOPE": ""}):
            self.assertEqual(_bridge(self.app, {"action": "search", "query": "诚信原则"})["items"], [])
            with self.assertRaises(ValueError):
                _bridge(self.app, {"action": "start_task", "question": "诚信原则"})
        with patch.dict(os.environ, {"LEX_DSH_SOURCE_IDS": p["source_id"], "LEX_DSH_TASK_SCOPE": "test-scope-12345"}):
            search = {"action": "search", "query": "诚信原则", "limit": 1}
            self.assertEqual(_bridge(self.app, search)["items"][0]["id"], p["id"])
            self.assertEqual(_bridge(self.app, dict(search, date="2020-01-01"))["items"], [])
            with self.assertRaises(ValueError):
                _bridge(self.app, dict(search, limit=7))
            result = _bridge(self.app, {"action": "start_task", "question": "诚信原则"})
            key = result["task_id"]
            task = self.app.tasks.get(key)
            result = _bridge(self.app, {"action": "draft_task", "task_id": key, "draft": self.draft(p, task)})
            self.assertEqual(result["state"], "awaiting_review")
        with patch.dict(os.environ, {"LEX_DSH_SOURCE_IDS": p["source_id"], "LEX_DSH_TASK_SCOPE": "other-scope-12345"}):
            with self.assertRaises(LookupError):
                _bridge(self.app, {"action": "read_task", "task_id": key})

    def test_model_privacy_and_endpoint_validation(self):
        for endpoint in ("http://example.org/v1", "http://127.0.0.1:8080/?secret=1",
                         "https://x:y@localhost", "file:///tmp/pass"):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                configuration({"endpoint": endpoint, "name": "test"})
        with self.assertRaises(ValueError):
            configuration({"endpoint": "https://api.deepseek.com.example.org", "key_env": "LEX_DEEPSEEK_API_KEY"})
        cfg = configuration({"endpoint": "https://api.deepseek.com/v1/", "key_env": "LEX_DEEPSEEK_API_KEY"})
        self.assertEqual(cfg["endpoint"], "https://api.deepseek.com/v1")
        self.app.configure({"model": {"endpoint": "https://example.org/api", "name": "test"}})
        with self.assertRaises(ValueError):
            self.app.tasks.create({"question": "本地资料", "backend": "model"})
        with self.assertRaises(ModelError):
            Model(self.app.settings()["model"]).compose({"question": "仅本地的内容"})
        self.assertNotIn("secret", json.dumps(self.app.settings()))

    def test_dsh_account_transport_requires_per_task_consent(self):
        with self.assertRaises(ValueError):
            configuration({"transport": "dsh_account", "endpoint": "https://other.invalid"})
        self.app.configure({"model": {"transport": "dsh_account", "name": "deepseek-flash"}})
        with self.assertRaises(ValueError):
            self.app.tasks.create({"question": "本地笔记", "backend": "model"})
        task = self.app.tasks.create({"question": "公开法学问题", "backend": "model", "share_remote": True})
        with patch.dict(os.environ, {"LEX_DSH_ACCOUNT_RUNTIME": ""}):
            result = self.app.tasks.run(task)
        self.assertEqual((result["state"], result["stage"]), ("error", 1))
        self.assertIn("LEX_DSH_ACCOUNT_RUNTIME", result["error"])

    def test_http_guards_file_import_and_task(self):
        server = ApiServer(("127.0.0.1", 0), self.app)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        opener = build_opener(ProxyHandler({}))

        def request(path, data=None, headers=None):
            default = {"Content-Type": "application/json"}
            default.update(headers or {})
            with opener.open(Request(base + path, data=None if data is None else json.dumps(data).encode(),
                                     headers=default), timeout=5) as response:
                return response.headers, response.read()

        headers, page = request("/")
        self.assertIn(b"Lex Harness", page)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        with self.assertRaises(HTTPError) as wrong_host:
            request("/api/session", headers={"Host": "foreign.example"})
        self.assertEqual(wrong_host.exception.code, 403)
        _, payload = request("/api/session")
        token = json.loads(payload)["csrf"]
        for headers in ({}, {"X-Lex-Request": token, "Origin": "https://foreign.example"}):
            with self.assertRaises(HTTPError) as csrf:
                request("/api/tasks", {"question": "测试"}, headers)
            self.assertEqual(csrf.exception.code, 403)
        headers = {"X-Lex-Request": token, "Origin": base}
        document = base64.b64encode("本机资料检索测试".encode()).decode()
        request("/api/sources/file", {"filename": "test.md", "base64": document,
                                     "metadata": {"title": "测试", "category": "note"}}, headers)
        _, hits = request("/api/search", {"query": "资料检索"}, headers)
        self.assertEqual(json.loads(hits)[0]["title"], "测试")
        _, payload = request("/api/tasks", {"question": "资料检索"}, headers)
        identifier = json.loads(payload)["id"]
        _, task = request("/api/tasks/" + identifier)
        self.assertEqual(json.loads(task)["id"], identifier)


if __name__ == "__main__":
    unittest.main()
