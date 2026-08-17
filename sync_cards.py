from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from riftbound_sync import ConfigError, load_config, run_sync
from riftbound_sync.china_client import ChinaApiError
from riftbound_sync.http import HttpRequestError
from riftbound_sync.riot_client import RiotApiError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="同步 Riot Riftbound 英文卡牌、简体中文资料和中英文卡图。"
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).resolve().parent / "config.toml",
        help="TOML 配置文件路径（默认：项目根目录 config.toml）",
    )
    image_group = parser.add_mutually_exclusive_group()
    image_group.add_argument(
        "--skip-images", action="store_true", help="只同步元数据，不下载图片"
    )
    image_group.add_argument(
        "--force-images", action="store_true", help="强制重新下载所有图片"
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        config = load_config(args.config)
        report = run_sync(
            config,
            skip_images=args.skip_images,
            force_images=args.force_images,
            progress=lambda message: print(message, flush=True),
        )
    except (ConfigError, RiotApiError, ChinaApiError, HttpRequestError) as error:
        print(f"同步失败：{error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n同步已取消；不会覆盖未完成的 JSON 输出。", file=sys.stderr)
        return 130
    except Exception as error:
        print(f"同步失败：{type(error).__name__}: {error}", file=sys.stderr)
        return 1

    print(
        json.dumps(
            {
                "matched": report["matchedChineseCardCount"],
                "unmatched": report["unmatchedChinaCount"],
                "ambiguous": report["ambiguousChinaCount"],
                "englishImagesDownloaded": report["englishImagesDownloaded"],
                "chineseImagesDownloaded": report["chineseImagesDownloaded"],
                "imageFailures": report["imageFailureCount"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
