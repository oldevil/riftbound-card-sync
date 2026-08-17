from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .china_client import fetch_all_chinese_cards
from .config import AppConfig
from .images import collect_image_tasks, download_images
from .matcher import merge_chinese_localizations
from .riot_client import fetch_riftbound_content
from .serializer import write_json_bundle


ProgressCallback = Callable[[str], None]


def run_sync(
    config: AppConfig,
    *,
    skip_images: bool = False,
    force_images: bool = False,
    progress: ProgressCallback | None = None,
) -> dict[str, Any]:
    report_progress = progress or (lambda _: None)

    report_progress("正在获取 Riot Riftbound 英文卡牌数据……")
    riot_content = deepcopy(fetch_riftbound_content(config.riot))
    riot_card_count = _count_riot_cards(riot_content)
    report_progress(f"已获取 {riot_card_count} 条 Riot 卡牌记录。")

    report_progress("正在获取中国大陆官网简体中文卡牌数据……")
    chinese_cards = fetch_all_chinese_cards(config.china)
    report_progress(f"已获取 {len(chinese_cards)} 条简体中文卡牌记录。")

    report_progress("正在匹配并合并简体中文字段……")
    merge_result = merge_chinese_localizations(riot_content, chinese_cards)

    image_summary = None
    should_download_images = config.images.download and not skip_images
    if should_download_images:
        tasks = collect_image_tasks(
            riot_content,
            merge_result.unmatched,
            merge_result.ambiguous,
            config.output.directory,
        )
        report_progress(f"正在处理 {len(tasks)} 张中英文卡牌图片……")
        image_summary = download_images(tasks, config.images, force=force_images)
    else:
        report_progress("已按配置或命令行参数跳过图片下载。")

    synced_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    image_failures = image_summary.failures if image_summary else []
    sync_report: dict[str, Any] = {
        "syncedAt": synced_at,
        "success": True,
        "riotCardCount": riot_card_count,
        "chinaCardCount": len(chinese_cards),
        "matchedChineseCardCount": len(merge_result.matched),
        "unmatchedChinaCount": len(merge_result.unmatched),
        "ambiguousChinaCount": len(merge_result.ambiguous),
        "imagesEnabled": should_download_images,
        "englishImagesDownloaded": (
            image_summary.english_downloaded if image_summary else 0
        ),
        "chineseImagesDownloaded": (
            image_summary.chinese_downloaded if image_summary else 0
        ),
        "imagesSkipped": image_summary.skipped if image_summary else 0,
        "imageFailureCount": len(image_failures),
        "imageFailures": image_failures,
        "warnings": _build_warnings(merge_result.unmatched, merge_result.ambiguous),
    }

    riot_content["syncMetadata"] = {
        "syncedAt": synced_at,
        "riotLocale": config.riot.locale,
        "riotRegion": config.riot.region,
        "chinaSource": config.china.base_url,
        "riotCardCount": riot_card_count,
        "chinaCardCount": len(chinese_cards),
        "matchedChineseCardCount": len(merge_result.matched),
        "unmatchedChinaCount": len(merge_result.unmatched),
        "ambiguousChinaCount": len(merge_result.ambiguous),
        "imageFailureCount": len(image_failures),
    }

    output_directory = config.output.directory
    documents = {
        output_directory / config.output.json_filename: riot_content,
        output_directory / "unmatched_cn_cards.json": {
            "generatedAt": synced_at,
            "count": len(merge_result.unmatched),
            "records": merge_result.unmatched,
        },
        output_directory / "ambiguous_cn_cards.json": {
            "generatedAt": synced_at,
            "count": len(merge_result.ambiguous),
            "records": merge_result.ambiguous,
        },
        output_directory / "sync_report.json": sync_report,
    }
    report_progress("正在写入 JSON 文件……")
    write_json_bundle(documents, pretty=config.output.pretty_json)
    report_progress(f"同步完成，输出目录：{output_directory}")
    return sync_report


def _count_riot_cards(content: dict[str, Any]) -> int:
    return sum(
        len(set_value.get("cards", []))
        for set_value in content.get("sets", [])
        if isinstance(set_value, dict)
    )


def _build_warnings(
    unmatched: list[dict[str, Any]], ambiguous: list[dict[str, Any]]
) -> list[str]:
    warnings = []
    if unmatched:
        warnings.append(
            f"有 {len(unmatched)} 条简体中文记录未匹配，详情见 unmatched_cn_cards.json。"
        )
    if ambiguous:
        warnings.append(
            f"有 {len(ambiguous)} 条简体中文记录存在歧义，详情见 ambiguous_cn_cards.json。"
        )
    return warnings
