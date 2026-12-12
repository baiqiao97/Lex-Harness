"""法学方法、文书模板和统一草稿结构。"""

from .validation import choice, day, obj, sequence, text


METHODS = {
    "civil": ("请求权基础", {"issues": "争点与请求", "relationships": "主体与民事法律关系",
        "elements": "请求权基础、构成要件与涵摄", "defenses": "抗辩、消灭事由与时效", "result": "分项结论"}),
    "criminal": ("犯罪构成四要件", {"issues": "争点与候选罪名", "object": "犯罪客体",
        "objective": "客观方面、因果关系与证据", "subject": "犯罪主体", "subjective": "主观方面",
        "defenses": "违法阻却、责任、竞合及反证", "result": "分项结论"}),
    "administrative": ("行政法律关系", {"issues": "争点、行政行为与主体", "authority": "职权和法律依据",
        "process": "事实、程序与裁量", "remedy": "救济、管辖与期间", "result": "结论"}),
    "procedure": ("诉讼法分析", {"issues": "诉讼请求与争点", "jurisdiction": "当事人及管辖",
        "proof": "举证责任、证明标准与证据", "timeline": "程序节点及期间", "result": "程序结论"}),
    "economic": ("经济法分析", {"issues": "主体、行为与争点", "market": "相关市场与监管框架",
        "elements": "构成要件、涵摄与证据", "defenses": "例外、抗辩与规制后果", "result": "结论"}),
    "interpretation": ("法律解释与规范冲突", {"issues": "解释对象与歧义", "text": "文义与体系解释",
        "purpose": "历史与目的解释", "time": "位阶、特别法、新旧法与过渡规定", "result": "竞争解释与结论"}),
    "argument": ("争点与论证重建", {"issues": "争点及待证命题", "argument": "前提、规则、涵摄和结论",
        "positions": "相反观点及前提", "rebuttal": "反方论证与回应", "result": "结论及限制"}),
}

TEMPLATES = {
    "opinion": ("法律意见书", {"facts": "委托事项与事实", "evidence": "证据及限制", "law": "法律依据",
        "analysis": "法律分析及反方", "result": "结论与保留"}),
    "complaint": ("民事起诉状", {"parties": "当事人", "requests": "诉讼请求", "facts": "事实",
        "evidence": "证据及来源", "law": "法律依据", "analysis": "事实、理由及司法管辖",
        "court": "受诉法院、落款与附件"}),
    "defense": ("答辩状", {"parties": "当事人", "requests": "答辩请求", "facts": "事实与争议",
        "evidence": "证据及来源", "law": "法律依据", "analysis": "答辩理由与反方",
        "court": "受诉法院、落款与附件"}),
    "case_report": ("案例分析报告", {"facts": "案情及程序", "evidence": "证据", "issues": "争点",
        "law": "规则及涵摄", "result": "评析与结论"}),
    "research_report": ("研究报告", {"issues": "研究问题与方法", "literature": "文献与资料",
        "evidence": "证据", "analysis": "论证和反论证", "result": "结论及限制"}),
    "paper": ("学术论文", {"abstract": "摘要及关键词", "issues": "引言与方法", "literature": "文献综述",
        "analysis": "主要论证、反驳与证据", "result": "结论", "references": "参考文献"}),
}

RESEARCH = {"scope": "问题界定与方法", "literature": "检索、筛选及文献比较", "chain": "论点与证据链",
            "counter": "反方论证及回应", "result": "结论及后续资料"}
STUDY = {"recall": "知识点与主动回忆", "diagnosis": "错因和知识缺口", "references": "教材、讲义与题库",
         "plan": "复习反馈"}

KINDS = {"reason": "法律推理", "research": "法学研究", "document": "法律文书", "study": "法学学习"}
CLAIM_KINDS = {"legal", "case", "scholarship", "fact", "inference", "interpretation"}
RELATIONS = {"support", "oppose", "context"}


def classify(question):
    if any(keyword in question for keyword in ("起诉状", "答辩状", "意见书", "撰写文书")):
        return "document"
    if any(keyword in question for keyword in ("综述", "论文", "文献", "研究课题", "学说比较")):
        return "research"
    if any(keyword in question for keyword in ("复习", "练习", "错题", "记忆", "测验")):
        return "study"
    return "reason"


