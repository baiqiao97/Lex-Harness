"""SQLite 数据布局与事务。"""

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


SOURCE_CORRECTIONS = """
CREATE TABLE source_corrections (
    source_id TEXT PRIMARY KEY REFERENCES sources(id),
    replacement_id TEXT NOT NULL REFERENCES sources(id)
)
"""

PERIOD_EVENTS = """
CREATE TABLE source_period_events (
    id INTEGER PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
    previous_start TEXT, previous_end TEXT, next_start TEXT, next_end TEXT,
    note TEXT NOT NULL, created TEXT NOT NULL
)
"""

SOURCE_CHECKS = """
CREATE TABLE source_checks (
    source_id TEXT PRIMARY KEY REFERENCES sources(id), provider TEXT NOT NULL,
    status TEXT NOT NULL, record TEXT NOT NULL, checked_at TEXT NOT NULL
)
"""

SCHEMA = """
CREATE TABLE sources (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, category TEXT NOT NULL,
    identifier TEXT NOT NULL, version TEXT NOT NULL, start TEXT, end TEXT,
    publisher TEXT NOT NULL, url TEXT NOT NULL, fingerprint TEXT NOT NULL,
    imported TEXT NOT NULL, attestation TEXT, attested_at TEXT,
    UNIQUE(category, identifier, version)
);
CREATE TABLE passages (
    id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
    locator TEXT NOT NULL, text TEXT NOT NULL, fingerprint TEXT NOT NULL,
    UNIQUE(source_id, locator)
);
CREATE VIRTUAL TABLE passage_index USING fts5(
    id UNINDEXED, words, tokenize='unicode61'
);
CREATE TABLE embeddings (
    passage_id TEXT NOT NULL REFERENCES passages(id), backend TEXT NOT NULL,
    vector TEXT NOT NULL, PRIMARY KEY(passage_id, backend)
);
CREATE TABLE projects (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, question TEXT NOT NULL,
    stage TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE project_sources (
    project_id TEXT NOT NULL REFERENCES projects(id),
    source_id TEXT NOT NULL REFERENCES sources(id), decision TEXT NOT NULL,
    note TEXT NOT NULL, PRIMARY KEY(project_id, source_id)
);
CREATE TABLE project_log (
    id INTEGER PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
    kind TEXT NOT NULL, text TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE project_queries (
    project_id TEXT NOT NULL REFERENCES projects(id), query_key TEXT NOT NULL,
    corpus_revision TEXT NOT NULL, results TEXT NOT NULL,
    PRIMARY KEY(project_id, query_key, corpus_revision)
);
CREATE TABLE tasks (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, question TEXT NOT NULL,
    on_date TEXT NOT NULL, project_id TEXT REFERENCES projects(id),
    state TEXT NOT NULL, stage INTEGER NOT NULL DEFAULT 0,
    options TEXT NOT NULL, context TEXT, draft TEXT, audit TEXT, review TEXT,
    lease TEXT, lease_until REAL, error TEXT, created TEXT NOT NULL, updated TEXT NOT NULL
);
CREATE TABLE task_log (
    id INTEGER PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id),
    event TEXT NOT NULL, details TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE evidence (
    task_id TEXT NOT NULL REFERENCES tasks(id), claim_id TEXT NOT NULL,
    passage_id TEXT NOT NULL REFERENCES passages(id), quote TEXT NOT NULL,
    PRIMARY KEY(task_id, claim_id, passage_id, quote)
);
CREATE TABLE cards (
    id TEXT PRIMARY KEY, question TEXT NOT NULL, answer TEXT NOT NULL,
    passage_id TEXT REFERENCES passages(id), level TEXT NOT NULL,
    plan TEXT NOT NULL, step INTEGER NOT NULL DEFAULT 0,
    due TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE card_reviews (
    id TEXT PRIMARY KEY, card_id TEXT NOT NULL REFERENCES cards(id),
    answer TEXT NOT NULL, grade TEXT NOT NULL, reason TEXT NOT NULL,
    created TEXT NOT NULL, previous_due TEXT NOT NULL, next_due TEXT NOT NULL
);
CREATE TABLE study_attempts (
    id TEXT PRIMARY KEY, card_id TEXT NOT NULL REFERENCES cards(id),
    answer TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE preferences (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX task_project ON tasks(project_id);
CREATE INDEX task_events ON task_log(task_id);
CREATE INDEX card_due ON cards(due);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def default_data():
    if os.environ.get("LEX_HOME"):
        return Path(os.environ["LEX_HOME"]).expanduser()
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "LexHarness"
    return Path.home() / ".lex-harness"


class Store:
    def __init__(self, folder):
        self.folder = Path(folder).expanduser().resolve()
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.folder / "lex.sqlite3"
        if not self.path.exists():
            self.path.touch(mode=0o600, exist_ok=True)
        with self.session() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                for statement in SCHEMA.strip().split(";"):
                    if statement.strip():
                        db.execute(statement)
                db.execute(SOURCE_CHECKS)
                db.execute(PERIOD_EVENTS)
                db.execute(SOURCE_CORRECTIONS)
                db.execute("PRAGMA user_version=5")
            elif version in (1, 2, 3, 4):
                if version == 1:
                    db.execute("""CREATE TABLE study_attempts (
                        id TEXT PRIMARY KEY, card_id TEXT NOT NULL REFERENCES cards(id),
                        answer TEXT NOT NULL, created TEXT NOT NULL
                    )""")
                if version <= 2:
                    db.execute(SOURCE_CHECKS)
                if version <= 3:
                    db.execute(PERIOD_EVENTS)
                db.execute(SOURCE_CORRECTIONS)
                db.execute("PRAGMA user_version=5")
            elif version != 5:
                raise RuntimeError("数据库版本高于当前程序，请安装对应版本后重试。")

    @contextmanager
    def session(self, *, write=False):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def preference(self, name, default=None):
        with self.session() as db:
            row = db.execute("SELECT value FROM preferences WHERE name=?", (name,)).fetchone()
        return json.loads(row["value"]) if row else default

    def set_preference(self, name, value):
        with self.session(write=True) as db:
            db.execute("INSERT OR REPLACE INTO preferences VALUES (?,?)", (name, encode(value)))

    def backup(self, target):
        target = Path(target).expanduser().resolve()
        if target == self.path:
            raise ValueError("备份必须使用新文件。")
        target.touch(mode=0o600, exist_ok=False)
        backup = sqlite3.connect(target)
        try:
            with self.session() as db:
                db.backup(backup)
        except BaseException:
            backup.close()
            target.unlink()
            raise
        else:
            backup.close()
        return target
