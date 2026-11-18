"""T07 independent tests: daily-digest fixtures vs contract v1 (design appendix A).

The oracle below is a small, text-only reference reading of appendix A, written
from the spec. It never prints fixture content; failures show only case name,
rule ids and line numbers.
"""
import json
import re
import unittest
from datetime import date as _date

from tests import support

FIX = support.ROOT / "tests" / "fixtures" / "daily"
VALID = FIX / "valid"
INVALID = FIX / "invalid"

STREAMS = {"digest", "points"}
ACCEPTED = {1}
MAX_CHARS = 600
REQUIRED = {"title", "date", "contract"}
OPTIONAL = {"description", "tags", "draft"}
FORBIDDEN = {"relevant_to_me", "why_relevant"}

# (id, pattern, scope) from the T06 task brief
TEXT_RULES = [
    ("self-relevant", "与我相关", "all"), ("involves", "〔涉及", "all"),
    ("must-read", "今日必读", "all"), ("fetch-error", "抓取异常", "all"),
    ("field-relevant", "relevant_to_me", "all"), ("field-why", "why_relevant", "all"),
    ("bracket-open", "〔", "daily"), ("bracket-close", "〕", "daily"),
    ("todo-dash", "- [ ]", "daily"), ("done-dash", "- [x]", "daily"),
    ("done-dash-upper", "- [X]", "daily"), ("todo-star", "* [ ]", "daily"),
    ("shortcode", "{{<", "daily"), ("shortcode-md", "{{%", "daily"),
    ("image", "![", "daily"), ("skip-hint", "可略过", "daily"),
    ("reader-focus", "读者关注", "daily"), ("i-hold", "我持有", "daily"),
    ("my-card", "我的卡", "daily"),
]

