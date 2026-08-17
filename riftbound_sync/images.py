from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import mimetypes
import os
from pathlib import Path
import re
import tempfile
from typing import Any
from urllib.parse import urlparse

from .config import ImageConfig
from .http import HttpRequestError, request_bytes


@dataclass
class ImageTask:
    url: str
    directory: Path
    relative_directory: Path
    stem: str
    language: str
    card_id: str
    target: dict[str, Any]
    target_key: str


@dataclass(frozen=True)
class ImageResult:
    task: ImageTask
    status: str
    relative_path: str | None = None
    error: str | None = None


@dataclass
class ImageDownloadSummary:
    english_downloaded: int = 0
    chinese_downloaded: int = 0
    skipped: int = 0
    failures: list[dict[str, str]] | None = None

    def __post_init__(self) -> None:
        if self.failures is None:
            self.failures = []


def collect_image_tasks(
    riot_content: dict[str, Any],
    unmatched: list[dict[str, Any]],
    ambiguous: list[dict[str, Any]],
    output_directory: Path,
) -> list[ImageTask]:
    tasks: list[ImageTask] = []
    image_root = output_directory / "images"

    for set_value in riot_content.get("sets", []):
        set_code = _safe_component(set_value.get("id") or "unknown")
        for card in set_value.get("cards", []):
            card_id = str(card.get("id") or card.get("collectorNumber") or "card")
            art = card.get("art")
            if isinstance(art, dict):
                art["localPath"] = None
                english_url = art.get("fullURL") or art.get("thumbnailURL")
                if english_url:
                    relative_directory = Path("images") / "en" / set_code
                    tasks.append(
                        ImageTask(
                            url=str(english_url),
                            directory=image_root / "en" / set_code,
                            relative_directory=relative_directory,
                            stem=_safe_component(card_id),
                            language="en",
                            card_id=card_id,
                            target=art,
                            target_key="localPath",
                        )
                    )

            localization = card.get("localizations", {}).get("zh-CN")
            if isinstance(localization, dict):
                _collect_chinese_tasks(
                    localization.get("image"),
                    source_id=localization.get("sourceId") or card_id,
                    card_code=localization.get("cardCode"),
                    set_code=set_code,
                    image_root=image_root,
                    tasks=tasks,
                )

    for record in [*unmatched, *ambiguous]:
        chinese_card = record.get("chineseCard")
        if not isinstance(chinese_card, dict):
            continue
        parsed = record.get("normalizedCode")
        set_code = _safe_component(
            parsed.get("setCode") if isinstance(parsed, dict) else "unknown"
        )
        image_target = chinese_card.setdefault(
            "localImages", {"frontLocalPath": None, "backLocalPath": None}
        )
        _collect_chinese_tasks(
            {
                "frontURL": chinese_card.get("frontImage"),
                "backURL": chinese_card.get("backImage"),
                **image_target,
            },
            source_id=chinese_card.get("id") or chinese_card.get("cardNo") or "card",
            card_code=parsed,
            set_code=set_code,
            image_root=image_root,
            tasks=tasks,
            final_target=image_target,
        )

    return tasks


def _collect_chinese_tasks(
    image: object,
    *,
    source_id: object,
    card_code: object,
    set_code: str,
    image_root: Path,
    tasks: list[ImageTask],
    final_target: dict[str, Any] | None = None,
) -> None:
    if not isinstance(image, dict):
        return
    target = final_target or image
    stem_base = _safe_component(source_id)
    if stem_base == "unknown" and isinstance(card_code, dict):
        stem_base = _safe_component(card_code.get("normalized") or "card")

    for side in ("front", "back"):
        url_key = f"{side}URL"
        local_key = f"{side}LocalPath"
        target[local_key] = None
        url = image.get(url_key)
        if not url:
            continue
        relative_directory = Path("images") / "zh-CN" / set_code
        tasks.append(
            ImageTask(
                url=str(url),
                directory=image_root / "zh-CN" / set_code,
                relative_directory=relative_directory,
                stem=f"{stem_base}-{side}",
                language="zh-CN",
                card_id=str(source_id),
                target=target,
                target_key=local_key,
            )
        )


