"""个人复习计划、独立练习与人工反馈。"""

import json
import re
from datetime import timedelta, date
from uuid import uuid4

from .store import encode, now
from .validation import choice, day, obj, sequence, text, today


GRADES = {"again": "未掌握", "hard": "部分掌握", "good": "掌握", "easy": "熟练"}
DEFAULT_PLAN = {"method": "主动回忆与间隔复习", "levels": {"basic": "基础", "advanced": "进阶"},
                "intervals": [1, 3, 7, 14, 30], "progress_grades": ["good", "easy"]}


def study_plan(raw):
    raw = obj(raw, "学习计划")
    levels = obj(raw.get("levels"), "知识层级")
    if not 1 <= len(levels) <= 20:
        raise ValueError("计划须定义 1 至 20 个知识层级。")
    levels = {text(key, "层级 ID", 50): text(value, "层级名称", 100) for key, value in levels.items()}
    intervals = sequence(raw.get("intervals"), "复习间隔", 25)
    if (not intervals or any(type(value) is not int or not 1 <= value <= 3650 for value in intervals)
            or intervals != sorted(set(intervals))):
        raise ValueError("复习间隔须为严格递增的 1 至 3650 天整数。")
    progress = sequence(raw.get("progress_grades", ["good", "easy"]), "推进条件", 4)
    if not progress:
        raise ValueError("请至少配置一个可推进的评价等级。")
    return {"method": text(raw.get("method"), "学习方法", 200), "levels": levels,
            "intervals": intervals, "progress_grades": [choice(value, GRADES, "推进条件") for value in progress]}


