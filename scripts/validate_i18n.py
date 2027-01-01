#!/usr/bin/env python3
"""Validate Transport Fever 3 mod i18n strings.json files.

Zero external dependencies (Python 3 standard library only).

Usage:
    python scripts/validate_i18n.py
    python scripts/validate_i18n.py --file path/to/strings.json --base en --langs de,fr,ru,ja,zh_TW
    python scripts/validate_i18n.py --json
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Any

# Official TF3 LangKey.code pattern (api/tealdef/api/type.d.tl):
# two-letter lowercase ISO 639-1 code, optionally followed by "_" + two-letter uppercase region.
LOCALE_CODE_RE = re.compile(r"^[a-z]{2}(?:_[A-Z]{2})?$")

# Official TF3 languages shipped in base/strings/<code>/LC_MESSAGES/base.mo.
KNOWN_TF3_LOCALES = frozenset({
    "de", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt_BR", "ru", "zh_CN", "zh_TW",
})

# Non-CJK locales whose primary TF3 font (Lato) lacks CJK glyphs.
NON_CJK_LOCALES = frozenset({
    "de", "en", "es", "fr", "it", "nl", "pl", "pt_BR", "ru",
})

# CJK ideographs and kana ranges (must NOT appear in NON_CJK_LOCALES).
CJK_GLYPH_RE = re.compile(
    "["
    "\u3040-\u309f"  # Hiragana
    "\u30a0-\u30ff"  # Katakana
    "\u31f0-\u31ff"  # Katakana Phonetic Extensions
    "\u3400-\u4dbf"  # CJK Unified Ideographs Extension A
    "\u4e00-\u9fff"  # CJK Unified Ideographs
    "\uf900-\ufaff"  # CJK Compatibility Ideographs
    "\uac00-\ud7af"  # Hangul Syllables
    "\uff66-\uff9f"  # Halfwidth Katakana
    "\U00020000-\U0002a6df"  # CJK Extension B
    "]"
)

# Fullwidth / CJK punctuation that looks out of place in Latin/Cyrillic UI text.
CJK_PUNCT_RE = re.compile(r"[\u3000-\u303f\uff01-\uff0f\uff1a-\uff20\uff3b-\uff40\uff5b-\uff65]")

# Raw JSON \uXXXX escape detector (raw UTF-8 is preferred over \uXXXX escapes).
RAW_UNICODE_ESCAPE_RE = re.compile(r"(?<!\\)(?:\\\\)*\\u([0-9a-fA-F]{4})")

# Control chars (excluding \t, \n, \r) and invisible formatting characters.
CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
INVISIBLE_CHAR_RE = re.compile(r"[\ufeff\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069]")

# Double-escaped sequences inside decoded string values (likely accidental \\n, \\", etc.).
DOUBLE_ESCAPE_RE = re.compile(r"\\[nrt\"']")

# Placeholders & rich-text token extractor (order-preserving).
PLACEHOLDER_RE = re.compile(
    r"(?P<pct_esc>%%)"
    r"|(?P<printf>%(?:\d+\$)?[-+ #0]*(?:\d+|\*)?(?:\.(?:\d+|\*))?[hlL]?[diuoxXfFeEgGcsp])"
    r"|(?P<braced>\{[^{}\r\n]+\})"
    r"|(?P<ws_esc>\r\n|\n|\r|\t)"
    r"|(?P<tag></?[a-zA-Z][a-zA-Z0-9_-]*(?:\s+[^<>]*)?/?>)"
)

# Pure numeric/unit/locked-token values allowed to stay identical across languages.
IDENTICAL_ALLOWLIST = frozenset({
    "1x", "2x", "4x", "1850", "1950", "2000", "2020",
    "Mk.I", "PBR", "BC5", "SoC", "filterTags", "loadSpeed",
})
PURE_NUM_UNIT_RE = re.compile(
    r"^\s*[\d.,xX×+\-/:%()\[\]\s]+(?:m|km|cm|mm|kg|t|s|ms|x)?\s*$"
)

# Balanced delimiter pairs to verify in decoded string values.
BRACKET_PAIRS = (
    ("(", ")"),
    ("[", "]"),
    ("{", "}"),
    ("（", "）"),
    ("「", "」"),
    ("『", "』"),
    ("【", "】"),
    ("《", "》"),
    ("“", "”"),
    ("‘", "’"),
)
OPEN_TO_CLOSE = dict(BRACKET_PAIRS)
CLOSE_TO_OPEN = {close: opener for opener, close in BRACKET_PAIRS}

# Unambiguous Simplified-only Han characters (cross-checked against TF3 zh_TW base.mo).
# Intentionally excludes shared/valid TC characters such as 台/里/化/模/默/停/繁/污/准/卸/工/云.
SIMPLIFIED_ONLY_CHARS = frozenset(
    "货车机无设载运输护线动发实标专开买简语调节体变为们来对与时将从当处该请让进过还门间"
    "电长风飞马鸟鱼龙齐齿龟点压厂厅历双优认块杂钢卧仓扩选户项启卖径响声质装陆经继统维"
    "环绕悬负频紧缩仅栏类储库盘应态图旧档键签单详细适范围属种离闭关击称号级复职构筑总数"
    "驳边区养备轻圆现观视览显页确错误稳绿蓝红黄贴这个带"
)

# Mainland terms in zh_TW that have preferred Traditional Chinese / Taiwan gaming equivalents.
ZH_TW_WARN_TERMS: dict[str, str] = {
    "優化": "最佳化",
    "默認": "預設",
    "模塊": "模組",
    "信息": "資訊",
    "菜單": "選單",
    "圖標": "圖示",
    "兼容": "相容",
    "激活": "啟用",
    "打印": "列印",
    "視頻": "影片",
    "內存": "記憶體",
    "屏幕": "螢幕",
    "鼠標": "滑鼠",
    "軟件": "軟體",
    "硬件": "硬體",
    "網絡": "網路",
    "鏈接": "連結",
}

# Milder zh_TW style hints (also occasionally seen in TF3's own zh_TW base.mo).
ZH_TW_INFO_TERMS: dict[str, str] = {
    "設置": "設定",
    "點擊": "點選",
    "支持": "支援",
    "數據": "資料",
    "通過": "透過",
}


@dataclass(frozen=True)
class Issue:
    level: str  # "FAIL", "WARN", "INFO"
    lang: str  # locale code or "<file>"
    key: str  # string key or ""
    check: str
    message: str


@dataclass
class LangStats:
    lang: str
    keys: int = 0
    fails: int = 0
    warnings: int = 0
    infos: int = 0
    placeholder_status: str = "OK"
    syntax_status: str = "OK"

    @property
    def status(self) -> str:
        if self.fails > 0:
            return "FAIL"
        if self.warnings > 0:
            return "WARN"
        return "PASS"


def _configure_stdio() -> None:
    """Avoid UnicodeEncodeError when printing CJK/Cyrillic on Windows cp1252/gbk consoles."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except OSError:
                pass


