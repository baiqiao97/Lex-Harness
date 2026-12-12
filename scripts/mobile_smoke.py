"""验证私人手机入口、HTTPS 配对和 Chromium 可安装条件。"""

import argparse
import base64
import hashlib
import json
import os
import ssl
import subprocess
import tempfile
from http.client import HTTPSConnection
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


def certificate(folder):
    cert = folder / "cert.pem"
    key = folder / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                    "-keyout", key, "-out", cert], check=True, capture_output=True)
    public = subprocess.check_output(["openssl", "x509", "-in", cert, "-pubkey", "-noout"])
    spki = subprocess.run(["openssl", "pkey", "-pubin", "-outform", "DER"], input=public, check=True,
                          capture_output=True).stdout
    return cert, key, base64.b64encode(hashlib.sha256(spki).digest()).decode()


def verify_requests(url, cert, code):
    parts = urlsplit(url)
    origin = url.rstrip("/")
    context = ssl.create_default_context(cafile=str(cert))

    def request(method, path, data=None, **headers):
        transport = HTTPSConnection(parts.hostname, parts.port, timeout=10, context=context)
        try:
            transport.request(method, path, data, headers)
            response = transport.getresponse()
            return response.status, response.getheaders(), response.read()
        finally:
            transport.close()

    assert request("GET", "/api/session")[0] == 401
    assert request("GET", "/api/settings")[0] == 401
    assert request("GET", "/api/tasks", Host="other.invalid")[0] == 403
    form = {"Content-Type": "application/x-www-form-urlencoded"}
    body = urlencode({"code": code})
    assert request("POST", "/mobile/login", body, Origin="https://other.invalid", **form)[0] == 403
    assert request("POST", "/mobile/login", body, **form)[0] == 403
    wrong, wrong_headers, _ = request("POST", "/mobile/login", "code=invalid", Origin=origin, **form)
    assert wrong == 303 and dict(wrong_headers)["Location"] == "/?pairing=failed"
    assert "Set-Cookie" not in dict(wrong_headers)
    status, good_headers, _ = request("POST", "/mobile/login", body, Origin=origin, **form)
    assert status == 303
    cookie_header = dict(good_headers)["Set-Cookie"]
    assert all(flag in cookie_header for flag in ("; Secure", "; HttpOnly", "; SameSite=Strict"))
    cookie = cookie_header.split(";", 1)[0]
    status, _, raw = request("GET", "/api/session", Cookie=cookie)
    data = json.loads(raw)
    assert status == 200 and data["mobile"]
    form = {"Content-Type": "application/json", "Cookie": cookie}
    assert request("POST", "/api/sources/starter", b"{}", Origin=origin, **form)[0] == 403
    form["X-Lex-Request"] = data["csrf"]
    assert request("POST", "/api/sources/starter", b"{}", Origin="https://other.invalid", **form)[0] == 403
    assert request("POST", "/api/sources/starter", b"{}", Origin=origin, **form)[0] == 200
    assert request("POST", "/mobile/logout", Origin=origin, Cookie=cookie)[0] == 303
    assert request("GET", "/api/session", Cookie=cookie)[0] == 401