class Study:
    def __init__(self, store, knowledge):
        self.store, self.knowledge = store, knowledge

    def plan(self):
        return self.store.preference("study_plan", DEFAULT_PLAN)

    def add_card(self, raw):
        raw = obj(raw, "知识卡片")
        return self.add_cards([raw])[0]

    def add_cards(self, items):
        items = sequence(items, "知识卡片", 100)
        if not items:
            raise ValueError("至少需要一张知识卡片。")
        plan = self.plan()
        day_now = today().isoformat()
        entries = []
        for raw in items:
            raw = obj(raw, "知识卡片")
            question = text(raw.get("question"), "练习题", 5000)
            answer = text(raw.get("answer"), "参考答案", 10000)
            level = choice(raw.get("level") or next(iter(plan["levels"])), plan["levels"], "知识层级")
            source = text(raw.get("passage_id"), "来源片段", 80, optional=True) or None
            entries.append((uuid4().hex, question, answer, source, level, encode(plan), 0, day_now, now()))
        with self.store.session(write=True) as db:
            for entry in entries:
                if entry[3] and self.knowledge.passage(entry[3], db) is None:
                    raise LookupError("卡片的来源片段不存在。")
            db.executemany("INSERT INTO cards VALUES (?,?,?,?,?,?,?,?,?)", entries)
        return [entry[0] for entry in entries]

    def split(self, passage_id, level=None):
        passage = self.knowledge.passage(passage_id)
        if not passage:
            raise LookupError("来源片段不存在。")
        units = list(dict.fromkeys(fragment.strip() for fragment in re.findall(r"[^。！？；\n]+[。！？；]?", passage["text"])
                                   if 12 <= len(fragment.strip()) <= 600))[:24]
        if not units:
            raise ValueError("此片段没有可单独练习的句子，可从原文手动建立卡片。")
        items = []
        for index, unit in enumerate(units, 1):
            width = max(4, min(24, len(unit) // 2))
            offset = min(5, len(unit) - width)
            gap = unit[offset:offset + width]
            masked = unit.replace(gap, "____")
            items.append({"question": f"{passage['title']} · {passage['locator']} · 挖空 {index}\n{masked}",
                          "answer": unit, "passage_id": passage_id, "level": level})
        return self.add_cards(items)

    def cards(self, due_only=False):
        with self.store.session() as db:
            sql = "SELECT id,question,level,step,due,passage_id FROM cards"
            if due_only:
                sql += " WHERE due<=?"
            return [dict(row) for row in db.execute(sql + " ORDER BY due,rowid",
                                                    (today().isoformat(),) if due_only else ())]

    def attempt(self, key, raw):
        raw = obj(raw, "独立练习")
        answer = text(raw.get("answer"), "独立作答", 16000)
        attempt_id = text(raw.get("attempt_id") or uuid4().hex, "作答记录 ID", 80)
        with self.store.session(write=True) as db:
            card = db.execute("SELECT answer FROM cards WHERE id=?", (key,)).fetchone()
            if card is None:
                raise LookupError("卡片不存在。")
            prior = db.execute("SELECT card_id,answer FROM study_attempts WHERE id=?", (attempt_id,)).fetchone()
            if prior and tuple(prior) != (key, answer):
                raise ValueError("作答记录 ID 已使用。")
            if prior is None:
                db.execute("INSERT INTO study_attempts VALUES (?,?,?,?)", (attempt_id, key, answer, now()))
        return {"attempt_id": attempt_id, "reference": card["answer"]}

    def grade_attempt(self, key, raw):
        raw = obj(raw, "独立练习反馈")
        attempt_id = text(raw.get("attempt_id"), "作答记录 ID", 80)
        with self.store.session() as db:
            attempt = db.execute("SELECT answer FROM study_attempts WHERE id=? AND card_id=?",
                                 (attempt_id, key)).fetchone()
        if attempt is None:
            raise LookupError("找不到该卡片对应的独立作答。")
        return self.review(key, {"answer": attempt["answer"], "grade": raw.get("grade"),
                                 "reason": raw.get("reason"), "review_id": attempt_id})

    def review(self, key, raw):
        raw = obj(raw, "练习记录")
        answer = text(raw.get("answer"), "作答", 16000)
        grade = choice(raw.get("grade"), GRADES, "掌握程度")
        reason = text(raw.get("reason"), "反馈或错题归因", 3500)
        review_id = text(raw.get("review_id") or uuid4().hex, "复习记录 ID", 80)
        date_now = today()
        with self.store.session(write=True) as db:
            card = db.execute("SELECT * FROM cards WHERE id=?", (key,)).fetchone()
            if not card:
                raise LookupError("卡片不存在。")
            previous = db.execute("SELECT * FROM card_reviews WHERE id=?", (review_id,)).fetchone()
            if previous:
                if tuple(previous[name] for name in ("card_id", "answer", "grade", "reason")) != (key, answer, grade, reason):
                    raise ValueError("复习记录 ID 已用于其他作答。")
                return {"answer": card["answer"], "due": previous["next_due"], "id": review_id}
            plan = json.loads(card["plan"])
            due, step = card["due"], card["step"]
            if due <= date_now.isoformat():
                intervals = plan["intervals"]
                advance = grade in plan["progress_grades"]
                days = intervals[min(step, len(intervals) - 1)] if advance else intervals[0]
                due = (date_now + timedelta(days=days)).isoformat()
                step += advance and step < len(intervals) - 1
                db.execute("UPDATE cards SET step=?,due=? WHERE id=?", (step, due, key))
            db.execute("INSERT INTO card_reviews VALUES (?,?,?,?,?,?,?,?)",
                       (review_id, key, answer, grade, reason, now(), card["due"], due))
            return {"answer": card["answer"], "due": due, "id": review_id}

    def diagnosis(self):
        with self.store.session() as db:
            results = db.execute("""
                SELECT c.id,c.question,c.level,c.due,r.grade,r.reason,r.created
                FROM cards c LEFT JOIN card_reviews r ON r.id=(
                    SELECT cr.id FROM card_reviews cr WHERE cr.card_id=c.id ORDER BY cr.rowid DESC LIMIT 1
                ) ORDER BY c.due,c.rowid
            """)
            cards = [dict(row) for row in results]
            history = [dict(row) for row in db.execute(
                "SELECT card_id,grade,reason,created,previous_due,next_due FROM card_reviews ORDER BY rowid DESC LIMIT 200")]
        return {"cards": cards, "history": history, "weak": [row for row in cards if row["grade"] in {"again", "hard"}]}
