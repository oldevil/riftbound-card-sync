from __future__ import annotations

from typing import Any

from .config import RiotConfig
from .http import HttpRequestError, request_json


class RiotApiError(RuntimeError):
    """Riot Riftbound API 请求失败或返回无效数据。"""


def fetch_riftbound_content(config: RiotConfig) -> dict[str, Any]:
    url = (
        f"https://{config.region}.api.riotgames.com"
        "/riftbound/content/v1/contents"
    )
    try:
        payload = request_json(
            url=url,
            headers={"X-Riot-Token": config.api_key},
            query={"locale": config.locale},
            timeout=config.timeout_seconds,
            max_retries=config.max_retries,
        )
    except HttpRequestError as error:
        message = str(error)
        if "HTTP 401" in message:
            raise RiotApiError("Riot API Key 无效、已过期或未正确传入") from error
        if "HTTP 403" in message:
            raise RiotApiError(
                "Riot API 拒绝访问 Riftbound 内容接口（HTTP 403）。"
                "当前 Key 可能尚未获得 Riftbound 权限；请在 Developer Portal "
                "注册项目并申请获批的 App-specific API Key"
            ) from error
        raise RiotApiError(f"获取 Riot Riftbound 数据失败：{error}") from error

    if not isinstance(payload, dict):
        raise RiotApiError("Riot API 返回的顶层数据不是对象")
    sets = payload.get("sets")
    if not isinstance(sets, list):
        raise RiotApiError("Riot API 响应缺少 sets 数组")
    for set_value in sets:
        if not isinstance(set_value, dict) or not isinstance(
            set_value.get("cards"), list
        ):
            raise RiotApiError("Riot API 响应中的系列缺少 cards 数组")
    return payload