def download_images(
    tasks: list[ImageTask],
    config: ImageConfig,
    *,
    force: bool = False,
) -> ImageDownloadSummary:
    summary = ImageDownloadSummary()
    if not tasks:
        return summary

    with ThreadPoolExecutor(max_workers=config.concurrency) as executor:
        futures = {
            executor.submit(_download_one, task, config, force): task for task in tasks
        }
        for future in as_completed(futures):
            task = futures[future]
            try:
                result = future.result()
            except Exception as error:  # 防止单张图片使整个同步失败。
                result = ImageResult(task=task, status="failed", error=str(error))

            if result.relative_path:
                task.target[task.target_key] = result.relative_path
            if result.status == "downloaded":
                if task.language == "en":
                    summary.english_downloaded += 1
                else:
                    summary.chinese_downloaded += 1
            elif result.status == "skipped":
                summary.skipped += 1
            else:
                summary.failures.append(
                    {
                        "language": task.language,
                        "cardId": task.card_id,
                        "url": task.url,
                        "error": result.error or "未知错误",
                    }
                )
    return summary


def _download_one(
    task: ImageTask, config: ImageConfig, force: bool
) -> ImageResult:
    task.directory.mkdir(parents=True, exist_ok=True)

    if config.skip_existing and not force:
        existing = _find_existing(task.directory, task.stem)
        if existing:
            relative_path = (task.relative_directory / existing.name).as_posix()
            return ImageResult(task, "skipped", relative_path=relative_path)

    try:
        response = request_bytes(
            url=task.url,
            headers={"Accept": "image/*,*/*;q=0.8"},
            timeout=config.timeout_seconds,
            max_retries=config.max_retries,
        )
    except HttpRequestError as error:
        return ImageResult(task, "failed", error=str(error))

    if not response.body:
        return ImageResult(task, "failed", error="服务器返回空图片")

    extension = _detect_extension(
        task.url, response.headers.get("content-type", ""), response.body
    )
    destination = task.directory / f"{task.stem}{extension}"
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=f".{task.stem}-",
            suffix=".tmp",
            dir=task.directory,
            delete=False,
        ) as temporary:
            temporary.write(response.body)
            temporary.flush()
            os.fsync(temporary.fileno())
            temporary_path = Path(temporary.name)
        temporary_path.replace(destination)
        _remove_other_variants(task.directory, task.stem, destination)
    except BaseException:
        if temporary_path:
            temporary_path.unlink(missing_ok=True)
        raise

    relative_path = (task.relative_directory / destination.name).as_posix()
    return ImageResult(task, "downloaded", relative_path=relative_path)


def _remove_other_variants(directory: Path, stem: str, current: Path) -> None:
    for candidate in directory.glob(f"{stem}.*"):
        if candidate != current and candidate.is_file():
            candidate.unlink(missing_ok=True)


def _find_existing(directory: Path, stem: str) -> Path | None:
    for candidate in sorted(directory.glob(f"{stem}.*")):
        if (
            candidate.is_file()
            and candidate.stat().st_size > 0
            and not candidate.name.endswith(".tmp")
        ):
            return candidate
    return None


def _detect_extension(url: str, content_type: str, body: bytes) -> str:
    mime_type = content_type.split(";", 1)[0].strip().lower()
    mime_extensions = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/webp": ".webp",
        "image/gif": ".gif",
        "image/avif": ".avif",
        "image/svg+xml": ".svg",
    }
    if mime_type in mime_extensions:
        return mime_extensions[mime_type]

    path_suffix = Path(urlparse(url).path).suffix.lower()
    if path_suffix in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif", ".svg"}:
        return ".jpg" if path_suffix == ".jpeg" else path_suffix

    if body.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if body.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if body.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    if body.startswith(b"RIFF") and body[8:12] == b"WEBP":
        return ".webp"
    guessed = mimetypes.guess_extension(mime_type) if mime_type else None
    return guessed or ".img"


def _safe_component(value: object) -> str:
    normalized = re.sub(r"[^A-Za-z0-9._*-]+", "-", str(value or "unknown")).strip(
        ".-"
    )
    return normalized or "unknown"
