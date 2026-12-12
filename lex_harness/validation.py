"""公共入口的输入校验。"""

import hashlib
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def today():
    try:
        return datetime.now(ZoneInfo("Asia/Shanghai")).date()
    except ZoneInfoNotFoundError:
        from datetime import timedelta, timezone
        return datetime.now(timezone(timedelta(hours=8))).date()


def day(value, label="日期", *, optional=False):
    if optional and value in (None, ""):
        return None
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"{label}须为 YYYY-MM-DD。")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError(f"{label}无效。") from None


def text(value, label, maximum, *, optional=False):
    if optional and value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{label}须为文本。")
    value = value.strip()
    if len(value) > maximum or (not optional and not value) or "\0" in value:
        raise ValueError(f"{label}长度或内容无效。")
    return value


def choice(value, allowed, label):
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(f"{label}无效。")
    return value


def sequence(value, label, maximum):
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError(f"{label}须为最多 {maximum} 项的列表。")
    return value


def obj(value, label):
    if not isinstance(value, dict):
        raise ValueError(f"{label}须为对象。")
    return value


def digest(value):
    if isinstance(value, str):
        value = value.encode("utf-8")
    return hashlib.sha256(value).hexdigest()
