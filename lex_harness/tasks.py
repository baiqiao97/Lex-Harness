"""有租约保护的任务状态机与人工复核。"""

import json
import re
import time
from uuid import uuid4

from .model import Model, ModelError, SemanticIndex, configuration
from .quality import CONTESTABLE, verify
from .store import encode, now
from .validation import choice, day, obj, sequence, text, today
from .workflows import (KINDS, METHODS, TEMPLATES, classify, infer_method,
                        normalize_draft, offline_draft, sections_for)


STEPS = ("retrieve", "compose", "audit")
STATE_LABELS = {"queued": "待运行", "running": "执行中", "error": "可恢复错误",
                "unverified": "未核验", "awaiting_review": "待人工复核", "complete": "已复核"}
LEASE_SECONDS = 300


class BusyTask(RuntimeError):
    pass


class Tasks:
    def __init__(self, store, knowledge, research):
        self.store, self.knowledge, self.research = store, knowledge, research

    def create(self, values, *, dsh_scope=None, _revision=None):
        values = obj(values, "任务")
        question = text(values.get("question"), "任务描述", 12000)
        kind = values.get("kind", "auto")
        kind = classify(question) if kind == "auto" else choice(kind, KINDS, "任务类型")
        on_date = day(values.get("on_date") or today().isoformat(), "适用日期")
        project = text(values.get("project_id"), "项目 ID", 80, optional=True) or None
        backend = choice(values.get("backend") or "offline", {"offline", "model"}, "执行方式")
        model = self.store.preference("model", {}) if backend == "model" else {}
        model = configuration(model)
        share = values.get("share_remote", False)
        if type(share) is not bool:
            raise ValueError("远程传输授权须为布尔值。")
        if backend == "model" and (not (model["endpoint"] or model["transport"] == "dsh_account") or not model["name"]):
            raise ValueError("请先在模型设置中配置对话模型。")
        if backend == "model" and not model["local"] and not share:
            raise ValueError("远程任务须单独授权发送任务描述及所检索的资料片段。")
        source_ids = values.get("source_ids")
        if source_ids is not None:
            source_ids = [text(item, "来源 ID", 80) for item in sequence(source_ids, "指定来源", 100)]
        historical = values.get("historical", False)
        if type(historical) is not bool:
            raise ValueError("历史版本选项须为布尔值。")
        retrieval = choice(values.get("retrieval") or "fulltext", {"fulltext", "hybrid"}, "检索方式")
        if retrieval == "hybrid":
            embedding_model = configuration(self.store.preference("model", {}))
            if not embedding_model["embedding"]:
                raise ValueError("请先配置本机嵌入模型并建立语义索引。")
        else:
            embedding_model = None
        options = {"backend": backend, "retrieval": retrieval, "embedding_model": embedding_model, "model": model, "share_remote": share, "source_ids": source_ids,
                   "historical": historical or kind == "reason" and values.get("method") == "interpretation",
                   "query": text(values.get("query") or question[:500], "检索词", 500)}
        if "token_budget" in values:
            from .token_budget import validate_limit
            if backend != "model" or model["transport"] != "http" or retrieval != "fulltext":
                raise ValueError("Token 预算目前仅支持 HTTP 对话模型及全文检索。")
            options["token_budget"] = validate_limit(values["token_budget"])
        mode = choice(values.get("reasoning_mode", "linear"), {"linear", "search", "graph", "formal"}, "推理模式")
        if mode in {"search", "graph", "formal"} and (backend != "model" or kind != "reason"):
            raise ValueError("搜索式推理目前仅支持模型法律推理任务。")
        if mode in {"search", "graph", "formal"} and retrieval != "fulltext":
            raise ValueError("搜索式推理实验目前仅支持全文检索，以控制预算。")
        options["reasoning_mode"] = mode
        adaptive = values.get("adaptive_search", False)
        if type(adaptive) is not bool or (adaptive and mode not in {"search", "graph", "formal"}):
            raise ValueError("动态检索须显式开启且仅支持搜索式推理。")
        if "search_call_budget" in values and not adaptive:
            raise ValueError("自定义搜索预算须启用动态检索。")
        if adaptive:
            budget = values.get("search_call_budget", 6)
            if type(budget) is not int or budget not in {2, 4, 6}:
                raise ValueError("搜索调用预算须为2、4或6。")
            options.update(adaptive_search=True, search_call_budget=budget)
        semantic_repair = values.get("semantic_repair", False)
        if type(semantic_repair) is not bool or (semantic_repair and mode != "formal"):
            raise ValueError("语义自动修正须显式开启且仅支持 formal 模式。")
        if semantic_repair:
            options["semantic_repair"] = True
        semantic_gap_search = values.get("semantic_gap_search", False)
        if type(semantic_gap_search) is not bool or (semantic_gap_search and not semantic_repair):
            raise ValueError("语义缺口检索须显式开启且依赖形式化语义修正。")
        if semantic_gap_search:
            options["semantic_gap_search"] = True
        if dsh_scope is not None:
            options["dsh_scope"] = dsh_scope
        if kind == "reason":
            options["method"] = choice(values.get("method") or infer_method(question), METHODS, "推理方法")
        if kind == "reason" and options["method"] == "interpretation":
            options["historical"] = True
        if kind == "document":
            template = values.get("template") or next((key for key, (name, _) in TEMPLATES.items() if name in question), "opinion")
            options["template"] = choice(template, TEMPLATES, "文书模板")
            custom = self.store.preference("templates", {}).get(template)
            if custom:
                options["sections"] = custom
        options["section_snapshot"] = sections_for(kind, options)
        if mode == "formal":
            from .proof import validate_contract
            scope = self.research.source_scope(project, source_ids) if project else source_ids
            options["formal_contract"] = validate_contract(values.get("formal_contract"), options["section_snapshot"], self.knowledge, on_date, scope)
        elif "formal_contract" in values:
            raise ValueError("证明义务仅可用于 formal 实验模式。")
        if "learning_policy_id" in values:
            policy_id = text(values["learning_policy_id"], "经验策略 ID", 80)
            options["learning_policy_id"] = policy_id
        if _revision is not None:
            options["revision"] = _revision  # only the local revision service supplies lineage
        key = uuid4().hex
        stamp = now()
        with self.store.session(write=True) as db:
            if _revision is not None:
                from .revision import fingerprint
                from .proof import evaluate
                parent = self._row(db, _revision["parent_id"])
                if (parent["stage"] != 3 or parent["project_id"] != project or
                    fingerprint(parent["audit"]) != _revision["parent_audit_hash"] or
                    fingerprint(parent["options"]["formal_contract"]) != _revision["parent_contract_hash"]):
                    raise ValueError("上游审查快照已变化，请重新建立修订。")
                scope = self.research.source_scope(project, source_ids, db) if project else source_ids
                checked = evaluate(options["formal_contract"], self.knowledge, on_date, scope, db)
                if any(r["source_status"] != "matched" for r in checked["rules"]):
                    raise ValueError("修订绑定的法源已变化。")
            if project:
                details = self.research._require(db, project)
                if details["stage"] == "archived":
                    raise ValueError("请先重新开启已归档项目。")
            if source_ids is not None:
                for source in source_ids:
                    if not db.execute("SELECT 1 FROM sources WHERE id=?", (source,)).fetchone():
                        raise LookupError("指定来源不存在。")
            if "learning_policy_id" in options:
                from .learning import resolve
                policy = resolve(self, {"kind":kind,"project_id":project,"options":options}, options["learning_policy_id"], db)
                options["learning_policy_hash"] = policy["hash"]
            db.execute("""INSERT INTO tasks(id,kind,question,on_date,project_id,state,options,created,updated)
                       VALUES (?,?,?,?,?,'queued',?,?,?)""", (key, kind, question, on_date, project, encode(options), stamp, stamp))
            self._log(db, key, "queued")
            if _revision is not None:
                self._log(db, key, "case_revision", _revision)
            if project:
                self.research.log(db, project, "task", key)
        return key

    def _row(self, db, key):
        row = db.execute("SELECT * FROM tasks WHERE id=?", (key,)).fetchone()
        if not row:
            raise LookupError("任务不存在。")
        result = dict(row)
        for field in ("options", "context", "draft", "audit", "review"):
            if result[field] is not None:
                result[field] = json.loads(result[field])
        return result

    def _log(self, db, key, event, details=None):
        db.execute("INSERT INTO task_log(task_id,event,details,created) VALUES (?,?,?,?)",
                   (key, event, encode(details or {}), now()))

    def get(self, key):
        with self.store.session() as db:
            result = self._row(db, key)
            result["log"] = [dict(row) for row in db.execute(
                "SELECT event,details,created FROM task_log WHERE task_id=? ORDER BY id", (key,))]
            if "token_budget" in result["options"]:
                from .token_budget import summarize
                result["token_accounting"] = summarize(db, key, result["options"]["token_budget"])
        result["sections"] = sections_for(result["kind"], result["options"])
        if result["state"] == "running" and (result["lease_until"] or 0) <= time.time():
            result["state"] = "interrupted"
        for field in ("lease", "lease_until"):
            del result[field]
        return result

    def list(self):
        with self.store.session() as db:
            rows = db.execute("""SELECT id,kind,question,on_date,project_id,state,stage,lease_until,created,updated
                                 FROM tasks ORDER BY created DESC,rowid DESC""")
            return [dict(row, state="interrupted" if row["state"] == "running" and
                         (row["lease_until"] or 0) <= time.time() else row["state"]) for row in rows]

    @staticmethod
    def _lease_duration(row):
        options = row["options"]
        waits = [(options.get(key) or {}).get("timeout_seconds", 0) for key in ("model", "embedding_model")]
        return max(LEASE_SECONDS, max(waits) + 90)

    def _acquire(self, key):
        with self.store.session(write=True) as db:
            row = self._row(db, key)
            if row["stage"] >= len(STEPS):
                return None
            if row["lease"] and (row["lease_until"] or 0) > time.time():
                raise BusyTask("任务正在由另一个执行器处理。")
            lease = uuid4().hex
            db.execute("UPDATE tasks SET lease=?,lease_until=?,state='running',error=NULL,updated=? WHERE id=?",
                       (lease, time.time() + self._lease_duration(row), now(), key))
            self._log(db, key, "started", {"stage": STEPS[row["stage"]], "prior_state": row["state"]})
            return lease

    def run(self, key, steps=None):
        if steps is not None and (type(steps) is not int or not 1 <= steps <= len(STEPS)):
            raise ValueError("运行步骤数应在 1 至 3 之间。")
        lease = self._acquire(key)
        if not lease:
            return self.get(key)
        try:
            for _ in range(steps or len(STEPS)):
                with self.store.session() as db:
                    row = self._row(db, key)
                stage = row["stage"]
                if stage >= len(STEPS):
                    break
                if stage == 0:
                    result = self._retrieve(row)
                elif stage == 1:
                    if row["options"].get("reasoning_mode") in {"search", "graph", "formal"}:
                        result, selected_evidence = self._search_reasoning(row, lease)
                    else:
                        result = self._compose(row, lease)
                else:
                    result = None if row["options"].get("reasoning_mode") in {"search", "graph", "formal"} else self._challenge(row, lease)
                with self.store.session(write=True) as db:
                    fenced = self._row(db, key)
                    if fenced["lease"] != lease or fenced["stage"] != stage:
                        raise BusyTask("运行租约已变化，请重新查询任务。")
                    if stage == 0:
                        db.execute("UPDATE tasks SET context=? WHERE id=?", (encode(result), key))
                        if row["project_id"]:
                            self.research.track_candidates(db, row["project_id"], result["evidence"])
                    elif stage == 1:
                        db.execute("UPDATE tasks SET draft=? WHERE id=?", (encode(result), key))
                        if row["options"].get("reasoning_mode") in {"search", "graph", "formal"}:
                            context = fenced["context"]
                            context["evidence"] = selected_evidence
                            db.execute("UPDATE tasks SET context=? WHERE id=?", (encode(context), key))
                    else:
                        if result is not None:
                            count = len(result["counterarguments"]) - len(fenced["draft"]["counterarguments"])
                            fenced["draft"] = result
                            db.execute("UPDATE tasks SET draft=? WHERE id=?", (encode(result), key))
                            self._log(db, key, "counterarguments", {"added": count})
                        self._audit(db, fenced)
                    db.execute("UPDATE tasks SET stage=?, updated=?, lease_until=? WHERE id=?",
                               (stage + 1, now(), time.time() + self._lease_duration(row), key))
                    self._log(db, key, STEPS[stage])
        except BusyTask:
            raise
        except Exception as error:
            with self.store.session(write=True) as db:
                message = str(error) if isinstance(error, (ValueError, LookupError)) else "执行失败，可从当前检查点重试。"
                if isinstance(error, ModelError):
                    message = str(error)
                changed = db.execute("""UPDATE tasks SET state='error', error=?, lease=NULL,lease_until=NULL,updated=?
                    WHERE id=? AND lease=?""", (message[:600], now(), key, lease))
                if changed.rowcount:
                    self._log(db, key, "error", {"message": message[:600], "type": type(error).__name__})
            return self.get(key)
        with self.store.session(write=True) as db:
            db.execute("""UPDATE tasks SET state=CASE WHEN stage < 3 THEN 'queued' ELSE state END,
                       lease=NULL,lease_until=NULL,updated=? WHERE id=? AND lease=?""", (now(), key, lease))
        return self.get(key)

    def _retrieve(self, row):
        options = row["options"]
        on_date = row["on_date"]
        project = row["project_id"]
        query = options["query"]
        scope = self._source_scope(row)
        if project and options["source_ids"] is None:
            hits = self.research.search(project, query, on_date, options["historical"])
        else:
            hits = self.knowledge.search(query, on_date=on_date, historical=options["historical"],
                                         source_ids=scope, limit=12)
        if options.get("retrieval") == "hybrid":
            semantic = SemanticIndex(self.knowledge, Model(options["embedding_model"]))
            semantic_hits = semantic.search(query, on_date, 12, historical=options["historical"], source_ids=scope)
            fused = {}
            for ranking in (hits, semantic_hits):
                for index, item in enumerate(ranking, 1):
                    existing = fused.get(item["id"], (0, item))
                    fused[item["id"]] = (existing[0] + 1 / (60 + index), item)
            hits = [item for _, item in sorted(fused.values(), key=lambda entry: -entry[0])[:12]]
        if options.get("reasoning_mode") == "formal":
            from .proof import assert_sources
            from .knowledge import date_state
            contract = options["formal_contract"]
            assert_sources(contract, self.knowledge, on_date, scope)
            bound = {}
            for rule in contract["rules"]:
                p = self.knowledge.passage(rule["source"]["passage_id"])
                if p and (scope is None or p["source_id"] in scope):
                    bound[p["id"]] = dict(p, date_state=date_state(p,on_date))
            hits = list({**bound, **{h["id"]:h for h in hits}}.values())[:12]
        fields = ("id", "source_id", "title", "category", "identifier", "version", "locator",
                  "start", "end", "date_state", "passage_hash", "url")
        evidence = [dict({name: hit[name] for name in fields}, text=hit["text"][:3500],
                         source_reviewed=bool(hit["attestation"])) for hit in hits]
        return {"question": row["question"], "kind": row["kind"], "date": on_date,
                "sections": sections_for(row["kind"], options), "evidence": evidence,
                "research_question": self.research.detail(project)["question"] if project else None}

    def _search_reasoning(self, row, lease):
        from .reasoning import execute
        key = row["id"]
        def save(state=None):
            with self.store.session(write=True) as db:
                fenced = self._row(db, key)
                if fenced["lease"] != lease or fenced["stage"] != 1:
                    raise BusyTask("推理搜索租约已变化。")
                if state is not None:
                    context = fenced["context"]
                    context["reasoning_search"] = state
                    db.execute("UPDATE tasks SET context=? WHERE id=?", (encode(context), key))
                db.execute("UPDATE tasks SET lease_until=?,updated=? WHERE id=?",
                           (time.time() + self._lease_duration(row), now(), key))
        def retrieve(query):
            return self._retrieve(dict(row, options=dict(row["options"], query=query)))
        def policy():
            from .learning import resolve
            value = resolve(self, row, row["options"]["learning_policy_id"])
            if value["hash"] != row["options"]["learning_policy_hash"]:
                raise ValueError("经验策略版本变化，请新建任务。")
            return value
        return execute(row, self._task_model(row, lease), retrieve,
                       lambda db=None: self._source_scope(row, db), save, save, self.knowledge,
                       learning_policy=policy if "learning_policy_id" in row["options"] else None)

    def _task_model(self, row, lease):
        model = Model(row["options"]["model"])
        if "token_budget" in row["options"]:
            from .token_budget import TaskBudget
            model.token_ledger = TaskBudget(self.store, row["id"], lease, row["options"]["token_budget"])
        return model

    def _compose(self, row, lease):
        context, options = row["context"], row["options"]
        if options["backend"] == "offline":
            raw = offline_draft(context)
        else:
            raw = self._task_model(row, lease).compose(self._model_context(row), share=options["share_remote"])
        return normalize_draft(raw, sections_for(row["kind"], options))

    def _challenge(self, row, lease):
        draft, options = row["draft"], row["options"]
        if options["backend"] != "model":
            return None
        existing = draft["counterarguments"]
        covered = {item["claim_id"] for item in existing}
        targets = [claim for claim in draft["claims"] if claim["kind"] in CONTESTABLE and claim["id"] not in covered]
        targets = targets[:20 - len(existing)]
        if not targets:
            return None
        context = self._model_context(row)
        if len(context["evidence"]) != len(row["context"]["evidence"]):
            return None
        additions = self._task_model(row, lease).challenge(context, targets,
                                                      share=options["share_remote"])
        return normalize_draft(dict(draft, counterarguments=existing + additions), sections_for(row["kind"], options))

    def _source_scope(self, row, db=None):
        selected = row["options"]["source_ids"]
        return self.research.source_scope(row["project_id"], selected, db) if row["project_id"] else selected

    def _model_context(self, row):
        scope = self._source_scope(row)
        context = row["context"]
        if scope is None:
            return context
        allowed = set(scope)
        return dict(context, evidence=[item for item in context["evidence"] if item["source_id"] in allowed])

    def _audit(self, db, row):
        sections = sections_for(row["kind"], row["options"])
        audit, links = verify(self.knowledge, row["draft"], row["on_date"], sections, db, row["kind"],
                              scope=self._source_scope(row, db))
        if row["options"].get("reasoning_mode") == "formal":
            from .proof import extend_audit
            extend_audit(audit, row["draft"], row["options"]["formal_contract"], self.knowledge,
                         row["on_date"], self._source_scope(row, db), db)
        db.execute("DELETE FROM evidence WHERE task_id=?", (row["id"],))
        db.executemany("INSERT OR IGNORE INTO evidence VALUES (?,?,?,?)", [(row["id"], *link) for link in links])
        db.execute("UPDATE tasks SET audit=?,state=?,review=NULL,updated=? WHERE id=?",
                   (encode(audit), audit["status"], now(), row["id"]))
        return audit

    def replace_draft(self, key, raw):
        with self.store.session(write=True) as db:
            row = self._row(db, key)
            self._editable(row)
            if row["stage"] < 1:
                raise ValueError("请先运行资料检索。")
            row["draft"] = normalize_draft(raw, sections_for(row["kind"], row["options"]))
            db.execute("UPDATE tasks SET draft=?,stage=3,error=NULL WHERE id=?", (encode(row["draft"]), key))
            self._audit(db, row)
            self._log(db, key, "draft_revised")
        return self.get(key)

    def _editable(self, row):
        if row["state"] == "complete":
            raise ValueError("已复核任务为归档记录，请新建任务进行修订。")
        if row["lease"] and row["lease_until"] > time.time():
            raise BusyTask("任务运行中，稍后重试。")

    def recheck(self, key):
        with self.store.session(write=True) as db:
            row = self._row(db, key)
            self._editable(row)
            if row["draft"] is None:
                raise ValueError("任务还没有草稿。")
            result = self._audit(db, row)
            db.execute("UPDATE tasks SET stage=3 WHERE id=?", (key,))
            self._log(db, key, "rechecked")
        return result

    def approve(self, key, raw):
        values = obj(raw, "人工复核")
        reviewer = text(values.get("reviewer"), "复核人", 150)
        note = text(values.get("note"), "复核总说明", 3500)
        with self.store.session(write=True) as db:
            row = self._row(db, key)
            self._editable(row)
            if row["state"] != "awaiting_review" or row["draft"] is None:
                raise ValueError("程序核验门槛尚未通过。")
            audit = self._audit(db, row)
            if audit["status"] != "awaiting_review":
                exposed = False
            else:
                if values.get("draft_hash") != audit["draft_hash"]:
                    raise ValueError("草稿已变化，请重新核对。")
                claims = obj(values.get("claims"), "逐项论点人工复核")
                expected = {claim["id"] for claim in row["draft"]["claims"]}
                if claims.keys() != expected:
                    raise ValueError("每条论点须有一条人工复核意见。")
                notes = {key: text(value, "论点人工复核意见", 2500) for key, value in claims.items()}
                if values.get("counterarguments_checked") is not True or values.get("assumptions_checked") is not True:
                    raise ValueError("须确认已核对反方覆盖及草稿中的假设。")
                if row["options"].get("reasoning_mode") == "formal" and values.get("formal_contract_checked") is not True:
                    raise ValueError("须独立复核规则编码、假设事实及自由文本与结构化结论的一致性。")
                review = {"reviewer": reviewer, "note": note, "claims": notes, "at": now(),
                          "draft_hash": audit["draft_hash"], "counterarguments_checked": True, "assumptions_checked": True}
                if row["options"].get("reasoning_mode") == "formal":
                    review["formal_contract_checked"] = True
                    review["formal_contract_hash"] = audit["formal_proof"]["contract_hash"]
                db.execute("UPDATE tasks SET state='complete',review=?,updated=? WHERE id=?", (encode(review), now(), key))
                self._log(db, key, "approved", {"reviewer": reviewer})
                if row["project_id"]:
                    self.research.log(db, row["project_id"], "review", key)
                exposed = True
        if not exposed:
            raise ValueError("重新核验发现问题，已保存最新核验记录。")
        return self.get(key)

    @staticmethod
    def _md(value):
        return re.sub(r"([<>&\\`*_{}\[\]()#+!|])", r"\\\1", value).replace("\n", "  \n    ")

    def render(self, key):
        task = self.get(key)
        draft = task["draft"]
        if draft is None:
            raise ValueError("任务尚未生成可导出的草稿。")
        title = KINDS[task["kind"]]
        if task["kind"] == "document":
            title = TEMPLATES[task["options"]["template"]][0]
        label = STATE_LABELS.get(task["state"], task["state"])
        output = [f"# {title}", "", f"任务状态 · {label}", f"适用日期 · {task['on_date']}", "", self._md(task["question"])]
        for section, heading in task["sections"].items():
            output.extend(["", "## " + self._md(heading), ""])
            for claim in draft["claims"]:
                if claim["section"] != section:
                    continue
                output.append(f"- [{claim['kind']}] {self._md(claim['text'])}")
                for citation in claim["citations"]:
                    status = next((item["status"] for item in (task["audit"] or {}).get("citations", [])
                                   if item["claim_id"] == claim["id"] and item["citation"] == citation), "unverified")
                    mark = "引文匹配" if status == "matched" else "未核验"
                    output.append("  - " + " · ".join(self._md(value) for value in
                        (citation["identifier"], citation["version"], citation["locator"], mark)))
                    output.append(f"    > {self._md(citation['quote'])}")
        for heading, values in (("假设", draft["assumptions"]), ("待查事项", draft["open_questions"])):
            if values:
                output.extend(["", "## " + heading, "", *["- " + self._md(value) for value in values]])
        if draft["counterarguments"]:
            output.extend(["", "## 反方与回应", ""])
            for item in draft["counterarguments"]:
                output.append("- " + " · ".join(self._md(value) for value in
                    (item["claim_id"], item["position"], "回应", item["response"])))
                for citation in item["citations"]:
                    output.append("  - " + " · ".join(self._md(value) for value in
                        (citation["identifier"], citation["locator"], citation["quote"])))
        if task["audit"] and task["audit"]["issues"]:
            output.extend(["", "## 未核验事项", ""])
            output.extend("- " + issue["detail"] for issue in task["audit"]["issues"])
        if task["options"].get("revision"):
            revision = task["options"]["revision"]
            output.extend(["", "## 修订来源", "", "上游历史任务：" + self._md(revision["parent_id"]),
                           "修订原因：" + self._md(revision["reason"]), "以下比较仅为结构化命题的变化，不表示法律语义等价。"])
            for effect, change in revision["effect_changes"].items():
                output.append("- " + self._md(effect) + "：" + self._md(str(change["before"])) + " → " + self._md(str(change["after"])))
        if (task["audit"] or {}).get("formal_proof"):
            from .revision import snapshot
            live = snapshot(self, task)
            if live["state"] != "matches_recorded_proof":
                output.extend(["", "## 当前法源复查警告", "", "历史证明快照不能视为当前有效结论：" + self._md(live["state"]),
                               "请重新核验或建立后继修订任务。"])
            from .proof import LIMITATION
            output.extend(["", "## 条件化证明义务（非实质法律核验）", "", LIMITATION])
            proof = task["audit"]["formal_proof"]
            labels = {"supported_under_inputs":"在给定输入下得到支持", "opposed_under_inputs":"在给定输入下得到反向支持",
                      "undetermined":"尚不能确定", "disputed":"存在未解决争议"}
            for effect, status in proof["expected"].items():
                observed = [labels[a["status"]] for a in proof["bindings"] if a["effect"] == effect]
                output.append("- " + self._md(effect) + "：程序推导「" + labels[status] + "」；模型结构化主张「" + self._md("、".join(observed) or "缺失") + "」")
            for fact, value in task["options"]["formal_contract"]["facts"].items():
                output.append("- 假设事实：" + self._md(fact) + " · " + {"true":"成立", "false":"不成立", "unknown":"未知", "disputed":"争议"}[value])
            if "priority_resolutions" in proof:
                output.extend(["", "### 规范优先关系（条件化审核）", "", proof["priority_limitation"]])
                for edge in task["options"]["formal_contract"]["priorities"]:
                    output.append("- 外部审核优先关系：" + self._md(edge["higher"]) + " → " + self._md(edge["lower"]))
                for rule_id, resolution in proof["priority_resolutions"].items():
                    output.append("- " + self._md(rule_id) + "：" + self._md(resolution["decision"]) +
                                  "；排除依据：" + self._md("、".join(resolution["defeated_by"]) or "无") +
                                  "；未解决竞争规则：" + self._md("、".join(resolution["unresolved_attackers"]) or "无"))
            output.append("- 规则包指纹：" + proof["contract_hash"])
        semantic = (task["context"] or {}).get("reasoning_search", {}).get("semantic_repair")
        if semantic:
            from .semantic_repair import LIMITATION
            from .revision import fingerprint
            output.extend(["", "## 建议性语义修正记录", "", LIMITATION,
                           "执行状态：" + self._md(semantic["status"]),
                           "已占用语义调用预算：" + str(semantic["calls_reserved"]) + "/3"])
            selected = semantic.get("selected_snapshot") if semantic["status"] == "patch_selected" else semantic.get("original_snapshot")
            from .semantic_repair import candidate_snapshot
            try:
                current = candidate_snapshot(task, task["draft"], task["context"]["evidence"], self.knowledge, lambda db=None: self._source_scope(task, db))
                matches = selected is not None and all(current[k] == selected[k] for k in ("draft_hash", "contract_hash", "audit_hash", "packet_hash", "scope_hash", "evidence_hash"))
            except (ValueError, LookupError):
                matches = False
            if not matches or selected["audit_hash"] != fingerprint(task["audit"]):
                output.append("历史语义记录与当前审查快照未绑定，请重新人工复核。")
            else:
                decisions = semantic.get("after") if semantic["status"] == "patch_selected" else semantic.get("before")
                semantic_labels = {"no_issue_found": "未发现疑点（非通过认证）", "possible_conflict": "可能存在矛盾", "uncertain": "无法确定"}
                for decision in decisions or []:
                    output.append("- " + self._md(decision["effect"]) + "：" + semantic_labels[decision["verdict"]] + " · " + self._md(decision["note"]))
                    for finding in decision["findings"]:
                        output.append("  - " + self._md(finding["claim_id"] + "：" + finding["quote"] + " · " + finding["reason"]))
        if semantic and semantic.get("gap_report"):
            from .semantic_gaps import current as gaps_current, LIMITATION as GAPS_LIMITATION
            output.extend(["", "## 语义缺口的本地检索线索（初次评审）", "", GAPS_LIMITATION])
            gaps = semantic["gap_report"]
            if matches and selected["audit_hash"] == fingerprint(task["audit"]) and gaps_current(gaps, task, self.knowledge, lambda db=None: self._source_scope(task, db)):
                for run in gaps["runs"]:
                    output.append("- " + self._md(run["category"] + " · " + run["effect"]) + "：" + str(len(run["leads"])) + " 条新线索")
                    for lead in run["leads"]:
                        output.append("  - " + self._md(lead["title"] + " · " + lead["locator"] + " · " + lead["id"]))
                output.append("- 待查假设：" + self._md("、".join(gaps["unresolved_facts"]) or "无"))
            else:
                output.append("历史检索线索已失效或未绑定当前草稿，不再显示。")
        if task["review"]:
            output.extend(["", "## 人工复核记录", "", self._md(task["review"]["reviewer"]), self._md(task["review"]["note"])])
        return "\n".join(output) + "\n"
