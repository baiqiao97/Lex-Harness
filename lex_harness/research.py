"""研究项目、选材决策、检索复用和可移植归档。"""

import json
from uuid import uuid4

from .store import encode, now
from .validation import choice, text


STAGES = {"scope": "界定问题", "collect": "检索与筛选", "argue": "论证与反驳",
          "review": "核验", "archived": "归档"}
DECISIONS = {"candidate", "include", "exclude"}


class Research:
    def __init__(self, store, knowledge):
        self.store = store
        self.knowledge = knowledge

    def create(self, title, question):
        title, question = text(title, "项目名称", 160), text(question, "研究问题", 8000)
        key = uuid4().hex
        with self.store.session(write=True) as db:
            db.execute("INSERT INTO projects VALUES (?,?,?,?,?)", (key, title, question, "scope", now()))
            self.log(db, key, "scope", question)
        return key

    def log(self, db, key, kind, value):
        db.execute("INSERT INTO project_log(project_id,kind,text,created) VALUES (?,?,?,?)",
                   (key, kind, value, now()))

    def add_note(self, key, note, stage=None):
        note = text(note, "研究日志", 16000)
        if stage is not None:
            choice(stage, STAGES, "研究阶段")
        with self.store.session(write=True) as db:
            old = self._require(db, key)
            if stage == "archived" and old["stage"] != "archived":
                if not db.execute("SELECT 1 FROM tasks WHERE project_id=? AND state='complete'", (key,)).fetchone():
                    raise ValueError("归档前必须已有完成程序及人工核验的项目任务。")
            if stage is not None:
                db.execute("UPDATE projects SET stage=? WHERE id=?", (stage, key))
            self.log(db, key, stage or "note", note)

    def _require(self, db, key):
        row = db.execute("SELECT * FROM projects WHERE id=?", (key,)).fetchone()
        if row is None:
            raise LookupError("研究项目不存在。")
        return dict(row)

    def list(self):
        with self.store.session() as db:
            return [dict(row) for row in db.execute("SELECT * FROM projects ORDER BY created DESC,rowid DESC")]

    def detail(self, key):
        with self.store.session() as db:
            data = self._require(db, key)
            data["sources"] = [dict(row) for row in db.execute("""
                SELECT s.*,ps.decision,ps.note FROM project_sources ps JOIN sources s ON ps.source_id=s.id
                WHERE ps.project_id=? ORDER BY s.title,s.version
            """, (key,))]
            data["log"] = [dict(row) for row in db.execute("SELECT * FROM project_log WHERE project_id=? ORDER BY id", (key,))]
            data["tasks"] = [dict(row) for row in db.execute("""
                SELECT id,kind,question,state,created,updated FROM tasks WHERE project_id=? ORDER BY rowid
            """, (key,))]
            data["evidence"] = [dict(row) for row in db.execute("""
                SELECT e.*,p.source_id,p.locator,p.fingerprint,t.state FROM evidence e
                JOIN tasks t ON e.task_id=t.id JOIN passages p ON e.passage_id=p.id
                WHERE t.project_id=? ORDER BY t.rowid,e.claim_id,p.locator
            """, (key,))]
        return data

    def decide(self, key, source, decision, note):
        choice(decision, DECISIONS, "筛选决定")
        note = text(note, "筛选理由", 3500)
        with self.store.session(write=True) as db:
            self._require(db, key)
            if not db.execute("SELECT 1 FROM sources WHERE id=?", (source,)).fetchone():
                raise LookupError("来源不存在。")
            db.execute("INSERT OR REPLACE INTO project_sources VALUES (?,?,?,?)", (key, source, decision, note))
            self.log(db, key, decision, f"{source} {note}")

    def _exclusions(self, db, key):
        return [row[0] for row in db.execute(
            "SELECT source_id FROM project_sources WHERE project_id=? AND decision='exclude' ORDER BY source_id", (key,))]

    def source_scope(self, key, source_ids=None, db=None):
        if db is None:
            with self.store.session() as conn:
                return self.source_scope(key, source_ids, conn)
        excluded = set(self._exclusions(db, key))
        if not excluded:
            return source_ids
        candidates = source_ids if source_ids is not None else [row[0] for row in db.execute("SELECT id FROM sources")]
        return [source for source in candidates if source not in excluded]

    def track_candidates(self, db, key, hits):
        db.executemany("INSERT OR IGNORE INTO project_sources VALUES (?,?,?,?)",
                       [(key, source_id, "candidate", "由本地检索发现")
                        for source_id in dict.fromkeys(hit["source_id"] for hit in hits)])

    def search(self, key, query, on_date, historical=False):
        with self.store.session(write=True) as db:
            self._require(db, key)
            revision = self.knowledge.revision(db)
            excluded = self._exclusions(db, key)
            query_key = encode([query, on_date, historical, excluded])
            cached = db.execute("SELECT results FROM project_queries WHERE project_id=? AND query_key=? AND corpus_revision=?",
                                (key, query_key, revision)).fetchone()
            if cached:
                return json.loads(cached[0])
            results = self.knowledge.search(query, on_date=on_date, historical=historical, limit=12,
                                            source_ids=self.source_scope(key, db=db), db=db)
            db.execute("INSERT INTO project_queries VALUES (?,?,?,?)", (key, query_key, revision, encode(results)))
            self.log(db, key, "search", encode({"query": query, "date": on_date, "count": len(results), "corpus": revision}))
            self.track_candidates(db, key, results)
        return results
