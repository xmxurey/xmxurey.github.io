"""T06: data/publish_rules.toml holds exactly the specified rules."""
import tomllib
import unittest

from tests import support

RULES = support.ROOT / "data" / "publish_rules.toml"

ALL = [
    ("self-relevant", "与我相关"),
    ("involves", "〔涉及"),
    ("must-read", "今日必读"),
    ("fetch-error", "抓取异常"),
    ("field-relevant", "relevant_to_me"),
    ("field-why", "why_relevant"),
]
DAILY = [
    ("bracket-open", "〔"),
    ("bracket-close", "〕"),
    ("todo-dash", "- [ ]"),
    ("done-dash", "- [x]"),
    ("done-dash-upper", "- [X]"),
    ("todo-star", "* [ ]"),
    ("shortcode", "{{<"),
    ("shortcode-md", "{{%"),
    ("image", "!["),
    ("skip-hint", "可略过"),
    ("reader-focus", "读者关注"),
    ("i-hold", "我持有"),
    ("my-card", "我的卡"),
]
EXPECTED = {(i, p, "all") for i, p in ALL} | {(i, p, "daily") for i, p in DAILY}


class RulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(RULES, "rb") as f:
            cls.data = tomllib.load(f)
        cls.raw = RULES.read_text(encoding="utf-8")

    def test_top_level_keys(self):
        self.assertEqual(set(self.data), {"rules_version", "forbidden_keys", "text", "daily"})
        self.assertEqual(self.data["rules_version"], 1)
        self.assertEqual(self.data["forbidden_keys"], ["relevant_to_me", "why_relevant"])

    def test_text_rules_exact(self):
        text = self.data["text"]
        self.assertEqual(len(text), 19)
        for t in text:
            self.assertEqual(set(t), {"id", "pattern", "scope"})
        self.assertEqual({(t["id"], t["pattern"], t["scope"]) for t in text}, EXPECTED)

    def test_daily_section(self):
        d = self.data["daily"]
        self.assertEqual(set(d), {"streams", "accepted_contracts", "item_max_chars",
                                  "hugo_auto_keys", "site_cascade_keys", "contracts"})
        self.assertEqual(d["streams"], ["digest", "points"])
        self.assertEqual(d["accepted_contracts"], [1])
        self.assertEqual(d["item_max_chars"], 600)
        self.assertEqual(d["hugo_auto_keys"], ["iscjklanguage", "lastmod", "publishdate"])
        self.assertEqual(d["site_cascade_keys"], [])

    def test_contract_1(self):
        c = self.data["daily"]["contracts"]
        self.assertEqual(set(c), {"1"})
        self.assertEqual(set(c["1"]), {"required_keys", "optional_keys"})
        self.assertEqual(c["1"]["required_keys"], ["title", "date", "contract"])
        self.assertEqual(c["1"]["optional_keys"], ["description", "tags", "draft"])

    def test_ids_unique(self):
        ids = [t["id"] for t in self.data["text"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_patterns_safe(self):
        for t in self.data["text"]:
            p = t["pattern"]
            self.assertTrue(p, t["id"])
            for ch in p:
                o = ord(ch)
                self.assertNotIn(ch, '"\\', t["id"])
                self.assertFalse(o <= 0x1F or 0x7F <= o <= 0x9F, t["id"])

    def test_safety_check_catches_bad_patterns(self):
        # the predicate used above must reject bad characters (guard's other side)
        bad = ['a"b', "a\\b", "a\x00b", "a\x1fb", "a\x7fb", "a\x9fb"]
        for p in bad:
            self.assertTrue(any(ch in '"\\' or ord(ch) <= 0x1F or 0x7F <= ord(ch) <= 0x9F
                                for ch in p), repr(p))

    def test_comments_present(self):
        comments = "\n".join(l for l in self.raw.splitlines() if l.lstrip().startswith("#"))
        self.assertIn("字面子串", comments)
        self.assertIn('"', comments)  # mentions the forbidden quote
        self.assertIn("\\", comments)  # mentions the forbidden backslash
        self.assertIn("控制字符", comments)
        self.assertIn("site_cascade_keys", comments)


if __name__ == "__main__":
    unittest.main()
