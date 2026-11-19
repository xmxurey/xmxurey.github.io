#!/usr/bin/env python3
"""Publish-privacy checker shared by L1 (source) and L3 (output).

  python3 scripts/check_site.py source [--root DIR] [FILE ...]
  python3 scripts/check_site.py output [--root DIR] --dir DIR

Rules come from <root>/data/publish_rules.toml (root defaults to this script's
repository).  Output is one `path:line: RULE` per violation plus a final
`共 N 条违规`; matched text and field values are never printed.
Exit codes: 0 clean, 1 violations, 2 any error (bad rules, bad arguments,
Python too old, unexpected exception).

Standard library only, single file: the export script runs it with the system
python3 before `git commit`.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
from pathlib import Path
from typing import NamedTuple

try:
    import tomllib
except ImportError:  # Python < 3.11; main() reports it and exits 2
    tomllib = None

MIN_PYTHON = (3, 11)
DEFAULT_ROOT = Path(__file__).resolve().parent.parent
RULES_REL = Path("data") / "publish_rules.toml"
# L3 scans every output file that is not binary, whatever its suffix: static/ is copied
# as-is, so a .md, .js, .svg or extension-less file there is published too.  Binary means
# a NUL byte within the first BINARY_SNIFF_BYTES (images, fonts and archives have one).
BINARY_SNIFF_BYTES = 8192
# Keys that change how or where a page is published must never arrive by cascade.
PUBLISH_CONTROL_KEYS = {"build", "_build", "outputs", "layout", "type", "url", "slug",
                        "aliases", "headless", "cascade"}
# Types of the contract keys this checker knows (appendix A.2).
KEY_TYPES = {
    "title": lambda v: isinstance(v, str) and v.strip() != "",
    "date": lambda v: isinstance(v, str) and _parse_date(v) is not None,
    "contract": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "description": lambda v: isinstance(v, str),
    "tags": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
    "draft": lambda v: isinstance(v, bool),
}

HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]|$)")
ITEM_RE = re.compile(r"^ {0,3}### \[[^\]]+\]\(https?://\S+\)[ \t]*$")
UNDERLINE_RE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
FENCE_RE = re.compile(r"^\s*(?:```|~~~)")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
RULE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
SAFE_KEY_RE = re.compile(r"^[a-z0-9_-]{1,64}$")


class Violation(NamedTuple):
    path: str
    line: int
    rule: str


class RulesError(Exception):
    """The rules file is missing, unparsable or rejected."""


class ContractError(Exception):
    """A daily article cannot be parsed per the contract."""

    def __init__(self, rule_id: str, line: int):
        super().__init__(rule_id, line)
        self.rule_id = rule_id
        self.line = line


class UsageError(Exception):
    """Bad command-line arguments (exit code 2)."""


# ---------------------------------------------------------------- rules

def _str_list(value, what: str) -> list:
    if not isinstance(value, list) or not all(isinstance(x, str) and x for x in value):
        raise RulesError(what + " 必须是非空字符串列表")
    return value


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _bad_pattern_char(ch: str) -> bool:
    code = ord(ch)
    return ch in '"\\' or code <= 0x1F or 0x7F <= code <= 0x9F


def load_rules(path: Path) -> dict:
    """Read and validate data/publish_rules.toml; raise RulesError on any problem."""
    try:
        with open(path, "rb") as f:
            rules = tomllib.load(f)
    except FileNotFoundError:
        raise RulesError("规则文件不存在") from None
    except (OSError, ValueError):  # TOMLDecodeError is a ValueError
        raise RulesError("规则文件无法读取或解析") from None

    if not (_is_int(rules.get("rules_version")) and rules["rules_version"] == 1):
        raise RulesError("rules_version 必须是 1")
    forbidden = {k.lower() for k in _str_list(rules.get("forbidden_keys"), "forbidden_keys")}

    text = rules.get("text")
    if not isinstance(text, list) or not text:
        raise RulesError("缺少 [[text]] 规则")
    seen_ids = set()
    for rule in text:
        if not isinstance(rule, dict):
            raise RulesError("[[text]] 条目必须是表")
        rid, pattern, scope = rule.get("id"), rule.get("pattern"), rule.get("scope")
        if not (isinstance(rid, str) and RULE_ID_RE.match(rid)) or rid in seen_ids:
            raise RulesError("[[text]] 的 id 缺失、含非法字符或重复")
        seen_ids.add(rid)
        if not isinstance(pattern, str) or not pattern:
            raise RulesError("规则 %s 的 pattern 必须是非空字符串" % rid)
        if any(_bad_pattern_char(ch) for ch in pattern):
            raise RulesError("规则 %s 的 pattern 含双引号、反斜杠或控制字符" % rid)
        if scope not in ("all", "daily"):
            raise RulesError("规则 %s 的 scope 必须是 all 或 daily" % rid)

    daily = rules.get("daily")
    if not isinstance(daily, dict):
        raise RulesError("缺少 [daily] 表")
    _str_list(daily.get("streams"), "daily.streams")
    _str_list(daily.get("hugo_auto_keys"), "daily.hugo_auto_keys")
    cascade = daily.get("site_cascade_keys")
    if not isinstance(cascade, list) or not all(isinstance(x, str) and x for x in cascade):
        raise RulesError("daily.site_cascade_keys 必须是字符串列表")
    cascade = {k.lower() for k in cascade}
    if cascade & forbidden:
        raise RulesError("site_cascade_keys 与 forbidden_keys 重叠")
    if cascade & PUBLISH_CONTROL_KEYS:
        raise RulesError("site_cascade_keys 含发布控制键")
    max_chars = daily.get("item_max_chars")
    if not (_is_int(max_chars) and max_chars > 0):
        raise RulesError("daily.item_max_chars 必须是正整数")
    accepted = daily.get("accepted_contracts")
    if not isinstance(accepted, list) or not accepted or not all(_is_int(v) for v in accepted):
        raise RulesError("daily.accepted_contracts 必须是非空整数列表")
    contracts = daily.get("contracts")
    if not isinstance(contracts, dict):
        raise RulesError("缺少 [daily.contracts] 表")
    for version in accepted:
        table = contracts.get(str(version))
        if not isinstance(table, dict):
            raise RulesError("accepted_contracts 中的版本 %d 没有对应的 contracts 表" % version)
        _str_list(table.get("required_keys"), "required_keys")
        if not isinstance(table.get("optional_keys"), list) or not all(
                isinstance(x, str) and x for x in table["optional_keys"]):
            raise RulesError("optional_keys 必须是字符串列表")
    return rules


def _text_rules(rules: dict, scopes: set[str]) -> list:
    return [r for r in rules["text"] if r["scope"] in scopes]


# ---------------------------------------------------------------- text rules

def check_text(rel: str, text: str, rules: dict, scopes: set[str]) -> list[Violation]:
    """Literal-substring match of the in-scope text rules, line by line."""
    active = _text_rules(rules, scopes)
    out = []
    for lineno, line in enumerate(text.split("\n"), 1):
        for rule in active:
            if rule["pattern"] in line:
                out.append(Violation(rel, lineno, "TEXT:" + rule["id"]))
    return out


# ---------------------------------------------------------------- daily articles

def _parse_date(value: str):
    if not DATE_RE.match(value):
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


def _decode_front_matter(text: str):
    """Return (front_matter, end_offset); raise ContractError."""
    duplicates = []

    def pairs_hook(pairs):
        seen = set()
        for key, _ in pairs:
            if key.lower() in seen:
                duplicates.append(key)
            seen.add(key.lower())
        return dict(pairs)

    if not text.startswith("{"):
        raise ContractError("FM_FORMAT", 1)
    try:
        fm, end = json.JSONDecoder(object_pairs_hook=pairs_hook).raw_decode(text)
    except json.JSONDecodeError as exc:
        raise ContractError("FM_FORMAT", exc.lineno) from None
    if not isinstance(fm, dict):
        raise ContractError("FM_FORMAT", 1)
    if duplicates:
        raise ContractError("FM_DUPLICATE_KEY", 1)
    return fm, end


def _read_utf8(path: Path) -> str:
    data = path.read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        raise ContractError("ENCODING", 1)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ContractError("ENCODING", data.count(b"\n", 0, exc.start) + 1) from None


def parse_daily(path: Path) -> tuple[dict, str, int]:
    """Split a daily article into (front_matter, body, body_first_line)."""
    text = _read_utf8(path)
    fm, end = _decode_front_matter(text)
    first_line = text.count("\n", 0, end) + 1
    body = text[end:]
    if body.startswith("\n"):
        body = body[1:]
        first_line += 1
    return fm, body, first_line


def _daily_path_date(rel: str, rules: dict):
    """The date in a well-formed daily path, else None."""
    parts = rel.split("/")
    if len(parts) != 4 or parts[:2] != ["content", "daily"]:
        return None
    if parts[2] not in rules["daily"]["streams"] or not parts[3].endswith(".md"):
        return None
    return _parse_date(parts[3][:-3])


def _strings(value):
    """Every string inside a decoded JSON value, keys included."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _strings(item)