def detect_line_endings(raw: bytes) -> str:
    has_crlf = b"\r\n" in raw
    without_crlf = raw.replace(b"\r\n", b"")
    has_lf = b"\n" in without_crlf
    has_cr = b"\r" in without_crlf
    kinds = sum((has_crlf, has_lf, has_cr))
    if kinds == 0:
        return "NONE"
    if kinds > 1:
        return "MIXED"
    if has_crlf:
        return "CRLF"
    if has_lf:
        return "LF"
    return "CR"


def extract_placeholders(value: str) -> list[tuple[str, str]]:
    """Return ordered list of (kind, token) placeholders/escapes/tags."""
    tokens: list[tuple[str, str]] = []
    for match in PLACEHOLDER_RE.finditer(value):
        kind = match.lastgroup
        if kind and kind != "pct_esc":
            tokens.append((kind, match.group(0)))
    return tokens


def check_balanced_delimiters(value: str) -> list[str]:
    """Return human-readable mismatch descriptions for brackets and straight quotes.

    Supports both English/CJK (“…”) and German low-high („…“) double quotation marks.
    """
    problems: list[str] = []
    stack: list[tuple[str, int]] = []
    for idx, ch in enumerate(value):
        if ch == "„":
            stack.append((ch, idx))
        elif ch == "“":
            # In German typography „…“, U+201C closes U+201E; otherwise it opens “…”.
            if stack and stack[-1][0] == "„":
                stack.pop()
            else:
                stack.append((ch, idx))
        elif ch in OPEN_TO_CLOSE:
            stack.append((ch, idx))
        elif ch in CLOSE_TO_OPEN:
            expected_open = CLOSE_TO_OPEN[ch]
            if not stack:
                problems.append(f"unmatched closing '{ch}' at col {idx}")
            elif stack[-1][0] != expected_open:
                opener, open_idx = stack.pop()
                problems.append(
                    f"mismatched '{opener}' (col {open_idx}) closed by '{ch}' (col {idx})"
                )
            else:
                stack.pop()
    for opener, open_idx in stack:
        problems.append(f"unclosed '{opener}' at col {open_idx}")

    # Only check straight double quotes (apostrophes like l'/d'/don't are common and valid).
    if value.count('"') % 2 != 0:
        problems.append(f"odd number of straight double quotes ({value.count(chr(34))})")
    return problems


