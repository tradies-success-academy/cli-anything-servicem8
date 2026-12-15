"""A small, careful HTTP client for the ServiceM8 REST API (api_1.0).

Facts this client is built on (developer.servicem8.com, read 15/12/2026):
- Base https://api.servicem8.com/api_1.0, key in the X-API-Key header.
- Lists: GET /{object}.json. Every record: cursor=-1, then follow the
  x-next-cursor header until it is missing. Up to 1,000 a page; $top 1-999
  sets the page size. $sort cannot be combined with cursor.
- $filter supports eq, ne, gt and lt only, joined with "and", at most 10
  conditions, strings in single quotes, values at most 255 characters.
- Create: POST /{object}.json with JSON; the new uuid comes back in the
  x-record-uuid header. Update: POST /{object}/{uuid}.json.
- 180 calls a minute and 20,000 a day, then HTTP 429.

Standard library only, so it installs on the python3 that ships with a Mac.
"""

from __future__ import annotations

import http.client
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from cli_anything.servicem8 import __version__

BASE_URL = "https://api.servicem8.com/api_1.0"
DEFAULT_TIMEOUT = 30
# 180 a minute is one call every 0.333 s. Stay just under it.
MIN_INTERVAL = 0.35
MAX_RETRIES = 3
MAX_PAGES = 200

KEY_RE = re.compile(r"^[A-Za-z0-9._~+/=-]{8,256}\Z")
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\Z")
FIELD_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}\Z")
OBJECT_RE = re.compile(r"^[a-z]{2,40}\Z")
OPERATORS = ("eq", "ne", "gt", "lt")

# (method, url, headers, body, timeout) -> (status, headers lower-cased, body bytes)
Transport = Callable[[str, str, Dict[str, str], Optional[bytes], float], Tuple[int, Dict[str, str], bytes]]


class ServiceM8Error(Exception):
    def __init__(self, status: int, message: str, detail: Any = None, maybe_saved: bool = False):
        super().__init__(f"HTTP {status}: {message}" if status else message)
        self.status = status
        self.message = message
        self.detail = detail
        self.maybe_saved = maybe_saved


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: urllib would carry X-API-Key to the new host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def urllib_transport(method: str, url: str, headers: Dict[str, str], body: Optional[bytes], timeout: float):
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as e:
        hdrs = {k.lower(): v for k, v in (e.headers.items() if e.headers else [])}
        try:
            data = e.read()
        except Exception:  # pragma: no cover - defensive
            data = b""
        return e.code, hdrs, data
    except urllib.error.URLError as e:
        never_connected = isinstance(e.reason, (ConnectionRefusedError, socket.gaierror))
        if method != "GET" and not never_connected:
            raise ServiceM8Error(
                0,
                "The connection dropped during a write, so it may or may not have been saved in ServiceM8. "
                "Check in ServiceM8 (or with a list command) before trying again.",
                maybe_saved=True,
            ) from None
        raise ServiceM8Error(0, f"Could not reach ServiceM8: {e.reason}") from None
    except (OSError, socket.timeout, http.client.HTTPException) as e:
        if method != "GET":
            raise ServiceM8Error(
                0,
                "The connection dropped during a write, so it may or may not have been saved in ServiceM8. "
                "Check in ServiceM8 (or with a list command) before trying again.",
                maybe_saved=True,
            ) from None
        raise ServiceM8Error(0, f"The connection to ServiceM8 dropped ({type(e).__name__}). Try again.") from None


def check_uuid(value: str, what: str = "uuid") -> str:
    value = (value or "").strip()
    if not UUID_RE.match(value):
        raise ServiceM8Error(0, f"{what} must be a ServiceM8 uuid like 1a2b3c4d-1234-5678-9abc-0123456789ab, got {value!r}")
    return value.lower()


