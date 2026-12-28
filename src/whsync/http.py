"""Small JSON-over-HTTP helper with retries."""

import json
import time
import urllib.error
import urllib.request


class ApiError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status = status


def request(method, url, headers=None, body=None, *, repeatable=True, tries=5, sleep=time.sleep):
    """Send JSON and return the parsed response.

    429 means the server did no work, so it is always safe to retry. A 5xx may
    arrive after the server acted, so it is retried only when `repeatable`.
    """
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method)
    for name, value in {"Content-Type": "application/json", **(headers or {})}.items():
        req.add_header(name, value)

    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as err:
            retry = err.code == 429 or (err.code >= 500 and repeatable)
            if not retry or attempt == tries:
                raise ApiError(err.code, err.read().decode(errors="replace")) from err
            sleep(float(err.headers.get("Retry-After") or 2 ** (attempt - 1)))
            continue
        try:
            return json.loads(raw) if raw else {}
        except json.JSONDecodeError:  # tolerate an empty or plain text reply
            return {}
