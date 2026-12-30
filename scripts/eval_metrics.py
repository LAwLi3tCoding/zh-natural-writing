#!/usr/bin/env python3
"""Zero-dependency hard-metrics evaluator comparing original vs. rewritten Chinese text.

Checks L1 hard fidelity gates (safety semantic symbols, fenced/inline code, URLs,
numeric drift, direct quotes, and in-place length floor) plus before/after AI
signal density deltas.

Exit codes:
  0 - All hard gates passed
  2 - One or more hard gates failed
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from lint_zh import ANTITHESIS_PATTERNS, CJK_CHAR, load_whitelist, mask_markdown_lines  # noqa: E402


def _extract_fenced_blocks(text: str) -> list[str]:
    blocks: list[str] = []
    lines = text.splitlines()
    in_fence = False
    fence_char = ""
    fence_len = 0
    buf: list[str] = []
    for line in lines:
        m = re.match(r"^\s*(`{3,}|~{3,})", line)
        if m:
            marker = m.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
                buf = []
                continue
            if marker[0] == fence_char and len(marker) >= fence_len and line.strip() == marker:
                in_fence = False
                blocks.append("\n".join(buf))
                continue
        if in_fence:
            buf.append(line)
    return blocks


def _extract_inline_codes(text: str) -> Counter[str]:
    # Strip fenced code blocks first, then parse arbitrary-length backtick spans
    lines = text.splitlines()
    non_fence_lines: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    for line in lines:
        m = re.match(r"^\s*(`{3,}|~{3,})", line)
        if m:
            marker = m.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
                continue
            if marker[0] == fence_char and len(marker) >= fence_len and line.strip() == marker:
                in_fence = False
                continue
        if not in_fence:
            non_fence_lines.append(line)

    codes: Counter[str] = Counter()
    for line in non_fence_lines:
        n = len(line)
        i = 0
        while i < n:
            if line[i] == "`":
                tick_len = 1
                while i + tick_len < n and line[i + tick_len] == "`":
                    tick_len += 1
                close_pos = line.find("`" * tick_len, i + tick_len)
                while close_pos != -1:
                    end_pos = close_pos + tick_len
                    if end_pos < n and line[end_pos] == "`":
                        while end_pos < n and line[end_pos] == "`":
                            end_pos += 1
                        close_pos = line.find("`" * tick_len, end_pos)
                        continue
                    codes[line[i + tick_len : close_pos]] += 1
                    i = end_pos
                    break
                else:
                    i += tick_len
            else:
                i += 1
    return codes


def _extract_urls(text: str) -> Counter[str]:
    return Counter(re.findall(r"https?://[^\s\)\]>\"'`（）【】《》“”‘’，。；：、！？\u4e00-\u9fff]+", text))


def _strip_bounded_appendix(text: str) -> str:
    """Strip the bounded-mode trailing '建议删除（待确认）' appendix before numeric/body checks."""
    return re.split(r"(?m)^(?:#{1,4}\s*|\*\*)?建议删除[（(]?待确认[）)]?", text, maxsplit=1)[0]


def _extract_numbers(masked_text: str) -> Counter[str]:
    without_list_idx = re.sub(r"(?m)^\s*\d+[.、]\s+", "", masked_text)
    raw_nums = re.findall(r"(?<![A-Za-z0-9_])\d+(?:,\d{3})*(?:\.\d+)?(?:\s*%)?", without_list_idx)
    normalized = [re.sub(r"\s+%", "%", n.replace(",", "")) for n in raw_nums]
    return Counter(normalized)


def _count_sentences(masked_text: str) -> int:
    cleaned = masked_text.replace("\x00", "")
    # Count non-empty sentence units terminated by full-stop/question/exclamation or standalone prose lines
    sentences = [s.strip() for s in re.split(r"[。！？!?]+|\n+", cleaned) if re.search(r"[\u4e00-\u9fffA-Za-z0-9]", s)]
    return len(sentences)


def _extract_direct_quotes(masked_text: str) -> Counter[str]:
    quotes = re.findall(r"“([^”\n]{4,})”|「([^」\n]{4,})」", masked_text)
    flat = [a or b for a, b in quotes]
    return Counter(flat)


def _body_char_count(masked_text: str) -> int:
    return len(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", masked_text))


def _signal_stats(masked_text: str, buzzwords: list[str]) -> dict[str, float]:
    cjk_count = len(re.findall(CJK_CHAR, masked_text))
    scale = 1000.0 / cjk_count if cjk_count > 0 else 0.0
    antithesis = sum(len(p.findall(masked_text)) for p in ANTITHESIS_PATTERNS)
    dashes = masked_text.count("——")
    cue_colons = len(re.findall(r"(?:核心是|关键在于|本质上|残酷的现实是|答案很简单|换句话说|说白了)[：:]", masked_text))
    weak_verbs = len(re.findall(r"对[^，。；！？\n]{1,20}(?:进行|加以|予以)(?:了)?[\u4e00-\u9fff]{2,4}", masked_text))
    buzz = sum(masked_text.count(w) for w in buzzwords)
    return {
        "cjk_chars": cjk_count,
        "antithesis_count": antithesis,
        "antithesis_per_1k": round(antithesis * scale, 2),
        "dash_count": dashes,
        "dash_per_1k": round(dashes * scale, 2),
        "cue_colon_count": cue_colons,
        "weak_verb_count": weak_verbs,
        "buzzword_count": buzz,
    }


def evaluate_pair(
    original: str,
    rewritten: str,
    scope: str = "structural",
    whitelist: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    if scope not in ("structural", "bounded", "in-place"):
        raise ValueError(f"Unsupported scope: {scope}")

    wl = whitelist if whitelist is not None else load_whitelist()
    safety_symbols = wl.get("protected_semantic_symbols", ["❌", "✅", "⚠️"])
    buzzwords = wl.get("default_deconstruct_buzzwords", [])

    rew_body_for_check = _strip_bounded_appendix(rewritten) if scope == "bounded" else rewritten
    orig_masked = "\n".join(mask_markdown_lines(original, check_quotes=True))
    rew_masked = "\n".join(mask_markdown_lines(rew_body_for_check, check_quotes=True))

    orig_chars = _body_char_count(orig_masked)
    rew_chars = _body_char_count(rew_masked)
    retention = round(rew_chars / orig_chars, 4) if orig_chars > 0 else 1.0

    hard_failures: list[str] = []
    advisories: list[str] = []

    # 1. Safety symbols must never be dropped
    dropped_symbols: dict[str, int] = {}
    for sym in safety_symbols:
        before = original.count(sym)
        after = rewritten.count(sym)
        if after < before:
            dropped_symbols[sym] = before - after
            hard_failures.append(f"安全/语义符号丢失：{sym} 原有 {before} 处，改后仅剩 {after} 处")

    # 2. Fenced code blocks & inline code
    orig_fences = _extract_fenced_blocks(original)
    rew_fences = _extract_fenced_blocks(rewritten)
    if orig_fences != rew_fences:
        hard_failures.append(f"代码块内容或数量发生变化：原文 {len(orig_fences)} 块，改后 {len(rew_fences)} 块")

    orig_inline = _extract_inline_codes(original)
    rew_inline = _extract_inline_codes(rewritten)
    missing_inline = list((orig_inline - rew_inline).elements())
    if missing_inline:
        hard_failures.append(f"行内代码丢失：{missing_inline[:10]}")

    # 3. URLs
    orig_urls = _extract_urls(original)
    rew_urls = _extract_urls(rewritten)
    missing_urls = list((orig_urls - rew_urls).elements())
    if missing_urls:
        hard_failures.append(f"URL 链接丢失：{missing_urls[:5]}")

    # 4. Numbers (detect newly fabricated numbers + dropped numbers)
    orig_nums = _extract_numbers(orig_masked)
    rew_nums = _extract_numbers(rew_masked)
    added_nums = list((rew_nums - orig_nums).elements())
    missing_nums = list((orig_nums - rew_nums).elements())
    if added_nums:
        hard_failures.append(f"疑似新增原文未出现的数字：{added_nums[:10]}")
    if missing_nums:
        advisories.append(f"原文数字在改写后减少（若非删去纯无源论断请复核）：{missing_nums[:10]}")

    # 5. Direct quotes
    orig_quotes = _extract_direct_quotes(orig_masked)
    rew_quotes = _extract_direct_quotes(rew_masked)
    missing_quotes = list((orig_quotes - rew_quotes).elements())
    if missing_quotes:
        advisories.append(f"中文引号内文本有改动（若为直接引语须恢复原话）：{missing_quotes[:5]}")

    # 6. Scope retention floor & sentence-count check
    orig_sentences = _count_sentences(orig_masked)
    rew_sentences = _count_sentences(rew_masked)
    if scope == "in-place":
        if retention < 0.85:
            hard_failures.append(f"in-place 模式字数留存率过低：{retention:.1%}（硬下限 85%）")
        if orig_sentences >= 2 and rew_sentences < orig_sentences:
            advisories.append(
                f"in-place 模式句数减少（原文 {orig_sentences} 句，改后 {rew_sentences} 句），请复核是否误删整句"
            )

    return {
        "passed": len(hard_failures) == 0,
        "scope": scope,
        "char_retention": retention,
        "original_body_chars": orig_chars,
        "rewritten_body_chars": rew_chars,
        "original_sentences": orig_sentences,
        "rewritten_sentences": rew_sentences,
        "hard_failures": hard_failures,
        "advisories": advisories,
        "dropped_safety_symbols": dropped_symbols,
        "added_numbers": added_nums,
        "missing_numbers": missing_nums,
        "signals_before": _signal_stats(orig_masked, buzzwords),
        "signals_after": _signal_stats(rew_masked, buzzwords),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Hard-metrics comparison for Chinese rewriting evals")
    parser.add_argument("original", type=Path, help="Original text file")
    parser.add_argument("rewritten", type=Path, help="Rewritten text file")
    parser.add_argument("--scope", choices=("structural", "bounded", "in-place"), default="structural")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)

    for p in (args.original, args.rewritten):
        if not p.is_file():
            print(f"Error: file not found: {p}", file=sys.stderr)
            return 1

    result = evaluate_pair(
        args.original.read_text(encoding="utf-8"),
        args.rewritten.read_text(encoding="utf-8"),
        scope=args.scope,
    )

    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if result["passed"] else "FAIL"
        print(f"{status} (scope={result['scope']}, retention={result['char_retention']:.1%})")
        for item in result["hard_failures"]:
            print(f"  [HARD FAIL] {item}")
        for item in result["advisories"]:
            print(f"  [ADVISORY]  {item}")
        b = result["signals_before"]
        a = result["signals_after"]
        print(
            f"  Signals: 翻案腔 {b['antithesis_count']}->{a['antithesis_count']}, "
            f"破折号 {b['dash_count']}->{a['dash_count']}, "
            f"提示冒号 {b['cue_colon_count']}->{a['cue_colon_count']}, "
            f"弱动词 {b['weak_verb_count']}->{a['weak_verb_count']}, "
            f"黑话 {b['buzzword_count']}->{a['buzzword_count']}"
        )

    return 0 if result["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
