"""程序核验；引文一致性与人工内容审查分别留痕。"""

import re
import unicodedata

from .knowledge import LEGAL, date_state
from .store import encode
from .validation import digest


COMPATIBLE = {
    "legal": LEGAL,
    "interpretation": LEGAL | {"case", "paper", "book"},
    "case": {"case"},
    "scholarship": {"paper", "book"},
    "fact": {"evidence"},
}
CONTESTABLE = {"legal", "interpretation", "inference", "scholarship"}
COURT_ID = re.compile(r"\(\d{4}\)\s*[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9]{0,35}\s*[0-9]{1,12}\s*号"
                      r"|指导性?案例\s*第?\s*\d+\s*号|\d{4}-\d+-\d+-\d+")
CHINESE_DIGITS = dict(zip("零一二三四五六七八九", range(10))) | {"〇": 0, "两": 2}
CHINESE_UNITS = {"十": 10, "百": 100, "千": 1_000, "万": 10_000}
NUMBER = rf"[{''.join(CHINESE_DIGITS)}{''.join(CHINESE_UNITS)}0-9]+"
ARTICLE_ID = re.compile(rf"第({NUMBER})条(?:之({NUMBER}))?")
LAW_NAMES = (
    "民事诉讼法", "刑事诉讼法", "行政诉讼法", "行政处罚法", "行政许可法", "行政复议法",
    "反不正当竞争法", "反垄断法", "消费者权益保护法", "个人信息保护法", "企业破产法",
    "劳动合同法", "著作权法", "民法典", "合同法", "劳动法", "公司法", "专利法", "商标法", "刑法", "宪法",
)
BOOK_TITLE = r"《((?:[^《》]|《[^《》]{1,95}》){2,100})》"
NAMED_LAW = re.compile(rf"(?:{BOOK_TITLE}|({'|'.join(LAW_NAMES)}))\s*({ARTICLE_ID.pattern})")
PRIOR_LAW = r"(?:旧法|当时的?法律(?:[,、]司法解释)?)"
PRIOR_LAW_CONDITIONS = (
    re.compile(PRIOR_LAW + r"(?:并)?(?:无规定|未规定|没有规定)"),
    re.compile(PRIOR_LAW + r"(?:已|仅)?有原则性规定"),
)


