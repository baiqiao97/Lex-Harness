"""离线文档提取。位置以页码、段落范围或条号保存。"""

import io
import json
import os
import re
import subprocess
import sys
import sysconfig
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from defusedxml import ElementTree
from pypdf import PdfReader
from pypdf.errors import PdfReadError


MAX_BYTES = 16 * 1024 * 1024
MAX_TEXT = 1_500_000
MAX_PASSAGES = 5000
ARTICLE = re.compile(r"(?m)^[ \t　]*(第[零〇一二三四五六七八九十百千万两\d]+条(?:之[零〇一二三四五六七八九十百\d]+)?)(?=[\s：:，、]|[^\d])")
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _segments(value, label):
    value = value.strip()
    if not value:
        return
    for offset in range(0, len(value), 1500):
        part = value[offset:offset + 1650]
        locator = label if len(value) <= 1650 else f"{label} · 字符 {offset + 1}–{offset + len(part)}"
        if part.strip():
            yield locator, part
        if offset + len(part) == len(value):
            break


def _markdown(value):
    lines = value.splitlines()
    pack = []
    start = 1
    for index, line in enumerate(lines, 1):
        pack.append(line)
        if not line.strip() or index == len(lines):
            yield from _segments("\n".join(pack), f"第 {start}–{index} 行")
            start = index + 1
            pack = []


def _word(data):
    try:
        with ZipFile(io.BytesIO(data)) as document:
            info = document.getinfo("word/document.xml")
            if info.file_size > MAX_BYTES:
                raise ValueError("Word 主文档解压后超过大小上限。")
            root = ElementTree.fromstring(document.read(info))
    except (BadZipFile, KeyError, SyntaxError) as error:
        raise ValueError("无法读取 .docx 主文档。") from error
    paragraphs = []
    for node in root.iter(WORD + "p"):
        value = "".join(child.text or "" for child in node.iter(WORD + "t"))
        paragraphs.append(value)
    return paragraphs


def import_text(filename, data, category):
    if not data or len(data) > MAX_BYTES:
        raise ValueError("请选择不超过 16 MiB 的有效资料。")
    extension = Path(filename).suffix.lower()
    if extension == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted or len(reader.pages) > 1000:
                raise ValueError("请提供未加密且不超过 1000 页的 PDF。")
            contents = [(f"第 {index} 页", page.extract_text() or "")
                        for index, page in enumerate(reader.pages, 1)]
        except PdfReadError as error:
            raise ValueError("无法读取 PDF。") from error
    elif extension == ".docx":
        from defusedxml.common import DefusedXmlException
        try:
            contents = [(f"第 {index} 段", value) for index, value in enumerate(_word(data), 1)]
        except DefusedXmlException as error:
            raise ValueError("Word 文档包含被禁止的 XML 结构。") from error
    elif extension in {".md", ".markdown", ".txt"}:
        try:
            contents = [("文本", data.decode("utf-8-sig"))]
        except UnicodeDecodeError as error:
            raise ValueError("文本文件须为 UTF-8。") from error
    else:
        raise ValueError("支持 .pdf、.docx、.md、.markdown 和 .txt。旧版 .doc 请先转换。")
    if sum(len(value) for _, value in contents) > MAX_TEXT:
        raise ValueError("提取文本超过 150 万字，请拆分资料。")
    if category in {"law", "interpretation"}:
        merged = "\n".join(value for _, value in contents)
        matches = list(ARTICLE.finditer(merged))
        if not matches:
            raise ValueError("未识别行首条号，请使用带条号的逐条文本或 JSON 来源包。")
        passages = [(match[1], merged[match.end():matches[index + 1].start() if index + 1 < len(matches) else None].strip(" ：:\n\t　"))
                    for index, match in enumerate(matches)]
    elif extension in {".txt", ".md", ".markdown"}:
        passages = list(_markdown(contents[0][1]))
    else:
        passages = [item for label, value in contents for item in _segments(value, label)]
    if not passages:
        raise ValueError("未提取到文本。扫描件请先执行本地 OCR。")
    if len(passages) > MAX_PASSAGES:
        raise ValueError("资料片段过多，请拆分文件。")
    return passages


def extract_isolated(filename, data, category):
    if not isinstance(filename, str) or not 1 <= len(filename) <= 500 or "\0" in filename:
        raise ValueError("文件名无效。")
    if not data or len(data) > MAX_BYTES:
        raise ValueError("请选择不超过 16 MiB 的有效资料。")
    if Path(filename).suffix.lower() in {".md", ".markdown", ".txt"}:
        return import_text(filename, data, category)
    allowed_env = {"PATH", "SYSTEMROOT", "WINDIR", "TMP", "TEMP", "TMPDIR", "LANG", "LC_ALL"}
    environment = {key: value for key, value in os.environ.items() if key.upper() in allowed_env}
    # Isolated startup: do not run sitecustomize, user .pth files or PYTHONPATH
    # before imposing the resource limits in parse_worker. Supply only the
    # installed package root and the interpreter's standard dependency directories.
    roots = [str(Path(__file__).resolve().parent.parent),
             sysconfig.get_path("purelib"), sysconfig.get_path("platlib")]
    bootstrap = ("import sys; sys.path.extend(sys.argv[1:4]); del sys.argv[1:4]; "
                 "from lex_harness.parse_worker import main; main()")
    try:
        child = subprocess.run([sys.executable, "-I", "-S", "-c", bootstrap, *roots, filename, category],
                               input=data, capture_output=True, timeout=18, env=environment)
    except subprocess.TimeoutExpired:
        raise ValueError("资料解析超时，请拆分文档或使用文本导入。") from None
    if child.returncode != 0 or len(child.stdout) > MAX_BYTES:
        raise ValueError("文档无法提取，或解析超过资源上限。")
    try:
        result = json.loads(child.stdout)
    except (ValueError, UnicodeDecodeError):
        raise ValueError("无法读取文档提取结果。") from None
    if "error" in result:
        raise ValueError(result["error"])
    return result["passages"]
