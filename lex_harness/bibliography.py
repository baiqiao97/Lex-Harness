"""用户按需请求的 Crossref DOI 元数据核对。"""

import json
import re
import time
import unicodedata
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, build_opener

from .model import ModelError, NoRedirect
from .store import encode, now


DOI = re.compile(r"10\.\d{4,9}/[^\s]{1,220}", re.IGNORECASE)
LOCK = Lock()
_next_request = 0.0


def canonical_doi(value):
    value = value.strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if value.lower().startswith(prefix):
            value = value[len(prefix):].strip()
            break
    if not DOI.fullmatch(value):
        raise ValueError("学术引文需要明确的 DOI 标识。")
    return value.casefold()


def _normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _lookup(identifier):
    global _next_request
    opener = build_opener(NoRedirect())
    request = Request("https://api.crossref.org/works/" + quote(identifier, safe="/"),
                      headers={"Accept": "application/json", "User-Agent": "LexHarness/0.1 (public DOI lookup)"})
    with LOCK:
        delay = _next_request - time.monotonic()
        if delay > 0:
            raise ValueError("Crossref 核对请求过密，请稍后重试。")
        _next_request = time.monotonic() + 2
    try:
        with opener.open(request, timeout=15) as response:
            raw = response.read(1_000_001)
        if len(raw) > 1_000_000:
            raise ValueError
        message = json.loads(raw)["message"]
        return {"doi": message["DOI"], "title": message["title"][0],
                "container": (message.get("container-title") or [""])[0], "publisher": message.get("publisher", "")}
    except HTTPError as error:
        if error.code == 404:
            return None
        if error.code == 429:
            header = error.headers.get("Retry-After", "")
            with LOCK:
                delay = min(int(header), 3600) if header.isascii() and header.isdecimal() and len(header) <= 5 else 30
                _next_request = max(_next_request, time.monotonic() + delay)
        raise ModelError(f"Crossref 返回 HTTP {error.code}，未更改核对记录。") from None
    except (URLError, TimeoutError, OSError, ValueError, KeyError, IndexError, TypeError):
        raise ModelError("Crossref 请求失败或响应无效，未更改核对记录。") from None


def check_publication(knowledge, source_id):
    source = knowledge.source(source_id)
    if source["category"] != "paper":
        raise ValueError("DOI 核对用于学术文献来源。")
    identifier = canonical_doi(source["identifier"])
    record = _lookup(identifier)
    if record is None:
        status = "not_found"
    elif not isinstance(record["doi"], str) or not isinstance(record["title"], str):
        raise ModelError("Crossref 元数据字段无效，未更改核对记录。")
    elif record["doi"].casefold() != identifier or _normalize(record["title"]) != _normalize(source["title"]):
        status = "metadata_mismatch"
    else:
        status = "matched"
    stamp = now()
    with knowledge.store.session(write=True) as db:
        db.execute("INSERT OR REPLACE INTO source_checks VALUES (?,?,?,?,?)",
                   (source_id, "Crossref", status, encode(record or {"doi": identifier}), stamp))
    return {"provider": "Crossref", "status": status, "record": record, "checked_at": stamp}