def parse_json_no_duplicates(text: str) -> tuple[Any, list[tuple[str, str]]]:
    """Parse JSON while recording all duplicate keys at every object nesting level."""
    duplicates: list[tuple[str, str]] = []
    # Track object paths using a stack? object_pairs_hook runs bottom-up, so we can only
    # detect duplicates cleanly per object; attach context after parsing if needed.
    # For accurate reporting, store duplicate key names and parent preview.
    def hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        seen: set[str] = set()
        for k, v in pairs:
            if k in seen:
                duplicates.append((k, _preview_object(pairs)))
            seen.add(k)
            obj[k] = v
        return obj

    data = json.loads(text, object_pairs_hook=hook)
    return data, duplicates


def _preview_object(pairs: list[tuple[str, Any]]) -> str:
    keys = [k for k, _ in pairs]
    if all(isinstance(v, dict) for _, v in pairs):
        return "root"
    sample = ", ".join(keys[:3])
    return f"object({sample}{'...' if len(keys) > 3 else ''})"


def check_indentation(text: str) -> tuple[bool, bool]:
    """Return (has_tabs, has_non_4_space_indent) inspecting leading whitespace of lines."""
    has_tabs = False
    has_non_4 = False
    for line in text.splitlines():
        if not line or line.lstrip() == line:
            continue
        leading = line[: len(line) - len(line.lstrip())]
        if "\t" in leading:
            has_tabs = True
        elif " " in leading and (len(leading) % 4 != 0):
            has_non_4 = True
    return has_tabs, has_non_4


def is_allowlisted_identical(value: str) -> bool:
    if value in IDENTICAL_ALLOWLIST:
        return True
    if PURE_NUM_UNIT_RE.match(value):
        return True
    return False


