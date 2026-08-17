from __future__ import annotations

from typing import Any

from .config import ChinaConfig
from .http import HttpRequestError, request_json


class ChinaApiError(RuntimeError):
    """中国大陆官网图鉴接口请求失败或返回无效数据。"""


CARD_ENDPOINT = "/xcx/card/searchCardCraftWeb"


def fetch_all_chinese_cards(config: ChinaConfig) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    page_number = 1
    total: int | None = None

    while total is None or len(cards) < total:
        request_body = {
            "pageNum": page_number,
            "pageSize": config.page_size,
            "searchContent": "",
            "cardCategoryList": [],
            "cardColorList": [],
            "rarityList": [],
            "productCodeList": [],
        }
        try:
            payload = request_json(
                url=f"{config.base_url}{CARD_ENDPOINT}",
                method="POST",
                json_body=request_body,
                timeout=config.timeout_seconds,
                max_retries=config.max_retries,
            )
        except HttpRequestError as error:
            raise ChinaApiError(
                f"获取中国大陆官网卡牌第 {page_number} 页失败：{error}"
            ) from error

        if not isinstance(payload, dict) or payload.get("code") != 0:
            message = payload.get("message") if isinstance(payload, dict) else payload
            raise ChinaApiError(
                f"中国大陆官网接口第 {page_number} 页返回错误：{message}"
            )

        result = payload.get("result")
        if not isinstance(result, dict) or not isinstance(result.get("list"), list):
            raise ChinaApiError(
                f"中国大陆官网接口第 {page_number} 页缺少 result.list"
            )

        try:
            response_total = int(result.get("total", 0))
        except (TypeError, ValueError) as error:
            raise ChinaApiError("中国大陆官网接口返回了无效的 total") from error
        if total is None:
            total = response_total
        else:
            total = max(total, response_total)

        page_cards = [card for card in result["list"] if isinstance(card, dict)]
        cards.extend(page_cards)
        if not page_cards:
            break
        page_number += 1

    if total is not None and len(cards) < total:
        raise ChinaApiError(
            f"中国大陆官网声明共有 {total} 条记录，但仅获取到 {len(cards)} 条"
        )

    unique_cards: dict[object, dict[str, Any]] = {}
    for card in cards:
        unique_key = card.get("id")
        if unique_key is None:
            unique_key = (card.get("cardNo"), card.get("frontImage"))
        unique_cards[unique_key] = card
    return list(unique_cards.values())
