"""由已构建的通用 wheel 和仓库文档制作多平台离线包。"""

import argparse
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


LAUNCHERS = {
    "desktop": ("install.cmd", "start.cmd", "install.sh", "start.sh", "start-mobile.sh", "start-mobile.cmd", "start-workbench.sh", "start-workbench.cmd"),
    "android": ("install.sh", "start-android.sh"),
    "pwa": ("install.cmd", "install.sh", "start-mobile.sh", "start-mobile.cmd"),
}


def build(root, wheelhouse, destination, variant="desktop"):
    dependencies = ("lex_harness-", "pypdf-", "defusedxml-")
    wheels = []
    for package in dependencies:
        choices = sorted(wheelhouse.glob(package + "*-none-any.whl"))
        if len(choices) != 1:
            raise ValueError(f"{package} 须提供唯一一个纯 Python wheel。")
        wheels.append(choices[0])
    files = [(path, "wheels/" + path.name) for path in wheels]
    for scripts in LAUNCHERS[variant]:
        files.append((root / "scripts" / scripts, scripts))
    for folder in ("docs", "dsh-plugin", "skills"):
        files.extend((path, path.relative_to(root).as_posix()) for path in sorted((root / folder).rglob("*")) if path.is_file())
    files.extend((root / name, name) for name in ("README.md", "GOAL.md", "ROADMAP.md", "STATUS.md", "TEST_REPORT.md", "BLOCKERS.md", "CHANGELOG.md", "CODEX_HANDOFF.md"))
    for name in ("scripts/lex_dsh.py", "scripts/dsh_patch.py", "dsh-runtime/package.json", "dsh-runtime/package-lock.json", "scripts/portable_smoke.py", "scripts/installed_experiment_smoke.py"):
        files.append((root / name, name))
    files.extend((path, path.relative_to(root).as_posix()) for path in sorted((root / "evaluation").iterdir())
                 if path.is_file() and path.suffix in {".py", ".json", ".md"})
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, "x", compression=ZIP_DEFLATED) as archive:
        for path, name in files:
            info = ZipInfo("Lex-Harness/" + name)
            info.compress_type = ZIP_DEFLATED
            info.external_attr = (0o100755 if name.endswith(".sh") else 0o100644) << 16
            data = path.read_bytes()
            if name.endswith(".cmd"):
                data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            archive.writestr(info, data)
    result = hashlib.sha256(destination.read_bytes()).hexdigest()
    print(f"{result}  {destination.name}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("wheelhouse", type=Path)
    parser.add_argument("zip_file", type=Path)
    parser.add_argument("--variant", choices=LAUNCHERS, default="desktop")
    args = parser.parse_args()
    build(Path(__file__).resolve().parents[1], args.wheelhouse, args.zip_file, args.variant)


if __name__ == "__main__":
    main()