def _check_front_matter(rel: str, fm: dict, raw_fm: str, path_date, rules: dict) -> list:
    out = []
    daily = rules["daily"]
    accepted = daily["accepted_contracts"]
    contracts = daily["contracts"]
    forbidden = {k.lower() for k in rules["forbidden_keys"]}
    keys = {k.lower(): v for k, v in fm.items()}

    contract = keys.get("contract")
    if "contract" in keys and KEY_TYPES["contract"](contract) and contract not in accepted:
        out.append(Violation(rel, 1, "CONTRACT_VERSION"))
    if KEY_TYPES["contract"](contract) and contract in accepted:
        tables = [contracts[str(contract)]]
    else:  # no usable version: unknown = outside every accepted whitelist
        tables = [contracts[str(v)] for v in accepted]
    allowed = set().union(*({k.lower() for k in t["required_keys"] + t["optional_keys"]}
                            for t in tables))
    required = set.intersection(*({k.lower() for k in t["required_keys"]} for t in tables))

    for key in sorted(keys):
        if key in forbidden:
            out.append(Violation(rel, 1, "FM_FORBIDDEN_KEY:" + key))
        elif key not in allowed:
            shown = key if SAFE_KEY_RE.match(key) else "?"
            out.append(Violation(rel, 1, "FM_UNKNOWN_KEY:" + shown))
        elif key in KEY_TYPES and not KEY_TYPES[key](keys[key]):
            out.append(Violation(rel, 1, "FM_TYPE:" + key))
    for key in sorted(required - keys.keys()):
        out.append(Violation(rel, 1, "FM_MISSING:" + key))

    if path_date is not None and KEY_TYPES["date"](keys.get("date")):
        if _parse_date(keys["date"]) != path_date:
            out.append(Violation(rel, 1, "DATE_MISMATCH"))

    # Text rules on decoded values catch what JSON escapes hide from the line scan.
    decoded = list(_strings(fm))
    for rule in _text_rules(rules, {"all", "daily"}):
        pattern = rule["pattern"]
        if pattern not in raw_fm and any(pattern in s for s in decoded):
            out.append(Violation(rel, 1, "TEXT:" + rule["id"]))
    return out


