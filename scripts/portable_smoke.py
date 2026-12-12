"""解压发布候选，在当前系统的全新路径中离线安装并启动。"""

import argparse
import json
import os
import platform
import re
import subprocess
import tempfile
from hashlib import file_digest
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from urllib.request import ProxyHandler, build_opener
from zipfile import ZipFile


READY = re.compile(r"http://127\.0\.0\.1:[0-9]+/")


def _wait_url(server):
    events = Queue()

    def read_logs():
        for line in server.stdout:
            if found := READY.search(line):
                events.put(found.group())
        events.put(None)

    Thread(target=read_logs, daemon=True).start()
    try:
        url = events.get(timeout=30)
    except Empty:
        raise RuntimeError("便携启动脚本在 30 秒内没有给出本机地址。") from None
    if not url:
        raise RuntimeError("便携启动脚本提前退出。")
    return url


def _stop(server):
    if server.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill.exe", "/pid", str(server.pid), "/t", "/f"], timeout=10, capture_output=True)
    else:
        server.terminate()
    try:
        server.wait(timeout=5)
    except subprocess.TimeoutExpired:
        server.kill()
        server.wait(timeout=5)


def run(bundle, expected_version, android_launcher=False):
    starter = ["cmd.exe", "/d", "/c"] if os.name == "nt" else ["sh"]
    installer = "install.cmd" if os.name == "nt" else "install.sh"
    launcher = "start-workbench.cmd" if os.name == "nt" else "start-workbench.sh"
    with tempfile.TemporaryDirectory(prefix="lex-portable smoke-") as folder:
        with ZipFile(bundle) as archive:
            if archive.testzip():
                raise ValueError("压缩包校验失败。")
            archive.extractall(folder)
        root = Path(folder) / "Lex-Harness"
        env = os.environ.copy()
        env.pop("LEX_HOME", None)
        env["PYTHONUTF8"] = "1"
        installed = subprocess.run([*starter, installer], cwd=root, env=env, text=True,
                                   encoding="utf-8", errors="replace", capture_output=True, timeout=120)
        if installed.returncode:
            raise RuntimeError(installed.stderr.strip() or installed.stdout.strip())
        if expected_version not in installed.stdout.splitlines():
            raise ValueError("安装脚本报告的版本与预期不一致。")
        launch = ["bash", "start-android.sh"] if android_launcher else [*starter, launcher]
        server = subprocess.Popen([*launch, "--port", "0"], cwd=root, env=env, text=True,
                                  encoding="utf-8", errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            url = _wait_url(server)
            opener = build_opener(ProxyHandler({}))
            with opener.open(url, timeout=10) as response:
                if "法学工作台" not in response.read().decode("utf-8"):
                    raise ValueError("首页未返回中文工作台。")
            with opener.open(url + "api/session", timeout=10) as response:
                if "研究" not in json.load(response)["kinds"]["research"]:
                    raise ValueError("会话接口未提供研究入口。")
            if not (root / "data/lex.sqlite3").is_file():
                raise ValueError("便携数据库未出现在安装目录。")
        finally:
            _stop(server)
    with bundle.open("rb") as stream:
        checksum = file_digest(stream, "sha256").hexdigest()
    return {"platform": platform.system(), "release": platform.release(), "machine": platform.machine(),
            "version": expected_version, "bundle_sha256": checksum, "launcher": launch[-1],
            "checks": ["offline_install", "path_with_spaces", "sqlite_initialized", "chinese_ui", "session_api"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--android-launcher", action="store_true", help="在当前系统验证 Android 包的 Bash 启动器")
    args = parser.parse_args()
    output = json.dumps(run(args.bundle, args.version, args.android_launcher), ensure_ascii=False, indent=2)
    if args.report:
        args.report.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