def validate_file(
    file_path: Path,
    base_lang: str,
    cross_check_lang: str,
    only_langs: list[str] | None = None,
) -> tuple[dict[str, Any], list[Issue], dict[str, LangStats]]:
    issues: list[Issue] = []
    file_meta: dict[str, Any] = {
        "path": str(file_path),
        "bytes": 0,
        "encoding": "UTF-8",
        "bom": "No",
        "line_ending": "UNKNOWN",
        "trailing_newline": False,
        "syntax": "OK",
        "indent": "4-space",
    }
    stats_by_lang: dict[str, LangStats] = {}

    if not file_path.is_file():
        file_meta["encoding"] = "MISSING"
        file_meta["syntax"] = "ERR"
        issues.append(Issue("FAIL", "<file>", "", "file", f"File not found: {file_path}"))
        return file_meta, issues, stats_by_lang

    raw = file_path.read_bytes()
    file_meta["bytes"] = len(raw)

    # 1. Encoding, BOM, line endings, trailing newline, raw escapes & control chars.
    if raw.startswith(b"\xef\xbb\xbf"):
        file_meta["bom"] = "YES"
        issues.append(
            Issue("FAIL", "<file>", "", "encoding", "UTF-8 BOM (EF BB BF) detected; TF3 requires UTF-8 without BOM.")
        )

    line_end = detect_line_endings(raw)
    file_meta["line_ending"] = line_end
    if line_end in ("CRLF", "MIXED", "CR"):
        issues.append(
            Issue("WARN", "<file>", "", "line_ending", f"Line ending style is {line_end}; LF is recommended.")
        )

    decode_bytes = raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw
    try:
        text = decode_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        file_meta["encoding"] = "INVALID"
        file_meta["syntax"] = "ERR"
        issues.append(
            Issue("FAIL", "<file>", "", "encoding", f"Invalid UTF-8 byte sequence at offset {exc.start}: {exc.reason}")
        )
        return file_meta, issues, stats_by_lang

    file_meta["trailing_newline"] = text.endswith("\n")
    if text and not text.endswith("\n"):
        issues.append(Issue("WARN", "<file>", "", "trailing_newline", "Missing trailing LF newline at EOF."))

    has_tabs, has_non_4 = check_indentation(text)
    if has_tabs:
        file_meta["indent"] = "tabs"
        issues.append(Issue("WARN", "<file>", "", "indent", "Tab characters used for indentation; use 4 spaces."))
    elif has_non_4:
        file_meta["indent"] = "non-4-space"
        issues.append(Issue("WARN", "<file>", "", "indent", "Non-4-space indentation detected; repo convention is 4 spaces."))

    raw_escapes = list(RAW_UNICODE_ESCAPE_RE.finditer(text))
    if raw_escapes:
        samples = ", ".join(sorted({f"\\u{m.group(1)}" for m in raw_escapes})[:8])
        issues.append(
            Issue(
                "WARN",
                "<file>",
                "",
                "unicode_escape",
                f"Found {len(raw_escapes)} raw \\uXXXX escape(s) ({samples}); prefer raw UTF-8 characters.",
            )
        )

    raw_ctrl = CONTROL_CHAR_RE.search(text)
    if raw_ctrl:
        issues.append(
            Issue(
                "FAIL",
                "<file>",
                "",
                "control_char",
                f"Forbidden control character U+{ord(raw_ctrl.group(0)):04X} at offset {raw_ctrl.start()}.",
            )
        )

    # 2. JSON syntax & duplicate keys.
    try:
        data, duplicates = parse_json_no_duplicates(text)
    except json.JSONDecodeError as exc:
        file_meta["syntax"] = "FAIL"
        issues.append(
            Issue(
                "FAIL",
                "<file>",
                "",
                "json_syntax",
                f"JSON syntax error at line {exc.lineno}, col {exc.colno}: {exc.msg}",
            )
        )
        return file_meta, issues, stats_by_lang

    if duplicates:
        file_meta["syntax"] = "DUP_KEY"
        for dup_key, ctx in duplicates:
            issues.append(
                Issue("FAIL", "<file>", dup_key, "duplicate_key", f"Duplicate JSON key '{dup_key}' in {ctx}.")
            )

    if not isinstance(data, dict):
        file_meta["syntax"] = "FAIL"
        issues.append(Issue("FAIL", "<file>", "", "schema", "Root JSON value must be an object mapping locale -> strings."))
        return file_meta, issues, stats_by_lang

    all_langs = list(data.keys())
    if only_langs:
        missing_requested = [lang for lang in only_langs if lang not in data]
        for lang in missing_requested:
            issues.append(Issue("FAIL", lang, "", "missing_lang", f"Requested language '{lang}' not present in file."))
        target_langs = [lang for lang in all_langs if lang in only_langs]
    else:
        target_langs = all_langs

    # Validate locale codes for all languages in the file.
    for lang in all_langs:
        if not LOCALE_CODE_RE.match(lang):
            issues.append(
                Issue(
                    "FAIL",
                    lang,
                    "",
                    "locale_code",
                    f"Invalid TF3 locale code '{lang}' (expected '^[a-z]{{2}}(_[A-Z]{{2}})?$', e.g. 'zh_TW').",
                )
            )
        elif lang not in KNOWN_TF3_LOCALES:
            issues.append(
                Issue(
                    "WARN",
                    lang,
                    "",
                    "locale_code",
                    f"Locale code '{lang}' matches format but is not one of the 13 official TF3 base locales.",
                )
            )

    if base_lang not in data or not isinstance(data.get(base_lang), dict):
        issues.append(
            Issue("FAIL", base_lang, "", "base_lang", f"Base language '{base_lang}' is missing or not a JSON object.")
        )
        return file_meta, issues, stats_by_lang

    base_map: dict[str, Any] = data[base_lang]
    cross_map: dict[str, Any] | None = (
        data[cross_check_lang]
        if cross_check_lang and cross_check_lang in data and isinstance(data.get(cross_check_lang), dict)
        else None
    )

    # Reference key set: union of base and cross-check languages.
    ref_keys_ordered: list[str] = list(base_map.keys())
    ref_key_set: set[str] = set(ref_keys_ordered)
    if cross_map is not None:
        for k in cross_map.keys():
            if k not in ref_key_set:
                ref_keys_ordered.append(k)
                ref_key_set.add(k)

    if cross_map is not None and base_lang != cross_check_lang:
        only_in_base = [k for k in base_map if k not in cross_map]
        only_in_cross = [k for k in cross_map if k not in base_map]
        if only_in_base:
            issues.append(
                Issue(
                    "INFO",
                    cross_check_lang,
                    "",
                    "ref_diff",
                    f"Keys in '{base_lang}' but missing from '{cross_check_lang}': {', '.join(only_in_base)}",
                )
            )
        if only_in_cross:
            issues.append(
                Issue(
                    "INFO",
                    base_lang,
                    "",
                    "ref_diff",
                    f"Keys in '{cross_check_lang}' but missing from '{base_lang}': {', '.join(only_in_cross)}",
                )
            )

    # Precompute reference placeholders.
    ref_placeholders: dict[str, tuple[list[tuple[str, str]], str]] = {}
    for key in ref_keys_ordered:
        b_val = base_map.get(key)
        c_val = cross_map.get(key) if cross_map is not None else None
        b_ph = extract_placeholders(b_val) if isinstance(b_val, str) else []
        if isinstance(c_val, str):
            c_ph = extract_placeholders(c_val)
            if Counter(b_ph) != Counter(c_ph):
                issues.append(
                    Issue(
                        "INFO",
                        "<file>",
                        key,
                        "ref_placeholder_diff",
                        f"'{base_lang}' ({b_ph}) and '{cross_check_lang}' ({c_ph}) placeholders differ; comparing against '{base_lang}'.",
                    )
                )
                ref_placeholders[key] = (b_ph, base_lang)
            else:
                ref_placeholders[key] = (b_ph, f"{base_lang}+{cross_check_lang}")
        else:
            ref_placeholders[key] = (b_ph, base_lang)

    # 3–5. Per-language checks.
    for lang in target_langs:
        lang_obj = data[lang]
        st = LangStats(lang=lang)
        stats_by_lang[lang] = st

        if not isinstance(lang_obj, dict):
            st.syntax_status = "FAIL"
            issues.append(Issue("FAIL", lang, "", "schema", f"Language '{lang}' value must be a JSON object."))
            continue

        st.keys = len(lang_obj)
        lang_keys = list(lang_obj.keys())
        lang_key_set = set(lang_keys)

        # Missing & extra keys.
        for key in ref_keys_ordered:
            if key not in lang_key_set:
                issues.append(Issue("FAIL", lang, key, "missing_key", f"Missing key '{key}'."))
        for key in lang_keys:
            if key not in ref_key_set:
                issues.append(Issue("FAIL", lang, key, "extra_key", f"Extra key '{key}' not in reference set."))

        # Key order note (INFO only).
        common_lang_order = [k for k in lang_keys if k in ref_key_set]
        common_ref_order = [k for k in ref_keys_ordered if k in lang_key_set]
        if common_lang_order != common_ref_order:
            issues.append(
                Issue("INFO", lang, "", "key_order", f"Key order differs from '{base_lang}'.")
            )

        placeholder_fails = 0
        placeholder_warns = 0

        for key, value in lang_obj.items():
            # Non-string / empty checks.
            if not isinstance(value, str):
                st.syntax_status = "FAIL"
                issues.append(
                    Issue("FAIL", lang, key, "value_type", f"Expected string value, got {type(value).__name__}.")
                )
                continue
            if value == "" or value.strip() == "":
                issues.append(Issue("FAIL", lang, key, "empty_value", "Value is empty or whitespace-only."))
                continue

            # Invisible / control characters inside decoded string.
            ctrl_m = CONTROL_CHAR_RE.search(value)
            if ctrl_m:
                issues.append(
                    Issue(
                        "FAIL",
                        lang,
                        key,
                        "control_char",
                        f"Control character U+{ord(ctrl_m.group(0)):04X} inside string value.",
                    )
                )
            inv_m = INVISIBLE_CHAR_RE.search(value)
            if inv_m:
                issues.append(
                    Issue(
                        "WARN",
                        lang,
                        key,
                        "invisible_char",
                        f"Invisible/bidi character U+{ord(inv_m.group(0)):04X} inside string value.",
                    )
                )

            # Placeholders & escapes comparison.
            if key in ref_placeholders:
                expected_ph, ref_src = ref_placeholders[key]
                actual_ph = extract_placeholders(value)
                if Counter(actual_ph) != Counter(expected_ph):
                    placeholder_fails += 1
                    issues.append(
                        Issue(
                            "FAIL",
                            lang,
                            key,
                            "placeholder_mismatch",
                            f"Placeholder mismatch vs {ref_src}: expected {expected_ph}, got {actual_ph}.",
                        )
                    )
                elif actual_ph != expected_ph:
                    placeholder_warns += 1
                    issues.append(
                        Issue(
                            "WARN",
                            lang,
                            key,
                            "placeholder_order",
                            f"Placeholder order differs vs {ref_src}: expected {expected_ph}, got {actual_ph}.",
                        )
                    )

            # Double-escaped sequences & stray backslashes.
            dbl_matches = DOUBLE_ESCAPE_RE.findall(value)
            if dbl_matches:
                issues.append(
                    Issue(
                        "WARN",
                        lang,
                        key,
                        "double_escape",
                        f"Possible double-escaped sequence(s) in decoded text: {dbl_matches}.",
                    )
                )
            else:
                if "\\" in value:
                    issues.append(
                        Issue("WARN", lang, key, "stray_backslash", "Stray backslash '\\' found in string value.")
                    )

            # Balanced brackets/quotes.
            for delim_prob in check_balanced_delimiters(value):
                issues.append(Issue("WARN", lang, key, "delimiter", delim_prob))

            # Non-CJK font safety check (TF3 Lato lacks CJK glyphs).
            if lang in NON_CJK_LOCALES:
                cjk_hits = sorted(set(CJK_GLYPH_RE.findall(value)))
                if cjk_hits:
                    sample = "".join(cjk_hits[:10])
                    issues.append(
                        Issue(
                            "FAIL",
                            lang,
                            key,
                            "cjk_in_non_cjk",
                            f"CJK ideograph/kana glyph(s) found in non-CJK locale '{lang}' (Lato lacks CJK glyphs): {sample}",
                        )
                    )
                punct_hits = sorted(set(CJK_PUNCT_RE.findall(value)))
                if punct_hits:
                    sample = "".join(punct_hits[:10])
                    issues.append(
                        Issue(
                            "WARN",
                            lang,
                            key,
                            "cjk_punct_in_non_cjk",
                            f"Fullwidth/CJK punctuation found in non-CJK locale '{lang}': {sample}",
                        )
                    )

            # Short UI string length expansion check vs base.
            base_val = base_map.get(key)
            if (
                lang != base_lang
                and isinstance(base_val, str)
                and 0 < len(base_val) <= 60
                and len(value) > 15
                and len(value) > 1.4 * len(base_val)
            ):
                ratio = len(value) / len(base_val)
                issues.append(
                    Issue(
                        "WARN",
                        lang,
                        key,
                        "length_ratio",
                        f"Short UI string is {ratio:.2f}x length of '{base_lang}' ({len(value)} vs {len(base_val)} chars).",
                    )
                )

            # Identical-to-source check (skip base and cross_check comparing against themselves).
            if lang != base_lang and lang != cross_check_lang and not is_allowlisted_identical(value):
                if isinstance(base_val, str) and value == base_val:
                    issues.append(
                        Issue(
                            "WARN",
                            lang,
                            key,
                            "identical_to_source",
                            f"Value is identical to '{base_lang}' (untranslated?): {value!r}",
                        )
                    )
                elif cross_map is not None:
                    cross_val = cross_map.get(key)
                    if isinstance(cross_val, str) and value == cross_val:
                        issues.append(
                            Issue(
                                "WARN",
                                lang,
                                key,
                                "identical_to_source",
                                f"Value is identical to '{cross_check_lang}' (untranslated?): {value!r}",
                            )
                        )

            # Traditional Chinese (zh_TW) quality checks.
            if lang == "zh_TW":
                sc_hits = [ch for ch in dict.fromkeys(value) if ch in SIMPLIFIED_ONLY_CHARS]
                if sc_hits:
                    issues.append(
                        Issue(
                            "WARN",
                            lang,
                            key,
                            "zh_tw_simplified",
                            f"Simplified-only character(s) found in zh_TW: {''.join(sc_hits)}",
                        )
                    )
                for bad_term, preferred in ZH_TW_WARN_TERMS.items():
                    if bad_term in value:
                        issues.append(
                            Issue(
                                "WARN",
                                lang,
                                key,
                                "zh_tw_term",
                                f"Mainland term '{bad_term}' found in zh_TW; prefer '{preferred}'.",
                            )
                        )
                for hint_term, preferred in ZH_TW_INFO_TERMS.items():
                    if hint_term in value:
                        issues.append(
                            Issue(
                                "INFO",
                                lang,
                                key,
                                "zh_tw_term_hint",
                                f"Consider Taiwan gaming term '{preferred}' instead of '{hint_term}'.",
                            )
                        )

        if placeholder_fails > 0:
            st.placeholder_status = f"FAIL({placeholder_fails})"
        elif placeholder_warns > 0:
            st.placeholder_status = f"WARN({placeholder_warns})"
        else:
            st.placeholder_status = "OK"

    # Roll up per-language counts.
    for issue in issues:
        st = stats_by_lang.get(issue.lang)
        if st is None:
            continue
        if issue.level == "FAIL":
            st.fails += 1
        elif issue.level == "WARN":
            st.warnings += 1
        elif issue.level == "INFO":
            st.infos += 1

    return file_meta, issues, stats_by_lang