def _check_body(rel: str, body: str, first_line: int, rules: dict) -> list:
    out = []
    max_chars = rules["daily"]["item_max_chars"]
    has_item = False
    block, block_start = [], first_line

    def close_block():
        if len("\n".join(block).strip()) > max_chars:
            out.append(Violation(rel, block_start, "ITEM_TOO_LONG"))

    for lineno, line in enumerate(body.split("\n"), first_line):
        heading = HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            if level == 3:
                has_item = True
                if not ITEM_RE.match(line):
                    out.append(Violation(rel, lineno, "ITEM_NO_LINK"))
            elif level != 2:
                out.append(Violation(rel, lineno, "HEADING_LEVEL"))
            close_block()
            block, block_start = [], lineno + 1
            continue
        if UNDERLINE_RE.match(line):
            out.append(Violation(rel, lineno, "HEADING_LEVEL"))
        if FENCE_RE.match(line):
            out.append(Violation(rel, lineno, "BODY_CODE_FENCE"))
        block.append(line)
    close_block()
    if not has_item:
        out.append(Violation(rel, first_line, "BODY_EMPTY"))
    return out


def check_daily(path: Path, rel: str, rules: dict) -> list[Violation]:
    """Contract checks (appendix A) for one daily article.

    The line-by-line text rules are check_source's job; this only adds text hits that
    JSON escapes hide inside decoded front-matter strings.
    """
    out = []
    path_date = _daily_path_date(rel, rules)
    if path_date is None:
        out.append(Violation(rel, 1, "PATH_PATTERN"))
    if not rel.endswith(".md"):
        return out
    try:
        fm, body, first_line = parse_daily(path)
    except ContractError as exc:
        # Unparsable front matter: the body cannot be located, so no body checks.
        return out + [Violation(rel, exc.line, exc.rule_id)]
    raw_fm = path.read_text(encoding="utf-8").split("\n")[:first_line - 1]
    out += _check_front_matter(rel, fm, "\n".join(raw_fm), path_date, rules)
    out += _check_body(rel, body, first_line, rules)
    return out


# ---------------------------------------------------------------- source and output

def _site_daily_indexes(rules: dict) -> set[str]:
    """The section files the site owns: content/daily/_index.md and one per stream."""
    return {"content/daily/_index.md"} | {
        "content/daily/%s/_index.md" % s for s in rules["daily"]["streams"]}


