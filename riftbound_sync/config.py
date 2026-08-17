from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tomllib


class ConfigError(ValueError):
    """配置文件无效。"""


@dataclass(frozen=True)
class RiotConfig:
    api_key: str
    region: str = "americas"
    locale: str = "en"
    timeout_seconds: float = 30
    max_retries: int = 4


@dataclass(frozen=True)
class ChinaConfig:
    base_url: str = "https://lol-api.playloltcg.com"
    page_size: int = 500
    timeout_seconds: float = 30
    max_retries: int = 4


@dataclass(frozen=True)
class OutputConfig:
    directory: Path
    json_filename: str = "riftbound_cards.json"
    pretty_json: bool = True


@dataclass(frozen=True)
class ImageConfig:
    download: bool = True
    concurrency: int = 8
    timeout_seconds: float = 60
    max_retries: int = 4
    skip_existing: bool = True


@dataclass(frozen=True)
class AppConfig:
    riot: RiotConfig
    china: ChinaConfig
    output: OutputConfig
    images: ImageConfig
    project_root: Path


def _positive_number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ConfigError(f"{name} 必须是正数")
    return float(value)


def _positive_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConfigError(f"{name} 必须是正整数")
    return value


def load_config(path: Path) -> AppConfig:
    path = path.expanduser().resolve()
    if not path.is_file():
        raise ConfigError(f"配置文件不存在：{path}")

    try:
        with path.open("rb") as file:
            raw = tomllib.load(file)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"TOML 格式错误：{error}") from error

    project_root = path.parent
    riot_raw = raw.get("riot", {})
    china_raw = raw.get("china", {})
    output_raw = raw.get("output", {})
    images_raw = raw.get("images", {})

    api_key = str(riot_raw.get("api_key", "")).strip()
    if not api_key or "请替换" in api_key or not api_key.startswith("RGAPI-"):
        raise ConfigError("请在 config.toml 的 riot.api_key 中填写有效的 RGAPI- Key")

    region = str(riot_raw.get("region", "americas")).strip().lower()
    if region not in {"americas", "europe", "asia"}:
        raise ConfigError("riot.region 只能是 americas、europe 或 asia")

    output_directory_raw = str(output_raw.get("directory", "data")).strip()
    if not output_directory_raw:
        raise ConfigError("output.directory 不能为空")
    output_directory = Path(output_directory_raw).expanduser()
    if not output_directory.is_absolute():
        output_directory = project_root / output_directory
    output_directory = output_directory.resolve()

    json_filename = str(output_raw.get("json_filename", "riftbound_cards.json")).strip()
    if not json_filename or Path(json_filename).name != json_filename:
        raise ConfigError("output.json_filename 必须是单独的文件名")

    riot = RiotConfig(
        api_key=api_key,
        region=region,
        locale=str(riot_raw.get("locale", "en")).strip() or "en",
        timeout_seconds=_positive_number(
            riot_raw.get("timeout_seconds", 30), "riot.timeout_seconds"
        ),
        max_retries=_positive_int(riot_raw.get("max_retries", 4), "riot.max_retries"),
    )
    china = ChinaConfig(
        base_url=str(
            china_raw.get("base_url", "https://lol-api.playloltcg.com")
        ).rstrip("/"),
        page_size=_positive_int(china_raw.get("page_size", 500), "china.page_size"),
        timeout_seconds=_positive_number(
            china_raw.get("timeout_seconds", 30), "china.timeout_seconds"
        ),
        max_retries=_positive_int(
            china_raw.get("max_retries", 4), "china.max_retries"
        ),
    )
    output = OutputConfig(
        directory=output_directory,
        json_filename=json_filename,
        pretty_json=bool(output_raw.get("pretty_json", True)),
    )
    images = ImageConfig(
        download=bool(images_raw.get("download", True)),
        concurrency=_positive_int(
            images_raw.get("concurrency", 8), "images.concurrency"
        ),
        timeout_seconds=_positive_number(
            images_raw.get("timeout_seconds", 60), "images.timeout_seconds"
        ),
        max_retries=_positive_int(
            images_raw.get("max_retries", 4), "images.max_retries"
        ),
        skip_existing=bool(images_raw.get("skip_existing", True)),
    )

    return AppConfig(
        riot=riot,
        china=china,
        output=output,
        images=images,
        project_root=project_root,
    )
