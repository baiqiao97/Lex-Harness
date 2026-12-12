"""私人 HTTPS 手机入口的配对与会话。"""

import re
import secrets
import threading
import time
from http.cookies import CookieError, SimpleCookie


COOKIE = "__Host-lex-mobile"
SESSION_SECONDS = 12 * 60 * 60
HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*")


class MobileAccess:
    def __init__(self, hostname):
        self.hostname = hostname.lower()
        if len(hostname) > 253 or not HOST.fullmatch(self.hostname):
            raise ValueError("手机入口须填写证书匹配的域名或 IPv4 地址，端口另填。")
        self.pairing_code = secrets.token_urlsafe(18)
        self.sessions = {}
        self.lock = threading.Lock()

    def authority(self, port):
        return self.hostname if port == 443 else f"{self.hostname}:{port}"

    @staticmethod
    def cookie_token(header):
        if not header:
            return ""
        try:
            cookie = SimpleCookie(header).get(COOKIE)
        except CookieError:
            return ""
        return cookie.value if cookie else ""

    @staticmethod
    def cookie(token=""):
        age = SESSION_SECONDS if token else 0
        return f"{COOKIE}={token}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={age}"

    def active(self, token):
        with self.lock:
            return self.sessions.get(token, 0) > time.monotonic()

    def sign_in(self, candidate, previous):
        if not secrets.compare_digest(candidate.encode(), self.pairing_code.encode()):
            return None
        token = secrets.token_urlsafe(32)
        now = time.monotonic()
        with self.lock:
            self.sessions = {key: end for key, end in self.sessions.items() if end > now and key != previous}
            if len(self.sessions) >= 8:
                del self.sessions[next(iter(self.sessions))]
            self.sessions[token] = now + SESSION_SECONDS
        return token

    def sign_out(self, token):
        with self.lock:
            self.sessions.pop(token, None)