def _is_daily_article(rel: str, rules: dict) -> bool:
    """Everything under content/daily/ except the site's own section files.

    Any other _index.md there (a branch bundle, an unknown stream) is still published
    under /daily/, so it gets the daily rules and the contract, and fails PATH_PATTERN.
    """
    return rel.startswith("content/daily/") and rel not in _site_daily_indexes(rules)


def _reraise(exc: OSError):
    raise exc


def _walk(top: Path, skip_top: set[str] = frozenset()) -> list[Path]:
    """All files under top; an unreadable directory is an error, never skipped."""
    found = []
    for dirpath, dirnames, filenames in os.walk(top, onerror=_reraise):
        if Path(dirpath) == top:
            dirnames[:] = [d for d in dirnames if d not in skip_top]
        found += [Path(dirpath) / name for name in filenames]
    return sorted(found)


def _read_lossy(path: Path) -> str:
    return path.read_bytes().decode("utf-8", errors="replace")


def check_source(root: Path, rules: dict, files: list[Path] | None) -> list[Violation]:
    """All content/ files get the `all` text rules; daily articles also get `daily` and the contract."""
    root = Path(root).resolve()
    if files is None:
        if not (root / "content").is_dir():
            raise UsageError("--root 下没有 content/ 目录")
        files = _walk(root / "content")
    out = []
    for arg in files:  # errors name the argument: paths are not private, values are
        path = Path(arg).resolve()
        if not path.is_file():
            raise UsageError("不是文件：%s" % arg)
        try:
            rel = path.relative_to(root).as_posix()
        except ValueError:
            raise UsageError("文件不在 --root 之下：%s" % arg) from None
        if _is_daily_article(rel, rules):
            out += check_text(rel, _read_lossy(path), rules, {"all", "daily"})
            out += check_daily(path, rel, rules)
        else:
            out += check_text(rel, _read_lossy(path), rules, {"all"})
    return sorted(set(out))


def check_output(public: Path, rules: dict) -> list[Violation]:
    """Scan every non-binary built file for `all` rules; the top-level pagefind/ is skipped.

    Skipping pagefind/ is safe only together with scripts/build.sh: L3 runs before
    Pagefind, and build.sh fails when Hugo's output already contains pagefind/ (e.g. from
    static/pagefind/), so in `make build` that directory does not exist yet when L3 runs.
    """
    public = Path(public)
    if not public.is_dir():
        raise UsageError("--dir 不是目录")
    out = []
    for path in _walk(public, {"pagefind"}):
        data = path.read_bytes()
        if b"\x00" in data[:BINARY_SNIFF_BYTES]:
            continue
        rel = path.relative_to(public).as_posix()
        out += check_text(rel, data.decode("utf-8", errors="replace"), rules, {"all"})
    return sorted(set(out))


# ---------------------------------------------------------------- CLI

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def _build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="check_site.py", description="发布隐私检查（L1 源文件 / L3 产物）")
    sub = parser.add_subparsers(dest="mode", required=True, parser_class=_Parser)
    src = sub.add_parser("source", help="检查 content/ 下的源文件")
    src.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="站点根目录")
    src.add_argument("files", nargs="*", type=Path, metavar="FILE", help="只检查这些文件")
    outp = sub.add_parser("output", help="扫描构建产物")
    outp.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="站点根目录（读规则）")
    outp.add_argument("--dir", type=Path, required=True, help="产物目录")
    return parser


def _run(argv: list[str]) -> int:
    if sys.version_info < MIN_PYTHON or tomllib is None:
        print("需要 Python %d.%d 或更高版本" % MIN_PYTHON, file=sys.stderr)
        return 2
    try:
        args = _build_parser().parse_args(argv)
    except SystemExit as exc:  # --help
        return exc.code if isinstance(exc.code, int) else 2
    rules = load_rules(Path(args.root) / RULES_REL)
    if args.mode == "source":
        violations = check_source(args.root, rules, args.files or None)
    else:
        violations = check_output(args.dir, rules)
    for v in violations:
        print("%s:%d: %s" % v)
    print("共 %d 条违规" % len(violations))
    return 1 if violations else 0


def main(argv: list[str]) -> int:
    try:
        return _run(argv)
    except RulesError as exc:
        print("规则错误: %s" % exc, file=sys.stderr)
        return 2
    except UsageError as exc:
        print("参数错误: %s" % exc, file=sys.stderr)
        return 2
    except Exception as exc:  # anything unexpected fails closed, without its message
        print("内部错误: %s" % type(exc).__name__, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
