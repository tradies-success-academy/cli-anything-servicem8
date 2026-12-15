"""The one client per run, and the shared helpers the commands use."""

from __future__ import annotations

import datetime as _dt
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

from cli_anything.servicem8.core.client import ServiceM8Client, ServiceM8Error
from cli_anything.servicem8.core.keys import KeyMissing, find_api_key

# Tests replace this with a function that returns a client on a fake transport.
_factory = None  # type: Optional[Callable[[], ServiceM8Client]]
_client = None  # type: Optional[ServiceM8Client]
key_source = ""

JOB_STATUSES = ("Quote", "Work Order", "Unsuccessful", "Completed")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\Z")


def set_factory(factory: Optional[Callable[[], ServiceM8Client]]) -> None:
    global _factory, _client
    _factory = factory
    _client = None


def client() -> ServiceM8Client:
    global _client, key_source
    if _client is not None:
        return _client
    if _factory is not None:
        _client = _factory()
        key_source = "test"
        return _client
    try:
        key, key_source = find_api_key()
    except KeyMissing as e:
        raise ServiceM8Error(0, str(e))
    _client = ServiceM8Client(key)
    return _client


def pick(rec: Dict[str, Any], fields: Sequence[str]) -> Dict[str, Any]:
    return {f: rec.get(f) for f in fields}


def shape(rows: Iterable[Dict[str, Any]], fields: Optional[Sequence[str]]) -> List[Dict[str, Any]]:
    if fields is None:
        return list(rows)
    return [pick(r, fields) for r in rows]


def check_date(value: Optional[str], what: str) -> Optional[str]:
    if value is None:
        return None
    value = value.strip()
    if not DATE_RE.match(value):
        raise ServiceM8Error(0, f"{what} must be a date like 2026-12-15, got {value!r}")
    try:
        _dt.date.fromisoformat(value)
    except ValueError:
        raise ServiceM8Error(0, f"{what} is not a real date: {value!r}")
    return value


def parse_stamp(value: Any) -> Optional[_dt.datetime]:
    """ServiceM8 datetimes look like 2026-12-15 09:30:00; empty ones are blank or 0000-00-00."""
    if not value or not isinstance(value, str) or value.startswith("0000"):
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return _dt.datetime.strptime(value[:19], fmt)
        except ValueError:
            continue
    return None


def today() -> _dt.date:
    return _dt.date.today()


def contains(haystack: Any, needle: str) -> bool:
    return isinstance(haystack, str) and needle in haystack.lower()