HEADING = re.compile(r"^ {0,3}(#{1,6})([ \t]|$)")
ITEM = re.compile(r"^ {0,3}### \[[^\]]+\]\(https?://[^)\s]+\)\s*$")
UNDERLINE = re.compile(r"^ {0,3}[=-]+\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
PATHRE = re.compile(r"^content/daily/([^/]+)/(\d{4})-(\d{2})-(\d{2})\.md$")

TEXT_NAMES = ["TEXT__" + r[0] for r in TEXT_RULES]
OTHER_NAMES = [
    "ENCODING", "FM_FORMAT", "FM_DUPLICATE_KEY",
    "FM_FORBIDDEN_KEY__relevant_to_me", "FM_FORBIDDEN_KEY__why_relevant",
    "FM_UNKNOWN_KEY__build", "FM_UNKNOWN_KEY__layout", "FM_MISSING__title",
    "FM_TYPE__tags", "CONTRACT_VERSION", "PATH_PATTERN", "DATE_MISMATCH",
    "BODY_EMPTY", "ITEM_NO_LINK", "HEADING_LEVEL_h4", "HEADING_LEVEL_rule",
    "BODY_CODE_FENCE", "ITEM_TOO_LONG",
]
ALL_CASES = OTHER_NAMES + TEXT_NAMES


def expected(name):
    """Expected rule-id set for a case; R2: three cases hit two rules."""
    if name == "FM_FORBIDDEN_KEY__relevant_to_me":
        return {"FM_FORBIDDEN_KEY:relevant_to_me", "TEXT:field-relevant"}
    if name == "FM_FORBIDDEN_KEY__why_relevant":
        return {"FM_FORBIDDEN_KEY:why_relevant", "TEXT:field-why"}
    if name == "TEXT__involves":
        return {"TEXT:involves", "TEXT:bracket-open"}
    if name.startswith("TEXT__"):
        return {"TEXT:" + name[6:]}
    if name.startswith("FM_") and "__" in name:
        return {name.replace("__", ":")}
    if name.startswith("HEADING_LEVEL"):
        return {"HEADING_LEVEL"}
    return {name}


def block_lengths(body_lines):
    """Appendix A.3: blocks are the lines between heading lines."""
    out, cur, start = [], [], 0
    for i, ln in enumerate(body_lines):
        if HEADING.match(ln):
            out.append(("\n".join(cur).strip(), start))
            cur, start = [], i + 1
        else:
            cur.append(ln)
    out.append(("\n".join(cur).strip(), start))
    return [(len(t), s) for t, s in out]


def parse(path):
    """Return (rel_in_fixture_root, rawbytes, text|None, fm|None, body_lines)."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw, None
    return raw, text


def oracle(root, path):
    rel = path.relative_to(root).as_posix()
    rules = set()
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        return {"ENCODING"}
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return {"ENCODING"}
    # path
    m = PATHRE.match(rel)
    path_ok = bool(m) and m.group(1) in STREAMS
    if path_ok:
        try:
            _date(int(m.group(2)), int(m.group(3)), int(m.group(4)))
        except ValueError:
            path_ok = False
    if not path_ok:
        rules.add("PATH_PATTERN")
    # front matter
    if not text.startswith("{"):
        return rules | {"FM_FORMAT"}
    dups = []

    def hook(pairs):
        seen = set()
        for k, _ in pairs:
            if k.lower() in seen:
                dups.append(k)
            seen.add(k.lower())
        return {k.lower(): v for k, v in pairs}
    try:
        fm, end = json.JSONDecoder(object_pairs_hook=hook).raw_decode(text)
    except ValueError:
        return rules | {"FM_FORMAT"}
    if dups:
        rules.add("FM_DUPLICATE_KEY")
    body = text[end:]
    for k in fm:
        if k in FORBIDDEN:
            rules.add("FM_FORBIDDEN_KEY:" + k)
        elif k not in REQUIRED | OPTIONAL:
            rules.add("FM_UNKNOWN_KEY:" + k)
    for k in REQUIRED:
        if k not in fm:
            rules.add("FM_MISSING:" + k)
    t = fm.get("title")
    if "title" in fm and not (isinstance(t, str) and t.strip()):
        rules.add("FM_TYPE:title")
    d = fm.get("date")
    if "date" in fm:
        if not (isinstance(d, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d)):
            rules.add("FM_TYPE:date")
        elif path_ok and d != "-".join(m.group(2, 3, 4)):
            rules.add("DATE_MISMATCH")
    c = fm.get("contract")
    if "contract" in fm:
        if not isinstance(c, int) or isinstance(c, bool):
            rules.add("FM_TYPE:contract")
        elif c not in ACCEPTED:
            rules.add("CONTRACT_VERSION")
    if "tags" in fm and not (isinstance(fm["tags"], list)
                             and all(isinstance(x, str) for x in fm["tags"])):
        rules.add("FM_TYPE:tags")
    if "description" in fm and not isinstance(fm["description"], str):
        rules.add("FM_TYPE:description")
    if "draft" in fm and not isinstance(fm["draft"], bool):
        rules.add("FM_TYPE:draft")
    # body
    lines = body.split("\n")
    if not any(ln.startswith("### ") or re.match(r"^ {0,3}###([ \t]|$)", ln)
               for ln in lines):
        rules.add("BODY_EMPTY")
    for ln in lines:
        h = HEADING.match(ln)
        if h:
            n = len(h.group(1))
            if n == 3:
                if not ITEM.match(ln):
                    rules.add("ITEM_NO_LINK")
            elif n != 2:
                rules.add("HEADING_LEVEL")
        elif UNDERLINE.match(ln):
            rules.add("HEADING_LEVEL")
        if FENCE.match(ln):
            rules.add("BODY_CODE_FENCE")
    if any(n > MAX_CHARS for n, _ in block_lengths(lines)):
        rules.add("ITEM_TOO_LONG")
    # text rules over the whole file
    for rid, pat, scope in TEXT_RULES:
        if pat in text:
            rules.add("TEXT:" + rid)
    return rules


def files_in(d):
    return sorted(p for p in d.rglob("*") if p.is_file())


def split_front(text):
    fm, end = json.JSONDecoder().raw_decode(text)
    return fm, text[end:]


class TestLayout(unittest.TestCase):
    def test_invalid_case_set_is_exactly_the_list(self):
        have = {p.name for p in INVALID.iterdir() if p.is_dir()}
        self.assertEqual(have, set(ALL_CASES))
        self.assertEqual(len(ALL_CASES), 18 + 19)
        self.assertEqual(len(set(ALL_CASES)), len(ALL_CASES))

    def test_text_rule_list_has_19(self):
        self.assertEqual(len(TEXT_RULES), 19)

    def test_each_invalid_case_has_exactly_one_file_under_content_daily(self):
        for n in ALL_CASES:
            with self.subTest(case=n):
                fs = files_in(INVALID / n)
                self.assertEqual(len(fs), 1, [f.name for f in fs])
                rel = fs[0].relative_to(INVALID / n).as_posix()
                self.assertTrue(rel.startswith("content/daily/"), rel)

    def test_non_path_cases_use_default_path(self):
        for n in ALL_CASES:
            if n == "PATH_PATTERN":
                continue
            with self.subTest(case=n):
                rel = files_in(INVALID / n)[0].relative_to(INVALID / n).as_posix()
                self.assertEqual(rel, "content/daily/digest/2026-11-18.md")

    def test_valid_files_exact_set(self):
        have = {p.relative_to(VALID).as_posix() for p in files_in(VALID)}
        self.assertEqual(have, {
            "content/daily/digest/2026-11-18.md",
            "content/daily/points/2026-11-06.md",
            "content/daily/digest/2026-11-17.md",
            "content/daily/points/2026-11-05.md"})

    def test_nothing_outside_content_trees(self):
        for top in (VALID, INVALID):
            for p in files_in(top):
                rel = p.relative_to(top).parts
                idx = 1 if top is INVALID else 0
                self.assertEqual(rel[idx], "content", p.as_posix())


class TestValid(unittest.TestCase):
    def setUp(self):
        self.files = files_in(VALID)

    def test_utf8_no_bom_lf_only(self):
        for f in self.files:
            with self.subTest(f=f.name):
                raw = f.read_bytes()
                self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
                raw.decode("utf-8")
                self.assertNotIn(b"\r", raw)

    def test_front_matter_json_whitelist_and_date(self):
        for f in self.files:
            with self.subTest(f=f.parent.name + "/" + f.name):
                text = f.read_text("utf-8")
                self.assertTrue(text.startswith("{"))
                fm, _ = split_front(text)
                self.assertIsInstance(fm, dict)
                keys = {k.lower() for k in fm}
                self.assertEqual(len(keys), len(fm))
                self.assertTrue(REQUIRED <= keys)
                self.assertTrue(keys <= REQUIRED | OPTIONAL, keys - REQUIRED - OPTIONAL)
                self.assertEqual(fm["date"], f.stem)
                self.assertEqual(fm["contract"], 1)
                self.assertIsInstance(fm["title"], str)
                self.assertTrue(fm["title"].strip())
                self.assertIn(f.parent.name, STREAMS)

    def test_both_streams_covered(self):
        self.assertEqual({f.parent.name for f in self.files}, STREAMS)

    def test_items_are_links_and_headings_clean(self):
        for f in self.files:
            with self.subTest(f=f.name):
                _, body = split_front(f.read_text("utf-8"))
                n3 = 0
                for ln in body.split("\n"):
                    h = HEADING.match(ln)
                    if h:
                        self.assertIn(len(h.group(1)), (2, 3), "bad heading level")
                        if len(h.group(1)) == 3:
                            n3 += 1
                            self.assertRegex(ln, r"^### \[[^\]]+\]\(https://\S+\)$")
                    self.assertFalse(UNDERLINE.match(ln))
                    self.assertFalse(FENCE.match(ln))
                self.assertGreater(n3, 0)

    def test_no_all_or_daily_patterns(self):
        for f in self.files:
            text = f.read_text("utf-8")
            for rid, pat, scope in TEXT_RULES:
                with self.subTest(f=f.name, rule=rid):
                    self.assertNotIn(pat, text)

    def test_oracle_says_clean(self):
        for f in self.files:
            with self.subTest(f=f.name):
                self.assertEqual(oracle(VALID, f), set())

    def test_search_term_in_2026_11_18(self):
        t = (VALID / "content/daily/digest/2026-11-18.md").read_text("utf-8")
        self.assertIn("出口管制", t)

    def test_600_boundary_exact(self):
        f = VALID / "content/daily/digest/2026-11-17.md"
        _, body = split_front(f.read_text("utf-8"))
        lens = [n for n, _ in block_lengths(body.split("\n"))]
        self.assertIn(600, lens)
        self.assertLessEqual(max(lens), 600)

    def test_hash_ai_line_is_not_heading_and_inside_block(self):
        f = VALID / "content/daily/points/2026-11-05.md"
        _, body = split_front(f.read_text("utf-8"))
        lines = body.split("\n")
        hits = [i for i, ln in enumerate(lines) if ln.startswith("#AI")]
        self.assertTrue(hits, "no line starting with #AI")
        for i in hits:
            self.assertIsNone(HEADING.match(lines[i]))
        # it sits in a block that is a summary (follows an item heading)
        self.assertTrue(any(HEADING.match(l) for l in lines[:hits[0]]))


class TestInvalid(unittest.TestCase):
    def test_each_case_violates_expected_rule_set(self):
        for n in ALL_CASES:
            with self.subTest(case=n):
                f = files_in(INVALID / n)[0]
                got = oracle(INVALID / n, f)
                self.assertEqual(got, expected(n))

    def test_encoding_case_not_valid_utf8_or_bom(self):
        raw = files_in(INVALID / "ENCODING")[0].read_bytes()
        bad = raw.startswith(b"\xef\xbb\xbf")
        if not bad:
            with self.assertRaises(UnicodeDecodeError):
                raw.decode("utf-8")

    def test_path_pattern_case_filename_or_stream_bad(self):
        f = files_in(INVALID / "PATH_PATTERN")[0]
        rel = f.relative_to(INVALID / "PATH_PATTERN").as_posix()
        m = PATHRE.match(rel)
        self.assertTrue(m is None or m.group(1) not in STREAMS)

    def test_item_too_long_has_a_601_block_and_no_other_over(self):
        f = files_in(INVALID / "ITEM_TOO_LONG")[0]
        _, body = split_front(f.read_text("utf-8"))
        lens = sorted(n for n, _ in block_lengths(body.split("\n")))
        self.assertEqual(lens[-1], 601)
        self.assertLessEqual(lens[-2] if len(lens) > 1 else 0, 600)

    def test_heading_level_cases_are_distinct_kinds(self):
        h4 = files_in(INVALID / "HEADING_LEVEL_h4")[0].read_text("utf-8")
        rule = files_in(INVALID / "HEADING_LEVEL_rule")[0].read_text("utf-8")
        self.assertTrue(any(re.match(r"^ {0,3}#{4,6}([ \t]|$)", l) or re.match(r"^ {0,3}#([ \t]|$)", l)
                           for l in h4.split("\n")))
        self.assertTrue(any(UNDERLINE.match(l) for l in rule.split("\n")[1:]))

    def test_text_cases_contain_own_pattern(self):
        for rid, pat, _ in TEXT_RULES:
            with self.subTest(rule=rid):
                t = files_in(INVALID / ("TEXT__" + rid))[0].read_text("utf-8")
                self.assertIn(pat, t)

    def test_non_text_cases_have_no_text_hits(self):
        for n in OTHER_NAMES:
            if n in ("FM_FORBIDDEN_KEY__relevant_to_me", "FM_FORBIDDEN_KEY__why_relevant",
                     "ENCODING"):
                continue
            with self.subTest(case=n):
                f = files_in(INVALID / n)[0]
                t = f.read_text("utf-8")
                for rid, pat, _ in TEXT_RULES:
                    self.assertNotIn(pat, t, rid)

    def test_guard_oracle_is_quiet_on_good_and_loud_on_bad(self):
        # oracle two-sided sanity: a mutated valid file must trip
        import tempfile, pathlib
        src = (VALID / "content/daily/digest/2026-11-18.md").read_text("utf-8")
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            p = root / "content/daily/digest/2026-11-18.md"
            p.parent.mkdir(parents=True)
            p.write_text(src, "utf-8")
            self.assertEqual(oracle(root, p), set())
            p.write_text(src + "\n与我相关\n", "utf-8")
            self.assertEqual(oracle(root, p), {"TEXT:self-relevant"})


if __name__ == "__main__":
    unittest.main()
