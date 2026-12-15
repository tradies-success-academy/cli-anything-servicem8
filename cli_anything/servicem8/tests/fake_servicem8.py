"""An in-memory ServiceM8 that answers the way the docs say the real one does.

It records every call so tests can prove what was (and was not) sent.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import uuid as _uuid
from typing import Any, Dict, List, Optional, Tuple

BASE = "https://api.servicem8.com/api_1.0"
COND_RE = re.compile(r"^([a-z_]+) (eq|ne|gt|lt) ('(?:[^']|'')*'|\d+)$")


def _parse_filter(flt: str) -> List[Tuple[str, str, Any]]:
    out = []
    if not flt:
        return out
    # split on " and " outside quotes
    parts, buf, inq = [], "", False
    i = 0
    while i < len(flt):
        if flt[i] == "'":
            inq = not inq
        if not inq and flt.startswith(" and ", i):
            parts.append(buf)
            buf = ""
            i += 5
            continue
        buf += flt[i]
        i += 1
    parts.append(buf)
    for p in parts:
        m = COND_RE.match(p)
        if not m:
            raise ValueError(f"bad filter part {p!r}")
        f, op, v = m.groups()
        val: Any = v[1:-1].replace("''", "'") if v.startswith("'") else int(v)
        out.append((f, op, val))
    return out


def _match(rec: Dict[str, Any], conds) -> bool:
    for f, op, v in conds:
        have = rec.get(f)
        if isinstance(v, int):
            try:
                have = int(have)
            except (TypeError, ValueError):
                return False
        else:
            have = "" if have is None else str(have)
        if op == "eq" and not have == v:
            return False
        if op == "ne" and not have != v:
            return False
        if op == "gt" and not have > v:
            return False
        if op == "lt" and not have < v:
            return False
    return True


class FakeServiceM8:
    def __init__(self, page_size: int = 1000):
        self.tables: Dict[str, List[Dict[str, Any]]] = {
            "job": [], "company": [], "companycontact": [], "note": [],
            "task": [], "jobactivity": [], "staff": [],
        }
        self.calls: List[Dict[str, Any]] = []
        self.page_size = page_size
        self.fail_next: List[Tuple[int, str, Dict[str, str]]] = []
        self.update_wipes: Tuple[str, ...] = ()  # simulate a full-replace update
        self.key = "test-key"

    def add(self, table: str, **rec) -> Dict[str, Any]:
        rec.setdefault("uuid", str(_uuid.uuid4()))
        rec.setdefault("active", 1)
        self.tables[table].append(rec)
        return rec

    def writes(self) -> List[Dict[str, Any]]:
        return [c for c in self.calls if c["method"] != "GET"]

    def __call__(self, method: str, url: str, headers: Dict[str, str], body: Optional[bytes], timeout: float):
        parsed = urllib.parse.urlsplit(url)
        assert url.startswith(BASE), url
        path = parsed.path[len("/api_1.0"):]
        q = dict(urllib.parse.parse_qsl(parsed.query, keep_blank_values=True))
        payload = json.loads(body) if body else None
        self.calls.append({"method": method, "path": path, "query": q, "body": payload, "headers": dict(headers)})

        if self.fail_next:
            status, text, hdrs = self.fail_next.pop(0)
            return status, hdrs, text.encode()
        if headers.get("X-API-Key") != self.key:
            return 401, {}, b'{"errorCode":401,"message":"Unauthorized"}'

        m = re.match(r"^/([a-z]+)\.json$", path)
        m1 = re.match(r"^/([a-z]+)/([0-9a-f-]{36})\.json$", path)
        if method == "GET" and m:
            table = m.group(1)
            if table not in self.tables:
                return 404, {}, b'{"message":"Not Found"}'
            try:
                conds = _parse_filter(q.get("$filter", ""))
            except ValueError as e:
                return 400, {}, json.dumps({"message": str(e)}).encode()
            rows = [r for r in self.tables[table] if _match(r, conds)]
            if "cursor" not in q:
                return 200, {}, json.dumps(rows).encode()
            start = 0 if q["cursor"] == "-1" else int(q["cursor"].split("-")[-1])
            size = self.page_size
            if "$top" in q:
                size = min(size, int(q["$top"]))
            page = rows[start:start + size]
            hdrs = {}
            if start + size < len(rows):
                hdrs["x-next-cursor"] = f"00000000-0000-0000-0000-{start + size:012d}"
            return 200, hdrs, json.dumps(page).encode()
        if method == "GET" and m1:
            table, uid = m1.groups()
            for r in self.tables.get(table, []):
                if r["uuid"] == uid:
                    return 200, {}, json.dumps(r).encode()
            return 404, {}, b'{"message":"Not Found"}'
        if method == "POST" and m:
            table = m.group(1)
            rec = dict(payload or {})
            rec.setdefault("uuid", str(_uuid.uuid4()))
            rec.setdefault("active", 1)
            if table == "job":
                rec.setdefault("generated_job_id", str(1000 + len(self.tables["job"])))
            if table == "note":
                rec.setdefault("create_date", "2026-12-15 10:00:00")
            if table == "task":
                rec.setdefault("task_complete", "0")
            self.tables[table].append(rec)
            return 200, {"x-record-uuid": rec["uuid"]}, b'{"errorCode":0,"message":"OK"}'
        if method == "POST" and m1:
            table, uid = m1.groups()
            for r in self.tables.get(table, []):
                if r["uuid"] == uid:
                    for f in self.update_wipes:
                        r[f] = ""
                    r.update(payload or {})
                    return 200, {}, b'{"errorCode":0,"message":"OK"}'
            return 404, {}, b'{"message":"Not Found"}'
        return 405, {}, b'{"message":"Method not allowed"}'
