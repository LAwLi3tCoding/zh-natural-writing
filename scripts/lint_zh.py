#!/usr/bin/env python3
"""Zero-dependency Markdown-aware deterministic linter for Chinese text.

Masks Markdown syntax (frontmatter, fenced/inline code, math, HTML, URLs,
API paths, link targets, disable pragmas, and optional blockquotes) with
equal-length spaces before scanning so line and column numbers stay exact.

Exit codes:
  0 - No error-level findings (warnings/style hints may exist)
  2 - One or more error-level findings detected
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

DEFAULT_WHITELIST_PATH = Path(__file__).resolve().parent.parent / "assets" / "whitelist.json"

CJK_CHAR = r"[\u4e00-\u9fff]"
FULLWIDTH_PUNCT = "，。、；：？！（）《》「」『』“”‘’"
MASK_CHAR = "\x00"


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str  # "error" | "warning" | "style"
    line: int
    col: int
    match: str
    message: str


def load_whitelist(path: Path | None = None) -> dict[str, list[str]]:
    target = path or DEFAULT_WHITELIST_PATH
    with target.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Whitelist must be a JSON object: {target}")
    return data


def _mask_span(chars: list[str], start: int, end: int) -> None:
    for idx in range(start, end):
        chars[idx] = MASK_CHAR


def _mask_inline_code(line: str) -> str:
    """Mask Markdown inline code spans supporting arbitrary backtick fence lengths."""
    chars = list(line)
    n = len(chars)
    i = 0
    while i < n:
        if chars[i] == "`":
            tick_len = 1
            while i + tick_len < n and chars[i + tick_len] == "`":
                tick_len += 1
            close_pos = line.find("`" * tick_len, i + tick_len)
            if close_pos != -1:
                # Ensure closing sequence has exact tick_len (not longer)
                end_pos = close_pos + tick_len
                while end_pos < n and line[end_pos] == "`":
                    close_pos = line.find("`" * tick_len, end_pos)
                    if close_pos == -1:
                        break
                    end_pos = close_pos + tick_len
                if close_pos != -1:
                    _mask_span(chars, i, end_pos)
                    i = end_pos
                    continue
            i += tick_len
        else:
            i += 1
    return "".join(chars)


def _mask_inline_markdown(line: str) -> str:
    """Mask inline code, math, HTML tags/comments, link targets, URLs, and API paths."""
    masked = _mask_inline_code(line)
    chars = list(masked)

    # Mask inline HTML comments <!-- ... -->
    for m in re.finditer(r"<!--.*?-->", masked):
        _mask_span(chars, m.start(), m.end())
    masked = "".join(chars)

    # Mask single-line block math $$...$$
    for m in re.finditer(r"\$\$[^$]+\$\$", masked):
        _mask_span(chars, m.start(), m.end())
    masked = "".join(chars)

    # Mask inline math $...$ (avoid matching currency like $100)
    for m in re.finditer(r"(?<!\\)\$(?!\s)(?=[^$\n]*[A-Za-z\\^_+\-=<>])[^$\n]+(?<!\s)\$", masked):
        _mask_span(chars, m.start(), m.end())
    masked = "".join(chars)

    # Mask Markdown link/image destination URLs: [label](target) -> keep label, mask (target)
    for m in re.finditer(r"(!?\[[^\]]*\])(\([^)\n]+\))", masked):
        _mask_span(chars, m.start(2), m.end(2))
    masked = "".join(chars)

    # Mask autolinks and HTML tags
    for m in re.finditer(r"<(?:https?://[^>]+|/?[A-Za-z][A-Za-z0-9-]*(?:\s+[^>]*)?/?)>", masked):
        _mask_span(chars, m.start(), m.end())
    masked = "".join(chars)

    # Mask bare URLs
    for m in re.finditer(r"https?://[^\s\)\]>\"'，。；：、]+", masked):
        _mask_span(chars, m.start(), m.end())
    masked = "".join(chars)

    # Mask API/file paths such as /api/v1/users or /usr/local/bin
    for m in re.finditer(r"(?<![A-Za-z0-9_])/(?:[A-Za-z0-9._~:@!$&'()*+,;=-]+/)+[A-Za-z0-9._~:@!$&'()*+,;=-]*", masked):
        _mask_span(chars, m.start(), m.end())
    masked = "".join(chars)

    # Mask interior of explicit metalinguistic quoted examples or source-error citations
    # (e.g. 例如“大约 10 页左右” / 原文中的“缩小了 3 倍”).
    # Keep surrounding quote characters intact so quote-mix and adjacent-quote checks still apply.
    for m in re.finditer(r"(?:例如|比如|诸如|譬如|原文中?的?|原稿中?的?|原文所称的?)[：:]?\s*[“「]([^”」\n]{1,60})[”」]", masked):
        _mask_span(chars, m.start(1), m.end(1))

    return "".join(chars)


def mask_markdown_lines(text: str, check_quotes: bool = False) -> list[str]:
    """Return equal-length space-masked lines preserving original line/column offsets."""
    raw_lines = text.splitlines()
    masked_lines: list[str] = []

    in_frontmatter = False
    frontmatter_delim = ""
    in_fence = False
    fence_char = ""
    fence_len = 0
    in_math_block = False
    in_html_comment = False
    in_disable_block = False
    disable_next_line = False

    for idx, line in enumerate(raw_lines):
        stripped = line.strip()

        # Frontmatter on line 1
        if idx == 0 and stripped in ("---", "+++"):
            in_frontmatter = True
            frontmatter_delim = stripped
            masked_lines.append(" " * len(line))
            continue

        if in_frontmatter:
            masked_lines.append(" " * len(line))
            if stripped == frontmatter_delim or (frontmatter_delim == "---" and stripped == "..."):
                in_frontmatter = False
            continue

        # Block disable pragmas
        if "zh-lint-disable-next-line" in line:
            disable_next_line = True
            masked_lines.append(" " * len(line))
            continue

        if "zh-lint-disable-line" in line:
            masked_lines.append(" " * len(line))
            continue

        if "zh-lint-disable" in line and "zh-lint-enable" not in line:
            in_disable_block = True
            masked_lines.append(" " * len(line))
            continue

        if "zh-lint-enable" in line:
            in_disable_block = False
            masked_lines.append(" " * len(line))
            continue

        if disable_next_line:
            disable_next_line = False
            masked_lines.append(" " * len(line))
            continue

        if in_disable_block:
            masked_lines.append(" " * len(line))
            continue

        # Fenced code blocks
        fence_match = re.match(r"^\s*(`{3,}|~{3,})", line)
        if fence_match:
            marker = fence_match.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len and stripped == marker:
                in_fence = False
            masked_lines.append(" " * len(line))
            continue

        if in_fence:
            masked_lines.append(" " * len(line))
            continue

        # Multi-line math blocks $$ ... $$
        if stripped == "$$":
            in_math_block = not in_math_block
            masked_lines.append(" " * len(line))
            continue

        if in_math_block:
            masked_lines.append(" " * len(line))
            continue

        # Multi-line HTML comments <!-- ... -->
        if in_html_comment:
            close_idx = line.find("-->")
            if close_idx == -1:
                masked_lines.append(" " * len(line))
                continue
            in_html_comment = False
            after = " " * (close_idx + 3) + line[close_idx + 3 :]
            masked_lines.append(_mask_inline_markdown(after))
            continue

        # Check for unclosed HTML comment opening on this line (outside inline code)
        code_masked = _mask_inline_code(line)
        open_idx = code_masked.rfind("<!--")
        if open_idx != -1 and code_masked.find("-->", open_idx + 4) == -1:
            in_html_comment = True
            prefix = line[:open_idx]
            masked_lines.append(_mask_inline_markdown(prefix) + " " * (len(line) - open_idx))
            continue

        # Markdown reference link definitions: [id]: https://...
        if re.match(r"^\s{0,3}\[[^\]]+\]:\s+\S+", line):
            masked_lines.append(" " * len(line))
            continue

        # Markdown table separator rows: | --- | :---: |
        if re.match(r"^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$", line):
            masked_lines.append(" " * len(line))
            continue

        # Horizontal rules
        if re.match(r"^\s*(?:[-*_]\s*){3,}$", line):
            masked_lines.append(" " * len(line))
            continue

        # Blockquotes skipped by default to avoid modifying quoted source text
        if re.match(r"^\s*>", line) and not check_quotes:
            masked_lines.append(" " * len(line))
            continue

        masked_lines.append(_mask_inline_markdown(line))

    return masked_lines


# Compiled deterministic rule tables
BLEND_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"原因是[^，。；！？|\n]{1,30}(?:造成的|所致)"), "句式杂糅：保留“原因是……”或改用“是由……造成的/所致”"),
    (re.compile(r"是因为[^，。；！？|\n]{1,30}的原因"), "句式杂糅：保留“是因为……”或改用“原因是……”"),
    (re.compile(r"是由于[^，。；！？|\n]{1,30}的结果"), "句式杂糅：保留“是由于……”或改用“是……的结果”"),
    (re.compile(r"本着[^，。；！？|\n]{1,20}为原则"), "句式杂糅：改用“本着……的原则”或“以……为原则”"),
    (re.compile(r"(?:是为了[^，。；！？|\n]{1,20}为目的|目的旨在)"), "句式杂糅：保留“是为了/旨在……”或改用“以……为目的”"),
    (re.compile(r"围绕以[^，。；！？|\n]{1,20}为中心"), "句式杂糅：改用“围绕……中心”或“以……为中心”"),
    (re.compile(r"(?:大多以[^，。；！？|\n]{1,20}为主|以[^，。；！？|\n]{1,20}为主组成)"), "句式杂糅：改用“大多是……”或“以……为主”"),
    (re.compile(r"成分是[^，。；！？|\n]{1,20}配制而成的"), "句式杂糅：改用“主要成分是……”或“是由……配制而成的”"),
    (re.compile(r"对于[^，。；！？|\n]{1,25}问题上"), "句式杂糅：改用“对于……问题”或“在……问题上”"),
    (re.compile(r"(?:由于|经过)[^，。；！？|\n]{1,25}(?:条件|情况|背景|环境|前提)下"), "句式杂糅：改用“由于/经过……”或“在……下”"),
    (re.compile(r"(?:出于|关键在于)[^，。；！？|\n]{1,20}决定的"), "句式杂糅：保留“出于/关键在于……”或改用“是由……决定的”"),
    (re.compile(r"借口[^，。；！？|\n]{1,20}为名"), "句式杂糅：改用“借口……”或“以……为名”"),
    (re.compile(r"靠的是[^，。；！？|\n]{1,20}取得的"), "句式杂糅：改用“靠的是……”或“是……取得的”"),
    (re.compile(r"关键在于[^，。；！？|\n]{1,25}是十分重要的"), "句式杂糅：保留“关键在于……”或删去“关键在于”"),
    (re.compile(r"大约[^，。；！？|\n]{1,12}左右"), "成分赘余：“大约”与“左右”保留其一"),
]

HIGH_CONF_TYPOS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"做为"), "定型正字：介词表身份/性质应写作“作为”"),
    (re.compile(r"凭藉"), "定型正字：应写作“凭借”"),
    (re.compile(r"藉此"), "定型正字：应写作“借此”"),
    (re.compile(r"综合症"), "定型正字：规范写法为“综合征”"),
    (re.compile(r"阀值"), "错词：表示临界值应写作“阈值”"),
    (re.compile(r"布署"), "错词：部署系统/任务应写作“部署”"),
    (re.compile(r"反回"), "错词：应写作“返回”"),
    (re.compile(r"泄秘"), "错词：应写作“泄密”或“泄露秘密”"),
    (re.compile(r"非盈利"), "易混词：界定机构性质通常应写作“非营利”"),
    (re.compile(r"其它"), "定型正字：现代汉语规范统一写作“其他”"),
    (re.compile(r"戮力同心"), "错词：应写作“勠力同心”"),
    (re.compile(r"城乡结合部"), "定型正字：规范写法为“城乡接合部”"),
]

ANTITHESIS_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"不是[^，。！？；|\n]{1,25}[，,]?\s*而是"),
    re.compile(r"并非[^，。！？；|\n]{1,25}[，,]?\s*而是"),
    re.compile(r"与其说[^，。！？；|\n]{1,25}[，,]?\s*不如说"),
    re.compile(r"表面[^，。！？；|\n]{1,20}[，,]?\s*实则"),
]

CONFUSE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"截止\s*\d"), "易混词提示：“截止”不直接带时间宾语，请核查是否应改为“截至”或“截止到”"),
    (re.compile(r"正在制定"), "易混词提示：草拟商讨过程通常用“制订”，已出台结果用“制定”"),
    (re.compile(r"窜改"), "易混词提示：“窜改”针对文字/账目/数据，“篡改”针对历史/理论/政策实质"),
    (
        re.compile(r"(?:机密|秘密|隐私|密钥|密码|信息|数据|账号|客户资料|源码)[^，。；！？|\n]{0,4}泄漏|泄漏[^，。；！？|\n]{0,4}(?:机密|秘密|隐私|密钥|密码|信息|数据|账号|资料)"),
        "易混词提示：机密/隐私/密钥/数据外传应写作“泄露”（“泄漏”用于内存/句柄/液气漏出）",
    ),
    (re.compile(r"登陆(?:系统|账号|后台|控制台|平台|页面)"), "易混词提示：进入系统/账号应写作“登录”"),
    (re.compile(r"基于《[^》]+》"), "搭配提示：法规/制度/标准等硬性依据通常用“根据”而非“基于”"),
    (re.compile(r"^#*\s*对于[^，。|\n]{2,30}的通知"), "搭配提示：通知/文档标题限定主题通常用“关于”而非“对于”"),
]

HONORIFIC_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"向[^，。；！？|\n]{1,10}垂询"), "敬谦辞误用：“垂询”为敬辞（对方询问己方），己方询问对方应改用“咨询/询问”"),
    (re.compile(r"(?:我|本人|我们|我司)(?:一定|定当|将|会)鼎力相助"), "敬谦辞误用：“鼎力相助”为敬辞（用于请托或感谢对方），自称应改用“全力协助/尽力支持”"),
    (re.compile(r"(?:我的|本人)(?:令尊|令堂|令郎|令爱)"), "敬谦辞误用：“令”字族专称对方亲属，称己方亲属不可用“令”"),
    (re.compile(r"(?:贵方|您的|你的)(?:拙见|愚见|寒舍|鄙人)"), "敬谦辞误用：“拙见/愚见/寒舍/鄙人”为谦辞，只能用于己方"),
]

BAD_VO_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"加强[^，。；！？|\n]{0,6}水平"), "动宾错配：“水平”应配“提高/提升”，而非“加强”"),
    (re.compile(r"提高[^，。；！？|\n]{0,6}研究"), "动宾错配：“研究”应配“加强/深入”，而非“提高”"),
    (re.compile(r"退出[^，。；！？|\n]{0,6}生涯"), "动宾错配：“生涯”应配“结束”，不可“退出”"),
    (re.compile(r"塑造[^，。；！？|\n]{0,6}事迹"), "动宾错配：“事迹”不可“塑造”，应配“宣传/记录”或将宾语改为“形象”"),
]

REDUNDANT_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"标志标识"), "成分赘余：“标志”与“标识”语义重复，择一使用"),
    (re.compile(r"(?:可以堪称|堪称是)"), "成分赘余：“堪称”已含“可以称作”，勿叠用“可以/是”"),
    (re.compile(r"涉及有关"), "成分赘余：“涉及”与“有关”重复，删去“有关”"),
    (re.compile(r"(?:切忌不要|防止不再)"), "否定失当：“切忌/防止”已含否定，勿再叠用“不要/不再”"),
]

LITERAL_TRANS_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"以一种[^，。；！？|\n]{1,10}的方式"), "英译中直译壳：建议删去“以一种……的方式”，改用直接状语或动词"),
    (re.compile(r"不要犹豫去"), "英译中直译：Don't hesitate to 建议改写为“尽管……/随时……”"),
    (re.compile(r"当[^，。；！？|\n]{2,18}的时候"), "欧化时间壳：核查是否可删去“当……的时候”，改为“……时”或直接意合"),
    (re.compile(r"(?:充当|扮演)[^，。；！？|\n]{1,10}(?:角色|空间)"), "绕弯系词直译：核查是否可直接改用“是/作为/承担”"),
    (re.compile(r"具备[^，。；！？|\n]{1,10}属性"), "绕弯系词直译：核查是否可直接改用“有/具有”"),
    (re.compile(r"作出[^，。；！？|\n]{1,4}(?:决定|调整|贡献|努力)"), "弱动词直译：核查是否可直接改用“决定/调整/贡献/努力”"),
    (re.compile(r"共享秘密"), "英译中直译假朋友：shared secret 在中文加密说明中建议译为“临时密钥/会话密钥”"),
    (re.compile(r"审计(?:你的|您的|该|这个)?网站"), "英译中直译假朋友：site audit 面向产品/营销语境建议译为“检查/诊断网站”"),
    (re.compile(r"在(?:当前|当今)[^，。；！？|\n]{2,16}的背景下"), "空洞背景垫壳：建议删去前置背景壳，直接以具体问题或话题起手"),
    (re.compile(r"随着[^，。；！？|\n]{2,14}的(?:不断|快速|持续|深入)?(?:发展|推进|演进|普及)"), "空洞时间垫壳：核查是否可删去“随着……的发展”，直接陈述具体变化"),
    (re.compile(r"在某种程度上|从某种意义上(?:来说|来讲|说)"), "模糊认识情态对冲：建议删去圆滑缓冲，改用具体的适用范围或边界条件"),
    (re.compile(r"所需的时间"), "冗余名词化短语：建议精简为“花的时间 / 耗时”"),
    (re.compile(r"发生[\u4e00-\u9fff]{2,8}的情况"), "冗余名词化外壳：建议删去“发生……的情况”，直接用动词陈述现象"),
    (re.compile(r"在[^，。；！？|\n]{1,6}的上下文(?:里|中)"), "疑似英译中半熟直译（in X's context）：非程序 Context 对象时建议改用更自然的中文表达（如“一个人就能摸清/在当前场景下”）"),
    (re.compile(r"具备[\u4e00-\u9fff]{2,4}性(?=[，。；！？、\s]|$)"), "抽象名词化壳：建议删去“具备……性”，改用直接形容词或短句（如“本身幂等/可扩展”）"),
]

PSEUDO_ORAL_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"(?:分裂|脏页|占用|开销|成本|故障|报错|风险|复杂度|压力)[^，。；！？|\n]{0,8}(?:都会上去|会上去|会上来|都会下来)"),
        "伪口语主谓失配：非单一标量主语不宜用“上去/下来”，建议改回准确中性动词“增加/上升/增大/变多”",
    ),
    (
        re.compile(r"(?:记录|订单|账目|数据|日志|堆栈|崩溃栈|耗时|指标|字段|版本|结果|口径)[^，。；！？|\n]{0,10}(?:对得上|对不上)"),
        "万能口语补语腔：技术/数据/账务语境建议改用准确动词“一致/匹配/对应/吻合”",
    ),
    (
        re.compile(r"把[^，。；！？|\n]{1,6}(?:慌|焦虑|紧张)用掉"),
        "生造口语搭配：“慌/焦虑”不与“用掉”搭配，建议改回具体做法",
    ),
    (
        re.compile(r"把[\u4e00-\u9fff]{1,4}查回来|空间花在哪些|删到别的盘"),
        "生硬伪口语技术动词：建议改用准确工程表达（如“查询记录/哪些目录占用空间/误删其他挂载盘”）",
    ),
]

POTENTIAL_COMPLEMENT_CLICHE_RE = re.compile(
    r"(?:对得上|对不上|答得上|答不上|答不出|补不上|标不出|证不了|定不了|决不了|收得住|兜得住|站得住|接得住)"
)


def _scan_line_errors(line_no: int, line: str) -> list[Finding]:
    findings: list[Finding] = []

    for pat, msg in BLEND_PATTERNS:
        for m in pat.finditer(line):
            findings.append(Finding("GRAM-BLEND-01", "error", line_no, m.start() + 1, m.group(0), msg))

    # Subject swallowed by preposition + causative verb
    for m in re.finditer(r"(?:^|[，,。！？；|\s])((?:通过|经过|由于)[^，。；！？|\n]{2,35}[，,]\s*(?:使|让|令))", line):
        findings.append(
            Finding(
                "GRAM-SUBJ-01",
                "error",
                line_no,
                m.start(1) + 1,
                m.group(1),
                "疑似介词淹没主语：“通过/经过/由于”与“使/让/令”同现，建议删其一",
            )
        )

    # 根据……显示/表明 & 和及其
    for m in re.finditer(r"根据[^，。；！？|\n]{1,20}(?:显示|表明)", line):
        findings.append(
            Finding(
                "GRAM-COLL-01",
                "error",
                line_no,
                m.start() + 1,
                m.group(0),
                "句式杂糅：“根据……”与“……显示/表明”保留其一",
            )
        )
    for m in re.finditer(r"[和与]及其", line):
        findings.append(
            Finding(
                "GRAM-COLL-01",
                "error",
                line_no,
                m.start() + 1,
                m.group(0),
                "连词叠用：“及其”已含“和它的”，不可写作“和及其/与及其”",
            )
        )

    # ASCII straight double quotes wrapping or adjacent to Chinese text
    for m in re.finditer(r'"[^"\n]*[\u4e00-\u9fff][^"\n]*"', line):
        findings.append(
            Finding(
                "TYPO-QUOTE-ASCII",
                "error",
                line_no,
                m.start() + 1,
                m.group(0),
                "中文正文禁混用 ASCII 直引号，应按简体中文规范改用弯引号“”",
            )
        )

    # Enumeration comma errors (GB/T 15834)
    for m in re.finditer(r"》、\s*《|”、\s*“|」、\s*「", line):
        findings.append(
            Finding(
                "TYPO-PUNCT-ENUM",
                "error",
                line_no,
                m.start() + 1,
                m.group(0),
                "国标标点：并列书名号或并列引号之间通常不加顿号",
            )
        )
    for m in re.finditer(r"(?:^|[\s，。；：！？])((?:（[一二三四五六七八九十\d]+）|\([一二三四五六七八九十\d]+\))、)", line):
        findings.append(
            Finding(
                "TYPO-PUNCT-ENUM",
                "error",
                line_no,
                m.start(1) + 1,
                m.group(1),
                "国标标点：带括号序号后不加顿号",
            )
        )
    for m in re.finditer(r"(?<!\d)\d、\d\s*[个次天月年人项部条家台套件种]", line):
        findings.append(
            Finding(
                "TYPO-PUNCT-ENUM",
                "error",
                line_no,
                m.start() + 1,
                m.group(0),
                "国标数字：相邻数字表示概数应用汉字且不加顿号（如“三四个月”）",
            )
        )

    # Ellipsis, dash, repeated punctuation
    for m in re.finditer(rf"{CJK_CHAR}\.\.\.|\.\.\.{CJK_CHAR}", line):
        findings.append(
            Finding(
                "TYPO-PUNCT-ELLIPSIS",
                "error",
                line_no,
                m.start() + 1,
                m.group(0),
                "国标标点：中文省略号应写作六连点“……”而非英文三点“...”",
            )
        )
    for m in re.finditer(rf"{CJK_CHAR}--{CJK_CHAR}", line):
        findings.append(
            Finding(
                "TYPO-PUNCT-DASH",
                "error",
                line_no,
                m.start() + 1,
                m.group(0),
                "国标标点：中文破折号应写作二字线“——”而非“--”",
            )
        )
    if re.search(CJK_CHAR, line):
        # Flag English-style spaced single em-dash in prose (" — "), while preserving
        # GB/T one-char connection marks ("话题—说明", "GB/T 15834—2011") and table cell markers ("| — ...").
        for m in re.finditer(r"(?<!—)(?<!\|)\s+—\s+(?!—)(?!\|)", line):
            pos = m.start()
            # Skip Markdown table sub-item indent like "| — 自然度" or "| — / 57%"
            before = line[:pos]
            if re.search(r"\|\s*$", before):
                continue
            findings.append(
                Finding(
                    "TYPO-DASH-SINGLE",
                    "error",
                    line_no,
                    pos + 1,
                    line[max(0, pos - 3) : min(len(line), m.end() + 3)].strip(),
                    "国标标点：中文正文禁混用英文单破折号“ — ”，破折号应写作二字线“——”或改用中文逗号/冒号",
                )
            )
    for m in re.finditer(r"[！!]{2,}|[？?]{2,}", line):
        findings.append(
            Finding(
                "TYPO-PUNCT-REPEAT",
                "error",
                line_no,
                m.start() + 1,
                m.group(0),
                "标点规范：避免叠用感叹号或问号",
            )
        )

    # GB/T 15835 numbers & units
    for m in re.finditer(r"(?<!\d)\d+(?:十万|百万|百|千)", line):
        findings.append(
            Finding(
                "NUM-MIX-01",
                "error",
                line_no,
                m.start() + 1,
                m.group(0),
                "国标数字：阿拉伯数字仅可与“万/亿”连用，禁与“百/千/十万/百万”混写",
            )
        )
    for m in re.finditer(r"(?<!\d)\d+(?:\.\d+)?\s*[~～—-]\s*\d+(?:\.\d+)?%", line):
        findings.append(
            Finding(
                "NUM-PCT-RANGE",
                "error",
                line_no,
                m.start() + 1,
                m.group(0),
                "国标数字：百分数范围前项不可省略“%”（应写如 5.3%～9.8%）",
            )
        )
    for m in re.finditer(r"(?<!\d)\d+(?:\.\d+)?%\s*[~～]\s*\d+(?:\.\d+)?%\s*之间", line):
        findings.append(
            Finding(
                "NUM-PCT-RANGE",
                "error",
                line_no,
                m.start() + 1,
                m.group(0),
                "国标数字：百分数范围符号“～/~”不与“之间”叠用，删去“之间”或改用“在……至……之间”",
            )
        )
    for m in re.finditer(r"\d+\s+°", line):
        findings.append(
            Finding(
                "NUM-ANGLE-SPACE",
                "error",
                line_no,
                m.start() + 1,
                m.group(0),
                "国标量纲：平面角符号“°”前不留空格（应写如 45°）",
            )
        )

    # High-confidence bad verb-object collocations, redundancy & quantity logic errors
    for pat, msg in BAD_VO_PATTERNS:
        for m in pat.finditer(line):
            findings.append(Finding("GRAM-COLL-02", "error", line_no, m.start() + 1, m.group(0), msg))

    for pat, msg in REDUNDANT_PATTERNS:
        for m in pat.finditer(line):
            findings.append(Finding("GRAM-REDUNDANT", "error", line_no, m.start() + 1, m.group(0), msg))

    for m in re.finditer(r"(?:缩小|减少|降低)(?:了)?\s*(?:\d+(?:\.\d+)?|[一二两三四五六七八九十]+)\s*倍", line):
        findings.append(
            Finding(
                "NUM-LOGIC-01",
                "error",
                line_no,
                m.start() + 1,
                m.group(0),
                "数量逻辑错误：倍数只用于增加，减少/降低/缩小应改用百分比或分数",
            )
        )
    for m in re.finditer(r"(?:不超过|低于|少于)\s*\d+(?:\.\d+)?[^\n，。；！？]{0,4}以上", line):
        findings.append(
            Finding(
                "NUM-LOGIC-01",
                "error",
                line_no,
                m.start() + 1,
                m.group(0),
                "数量逻辑矛盾：“不超过/低于/少于”不可与“以上”并用",
            )
        )

    # High-confidence typos
    for pat, msg in HIGH_CONF_TYPOS:
        for m in pat.finditer(line):
            findings.append(Finding("WORD-TYPO-01", "error", line_no, m.start() + 1, m.group(0), msg))

    return findings


def _scan_line_warnings(
    line_no: int,
    line: str,
    buzzwords: Iterable[str],
    ctx_buzzwords: Iterable[str] = (),
    tech_terms: Iterable[str] = (),
) -> list[Finding]:
    findings: list[Finding] = []

    for pat in ANTITHESIS_PATTERNS:
        for m in pat.finditer(line):
            findings.append(
                Finding(
                    "DEAI-ANTITHESIS",
                    "warning",
                    line_no,
                    m.start() + 1,
                    m.group(0),
                    "高信号 AI 翻案腔：如非真实误区纠偏，建议删前半句直接正面判断",
                )
            )

    for m in re.finditer(r"(?:核心是|关键在于|本质上|残酷的现实是|答案很简单|换句话说|说白了)[：:]", line):
        findings.append(
            Finding(
                "DEAI-COLON-CLUE",
                "warning",
                line_no,
                m.start() + 1,
                m.group(0),
                "结论提示冒号线索：建议删提示壳直接陈述结论",
            )
        )

    for m in re.finditer(r"对[^，。；！？|\n]{1,20}(?:进行(?!中)|加以|予以)(?:了)?[\u4e00-\u9fff]{2,4}", line):
        findings.append(
            Finding(
                "DEAI-WEAK-VERB",
                "warning",
                line_no,
                m.start() + 1,
                m.group(0),
                "弱动词义肢线索：建议去掉“进行/加以/予以”，直接还原为核心动词",
            )
        )

    # Clause-level checks (consecutive 的 and repeated 和)
    for clause_match in re.finditer(r"[^，。；！？|\n]+", line):
        clause = clause_match.group(0)
        if clause.count("的") >= 3:
            findings.append(
                Finding(
                    "DEAI-LONG-DE",
                    "warning",
                    line_no,
                    clause_match.start() + 1,
                    clause.strip()[:40],
                    "单分句含 3 个及以上“的”字：核查是否存在过长欧化前置定语",
                )
            )
        # Single long pre-nominal modifier (>15 chars before 的 + noun phrase)
        for m in re.finditer(r"((?:一个|一种|能够|可以|用于|用来|通过|基于)[^，。；！？|\n\x00]{15,}的[\u4e00-\u9fff]{2,8})", clause):
            findings.append(
                Finding(
                    "DEAI-LONG-ATTR",
                    "warning",
                    line_no,
                    clause_match.start() + m.start(1) + 1,
                    m.group(1)[:40],
                    "过长前置定语线索（>15 字）：建议化前饰为后饰或拆成短句",
                )
            )
        if clause.count("和") >= 3:
            findings.append(
                Finding(
                    "COLL-HE-CHAIN",
                    "warning",
                    line_no,
                    clause_match.start() + 1,
                    clause.strip()[:40],
                    "单分句连用 3 个及以上“和”字：建议按“顿号→和→以及”整理并列层级",
                )
            )

    for pat, msg in LITERAL_TRANS_PATTERNS:
        for m in pat.finditer(line):
            findings.append(Finding("TRANS-LITERAL", "warning", line_no, m.start() + 1, m.group(0), msg))

    for pat, msg in PSEUDO_ORAL_PATTERNS:
        for m in pat.finditer(line):
            findings.append(Finding("COLL-PSEUDO-ORAL", "warning", line_no, m.start() + 1, m.group(0), msg))

    pc_hits = list(POTENTIAL_COMPLEMENT_CLICHE_RE.finditer(line))
    if len(pc_hits) >= 2:
        findings.append(
            Finding(
                "COLL-PSEUDO-ORAL",
                "warning",
                line_no,
                pc_hits[0].start() + 1,
                " / ".join(m.group(0) for m in pc_hits[:4]),
                "同段万能口语补语（V-得/不-X）扎堆：建议将部分替换回准确常规动词",
            )
        )

    for m in re.finditer(r"(?:导致|造成)[^，。；！？|\n]{0,12}(?:翻倍|大幅提升|显著提升|明显改善|良好体验|增长)", line):
        findings.append(
            Finding(
                "COLL-CAUSE-POS",
                "warning",
                line_no,
                m.start() + 1,
                m.group(0),
                "搭配提示：“导致/造成”偏负面因果，积极结果建议改用“使/带来”",
            )
        )

    for pat, msg in CONFUSE_PATTERNS:
        for m in pat.finditer(line):
            findings.append(Finding("WORD-CONFUSE", "warning", line_no, m.start() + 1, m.group(0), msg))

    for pat, msg in HONORIFIC_PATTERNS:
        for m in pat.finditer(line):
            findings.append(Finding("WORD-HONORIFIC", "warning", line_no, m.start() + 1, m.group(0), msg))

    for m in re.finditer(r"(?:不知道|不清楚|不确定|拿不准|关于什么)[^。！？|\n]{1,30}？", line):
        findings.append(
            Finding(
                "TYPO-PUNCT-QMARK",
                "warning",
                line_no,
                m.start() + 1,
                m.group(0),
                "国标标点提示：含疑问词但全句无疑问语气的陈述句末应改用句号",
            )
        )

    # Tier 1 default buzzwords: match longest-first to avoid duplicate overlapping hits (e.g. 全链路赋能 vs 赋能)
    covered_spans: list[tuple[int, int]] = []
    for word in sorted(set(buzzwords), key=len, reverse=True):
        if not word:
            continue
        start = 0
        while True:
            pos = line.find(word, start)
            if pos == -1:
                break
            end = pos + len(word)
            if not any(s <= pos and end <= e for s, e in covered_spans):
                covered_spans.append((pos, end))
                findings.append(
                    Finding(
                        "DEAI-BUZZWORD",
                        "warning",
                        line_no,
                        pos + 1,
                        word,
                        f"空泛黑话线索“{word}”：若无具体动作支撑，建议改写为具体动词与结果",
                    )
                )
            start = end

    # Tier 2 context-dependent buzzwords: warn only when clustered in the same paragraph/line
    ctx_hits: list[tuple[int, str]] = []
    ctx_spans: list[tuple[int, int]] = []
    for word in sorted(set(ctx_buzzwords), key=len, reverse=True):
        if not word:
            continue
        start = 0
        while True:
            pos = line.find(word, start)
            if pos == -1:
                break
            end = pos + len(word)
            if not any(s <= pos and end <= e for s, e in ctx_spans) and not any(
                s <= pos and end <= e for s, e in covered_spans
            ):
                ctx_spans.append((pos, end))
                ctx_hits.append((pos, word))
            start = end
    line_cjk = len(re.findall(CJK_CHAR, line))
    ctx_threshold = 2 if line_cjk < 100 else 3
    if len(ctx_hits) >= ctx_threshold and not re.match(r"^\s*\|", line):
        ctx_hits.sort(key=lambda item: item[0])
        matched_words = " / ".join(w for _, w in ctx_hits[:5])
        findings.append(
            Finding(
                "DEAI-CTX-BUZZWORD",
                "warning",
                line_no,
                ctx_hits[0][0] + 1,
                matched_words,
                f"语境高频黑话同段聚集（{len(ctx_hits)} 处）：核查是否可保留最贴切一处、其余还原为具体对象或动作",
            )
        )

    # Case-sensitive tech terms from whitelist (skip all-lowercase CLI/flag-like tokens already masked in backticks)
    for canonical in tech_terms:
        if not canonical:
            continue
        pattern = re.compile(rf"(?<![A-Za-z0-9._/\-]){re.escape(canonical)}(?![A-Za-z0-9._/\-])", re.IGNORECASE)
        for m in pattern.finditer(line):
            actual = m.group(0)
            if actual != canonical:
                findings.append(
                    Finding(
                        "TYPO-TECH-CASE",
                        "warning",
                        line_no,
                        m.start() + 1,
                        actual,
                        f"技术专名大小写规范：建议写作“{canonical}”",
                    )
                )

    return findings


def _mask_mixed_terms(line: str, mixed_terms: Iterable[str]) -> str:
    chars = list(line)
    for term in mixed_terms:
        start = 0
        while True:
            pos = line.find(term, start)
            if pos == -1:
                break
            _mask_span(chars, pos, pos + len(term))
            start = pos + len(term)
    return "".join(chars)


def _scan_line_style(line_no: int, line: str, profile: str, mixed_terms: Iterable[str]) -> list[Finding]:
    findings: list[Finding] = []
    for m in re.finditer(r"^\s*(?:[-*+]|\d+\.)\s+(\*\*[^*\n]{2,20}。\*\*\s*\S)", line):
        findings.append(
            Finding(
                "STYLE-BOLD-PERIOD",
                "style",
                line_no,
                m.start(1) + 1,
                m.group(1)[:24],
                "英文式加粗句号引导：中文列表/引导项建议改用“**短标签**：说明”",
            )
        )
    for m in re.finditer(r"^\s*(?:[-*+]|\d+\.)\s+(\*\*[^*\n]{2,20}\*\*\u3000+\S)", line):
        findings.append(
            Finding(
                "STYLE-BOLD-FULLSPACE",
                "style",
                line_no,
                m.start(1) + 1,
                m.group(1)[:24],
                "列表加粗引导词后禁以全角空格代冒号，建议改用“**短标签**：说明”",
            )
        )
    if profile == "zh-standard":
        clean_for_space = _mask_mixed_terms(line, mixed_terms)
        for m in re.finditer(rf"({CJK_CHAR}[A-Za-z]|[A-Za-z]{CJK_CHAR})", clean_for_space):
            findings.append(
                Finding(
                    "STYLE-SPACE-ZH-EN",
                    "style",
                    line_no,
                    m.start() + 1,
                    m.group(0),
                    "中文 Markdown 留白建议：汉字与半角英文间留 1 个半角空格",
                )
            )
    elif profile == "gb-publish":
        for m in re.finditer(r"(?<!\d)\d+(?:\.\d+)?%", line):
            findings.append(
                Finding(
                    "STYLE-PCT-SPACE",
                    "style",
                    line_no,
                    m.start() + 1,
                    m.group(0),
                    "国标出版档提示：GB/T 3101 建议数值与百分号之间留 1 空格",
                )
            )

    # Extra space adjacent to fullwidth punctuation (skip leading Markdown prefix)
    body = re.sub(r"^(\s*(?:#{1,6}|[-*+]|\d+\.|>)\s+)", lambda m: MASK_CHAR * len(m.group(1)), line)
    for m in re.finditer(rf"(?:[{FULLWIDTH_PUNCT}] +[\u4e00-\u9fffA-Za-z0-9]|[\u4e00-\u9fffA-Za-z0-9] +[{FULLWIDTH_PUNCT}])", body):
        findings.append(
            Finding(
                "STYLE-SPACE-PUNCT",
                "style",
                line_no,
                m.start() + 1,
                m.group(0),
                "排版建议：全角中文标点与文字或数字之间不加空格",
            )
        )

    return findings


def lint_text(
    text: str,
    profile: str = "zh-standard",
    check_quotes: bool = False,
    whitelist: dict[str, list[str]] | None = None,
) -> list[Finding]:
    if profile not in ("zh-standard", "gb-publish"):
        raise ValueError(f"Unsupported profile: {profile}")

    wl = whitelist if whitelist is not None else load_whitelist()
    buzzwords = wl.get("default_deconstruct_buzzwords", [])
    ctx_buzzwords = wl.get("context_dependent_buzzwords", [])
    tech_terms = wl.get("case_sensitive_tech_terms", [])
    mixed_terms = wl.get("mixed_zh_en_terms", [])

    masked_lines = mask_markdown_lines(text, check_quotes=check_quotes)
    findings: list[Finding] = []

    has_curly_quote = False
    has_corner_quote = False
    total_cjk = 0
    total_dash = 0
    total_semicolon = 0

    for idx, line in enumerate(masked_lines, start=1):
        if not line.replace(MASK_CHAR, "").strip():
            continue
        if "“" in line or "”" in line:
            has_curly_quote = True
        if "「" in line or "」" in line:
            has_corner_quote = True
        total_cjk += len(re.findall(CJK_CHAR, line))
        total_dash += line.count("——")
        total_semicolon += line.count("；")

        findings.extend(_scan_line_errors(idx, line))
        findings.extend(_scan_line_warnings(idx, line, buzzwords, ctx_buzzwords, tech_terms))
        findings.extend(_scan_line_style(idx, line, profile, mixed_terms))

    if has_curly_quote and has_corner_quote:
        findings.append(
            Finding(
                "TYPO-QUOTE-MIX",
                "error",
                1,
                1,
                "“” / 「」",
                "同一文档混用了弯引号“”与直角引号「」，请全文统一为一套引号体系",
            )
        )
    elif has_corner_quote and profile == "zh-standard":
        findings.append(
            Finding(
                "TYPO-QUOTE-CORNER",
                "warning",
                1,
                1,
                "「」",
                "简体中文默认规范建议统一使用弯引号“”（除非目标仓库明确约定直角引号「」）",
            )
        )

    if total_cjk >= 150:
        # Detect staccato telegraph style: >=4 consecutive short full-stop sentences (<=15 CJK chars each)
        for line_no, line in enumerate(masked_lines, start=1):
            if not line.replace(MASK_CHAR, "").strip():
                continue
            segs = [s.strip() for s in line.split("。") if s.strip()]
            if len(segs) >= 4:
                run = 0
                for seg in segs:
                    cjk_n = len(re.findall(CJK_CHAR, seg))
                    if 4 <= cjk_n <= 15:
                        run += 1
                        if run >= 4:
                            findings.append(
                                Finding(
                                    "STYLE-STACCATO",
                                    "style",
                                    line_no,
                                    1,
                                    seg[:30],
                                    "连续 4 个以上 15 字内碎短句句号（电报腔）：非白描叙事场景建议用逗号合并为自然流水句",
                                )
                            )
                            break
                    else:
                        run = 0

    if total_cjk >= 300:
        dash_per_k = total_dash * 1000.0 / total_cjk
        if total_dash >= 2 and dash_per_k > 2.0:
            findings.append(
                Finding(
                    "STYLE-DENSITY-DASH",
                    "style",
                    1,
                    1,
                    f"—— ×{total_dash} ({dash_per_k:.2f}/千字)",
                    "破折号密度偏高（>2.0/千字）：核查是否存在戏剧化揭晓停顿破折号",
                )
            )
        semi_per_k = total_semicolon * 1000.0 / total_cjk
        if total_semicolon >= 2 and semi_per_k > 3.0:
            findings.append(
                Finding(
                    "STYLE-DENSITY-SEMI",
                    "style",
                    1,
                    1,
                    f"； ×{total_semicolon} ({semi_per_k:.2f}/千字)",
                    "全角分号密度偏高（>3.0/千字）：核查是否存在过密连环句",
                )
            )

    findings.sort(key=lambda f: (f.line, f.col, f.severity, f.rule_id))
    return findings


def _collect_targets(raw_targets: list[str]) -> list[tuple[str, str]]:
    """Resolve CLI targets (files, directories, or '-' for stdin) into (label, text) pairs."""
    collected: list[tuple[str, str]] = []
    for raw in raw_targets:
        if raw == "-":
            collected.append(("-", sys.stdin.read()))
            continue
        path = Path(raw)
        if path.is_file():
            collected.append((raw, path.read_text(encoding="utf-8")))
        elif path.is_dir():
            files = sorted(
                p
                for p in path.rglob("*")
                if p.is_file()
                and p.suffix.lower() in (".md", ".markdown", ".txt")
                and not any(part.startswith(".") for part in p.relative_to(path).parts)
            )
            if not files:
                raise FileNotFoundError(f"no .md/.txt files found in directory: {path}")
            for f in files:
                collected.append((str(f), f.read_text(encoding="utf-8")))
        else:
            raise FileNotFoundError(f"path not found: {path}")
    return collected


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic Chinese Markdown linter (stdlib-only)")
    parser.add_argument("target", nargs="*", help="Markdown/text file(s), directory(ies), or '-' to read stdin")
    parser.add_argument("--profile", choices=("zh-standard", "gb-publish"), default="zh-standard")
    parser.add_argument("--check-quotes", action="store_true", help="Also lint Markdown blockquote lines")
    parser.add_argument("--whitelist", type=Path, default=None, help="Path to custom whitelist JSON")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument(
        "--fail-on",
        choices=("error", "warning"),
        default="error",
        help="Minimum severity that causes non-zero exit code 2 (default: error)",
    )
    parser.add_argument(
        "--no-update-check",
        action="store_true",
        help="Skip the bounded, 24h-cached read-only skill update check",
    )
    parser.add_argument(
        "--snooze-update",
        metavar="VERSION",
        help="Snooze update reminders for VERSION for 7 days (never installs updates)",
    )
    parser.add_argument(
        "--ignore-update",
        metavar="VERSION",
        help="Ignore update reminders for exact VERSION (never installs updates)",
    )
    args = parser.parse_args(argv)

    script_dir = str(Path(__file__).resolve().parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    from update_check import check_for_update, set_update_preference

    if args.snooze_update and args.ignore_update:
        print("Error: pass only one of --snooze-update or --ignore-update", file=sys.stderr)
        return 1
    if args.snooze_update or args.ignore_update:
        mode = "snooze" if args.snooze_update else "ignore"
        ver = args.snooze_update or args.ignore_update
        try:
            pref_result = set_update_preference(mode, ver)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(pref_result, ensure_ascii=False))
        return 0

    if not args.target:
        parser.error("the following arguments are required: target")

    try:
        items = _collect_targets(args.target)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    whitelist = load_whitelist(args.whitelist)
    results: list[tuple[str, list[Finding], dict[str, int]]] = []
    total_counts = {"error": 0, "warning": 0, "style": 0}

    for label, text in items:
        findings = lint_text(text, profile=args.profile, check_quotes=args.check_quotes, whitelist=whitelist)
        counts = {
            "error": sum(1 for f in findings if f.severity == "error"),
            "warning": sum(1 for f in findings if f.severity == "warning"),
            "style": sum(1 for f in findings if f.severity == "style"),
        }
        for k in total_counts:
            total_counts[k] += counts[k]
        results.append((label, findings, counts))

    failed = total_counts["error"] > 0 or (args.fail_on == "warning" and total_counts["warning"] > 0)
    update_info = None if args.no_update_check else check_for_update()

    if args.format == "json":
        if len(results) == 1:
            label, findings, counts = results[0]
            payload = {
                "target": label,
                "profile": args.profile,
                "summary": counts,
                "findings": [asdict(f) for f in findings],
            }
        else:
            payload = {
                "profile": args.profile,
                "summary": total_counts,
                "files": [
                    {
                        "target": label,
                        "summary": counts,
                        "findings": [asdict(f) for f in findings],
                    }
                    for label, findings, counts in results
                ],
            }
        if update_info is not None:
            payload["update"] = update_info
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        multi = len(results) > 1
        for label, findings, counts in results:
            if multi:
                print(f"=== {label} ===")
            if not findings:
                print(f"PASS ({args.profile}): 0 findings.")
            else:
                for f in findings:
                    print(f"[{f.severity.upper()}] {f.line}:{f.col} {f.rule_id} | {f.match} -> {f.message}")
                status = (
                    "FAIL"
                    if (counts["error"] > 0 or (args.fail_on == "warning" and counts["warning"] > 0))
                    else "PASS WITH ADVICE"
                )
                print(
                    f"\n{status} ({args.profile}): "
                    f"{counts['error']} error(s), {counts['warning']} warning(s), {counts['style']} style hint(s)."
                )
        if multi:
            overall = "FAIL" if failed else "PASS"
            print(
                f"\nTOTAL ({len(results)} files, {overall}): "
                f"{total_counts['error']} error(s), {total_counts['warning']} warning(s), {total_counts['style']} style hint(s)."
            )
        if update_info and update_info.get("noticeRequired"):
            print(
                f"\n[UPDATE] zh-natural-writing {update_info['installedVersion']} -> "
                f"{update_info['availableVersion']} ({update_info['releasesUrl']}); "
                "informational only, never auto-updates."
            )

    return 2 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
