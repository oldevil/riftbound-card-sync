from __future__ import annotations

import unittest

from riftbound_sync.matcher import (
    code_from_riot_card,
    merge_chinese_localizations,
    parse_card_code,
)


class CardCodeTests(unittest.TestCase):
    def test_parses_common_and_special_codes(self) -> None:
        cases = {
            "OGN·001/298": ("OGN", "1", "", 298, ""),
            "UNL-131a/219": ("UNL", "131", "a", 219, ""),
            "UNL-226*/219": ("UNL", "226", "*", 219, ""),
            "UNL-R01": ("UNL", "R01", "", None, ""),
            "VEN·SP1": ("VEN", "SP01", "", None, ""),
            "SFD·T03": ("SFD", "T03", "", None, ""),
            "SFD·082b/221·P": ("SFD", "82", "b", 221, "P"),
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                parsed = parse_card_code(raw)
                self.assertIsNotNone(parsed)
                assert parsed is not None
                self.assertEqual(
                    (
                        parsed.set_code,
                        parsed.serial,
                        parsed.variant,
                        parsed.set_size,
                        parsed.promo_marker,
                    ),
                    expected,
                )

    def test_rejects_invalid_code(self) -> None:
        self.assertIsNone(parse_card_code("不是卡号"))

    def test_infers_variant_from_riot_id(self) -> None:
        card = {"id": "unl-226-star-219", "collectorNumber": 226}
        parsed = code_from_riot_card(card, "UNL")
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed.exact_key, ("UNL", "226", "*", ""))


class MatcherTests(unittest.TestCase):
    def test_exact_match_adds_chinese_localization(self) -> None:
        riot_content = {
            "game": "Riftbound",
            "sets": [
                {
                    "id": "UNL",
                    "name": "Unleashed",
                    "cards": [
                        {
                            "id": "unl-131-219",
                            "collectorNumber": 131,
                            "set": "UNL",
                            "name": "Abandon",
                            "description": "Counter a spell.",
                            "type": "spell",
                            "stats": {
                                "energy": 2,
                                "might": None,
                                "cost": None,
                                "power": None,
                            },
                            "art": {
                                "thumbnailURL": "https://example.test/thumb.png",
                                "fullURL": "https://example.test/full.png",
                                "artist": "Kudos Productions",
                            },
                        }
                    ],
                }
            ],
        }
        chinese_cards = [
            {
                "id": 34674,
                "cardNo": "UNL-131/219",
                "cardName": "遗弃",
                "subTitle": "",
                "cardCategoryList": ["spell"],
                "cardCategoryNameList": ["法术"],
                "cardColorList": ["purple"],
                "cardEffect": "无效化一个法术。",
                "flavorText": "",
                "energy": 2,
                "returnEnergy": None,
                "power": None,
                "artist": "Kudos Productions",
                "frontImage": "https://example.test/zh.webp",
                "backImage": "",
                "rarity": "rune_glimmer",
                "rarityName": "不凡",
                "extendRarity": "base_inscript",
                "extendRarityName": "平卡",
            }
        ]

        result = merge_chinese_localizations(riot_content, chinese_cards)

        self.assertEqual(len(result.matched), 1)
        self.assertEqual(result.unmatched, [])
        self.assertEqual(result.ambiguous, [])
        localization = riot_content["sets"][0]["cards"][0]["localizations"][
            "zh-CN"
        ]
        self.assertEqual(localization["name"], "遗弃")
        self.assertEqual(localization["description"], "无效化一个法术。")
        self.assertEqual(
            localization["matchMetadata"]["strategy"], "exact_normalized_code"
        )

    def test_ambiguous_base_number_is_not_guessed(self) -> None:
        riot_content = {
            "sets": [
                {
                    "id": "OGN",
                    "cards": [
                        {
                            "id": "ogn-066-298",
                            "collectorNumber": 66,
                            "name": "Ahri",
                            "type": "unit",
                            "stats": {},
                        },
                        {
                            "id": "ogn-066a-298",
                            "collectorNumber": 66,
                            "name": "Ahri",
                            "type": "unit",
                            "stats": {},
                        },
                    ],
                }
            ]
        }
        chinese_cards = [
            {
                "id": 1,
                "cardNo": "OGN·066b/298",
                "cardName": "阿狸",
                "cardCategoryList": ["unit"],
                "energy": None,
                "power": None,
                "returnEnergy": None,
            }
        ]

        result = merge_chinese_localizations(riot_content, chinese_cards)

        self.assertEqual(result.matched, [])
        self.assertEqual(result.unmatched, [])
        self.assertEqual(len(result.ambiguous), 1)
        self.assertEqual(len(result.ambiguous[0]["riotCandidates"]), 2)

    def test_unknown_card_is_reported_unmatched(self) -> None:
        result = merge_chinese_localizations(
            {"sets": []}, [{"id": 99, "cardNo": "XYZ·001", "cardName": "未知"}]
        )
        self.assertEqual(len(result.unmatched), 1)
        self.assertEqual(result.unmatched[0]["reason"], "no_riot_candidate")


if __name__ == "__main__":
    unittest.main()