def infer_method(question):
    for method, markers in (
        ("criminal", ("犯罪", "罪名", "刑法", "故意伤害")),
        ("procedure", ("管辖", "诉讼期间", "举证责任", "诉讼法")),
        ("administrative", ("行政行为", "行政复议", "行政处罚", "行政诉讼")),
        ("economic", ("反垄断", "市场支配", "反不正当竞争", "经济法")),
        ("interpretation", ("时际", "新旧法", "解释方法", "规范冲突")),
    ):
        if any(marker in question for marker in markers):
            return method
    return "civil"


def sections_for(kind, options):
    if options.get("section_snapshot"):
        return options["section_snapshot"]
    if kind == "reason":
        return METHODS[options["method"]][1]
    if kind == "document":
        return options.get("sections") or TEMPLATES[options["template"]][1]
    return RESEARCH if kind == "research" else STUDY


def _citation(raw):
    raw = obj(raw, "引用")
    return {
        "passage_id": text(raw.get("passage_id"), "片段 ID", 80),
        "quote": text(raw.get("quote"), "引文", 3500),
        "identifier": text(raw.get("identifier"), "来源标识", 250),
        "version": text(raw.get("version"), "来源版本", 150),
        "locator": text(raw.get("locator"), "原文定位", 140),
        "relation": choice(raw.get("relation", "support"), RELATIONS, "引用关系"),
        "as_of": day(raw.get("as_of"), "历史原文比较日期", optional=True),
    }


def normalize_draft(raw, sections):
    raw = obj(raw, "草稿")
    ids = set()
    claims = []
    for item in sequence(raw.get("claims"), "论点", 40):
        claim = obj(item, "论点")
        claim_id = text(claim.get("id"), "论点 ID", 60)
        if claim_id in ids:
            raise ValueError("论点 ID 重复。")
        ids.add(claim_id)
        claims.append({
            "id": claim_id,
            "kind": choice(claim.get("kind"), CLAIM_KINDS, "论点性质"),
            "text": text(claim.get("text"), "论点内容", 4000),
            "section": choice(claim.get("section"), sections, "论点所在章节"),
            "citations": [_citation(c) for c in sequence(claim.get("citations", []), "论点引用", 10)],
            "premises": [text(v, "前提 ID", 60) for v in sequence(claim.get("premises", []), "论点前提", 12)],
        })
    counterarguments = []
    for item in sequence(raw.get("counterarguments", []), "反方论证", 20):
        item = obj(item, "反方论证")
        counterarguments.append({
            "claim_id": text(item.get("claim_id"), "被反驳论点 ID", 60),
            "position": text(item.get("position"), "相反立场", 2400),
            "response": text(item.get("response"), "回应", 2400),
            "citations": [_citation(c) for c in sequence(item.get("citations", []), "反方引用", 10)],
        })
    out = {
        "claims": claims,
        "counterarguments": counterarguments,
        "assumptions": [text(v, "假设", 1500) for v in sequence(raw.get("assumptions", []), "假设", 30)],
        "open_questions": [text(v, "待查事项", 1500) for v in sequence(raw.get("open_questions", []), "待查事项", 30)],
    }

    if "proof_assertions" in raw:
        from .proof import STATUSES
        out["proof_assertions"] = []
        for value in sequence(raw["proof_assertions"], "结构化结论", 16):
            value = obj(value, "结构化结论")
            if set(value) != {"effect", "claim_id", "status"}:
                raise ValueError("结构化结论字段无效。")
            out["proof_assertions"].append({"effect": text(value["effect"], "证明义务", 100),
                "claim_id": text(value["claim_id"], "论点 ID", 60),
                "status": choice(value["status"], STATUSES, "条件化结论")})
    return out


def offline_draft(context):
    questions = ["根据原文写出待核验论点，并记录事实、来源和反方理由。"]
    if not context["evidence"]:
        questions.insert(0, "当前知识库中没有匹配资料。")
    return {"claims": [], "counterarguments": [], "assumptions": [], "open_questions": questions}
