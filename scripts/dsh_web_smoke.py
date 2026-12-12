"""在临时 DSH 配置启动 Web，仅在进程内处理启动口令。"""

import argparse
import http.cookiejar
import os
from pathlib import Path
from queue import Empty, Queue
from re import search
import subprocess
import sys
import tempfile
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, build_opener


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("install", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    binary = args.install.resolve() / "node_modules" / "@deepseek-ai" / "dsh" / "lib" / "bin.js"
    with tempfile.TemporaryDirectory(prefix="lex-dsh-web-") as temp:
        temp = Path(temp)
        overlay = temp / "lex-plugin.json"
        subprocess.run([sys.executable, str(root / "scripts/dsh_patch.py"), str(overlay)], check=True)
        env = {**os.environ, "DSH_HOME": str(temp / "dsh"), "DSH_AGENTS_HOME": str(temp / "agents"),
               "DSH_TELEMETRY_DISABLED": "1", "LEX_HOME": str(temp / "lex"),
               "LEX_PYTHON": sys.executable, "LEX_DSH_LEGAL_ONLY": "1"}
        server = subprocess.Popen(["node", str(binary), "web", "--patch", str(overlay), "--host",
                                   "127.0.0.1", "--port", "0", "--no-open"],
                                  cwd=temp, env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True)
        results = Queue()

        def listen():
            for line in server.stdout:
                found = search(r"dsh web: (http://127\.0\.0\.1:[0-9]+/\?token=\S+)", line)
                if found:
                    results.put(found[1])
            results.put(None)

        Thread(target=listen, daemon=True).start()
        try:
            try:
                authenticated = results.get(timeout=30)
            except Empty:
                authenticated = None
            if not authenticated:
                raise RuntimeError("DSH Web 未发出本机启动地址。")
            root_url = urlsplit(authenticated)._replace(query="").geturl()
            client = build_opener(ProxyHandler({}))
            try:
                client.open(root_url, timeout=5)
            except HTTPError as error:
                assert error.code == 401
            else:
                raise AssertionError("DSH Web 匿名访问没有被拒绝。")
            authenticated_client = build_opener(ProxyHandler({}), HTTPCookieProcessor(http.cookiejar.CookieJar()))
            try:
                with authenticated_client.open(authenticated, timeout=8) as response:
                    assert response.status == 200
                    assert "html" in response.headers.get("Content-Type", "").lower()
            except HTTPError as error:
                raise RuntimeError(f"DSH Web 认证请求返回 HTTP {error.code}。") from None
            print("修复锁树下的真实 DSH Web 正常启动，匿名请求 401，已授权请求 200。")
        finally:
            server.terminate()
            try:
                server.wait(timeout=8)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == "__main__":
    main()