def odata_filter(conditions: Sequence[Tuple[str, str, Any]]) -> Optional[str]:
    """Build a $filter string safely from (field, operator, value) triples.

    Field names and operators are checked against fixed patterns, and string
    values have their single quotes doubled, so nothing a user or a ServiceM8
    record supplies can change the shape of the filter.
    """
    if not conditions:
        return None
    if len(conditions) > 10:
        raise ServiceM8Error(0, "ServiceM8 allows at most 10 filter conditions")
    parts: List[str] = []
    for field, op, value in conditions:
        if not FIELD_RE.match(field):
            raise ServiceM8Error(0, f"Invalid filter field {field!r}")
        if op not in OPERATORS:
            raise ServiceM8Error(0, f"Invalid filter operator {op!r}; ServiceM8 supports eq, ne, gt, lt")
        if isinstance(value, bool):
            rendered = "1" if value else "0"
        elif isinstance(value, int):
            rendered = str(value)
        else:
            text = str(value)
            if len(text) > 255:
                raise ServiceM8Error(0, "A filter value can be at most 255 characters")
            if any(ord(c) < 32 for c in text):
                raise ServiceM8Error(0, "A filter value cannot contain control characters")
            rendered = "'" + text.replace("'", "''") + "'"
        parts.append(f"{field} {op} {rendered}")
    return " and ".join(parts)


