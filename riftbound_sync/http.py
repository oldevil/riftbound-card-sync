from __future__ import annotations

from dataclasses import dataclass
import json
import random
import ssl
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import certifi


class HttpRequestError(RuntimeError):
    """HTTP 请求失败。"""


@dataclass(frozen=True)
class HttpResponse:
    body: bytes
    status: int
    headers: dict[str, str]
    final_url: str

    def json(self) -> Any:
        try:
            return json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise HttpRequestError(f"响应不是有效 JSON：{self.final_url}") from error


def request_bytes(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    json_body: object | None = None,
    query: dict[str, str] | None = None,
    timeout: float = 30,
    max_retries: int = 4,
    retry_statuses: set[int] | None = None,
) -> HttpResponse:
    if query:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}{urlencode(query)}"

    request_headers = {
        "Accept": "application/json",
        "User-Agent": "riftbound-card-sync/1.0",
        **(headers or {}),
    }
    data = None
    if json_body is not None:
        data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")

    retryable = retry_statuses or {429, 500, 502, 503, 504}
    attempts = max_retries + 1
    last_error: Exception | None = None
    ssl_context = ssl.create_default_context(cafile=certifi.where())

    for attempt in range(attempts):
        request = Request(url, data=data, headers=request_headers, method=method)
        try:
            with urlopen(request, timeout=timeout, context=ssl_context) as response:
                return HttpResponse(
                    body=response.read(),
                    status=response.status,
                    headers={key.lower(): value for key, value in response.headers.items()},
                    final_url=response.url,
                )
        except HTTPError as error:
            body = error.read()
            if error.code not in retryable or attempt == attempts - 1:
                detail = _error_detail(body)
                raise HttpRequestError(
                    f"HTTP {error.code}：{detail or error.reason}（{url}）"
                ) from error
            last_error = error
            retry_after = error.headers.get("Retry-After")
            _sleep_before_retry(attempt, retry_after)
        except (URLError, TimeoutError, OSError) as error:
            if attempt == attempts - 1:
                raise HttpRequestError(f"网络请求失败：{url}：{error}") from error
            last_error = error
            _sleep_before_retry(attempt, None)

    raise HttpRequestError(f"网络请求失败：{url}：{last_error}")


def request_json(**kwargs: Any) -> Any:
    return request_bytes(**kwargs).json()


def _sleep_before_retry(attempt: int, retry_after: str | None) -> None:
    if retry_after:
        try:
            # Riot 的应用级窗口可长达 2 分钟，必须完整遵守 Retry-After，
            # 不能为了缩短等待而提前重试。
            delay = max(float(retry_after), 0)
        except ValueError:
            delay = 0
    else:
        delay = 0
    if delay <= 0:
        delay = min(2**attempt, 16) + random.uniform(0, 0.25)
    time.sleep(delay)


def _error_detail(body: bytes) -> str:
    try:
        value = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return body.decode("utf-8", errors="replace")[:300].strip()

    if isinstance(value, dict):
        status = value.get("status")
        if isinstance(status, dict) and status.get("message"):
            return str(status["message"])
        for key in ("message", "error"):
            if value.get(key):
                return str(value[key])
    return str(value)[:300]
