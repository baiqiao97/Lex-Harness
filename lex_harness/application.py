"""命令行、Web 与原生插件共用的服务边界。"""

import json
import re
from importlib import resources

from .knowledge import Knowledge
from .model import Model, SemanticIndex, configuration
from .research import Research
from .store import Store
from .study import Study, study_plan
from .tasks import Tasks
from .validation import obj, text
from .workflows import TEMPLATES


class Application:
    def __init__(self, directory):
        self.store = Store(directory)
        self.knowledge = Knowledge(self.store)
        self.research = Research(self.store, self.knowledge)
        self.study = Study(self.store, self.knowledge)
        self.tasks = Tasks(self.store, self.knowledge, self.research)
        self._load_starter(corrections_only=True)

    def settings(self):
        return {"model": configuration(self.store.preference("model", {})),
                "study_plan": self.study.plan(), "templates": self.store.preference("templates", {})}

    def configure(self, raw):
        settings = obj(raw, "配置")
        clean = {}
        if "model" in settings:
            clean["model"] = configuration(settings["model"])
        if "study_plan" in settings:
            clean["study_plan"] = study_plan(settings["study_plan"])
        if "templates" in settings:
            templates = obj(settings["templates"], "模板配置")
            if templates.keys() - TEMPLATES.keys():
                raise ValueError("模板配置包含未知文书类型。")
            clean["templates"] = {}
            for key, sections in templates.items():
                sections = obj(sections, "文书章节")
                if not 3 <= len(sections) <= 15 or any(not re.fullmatch(r"[a-z][a-z0-9_]{0,30}", section) for section in sections):
                    raise ValueError("每套模板须包含 3 至 15 个由小写字母开头的 ASCII 章节键。")
                clean["templates"][key] = {name: text(label, "章节名", 90) for name, label in sections.items()}
        with self.store.session(write=True) as db:
            from .store import encode
            db.executemany("INSERT OR REPLACE INTO preferences VALUES (?,?)",
                           [(name, encode(value)) for name, value in clean.items()])
        return self.settings()

    def semantic(self):
        return SemanticIndex(self.knowledge, Model(self.store.preference("model", {})))

    def load_public_starter(self):
        return self._load_starter()

    def _load_starter(self, *, corrections_only=False):
        folder = resources.files("lex_harness").joinpath("resources")
        entries = json.loads(folder.joinpath("public-sources.json").read_text(encoding="utf-8"))
        results = []
        for entry in entries:
            correction = entry.get("corrects")
            pending = correction and self.knowledge.starter_needs_correction(correction)
            if corrections_only and not pending:
                continue
            identifier = self.knowledge.import_bundle(entry)
            if pending:
                self.knowledge.record_starter_correction(correction, identifier)
            if entry.get("provenance"):
                metadata = entry["metadata"]
                self.knowledge.attest(identifier, entry["provenance"],
                                      expected_period=(metadata.get("start"), metadata.get("end")))
            results.append(identifier)
        return results