class ServiceM8Client:
    def __init__(
        self,
        api_key: str,
        transport: Optional[Transport] = None,
        base_url: str = BASE_URL,
        min_interval: float = MIN_INTERVAL,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        if not api_key or not KEY_RE.match(api_key):
            # Never echo the key itself: a bad character would otherwise surface in an exception.
            raise ServiceM8Error(
                0,
                "The stored ServiceM8 API key is empty or contains spaces, line breaks or odd characters. "
                "Store it again (cli-anything-servicem8 auth how).",
            )
        self._key = api_key
        self._transport = transport or urllib_transport
        self._base = base_url.rstrip("/")
        self._min_interval = min_interval
        self._sleep = sleep
        self._clock = clock
        self._last_call = None  # type: Optional[float]
        self.calls = 0

    def __repr__(self) -> str:  # never show the key
        return f"ServiceM8Client(base={self._base!r}, calls={self.calls})"

    # -- low level ------------------------------------------------------

    def _url(self, path: str, params: Optional[Dict[str, Any]] = None) -> str:
        url = f"{self._base}/{path.lstrip('/')}"
        if params:
            clean = {k: v for k, v in params.items() if v is not None}
            if clean:
                url += "?" + urllib.parse.urlencode(clean, quote_via=urllib.parse.quote)
        return url

    def _pace(self) -> None:
        if self._last_call is not None:
            wait = self._min_interval - (self._clock() - self._last_call)
            if wait > 0:
                self._sleep(wait)
        self._last_call = self._clock()

    def request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        body: Optional[Dict[str, Any]] = None,
    ) -> Tuple[int, Dict[str, str], Any]:
        headers = {
            "X-API-Key": self._key,
            "Accept": "application/json",
            "User-Agent": f"cli-anything-servicem8/{__version__}",
        }
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        url = self._url(path, params)

        attempt = 0
        while True:
            self._pace()
            self.calls += 1
            status, rhead, raw = self._transport(method, url, headers, data, DEFAULT_TIMEOUT)
            text = raw.decode("utf-8", errors="replace") if raw else ""
            if status == 429 or status >= 500:
                daily = "per day" in text.lower()
                # A 5xx after a POST may have been saved, so a write is retried only on 429,
                # which ServiceM8 sends before doing anything.
                retryable = status == 429 or method == "GET"
                if attempt < MAX_RETRIES and not daily and retryable:
                    attempt += 1
                    delay = 2.0 ** attempt  # 2, 4, 8 seconds
                    retry_after = rhead.get("retry-after")
                    if retry_after and retry_after.isdigit():
                        delay = max(delay, min(float(retry_after), 60.0))
                    self._sleep(delay)
                    continue
                if status == 429:
                    raise ServiceM8Error(429, "ServiceM8's limit was reached (180 calls a minute, 20,000 a day). Wait and try again.", text[:300])
                if method != "GET":
                    raise ServiceM8Error(
                        status,
                        "ServiceM8 had a server error during a write, so it may or may not have been saved. "
                        "Check before trying again.",
                        text[:300],
                        maybe_saved=True,
                    )
                raise ServiceM8Error(status, "ServiceM8 had a server error. Try again shortly.", text[:300])
            if 300 <= status < 400:
                raise ServiceM8Error(status, "ServiceM8 answered with a redirect, which this tool does not follow.")
            if status == 401:
                raise ServiceM8Error(401, "ServiceM8 refused the API key. Check it in ServiceM8, Settings, API Keys, and store it again.")
            if status == 403:
                raise ServiceM8Error(403, "ServiceM8 says this key cannot do that.", text[:300])
            if status == 404:
                raise ServiceM8Error(404, "Not found in ServiceM8.", text[:300])
            if status >= 400:
                msg = text[:300]
                try:
                    j = json.loads(text)
                    if isinstance(j, dict) and isinstance(j.get("message"), str):
                        msg = j["message"]
                except ValueError:
                    pass
                raise ServiceM8Error(status, f"ServiceM8 refused the request: {msg}")
            if not text:
                return status, rhead, None
            try:
                return status, rhead, json.loads(text)
            except ValueError:
                raise ServiceM8Error(status, "ServiceM8 sent back something that is not JSON.", text[:200])

    # -- reads ----------------------------------------------------------

    def get_record(self, obj: str, uuid: str) -> Dict[str, Any]:
        if not OBJECT_RE.match(obj):
            raise ServiceM8Error(0, f"Invalid object {obj!r}")
        uuid = check_uuid(uuid)
        _, _, data = self.request("GET", f"/{obj}/{uuid}.json")
        if not isinstance(data, dict):
            raise ServiceM8Error(0, "Unexpected reply from ServiceM8 (not a record)")
        return data

    def iter_records(
        self,
        obj: str,
        conditions: Sequence[Tuple[str, str, Any]] = (),
        limit: Optional[int] = None,
    ) -> Iterable[Dict[str, Any]]:
        """Yield records page by page, stopping at limit."""
        if not OBJECT_RE.match(obj):
            raise ServiceM8Error(0, f"Invalid object {obj!r}")
        flt = odata_filter(conditions)
        cursor = "-1"
        seen = 0
        pages = 0
        cursors = {cursor}
        while True:
            params = {"$filter": flt, "cursor": cursor}
            if limit is not None and limit - seen < 1000:
                params["$top"] = max(1, min(999, limit - seen))
            _, head, data = self.request("GET", f"/{obj}.json", params=params)
            pages += 1
            if data is None:
                data = []
            if not isinstance(data, list):
                raise ServiceM8Error(0, "Unexpected reply from ServiceM8 (not a list)")
            for rec in data:
                yield rec
                seen += 1
                if limit is not None and seen >= limit:
                    return
            nxt = head.get("x-next-cursor")
            if not nxt or not data:
                return
            # 200 pages is 200,000 records, ten times the largest --scan.
            if nxt in cursors or pages >= MAX_PAGES:
                raise ServiceM8Error(0, "ServiceM8 paging did not move on; stopped to protect your daily limit")
            cursors.add(nxt)
            cursor = nxt

    def list_records(self, obj: str, conditions: Sequence[Tuple[str, str, Any]] = (), limit: Optional[int] = None) -> List[Dict[str, Any]]:
        return list(self.iter_records(obj, conditions, limit))

    # -- writes ---------------------------------------------------------

    def create(self, obj: str, body: Dict[str, Any]) -> str:
        if not OBJECT_RE.match(obj):
            raise ServiceM8Error(0, f"Invalid object {obj!r}")
        _, head, _ = self.request("POST", f"/{obj}.json", body=body)
        new_uuid = head.get("x-record-uuid", "")
        if not new_uuid:
            raise ServiceM8Error(0, "ServiceM8 accepted the record but did not return its uuid")
        return new_uuid

    def update(self, obj: str, uuid: str, body: Dict[str, Any]) -> None:
        if not OBJECT_RE.match(obj):
            raise ServiceM8Error(0, f"Invalid object {obj!r}")
        uuid = check_uuid(uuid)
        self.request("POST", f"/{obj}/{uuid}.json", body=body)
