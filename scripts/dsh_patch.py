"""生成 DSH 可读取的绝对路径配置，准备仓库局部技能。"""

import argparse
import json
from pathlib import Path
from shutil import copy2


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="生成 Lex Harness Cordis 插件覆盖配置")
    parser.add_argument("patch", type=Path, help="生成的 JSON 文件")
    parser.add_argument("--workspace", type=Path, help="可选，复制技能至该项目的 .agents/skills")
    args = parser.parse_args()
    plugin_path = root / "dsh-plugin" / "plugin.mjs"
    if not plugin_path.is_file():
        raise SystemExit("找不到 dsh-plugin/plugin.mjs。")
    if args.workspace:
        source_paths = sorted((root / "skills").glob("*/SKILL.md"))
        targets = [args.workspace / ".agents" / "skills" / path.parent.name / "SKILL.md" for path in source_paths]
        for source, target in zip(source_paths, targets, strict=True):
            if target.exists() and target.read_bytes() != source.read_bytes():
                raise SystemExit(f"技能文件存在不同内容，未覆盖 {target}")
        for source, target in zip(source_paths, targets, strict=True):
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                copy2(source, target)
    with args.patch.open("x", encoding="utf-8") as stream:
        json.dump([{"insert": [{"id": "lex-harness", "name": str(plugin_path)}]}], stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