def format_report(
    file_meta: dict[str, Any],
    issues: list[Issue],
    stats_by_lang: dict[str, LangStats],
) -> str:
    lines: list[str] = []
    total_fails = sum(1 for i in issues if i.level == "FAIL")
    total_warns = sum(1 for i in issues if i.level == "WARN")
    total_infos = sum(1 for i in issues if i.level == "INFO")
    overall = "PASS" if total_fails == 0 else "FAIL"

    lines.append(f"i18n validation report: {file_meta['path']}")
    lines.append(
        f"File: {file_meta['bytes']} B | Encoding: {file_meta['encoding']} | BOM: {file_meta['bom']} | "
        f"LineEnd: {file_meta['line_ending']} | TrailingLF: {'Yes' if file_meta['trailing_newline'] else 'No'} | "
        f"Indent: {file_meta['indent']} | Syntax: {file_meta['syntax']}"
    )
    lines.append("")

    headers = ["Lang", "Keys", "Encoding", "BOM", "LineEnd", "Syntax", "Placeholders", "Warnings", "Status"]
    rows: list[list[str]] = []
    for st in stats_by_lang.values():
        rows.append([
            st.lang,
            str(st.keys),
            file_meta["encoding"],
            file_meta["bom"],
            file_meta["line_ending"],
            st.syntax_status if file_meta["syntax"] == "OK" else file_meta["syntax"],
            st.placeholder_status,
            str(st.warnings),
            st.status,
        ])

    if rows:
        widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
        fmt = " | ".join(f"{{:<{w}}}" for w in widths)
        lines.append(fmt.format(*headers))
        lines.append("-+-".join("-" * w for w in widths))
        for r in rows:
            lines.append(fmt.format(*r))
        lines.append("")

    for level, title in (("FAIL", "FAILURES"), ("WARN", "WARNINGS"), ("INFO", "INFO")):
        bucket = [i for i in issues if i.level == level]
        if not bucket:
            continue
        lines.append(f"[{title}] ({len(bucket)})")
        for item in bucket:
            loc = f"{item.lang}" + (f".{item.key}" if item.key else "")
            lines.append(f"  - [{item.check}] {loc}: {item.message}")
        lines.append("")

    lines.append(
        f"Summary: {overall} ({len(stats_by_lang)} lang(s), "
        f"{total_fails} fail(s), {total_warns} warning(s), {total_infos} info(s))"
    )
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    default_file = Path(__file__).resolve().parent.parent / "drone_logistics_1" / "strings.json"
    parser = argparse.ArgumentParser(description="Validate Transport Fever 3 mod strings.json.")
    parser.add_argument(
        "--file",
        type=Path,
        default=default_file,
        help=f"Path to strings.json (default: {default_file})",
    )
    parser.add_argument(
        "--base",
        default="en",
        help="Primary base language code (default: en)",
    )
    parser.add_argument(
        "--cross-check",
        default="zh_CN",
        help="Secondary reference language code for placeholder/source cross-check (default: zh_CN)",
    )
    parser.add_argument(
        "--langs",
        default="",
        help="Optional comma-separated subset of language codes to validate (default: all present).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output structured JSON report instead of text table.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    args = build_arg_parser().parse_args(argv)
    only_langs = [x.strip() for x in args.langs.split(",") if x.strip()] if args.langs else None

    file_meta, issues, stats_by_lang = validate_file(
        file_path=args.file,
        base_lang=args.base,
        cross_check_lang=args.cross_check,
        only_langs=only_langs,
    )
    total_fails = sum(1 for i in issues if i.level == "FAIL")

    if args.json:
        payload = {
            "file": file_meta,
            "status": "PASS" if total_fails == 0 else "FAIL",
            "summary": {
                "languages": len(stats_by_lang),
                "fails": total_fails,
                "warnings": sum(1 for i in issues if i.level == "WARN"),
                "infos": sum(1 for i in issues if i.level == "INFO"),
            },
            "stats": {lang: {**asdict(st), "status": st.status} for lang, st in stats_by_lang.items()},
            "issues": [asdict(i) for i in issues],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_report(file_meta, issues, stats_by_lang))

    return 0 if total_fails == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
