"""仅本机默认启动的中文界面和 JSON 接口。"""

import base64
import binascii
import json
import logging
import secrets
import threading
from concurrent.futures import CancelledError, ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import parse_qs, urlsplit

from .bibliography import check_publication
from .documents import MAX_BYTES
from .knowledge import CATEGORIES
from .model import ModelError
from .research import STAGES
from .store import encode
from .study import GRADES
from .tasks import BusyTask, STATE_LABELS
from .validation import choice, obj, today
from .workflows import KINDS, METHODS, TEMPLATES


LOG = logging.getLogger(__name__)
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/styles.css": ("styles.css", "text/css"), "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
          "/pwa.js": ("pwa.js", "text/javascript"), "/service-worker.js": ("service-worker.js", "text/javascript"),
          "/offline.html": ("offline.html", "text/html"),
          "/icon-192.png": ("icon-192.png", "image/png"), "/icon-512.png": ("icon-512.png", "image/png")}
MAX_REQUEST = MAX_BYTES * 4 // 3 + 4096


class ApiServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, app, preview_host=None, *, mobile=None):
        self.app = app
        self.preview_host = preview_host
        self.mobile = mobile
        self.csrf = secrets.token_urlsafe(24)
        self.worker = ThreadPoolExecutor(max_workers=2, thread_name_prefix="lex-worker")
        self.pending = set()
        self.lock = threading.Lock()
        super().__init__(address, Handler)

    def submit(self, key):
        with self.lock:
            if key in self.pending:
                return
            if len(self.pending) >= 48:
                raise BusyTask("任务队列已满，请稍后从任务列表继续。")
            self.pending.add(key)
        future = self.worker.submit(self.app.tasks.run, key)
        def finish(result):
            try:
                result.result()
            except (BusyTask, CancelledError):
                pass
            except Exception:
                LOG.exception("任务执行器异常")
            finally:
                with self.lock:
                    self.pending.discard(key)
        future.add_done_callback(finish)

    def server_close(self):
        super().server_close()
        self.worker.shutdown(wait=True, cancel_futures=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "LexHarness"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(25)

    def log_request(self, code="-", size="-"):
        LOG.debug("HTTP %s %s", self.command, code)

    def _output(self, status, data, mime, *, attachment=None, cookie=None, location=None):
        self.send_response(status)
        self.send_header("Content-Type", mime if mime.startswith("image/") else mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "connect-src 'self'; img-src 'self'; manifest-src 'self'; worker-src 'self'; "
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin" if self.server.mobile and mime == "text/html" else "no-referrer")
        if attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        if cookie:
            self.send_header("Set-Cookie", cookie)
        if location:
            self.send_header("Location", location)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, value):
        self._output(status, encode(value).encode("utf-8"), "application/json")

    def _guard(self, mutate, *, mobile_auth=False):
        host = self.headers.get("Host", "").lower()
        port = self.server.server_port
        mobile = self.server.mobile
        localhost = {f"localhost:{port}", f"127.0.0.1:{port}"}
        remote = self.server.preview_host
        allowed = {mobile.authority(port)} if mobile else localhost | ({remote} if remote else set())
        if host not in allowed:
            self._json(403, {"error": "请求主机未获授权。"})
            return False
        if not mutate:
            return True
        origin = self.headers.get("Origin")
        if mobile and origin != "https://" + host:
            self._json(403, {"error": "手机入口只接收本站请求。"})
            return False
        if mobile_auth:
            return True
        origins = {"http://" + host} if host in localhost else set()
        if remote:
            origins.add("https://" + remote)
        if mobile:
            origins.add("https://" + host)
        if (not secrets.compare_digest(self.headers.get("X-Lex-Request", ""), self.server.csrf)
                or (origin and origin not in origins)):
            self._json(403, {"error": "请求来源或会话校验无效。"})
            return False
        return True

    def do_GET(self):
        self._dispatch(False)

    def do_POST(self):
        self._dispatch(True)

    def _asset(self, name, mime, status=200):
        data = resources.files("lex_harness").joinpath("web", name).read_bytes()
        self._output(status, data, mime)

    def _sign_in(self, mobile, previous):
        length = int(self.headers.get("Content-Length", "0"))
        if (self.headers.get("Transfer-Encoding") or not 1 <= length <= 256
                or self.headers.get_content_type() != "application/x-www-form-urlencoded"):
            raise ValueError("配对表单无效。")
        try:
            fields = parse_qs(self.rfile.read(length).decode("ascii"), max_num_fields=1)
        except UnicodeDecodeError:
            raise ValueError("配对表单编码无效。") from None
        token = mobile.sign_in(fields.get("code", [""])[0], previous)
        if token:
            self._output(303, b"", "text/plain", cookie=mobile.cookie(token), location="/")
        else:
            self._output(303, b"", "text/plain", location="/?pairing=failed")

    def _dispatch(self, mutate):
        try:
            target = urlsplit(self.path)
            if target.scheme or target.netloc:
                raise LookupError("页面不存在。")
            mobile = self.server.mobile
            mobile_auth = bool(mobile and mutate and target.path in {"/mobile/login", "/mobile/logout"})
            if not self._guard(mutate, mobile_auth=mobile_auth):
                return
            if mobile:
                token = mobile.cookie_token(self.headers.get("Cookie"))
                if mobile_auth:
                    if target.path.endswith("/login"):
                        self._sign_in(mobile, token)
                    else:
                        mobile.sign_out(token)
                        self._output(303, b"", "text/plain", cookie=mobile.cookie(), location="/")
                    return
                if not mobile.active(token):
                    if not mutate and target.path == "/":
                        self._asset("mobile-login.html", "text/html")
                        return
                    if mutate or target.path not in STATIC:
                        self._json(401, {"error": "请先配对此手机。"})
                        return
            if not mutate and target.path in STATIC:
                self._asset(*STATIC[target.path])
                return
            parts = [part for part in target.path.split("/") if part]
            if not parts or parts[0] != "api":
                raise LookupError("页面不存在。")
            if mutate:
                if self.headers.get("Transfer-Encoding") or self.headers.get_content_type() != "application/json":
                    raise ValueError("请求须以带 Content-Length 的 JSON 发送。")
                length = int(self.headers.get("Content-Length", "0"))
                if not 1 <= length <= MAX_REQUEST:
                    raise ValueError("请求长度无效或超过上限。")
                try:
                    raw = obj(json.loads(self.rfile.read(length)), "请求")
                except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
                    raise ValueError("无法解析请求 JSON。") from None
                result = self._post(parts[1:], raw)
            else:
                result = self._get(parts[1:], parse_qs(target.query, max_num_fields=20))
            if isinstance(result, tuple):
                body, mime, filename = result
                self._output(200, body.encode("utf-8"), mime, attachment=filename)
            else:
                self._json(200, result)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except LookupError as error:
            self._json(404, {"error": str(error)})
        except BusyTask as error:
            self._json(409, {"error": str(error)})
        except (ValueError, ModelError) as error:
            self._json(400, {"error": str(error)})
        except Exception:
            LOG.exception("处理请求失败")
            self._json(500, {"error": "处理失败。请查看服务日志。"})

    def _get(self, route, params):
        app = self.server.app
        if route == ["session"]:
            return {"csrf": self.server.csrf, "date": today().isoformat(), "kinds": KINDS,
                    "categories": CATEGORIES, "methods": {key: value[0] for key, value in METHODS.items()},
                    "templates": {key: value[0] for key, value in TEMPLATES.items()},
                    "stages": STAGES, "grades": GRADES, "states": dict(STATE_LABELS, interrupted="已中断"),
                    "preview": bool(self.server.preview_host), "mobile": self.server.mobile is not None}
        if route == ["settings"]:
            return app.settings()
        if route == ["sources"]:
            return app.knowledge.list_sources()
        if route == ["tasks"]:
            return app.tasks.list()
        if route == ["projects"]:
            return app.research.list()
        if route == ["study", "cards"]:
            return app.study.cards(params.get("due") == ["1"])
        if route == ["study", "diagnosis"]:
            return app.study.diagnosis()
        if len(route) == 2:
            collection, key = route
            if collection == "tasks":
                return app.tasks.get(key)
            if collection == "sources":
                return app.knowledge.source_passages(key)
            if collection == "projects":
                return app.research.detail(key)
        if len(route) == 3 and route[0] == "sources" and route[2] == "period":
            app.knowledge.source(route[1])
            return app.knowledge.periods(route[1])
        if len(route) == 3 and route[2] == "export":
            if route[0] == "tasks":
                return app.tasks.render(route[1]), "text/markdown", "lex-task.md"
            if route[0] == "projects":
                project = app.research.detail(route[1])
                project["outputs"] = {}
                for task in project["tasks"]:
                    detail = app.tasks.get(task["id"])
                    if detail["draft"] is not None:
                        project["outputs"][task["id"]] = {"state": detail["state"], "audit": detail["audit"],
                              "review": detail["review"], "markdown": app.tasks.render(task["id"])}
                return encode(project), "application/json", "lex-research.json"
        raise LookupError("接口不存在。")

    def _post(self, route, data):
        app = self.server.app
        if route == ["settings"]:
            if self.server.preview_host and "model" in data:
                raise ValueError("预览实例仅使用离线方式。")
            return app.configure(data)
        if route == ["search"]:
            mode = choice(data.get("mode", "fulltext"), {"fulltext", "semantic"}, "检索方式")
            historic = data.get("historical", False)
            if type(historic) is not bool:
                raise ValueError("历史版本选项须为布尔值。")
            category = data.get("category") or None
            if category:
                choice(category, CATEGORIES, "来源类型")
            if mode == "semantic":
                return app.semantic().search(data.get("query"), data.get("date"), historical=historic, category=category)
            return app.knowledge.search(data.get("query"), on_date=data.get("date"), historical=historic, category=category)
        if route == ["index"]:
            if self.server.preview_host:
                raise ValueError("预览实例仅使用离线方式。")
            return {"indexed": app.semantic().update(data.get("maximum", 256))}
        if route == ["sources", "starter"]:
            return {"ids": app.load_public_starter()}
        if route == ["sources", "bundle"]:
            return {"id": app.knowledge.import_bundle(data)}
        if route == ["sources", "file"]:
            try:
                raw = base64.b64decode(data.get("base64", ""), validate=True)
            except (binascii.Error, ValueError, TypeError):
                raise ValueError("文件传输编码无效。") from None
            return {"id": app.knowledge.import_file(data.get("filename", ""), raw, data.get("metadata"))}
        if route == ["tasks"]:
            if self.server.preview_host and data.get("backend") == "model":
                raise ValueError("预览实例仅使用离线方式。")
            key = app.tasks.create(data)
            self.server.submit(key)
            return {"id": key}
        if route == ["projects"]:
            return {"id": app.research.create(data.get("title"), data.get("question"))}
        if route == ["study", "cards"]:
            if "cards" in data:
                return {"ids": app.study.add_cards(data["cards"])}
            return {"id": app.study.add_card(data)}
        if route == ["study", "split"]:
            return {"ids": app.study.split(data.get("passage_id"), data.get("level"))}
        if len(route) == 3:
            collection, key, action = route
            if collection == "sources" and action == "doi":
                if self.server.preview_host:
                    raise ValueError("临时预览不连接外部文献服务。")
                return check_publication(app.knowledge, key)
            if collection == "sources" and action == "period":
                app.knowledge.revise_period(key, start=data.get("start"), end=data.get("end"), note=data.get("note"))
                return {"id": key}
            if collection == "sources" and action == "attest":
                app.knowledge.attest(key, data.get("note"))
                return {"id": key}
            if collection == "tasks":
                if action == "run":
                    app.tasks.get(key)
                    self.server.submit(key)
                    return {"id": key}
                if action == "draft":
                    return app.tasks.replace_draft(key, data)
                if action == "recheck":
                    return app.tasks.recheck(key)
                if action == "approve":
                    return app.tasks.approve(key, data)
            if collection == "projects":
                if action == "note":
                    app.research.add_note(key, data.get("note"), data.get("stage") or None)
                    return app.research.detail(key)
                if action == "source":
                    app.research.decide(key, data.get("source_id"), data.get("decision"), data.get("note"))
                    return app.research.detail(key)
            if collection == "study":
                if action == "attempt":
                    return app.study.attempt(key, data)
                if action == "grade":
                    return app.study.grade_attempt(key, data)
        raise LookupError("接口不存在。")
