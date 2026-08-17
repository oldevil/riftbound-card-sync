from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Iterable


_CARD_CODE_RE = re.compile(
    r"^(?P<set>[A-Z0-9]+)-"
    r"(?P<serial>(?:\d{1,3}|R\d{1,2}|SP\d{1,2}|T\d{1,2}))"
    r"(?P<variant>[A-Z*]?)"
    r"(?:/(?P<set_size>\d+))?"
    r"(?:-(?P<promo>[A-Z]+))?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CardCode:
    raw: str
    normalized: str
    set_code: str
    serial: str
    variant: str
    set_size: int | None
    promo_marker: str

    @property
    def exact_key(self) -> tuple[str, str, str, str]:
        return self.set_code, self.serial, self.variant, self.promo_marker

    @property
    def base_key(self) -> tuple[str, str]:
        return self.set_code, self.serial

    def to_dict(self) -> dict[str, Any]:
        return {
            "raw": self.raw,
            "normalized": self.normalized,
            "setCode": self.set_code,
            "serial": self.serial,
            "variant": self.variant or None,
            "setSize": self.set_size,
            "promoMarker": self.promo_marker or None,
        }


@dataclass
class MatchResult:
    riot_card: dict[str, Any] | None
    chinese_card: dict[str, Any]
    strategy: str | None
    confidence: str | None
    candidates: list[dict[str, Any]]
    chinese_code: CardCode | None
    riot_code: CardCode | None = None


@dataclass
class MergeResult:
    matched: list[MatchResult]
    unmatched: list[dict[str, Any]]
    ambiguous: list[dict[str, Any]]


def parse_card_code(raw: object) -> CardCode | None:
    if raw is None:
        return None
    original = str(raw).strip()
    if not original:
        return None

    normalized = (
        original.upper()
        .replace("·", "-")
        .replace("•", "-")
        .replace("（", "(")
        .replace("）", ")")
        .replace(" ", "")
    )
    normalized = re.sub(r"[-–—]+", "-", normalized)
    # 中国官网部分促销牌使用 SFD-082b/221-P 的等价写法 SFD·082b/221·P。
    match = _CARD_CODE_RE.fullmatch(normalized)
    if not match:
        return None

    serial_raw = match.group("serial").upper()
    if serial_raw.isdigit():
        serial = str(int(serial_raw))
    else:
        prefix_match = re.fullmatch(r"([A-Z]+)(\d+)", serial_raw)
        if prefix_match:
            serial = f"{prefix_match.group(1)}{int(prefix_match.group(2)):02d}"
        else:
            serial = serial_raw

    set_size_raw = match.group("set_size")
    return CardCode(
        raw=original,
        normalized=normalized,
        set_code=match.group("set").upper(),
        serial=serial,
        variant=(match.group("variant") or "").lower(),
        set_size=int(set_size_raw) if set_size_raw else None,
        promo_marker=(match.group("promo") or "").upper(),
    )


def code_from_riot_card(card: dict[str, Any], set_code: str) -> CardCode | None:
    for value in (card.get("publicCode"), card.get("public_code"), card.get("code")):
        parsed = parse_card_code(value)
        if parsed:
            return parsed

    card_id = str(card.get("id", "")).strip().lower()
    if card_id:
        inferred = _code_from_riot_id(card_id, set_code)
        if inferred:
            return inferred

    collector = card.get("collectorNumber")
    if collector is None:
        return None
    return parse_card_code(f"{set_code}-{collector}")


def _code_from_riot_id(card_id: str, set_code: str) -> CardCode | None:
    escaped_set = re.escape(set_code.lower())
    patterns = [
        rf"^{escaped_set}-(?P<serial>r\d+|sp\d+|t\d+)$",
        rf"^{escaped_set}-(?P<serial>\d+)(?P<variant>[a-z]?)-(?P<size>\d+)$",
        rf"^{escaped_set}-(?P<serial>\d+)-star-(?P<size>\d+)$",
    ]
    for pattern in patterns:
        match = re.fullmatch(pattern, card_id)
        if not match:
            continue
        serial = match.group("serial")
        variant = match.groupdict().get("variant", "")
        if "-star-" in card_id:
            variant = "*"
        set_size = match.groupdict().get("size")
        suffix = f"{variant}/{set_size}" if set_size else variant
        return parse_card_code(f"{set_code}-{serial}{suffix}")
    return None


def merge_chinese_localizations(
    riot_content: dict[str, Any], chinese_cards: list[dict[str, Any]]
) -> MergeResult:
    riot_entries: list[tuple[dict[str, Any], CardCode]] = []
    exact_index: dict[tuple[str, str, str, str], list[tuple[dict[str, Any], CardCode]]] = {}
    base_index: dict[tuple[str, str], list[tuple[dict[str, Any], CardCode]]] = {}

    for set_value in riot_content.get("sets", []):
        set_code = str(set_value.get("id", "")).upper()
        for card in set_value.get("cards", []):
            code = code_from_riot_card(card, set_code)
            if not code:
                continue
            riot_entries.append((card, code))
            exact_index.setdefault(code.exact_key, []).append((card, code))
            base_index.setdefault(code.base_key, []).append((card, code))

    matched: list[MatchResult] = []
    unmatched: list[dict[str, Any]] = []
    ambiguous: list[dict[str, Any]] = []
    assigned_riot_ids: set[int] = set()

    for chinese_card in chinese_cards:
        chinese_code = parse_card_code(chinese_card.get("cardNo"))
        if not chinese_code:
            unmatched.append(
                _diagnostic_record(chinese_card, None, "invalid_chinese_card_code", [])
            )
            continue

        exact_candidates = exact_index.get(chinese_code.exact_key, [])
        available_exact = [
            entry for entry in exact_candidates if id(entry[0]) not in assigned_riot_ids
        ]
        if len(available_exact) == 1:
            riot_card, riot_code = available_exact[0]
            _attach_localization(
                riot_card,
                chinese_card,
                chinese_code,
                riot_code,
                "exact_normalized_code",
                "exact",
            )
            assigned_riot_ids.add(id(riot_card))
            matched.append(
                MatchResult(
                    riot_card,
                    chinese_card,
                    "exact_normalized_code",
                    "exact",
                    [riot_card],
                    chinese_code,
                    riot_code,
                )
            )
            continue

        base_candidates = [
            entry
            for entry in base_index.get(chinese_code.base_key, [])
            if id(entry[0]) not in assigned_riot_ids
        ]
        if len(base_candidates) == 1:
            riot_card, riot_code = base_candidates[0]
            _attach_localization(
                riot_card,
                chinese_card,
                chinese_code,
                riot_code,
                "unique_set_and_number",
                "high",
            )
            assigned_riot_ids.add(id(riot_card))
            matched.append(
                MatchResult(
                    riot_card,
                    chinese_card,
                    "unique_set_and_number",
                    "high",
                    [riot_card],
                    chinese_code,
                    riot_code,
                )
            )
            continue

        narrowed = _narrow_candidates(chinese_card, base_candidates)
        if len(narrowed) == 1:
            riot_card, riot_code = narrowed[0]
            _attach_localization(
                riot_card,
                chinese_card,
                chinese_code,
                riot_code,
                "unique_attribute_match",
                "medium",
            )
            assigned_riot_ids.add(id(riot_card))
            matched.append(
                MatchResult(
                    riot_card,
                    chinese_card,
                    "unique_attribute_match",
                    "medium",
                    [riot_card],
                    chinese_code,
                    riot_code,
                )
            )
        elif base_candidates:
            ambiguous.append(
                _diagnostic_record(
                    chinese_card,
                    chinese_code,
                    "multiple_riot_candidates",
                    base_candidates,
                )
            )
        else:
            unmatched.append(
                _diagnostic_record(
                    chinese_card, chinese_code, "no_riot_candidate", []
                )
            )

    return MergeResult(matched=matched, unmatched=unmatched, ambiguous=ambiguous)


def _narrow_candidates(
    chinese_card: dict[str, Any],
    candidates: list[tuple[dict[str, Any], CardCode]],
) -> list[tuple[dict[str, Any], CardCode]]:
    if len(candidates) <= 1:
        return candidates

    filters = [
        lambda card: _equal_number(
            chinese_card.get("energy"), _riot_stat(card, "energy")
        ),
        lambda card: _equal_number(
            chinese_card.get("power"), _riot_stat(card, "might")
        ),
        lambda card: _equal_number(
            chinese_card.get("returnEnergy"), _riot_stat(card, "power")
        ),
        lambda card: _artist_matches(chinese_card.get("artist"), card.get("art")),
        lambda card: _type_matches(chinese_card.get("cardCategoryList"), card.get("type")),
    ]
    current = candidates
    for predicate in filters:
        narrowed = [entry for entry in current if predicate(entry[0])]
        if len(narrowed) == 1:
            return narrowed
        if narrowed:
            current = narrowed
    return current


def _equal_number(left: object, right: object) -> bool:
    if left is None or right is None:
        return False
    try:
        return int(left) == int(right)
    except (TypeError, ValueError):
        return False


def _riot_stat(card: dict[str, Any], name: str) -> object:
    stats = card.get("stats")
    if isinstance(stats, dict):
        return stats.get(name)
    return card.get(name)


def _artist_matches(chinese_artist: object, art: object) -> bool:
    if not chinese_artist or not isinstance(art, dict):
        return False
    riot_artist = art.get("artist")
    return _normalized_text(chinese_artist) == _normalized_text(riot_artist)


def _type_matches(chinese_types: object, riot_type: object) -> bool:
    if not isinstance(chinese_types, list) or not riot_type:
        return False
    mapping = {
        "legendary": "legend",
        "hero_unit": "unit",
        "exclusive_unit": "unit",
        "unit": "unit",
        "indicator_unit": "unit",
        "exclusive_spell": "spell",
        "spell": "spell",
        "exclusive_equipment": "gear",
        "indicator_equipment": "gear",
        "equipment": "gear",
        "indicator_battlefield": "battlefield",
        "battlefield": "battlefield",
        "rune": "rune",
    }
    chinese_normalized = {mapping.get(str(value), str(value)) for value in chinese_types}
    riot_normalized = _normalized_type_values(riot_type)
    return bool(chinese_normalized & riot_normalized)


def _normalized_type_values(value: object) -> set[str]:
    if isinstance(value, str):
        values: Iterable[object] = [value]
    elif isinstance(value, list):
        values = value
    else:
        return set()
    result = set()
    for item in values:
        if isinstance(item, dict):
            item = item.get("id") or item.get("label")
        if item:
            result.add(str(item).strip().lower())
    return result


def _normalized_text(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def _attach_localization(
    riot_card: dict[str, Any],
    chinese_card: dict[str, Any],
    chinese_code: CardCode,
    riot_code: CardCode,
    strategy: str,
    confidence: str,
) -> None:
    localizations = riot_card.setdefault("localizations", {})
    localizations["zh-CN"] = {
        "source": "playloltcg.com",
        "sourceId": chinese_card.get("id"),
        "cardCode": chinese_code.to_dict(),
        "name": chinese_card.get("cardName") or "",
        "subtitle": chinese_card.get("subTitle") or "",
        "description": chinese_card.get("cardEffect") or "",
        "type": chinese_card.get("cardCategoryNameList") or [],
        "typeCodes": chinese_card.get("cardCategoryList") or [],
        "flavorText": chinese_card.get("flavorText") or "",
        "energy": chinese_card.get("energy"),
        "power": chinese_card.get("power"),
        "runeCost": chinese_card.get("returnEnergy"),
        "colors": chinese_card.get("cardColorList") or [],
        "hero": chinese_card.get("hero") or "",
        "region": chinese_card.get("region") or "",
        "tags": chinese_card.get("tag") or "",
        "artist": chinese_card.get("artist") or "",
        "rarity": {
            "code": chinese_card.get("rarity"),
            "name": chinese_card.get("rarityName") or "",
        },
        "treatment": {
            "code": chinese_card.get("extendRarity"),
            "name": chinese_card.get("extendRarityName") or "",
        },
        "products": [
            {"code": code, "name": name}
            for code, name in _zip_longest_strings(
                chinese_card.get("productCodeList"),
                chinese_card.get("productNameList"),
            )
        ],
        "qa": chinese_card.get("cardQaList") or [],
        "errata": chinese_card.get("errata") or "",
        "isPreview": bool(chinese_card.get("isPreview")),
        "image": {
            "frontURL": chinese_card.get("frontImage") or None,
            "backURL": chinese_card.get("backImage") or None,
            "frontLocalPath": None,
            "backLocalPath": None,
        },
        "matchMetadata": {
            "strategy": strategy,
            "confidence": confidence,
            "riotCardCode": riot_code.to_dict(),
        },
    }


def _zip_longest_strings(left: object, right: object) -> list[tuple[str, str]]:
    left_values = left if isinstance(left, list) else []
    right_values = right if isinstance(right, list) else []
    length = max(len(left_values), len(right_values))
    return [
        (
            str(left_values[index]) if index < len(left_values) else "",
            str(right_values[index]) if index < len(right_values) else "",
        )
        for index in range(length)
    ]


def _diagnostic_record(
    chinese_card: dict[str, Any],
    chinese_code: CardCode | None,
    reason: str,
    candidates: list[tuple[dict[str, Any], CardCode]],
) -> dict[str, Any]:
    return {
        "reason": reason,
        "normalizedCode": chinese_code.to_dict() if chinese_code else None,
        "chineseCard": chinese_card,
        "riotCandidates": [
            {
                "id": card.get("id"),
                "collectorNumber": card.get("collectorNumber"),
                "name": card.get("name"),
                "cardCode": code.to_dict(),
            }
            for card, code in candidates
        ],
    }