def verify_browser(url, code, pin):
    with tempfile.TemporaryDirectory(prefix="lex-mobile-browser-") as profile, sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(profile, viewport={"width": 390, "height": 844},
                    is_mobile=True, has_touch=True, executable_path=os.environ.get("LEX_TEST_CHROMIUM", "/usr/bin/chromium"),
                    args=["--no-sandbox", f"--ignore-certificate-errors-spki-list={pin}"])
        page = context.pages[0]
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        expect(page.get_by_role("heading", name="配对手机")).to_be_visible()
        page.get_by_label("配对码").fill("错误配对码")
        page.get_by_role("button", name="打开工作台").click()
        expect(page.get_by_role("alert")).to_be_visible()
        page.get_by_label("配对码").fill(code)
        page.get_by_role("button", name="打开工作台").click()
        expect(page.get_by_role("heading", name="法学工作台")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.get_by_role("navigation").get_by_text("设置").click()
        official = page.get_by_role("link", name="登录 DeepSeek 官方平台并获取 API Key")
        expect(official).to_have_attribute("href", "https://platform.deepseek.com/api_keys")
        page.get_by_role("button", name="使用 DeepSeek 官方 API").click()
        expect(page.get_by_label("API 根地址")).to_have_value("https://api.deepseek.com")
        expect(page.get_by_label("密钥环境变量名")).to_have_value("LEX_DEEPSEEK_API_KEY")
        page.get_by_label("对话模型名称").fill("deepseek-v4-flash")
        page.get_by_role("button", name="保存模型设置").click()
        expect(page.get_by_role("status")).to_contain_text("已保存模型设置")
        page.get_by_label("连接方式").select_option("dsh_account")
        expect(page.get_by_label("API 根地址")).to_be_disabled()
        page.get_by_label("对话模型名称").fill("deepseek-flash")
        page.get_by_role("button", name="保存模型设置").click()
        expect(page.get_by_role("status")).to_contain_text("已保存模型设置")
        expect(page.get_by_label("连接方式")).to_have_value("dsh_account")
        cached = sorted(page.evaluate("""async () => {
          await navigator.serviceWorker.ready;
          const cache = await caches.open('lex-harness-offline-v1');
          return (await cache.keys()).map(key => new URL(key.url).pathname);
        }"""))
        assert cached == ["/offline.html", "/styles.css"]
        page.goto(url)
        page.wait_for_function("navigator.serviceWorker.controller !== null")
        session = context.new_cdp_session(page)
        manifest = session.send("Page.getAppManifest")
        assert not manifest["errors"] and json.loads(manifest["data"])["display"] == "standalone"
        reasons = session.send("Page.getInstallabilityErrors")["installabilityErrors"]
        assert not reasons, reasons
        context.set_offline(True)
        page.goto(url)
        expect(page.get_by_role("heading", name="工作台暂未连接")).to_be_visible()
        context.set_offline(False)
        page.get_by_role("link", name="重新连接").click()
        page.get_by_role("button", name="退出手机会话").click()
        expect(page.get_by_role("heading", name="配对手机")).to_be_visible()
        assert not errors, errors
        context.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, help="从发布 ZIP 的全新安装验证手机入口")
    options = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    python = os.environ.get("LEX_TEST_PYTHON", str(root / ".venv/bin/python"))
    with tempfile.TemporaryDirectory(prefix="lex-mobile-smoke-") as temporary:
        folder = Path(temporary)
        cert, key, pin = certificate(folder)
        env = dict(os.environ, LEX_HOME=str(folder / "data"), PYTHONUTF8="1")
        command = [python, "-m", "lex_harness", "serve-mobile"]
        if options.bundle:
            with ZipFile(options.bundle) as archive:
                assert archive.testzip() is None
                archive.extractall(folder)
            root = folder / "Lex-Harness"
            install = subprocess.run(["sh", "install.sh"], cwd=root, env=env, check=True, capture_output=True, text=True)
            assert install.stdout.splitlines()[-1] == "0.1.3"
            command = ["sh", "start-mobile.sh"]
        args = [*command, "--host", "localhost", "--port", "0", "--cert", str(cert), "--key", str(key)]
        server = subprocess.Popen(args, cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            url = server.stdout.readline().strip().split()[-1]
            code = server.stdout.readline().strip().split()[-1]
            assert url.startswith("https://localhost:")
            verify_requests(url, cert, code)
            verify_browser(url, code, pin)
        finally:
            server.terminate()
            server.wait(timeout=10)
    print(json.dumps({"browser": "Chromium", "viewport": [390, 844], "bundle_install": bool(options.bundle),
                      "tls": True, "pairing_and_revocation": True,
                      "csrf_and_host_guards": True, "installability_errors": [], "private_cache_entries": 0,
                      "official_key_portal_and_preset": True, "platform": os.uname().sysname}, ensure_ascii=False))


if __name__ == "__main__":
    main()
