"""来源、全文搜索和版本选择。"""

import json
import re
import sqlite3
import unicodedata
from urllib.parse import urlsplit

from .documents import MAX_PASSAGES, extract_isolated
from .store import now
from .validation import choice, day, digest, obj, sequence, text, today


CATEGORIES = {
    "law": "法律法规", "interpretation": "司法解释", "case": "案例",
    "paper": "学术文献", "book": "教材讲义", "note": "个人笔记",
    "evidence": "事实或证据材料", "exam": "题库",
}
LEGAL = {"law", "interpretation"}
CITABLE = LEGAL | {"case", "paper", "book", "evidence", "exam"}
PASSAGE_SQL = """
SELECT p.id, p.locator, p.text, p.fingerprint AS passage_hash,
       s.id AS source_id, s.title, s.category, s.identifier, s.version,
       s.start, s.end, s.publisher, s.url, s.fingerprint AS source_hash,
       s.attestation, s.attested_at, sc.status AS publication_check, sr.replacement_id
FROM passages p JOIN sources s ON p.source_id = s.id
LEFT JOIN source_checks sc ON sc.source_id = s.id
LEFT JOIN source_corrections sr ON sr.source_id = s.id
"""
TOKEN = re.compile(r"[\u3400-\u9fff]+|[a-z0-9]+")
NOISE = frozenset("的与和或及在为有了与并而按是等之将一种根据是否如何分析什么")


def tokens(value):
    output = []
    for run in TOKEN.findall(unicodedata.normalize("NFKC", value).lower()):
        if run.isascii():
            output.append(run[:80])
        else:
            output.extend(run)
            output.extend(run[index:index + 2] for index in range(len(run) - 1))
    return output


def date_state(row, on_date):
    if row["category"] not in LEGAL:
        return "not_applicable"
    if not row["start"]:
        return "unknown"
    if on_date < row["start"]:
        return "future"
    if row["end"] and on_date >= row["end"]:
        return "historical"
    return "effective"