def whitespace(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", value))


def _article_number(number):
    if number is None:
        return None
    if len(number) > 12:
        return number
    if number.isascii() and number.isdecimal():
        return int(number)
    if all(char in CHINESE_DIGITS for char in number):
        return int("".join(str(CHINESE_DIGITS[char]) for char in number))
    total, digit, last_unit = 0, None, float("inf")
    for char in number:
        if char in CHINESE_DIGITS:
            if digit not in {None, 0}:
                return number
            digit = CHINESE_DIGITS[char]
            continue
        unit = CHINESE_UNITS.get(char)
        if unit is None or unit >= last_unit or (digit is None and char != "十") or digit == 0:
            return number
        total += (1 if digit is None else digit) * unit
        digit, last_unit = None, unit
    return total + (digit or 0)


def _article_key(match):
    return tuple(_article_number(value) for value in match.groups())


def _law_title(value):
    return whitespace(unicodedata.normalize("NFKC", value)).replace("〈", "《").replace("〉", "》")


def _case_identifier(value):
    identifier = whitespace(unicodedata.normalize("NFKC", value))
    return re.sub(r"^指导性?案例第?", "指导案例", identifier)


def _opposition_key(value):
    compact = re.sub(r"[，。；！？、,.!?;]", "", whitespace(value))
    return re.sub(r"(?:应当|应该|应)(?=(?:分别)?适用)", "", compact)


def dependency_cycles(claims):
    visiting, finished, cycles = set(), set(), set()

    def visit(claim_id, trail):
        if claim_id in visiting:
            cycles.update(trail[trail.index(claim_id):])
        elif claim_id in claims and claim_id not in finished:
            visiting.add(claim_id)
            for premise in claims[claim_id]["premises"]:
                visit(premise, trail + [claim_id])
            visiting.remove(claim_id)
            finished.add(claim_id)

    for claim_id in claims:
        visit(claim_id, [])
    return cycles


def verify(knowledge, draft, on_date, sections, db=None, kind=None, *, scope=None):
    if db is None:
        with knowledge.store.session() as connection:
            return verify(knowledge, draft, on_date, sections, connection, kind, scope=scope)
    issues, checked, links = [], [], []
    claims = {claim["id"]: claim for claim in draft["claims"]}
    countered = set()
    objections_by_claim = {}
    occupied = {claim["section"] for claim in claims.values()}

    def issue(code, detail, target=None):
        issues.append({"code": code, "detail": detail, "claim_id": target})

    if not claims:
        issue("empty_draft", "未填写任何可核验论点。")
    for missing in sections.keys() - occupied:
        issue("section_empty", f"缺少「{sections[missing]}」中的论点。")
    if draft["open_questions"]:
        issue("open_questions", "草稿仍有明确待查事项。")

    def check(citation, target, expected=None):
        passage = knowledge.passage(citation["passage_id"], db)
        reasons = []
        if passage and scope is not None and passage["source_id"] not in scope:
            passage = None
        if passage is None:
            reasons.append(("source_missing", "核验范围内没有这个片段。"))
        else:
            if passage["replacement_id"]:
                reasons.append(("source_corrected", "此示例来源已有校订版，请改引校订版并重新核对。"))
            if digest(passage["text"]) != passage["passage_hash"]:
                reasons.append(("integrity_failed", "片段的原文指纹不一致。"))
            if passage["category"] == "paper" and passage["publication_check"] in {"metadata_mismatch", "not_found"}:
                reasons.append(("publication_unresolved", "已有的 DOI 核对记录未能确认该论文来源。"))
            if not passage["attestation"]:
                reasons.append(("source_unattested", "来源尚无人工核对记录。"))
            if any(citation[key] != passage[key] for key in ("identifier", "version", "locator")):
                reasons.append(("metadata_mismatch", "来源标识、版本或原文定位不一致。"))
            quote = whitespace(citation["quote"])
            if len(quote) < 8 or quote not in whitespace(passage["text"]):
                reasons.append(("quote_mismatch", "引文至少须含 8 个非空白字符且是同一片段的原文。"))
            if expected is not None and passage["category"] not in expected:
                reasons.append(("wrong_source_type", "引用的来源类型无法承担该论点的主要依据。"))
            cited_on = on_date
            if citation.get("as_of") is not None:
                if citation["relation"] != "context" or passage["category"] not in LEGAL:
                    reasons.append(("invalid_comparison_date", "独立比较日期只允许用于背景性法律版本引文。"))
                else:
                    cited_on = citation["as_of"]
            if passage["category"] in LEGAL and date_state(passage, cited_on) != "effective":
                reasons.append(("ineffective_version", "该版本在核对日期未生效、已终止或效力日期未知。"))
        for code, detail in reasons:
            issue(code, detail, target)
        checked.append({"claim_id": target, "status": "unverified" if reasons else "matched",
                        "citation": citation, "passage_hash": passage["passage_hash"] if passage else None,
                        "category": passage["category"] if passage else None,
                        "effective_on": citation.get("as_of") or on_date,
                        "publication_check": passage["publication_check"] if passage else None,
                        "version_window": {key: passage[key] for key in ("start", "end", "attested_at")} if passage else None})
        if not reasons:
            links.append((target, citation["passage_id"], citation["quote"]))
        return passage if not reasons else None

    def check_inline(statement, passages, claim_id, *, opposition=False):
        prefix = "counter_" if opposition else ""
        subject = "反方或回应" if opposition else "论点"
        statement = unicodedata.normalize("NFKC", statement)
        case_refs = {_case_identifier(ref) for ref in COURT_ID.findall(statement)}
        case_ids = {_case_identifier(p["identifier"]) for p in passages if p["category"] == "case"}
        if case_refs - case_ids:
            issue(prefix + "case_identifier_unverified", f"{subject}中有未关联到可核对案例来源的案号。", claim_id)
        legal = {}
        for passage in passages:
            locator = ARTICLE_ID.fullmatch(whitespace(unicodedata.normalize("NFKC", passage["locator"])))
            if passage["category"] in LEGAL and locator:
                legal.setdefault(_article_key(locator), set()).update(
                    _law_title(value)
                    for value in (passage["identifier"], passage["title"], passage["title"].removeprefix("中华人民共和国")))
        for named in NAMED_LAW.finditer(statement):
            title = _law_title(named[1] or named[2])
            article = _article_key(ARTICLE_ID.fullmatch(named[3]))
            if title not in legal.get(article, ()):
                issue(prefix + "named_article_unverified", f"{subject}中的法名和条号没有匹配同一来源。", claim_id)
        if {_article_key(article) for article in ARTICLE_ID.finditer(statement)} - legal.keys():
            issue(prefix + "article_unverified", f"{subject}中有未关联到可核对法律原文的条号。", claim_id)

    for objection in draft["counterarguments"]:
        target = objection["claim_id"]
        if target not in claims:
            issue("broken_counterargument", "反方论证无对应论点。", target)
            continue
        if (_opposition_key(objection["position"]) == _opposition_key(claims[target]["text"])
                or _opposition_key(objection["response"]) == _opposition_key(objection["position"])):
            issue("counterargument_repetition", "反方立场或回应仅重复原文。", target)
        else:
            countered.add(target)
        evidence = [check(citation, target) for citation in objection["citations"]]
        objections_by_claim.setdefault(target, []).append((objection, [item for item in evidence if item]))

    for claim_id in sorted(dependency_cycles(claims)):
        issue("cyclic_evidence", "论点的前提链存在循环。", claim_id)

    for claim_id, claim in claims.items():
        matched = []
        conditions = {condition for condition in PRIOR_LAW_CONDITIONS if condition.search(whitespace(claim["text"]))}
        contradictory = False
        available = set(claim["premises"]) & claims.keys()
        if claim_id in available or available != set(claim["premises"]):
            issue("broken_premise", "论点前提缺失或引用自身。", claim_id)
        for citation in claim["citations"]:
            expected = COMPATIBLE.get(claim["kind"]) if citation["relation"] == "support" else None
            passage = check(citation, claim_id, expected)
            if passage and citation["relation"] == "support":
                matched.append(passage)
                if passage["category"] in LEGAL and len(conditions) == 1:
                    quote = whitespace(citation["quote"])
                    explicit = {condition for condition in PRIOR_LAW_CONDITIONS if condition.search(quote)}
                    if len(explicit) == 1 and explicit != conditions:
                        contradictory = True
        if contradictory:
            issue("prior_law_condition_mismatch", "主张所述的旧法规定状态与支撑引文的明示条件相矛盾。", claim_id)
        if claim["kind"] in COMPATIBLE and not matched:
            issue("unsupported_claim", "核心论点缺少同类型的可核对支撑引文。", claim_id)
        if claim["kind"] == "inference" and not available:
            issue("missing_premises", "模型推断必须指向有记录的前提。", claim_id)
        if claim["kind"] in CONTESTABLE and claim_id not in countered:
            issue("missing_counterargument", "该可争论论点缺少可审查的反方及回应。", claim_id)
        check_inline(claim["text"], matched, claim_id)
        for objection, evidence in objections_by_claim.get(claim_id, []):
            check_inline(objection["position"] + "\n" + objection["response"], matched + evidence, claim_id, opposition=True)
    if kind in {"reason", "document"} and claims and not any(c["kind"] in {"legal", "interpretation"} for c in claims.values()):
        issue("missing_legal_basis", "推理或文书缺少可核查的法律规范分析。")
    if kind == "research" and claims and not any(c["kind"] in {"scholarship", "interpretation"} for c in claims.values()):
        issue("missing_literature", "研究缺少可核查的文献或学说分析。")

    issues.sort(key=lambda entry: (entry["claim_id"] or "", entry["code"], entry["detail"]))
    report = {"status": "unverified" if issues else "awaiting_review",
              "date": on_date, "issues": issues, "citations": checked,
              "draft_hash": digest(encode(draft))}
    return report, links