class Knowledge:
    def __init__(self, store):
        self.store = store

    def import_source(self, metadata, passages, fingerprint=None):
        data = obj(metadata, "来源")
        category = choice(data.get("category"), CATEGORIES, "来源类型")
        title = text(data.get("title"), "标题", 250)
        identifier = text(data.get("identifier") or title, "来源标识", 250)
        version = text(data.get("version") or ("本地导入" if category not in LEGAL else ""), "版本", 150)
        start = day(data.get("start"), "施行日", optional=True)
        end = day(data.get("end"), "终止日", optional=True)
        if end and (not start or start >= end):
            raise ValueError("终止日必须晚于施行日。")
        if (start or end) and category not in LEGAL:
            raise ValueError("仅法律规范使用生效区间。")
        publisher = text(data.get("publisher"), "发布机构", 250, optional=True)
        url = text(data.get("url"), "出处链接", 1000, optional=True)
        if url:
            address = urlsplit(url)
            if address.scheme not in {"http", "https"} or not address.hostname or address.username or address.password:
                raise ValueError("出处必须是无凭证的 HTTP(S) 链接。")
        if not passages or len(passages) > MAX_PASSAGES:
            raise ValueError("来源必须包含 1 至 5000 个片段。")
        clean = [(text(label, "定位", 140), text(value, "片段", 12000)) for label, value in passages]
        if sum(len(value) for _, value in clean) > 1_500_000:
            raise ValueError("来源片段总长度超过 150 万字。")
        if len({label for label, _ in clean}) != len(clean):
            raise ValueError("同一来源的定位必须唯一。")
        encoded = json.dumps(clean, ensure_ascii=False)
        fingerprint = fingerprint or digest(encoded)
        source_id = digest(json.dumps([category, identifier, version], ensure_ascii=False))
        with self.store.session(write=True) as db:
            existing = db.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
            if existing:
                expected = (title, publisher, url, fingerprint)
                values = tuple(existing[key] for key in ("title", "publisher", "url", "fingerprint"))
                periods = {(existing["start"], existing["end"])}
                for event in db.execute("""SELECT previous_start,previous_end,next_start,next_end
                                           FROM source_period_events WHERE source_id=?""", (source_id,)):
                    periods.update({(event[0], event[1]), (event[2], event[3])})
                stored = [tuple(row) for row in db.execute(
                    "SELECT locator,text FROM passages WHERE source_id=? ORDER BY rowid", (source_id,))]
                if expected != values or clean != stored or (start, end) not in periods:
                    raise ValueError("此来源版本已有不同的内容或元数据，请以独立版本导入。")
                return source_id
            db.execute(
                "INSERT INTO sources VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
                (source_id, title, category, identifier, version, start, end, publisher, url, fingerprint, now()),
            )
            for label, value in clean:
                passage_id = digest(source_id + "\0" + label)
                db.execute("INSERT INTO passages VALUES (?,?,?,?,?)", (passage_id, source_id, label, value, digest(value)))
                db.execute("INSERT INTO passage_index VALUES (?,?)",
                           (passage_id, " ".join(tokens(f"{title} {identifier} {label} {value}"))))
        return source_id

    def import_file(self, name, raw, metadata):
        data = obj(metadata, "来源")
        category = choice(data.get("category"), CATEGORIES, "来源类型")
        return self.import_source(data, extract_isolated(name, raw, category), digest(raw))

    def import_bundle(self, record):
        record = obj(record, "来源包")
        passages = [obj(item, "片段") for item in sequence(record.get("passages"), "片段", MAX_PASSAGES)]
        return self.import_source(record.get("metadata"), [(item.get("locator"), item.get("text")) for item in passages])

    def starter_needs_correction(self, correction):
        with self.store.session() as db:
            return db.execute("""SELECT 1 FROM sources s LEFT JOIN source_corrections sr ON sr.source_id=s.id
                WHERE s.id=? AND s.fingerprint=? AND sr.source_id IS NULL""",
                (correction["source_id"], correction["fingerprint"])).fetchone() is not None

    def record_starter_correction(self, correction, replacement_id):
        with self.store.session(write=True) as db:
            db.execute("""INSERT OR IGNORE INTO source_corrections
                SELECT id,? FROM sources WHERE id=? AND fingerprint=?""",
                (replacement_id, correction["source_id"], correction["fingerprint"]))

    def attest(self, source_id, note, *, expected_period=None):
        note = text(note, "人工来源核对说明", 3500)
        with self.store.session(write=True) as db:
            row = db.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
            if row is None:
                raise LookupError("来源不存在。")
            if db.execute("SELECT 1 FROM source_corrections WHERE source_id=?", (source_id,)).fetchone():
                raise ValueError("此示例摘录已有校订版，请核对校订后的版本。")
            if expected_period is not None:
                if row["attestation"] or (row["start"], row["end"]) != expected_period or db.execute(
                        "SELECT 1 FROM source_period_events WHERE source_id=? LIMIT 1", (source_id,)).fetchone():
                    return
            if row["category"] in LEGAL | {"case", "paper", "book", "exam"} and not (row["publisher"] and row["url"]):
                raise ValueError("人工核对前须提供出版或发布机构及出处链接。")
            if row["category"] in LEGAL:
                if not row["start"]:
                    raise ValueError("法律来源缺少已核对的施行日。")
                overlap = db.execute("""
                    SELECT id FROM sources
                    WHERE category=? AND identifier=? AND id<>? AND attestation IS NOT NULL
                      AND id NOT IN (SELECT source_id FROM source_corrections)
                      AND COALESCE(end,'9999-12-31')>? AND start<COALESCE(?,'9999-12-31')
                """, (row["category"], row["identifier"], source_id, row["start"], row["end"])).fetchone()
                if overlap:
                    raise ValueError("该法律标识已有有效期重叠的已核对版本。")
            db.execute("UPDATE sources SET attestation=?,attested_at=? WHERE id=?", (note, now(), source_id))

    def revise_period(self, source_id, *, start, end, note):
        start = day(start, "施行日")
        end = day(end, "终止日", optional=True)
        note = text(note, "效力变更出处与说明", 3500)
        if end and start >= end:
            raise ValueError("终止日必须晚于施行日。")
        with self.store.session(write=True) as db:
            row = db.execute("SELECT category,start,end FROM sources WHERE id=?", (source_id,)).fetchone()
            if row is None:
                raise LookupError("来源不存在。")
            if row["category"] not in LEGAL:
                raise ValueError("仅法律规范有需要调整的时间效力。")
            if (row["start"], row["end"]) == (start, end):
                return
            db.execute("""INSERT INTO source_period_events
                (source_id,previous_start,previous_end,next_start,next_end,note,created) VALUES (?,?,?,?,?,?,?)""",
                (source_id, row["start"], row["end"], start, end, note, now()))
            db.execute("""UPDATE sources SET start=?,end=?,attestation=NULL,attested_at=NULL WHERE id=?""",
                       (start, end, source_id))

    def periods(self, source_id):
        with self.store.session() as db:
            return [dict(row) for row in db.execute("SELECT * FROM source_period_events WHERE source_id=? ORDER BY id",
                                                     (source_id,))]

    def list_sources(self):
        with self.store.session() as db:
            return [dict(row) for row in db.execute("""
                SELECT s.*, sc.status AS publication_check, sc.checked_at AS publication_checked_at, sr.replacement_id
                FROM sources s LEFT JOIN source_checks sc ON sc.source_id=s.id
                LEFT JOIN source_corrections sr ON sr.source_id=s.id
                ORDER BY s.imported DESC,s.rowid DESC
            """)]

    def source(self, source_id):
        with self.store.session() as db:
            row = db.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
        if row is None:
            raise LookupError("来源不存在。")
        return dict(row)

    def passage(self, passage_id, db=None):
        if db is None:
            with self.store.session() as db:
                return self.passage(passage_id, db)
        row = db.execute(PASSAGE_SQL + " WHERE p.id=?", (passage_id,)).fetchone()
        return dict(row) if row else None

    def source_passages(self, source_id):
        with self.store.session() as db:
            return [dict(row) for row in db.execute(PASSAGE_SQL + " WHERE s.id=? ORDER BY p.rowid", (source_id,))]

    def revision(self, db=None):
        if db is None:
            with self.store.session() as db:
                return self.revision(db)
        rows = db.execute("""SELECT s.id,s.fingerprint,s.attestation,s.start,s.end,sr.replacement_id
            FROM sources s LEFT JOIN source_corrections sr ON sr.source_id=s.id ORDER BY s.id""").fetchall()
        return digest(json.dumps([tuple(row) for row in rows], ensure_ascii=False))

    def search(self, query, *, on_date=None, historical=False, category=None, limit=10, source_ids=None, db=None):
        if db is None:
            with self.store.session() as connection:
                return self.search(query, on_date=on_date, historical=historical, category=category,
                                   limit=limit, source_ids=source_ids, db=connection)
        query = text(query, "检索式", 500)
        on_date = day(on_date or today().isoformat())
        if category:
            choice(category, CATEGORIES, "来源类型")
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("结果数量应在 1 至 50 之间。")
        words = list(dict.fromkeys(token for token in tokens(query) if token not in NOISE))
        words = sorted(words, key=len, reverse=True)[:90]
        if not words:
            return []
        match_expression = " OR ".join(f'"{word}"' for word in words)
        conditions = ["passage_index MATCH ?", "sr.replacement_id IS NULL"]
        params = [match_expression]
        if not historical:
            conditions.append("(s.category NOT IN ('law','interpretation') OR (s.start <= ? AND (s.end IS NULL OR s.end > ?)) OR s.start IS NULL)")
            params.extend([on_date, on_date])
        if category:
            conditions.append("s.category=?")
            params.append(category)
        if source_ids is not None:
            if not source_ids:
                return []
            conditions.append(f"s.id IN ({','.join('?' for _ in source_ids)})")
            params.extend(source_ids)
        ordering = "bm25(passage_index), p.rowid"
        if len(query) >= 4:
            ordering = "CASE WHEN instr(lower(p.text), lower(?)) > 0 THEN 0 ELSE 1 END, " + ordering
            params.append(query)
        params.append(limit)
        sql = (PASSAGE_SQL + " JOIN passage_index ON passage_index.id=p.id WHERE "
               + " AND ".join(conditions) + f" ORDER BY {ordering} LIMIT ?")
        try:
            return [dict(row, date_state=date_state(row, on_date)) for row in db.execute(sql, params)]
        except sqlite3.OperationalError as error:
            raise RuntimeError("全文检索失败。") from error
