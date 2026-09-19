"""Markdown → the HTML subset Qt's rich text draws.

Qt's own `setMarkdown` loses plain text inside table cells (only styled
spans such as `code` and *italics* survive), which made correct conversions
look wrong. This renderer covers what screenshots turn into: headings,
paragraphs, nested and task lists, tables, fenced code, quotes, rules, and
the inline marks. Lines inside a paragraph keep their breaks, so text reads
line for line like the screen it came from."""

from __future__ import annotations

import html
import re

LIST_RE = re.compile(r"^(\s*)([-*+]|\d{1,3}[.)])\s+(.*)$")
SEP_RE = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")
HR_RE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
HEAD_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE_RE = re.compile(r"^\s*(```|~~~)")


def _inline(text: str, t: dict) -> str:
    codes: list[str] = []

    def stash(m):
        codes.append(m.group(2))
        return f"\x00{len(codes) - 1}\x00"

    text = re.sub(r"(`+)(.+?)\1", stash, text)
    text = html.escape(text, quote=False)
    text = re.sub(r"&lt;br\s*/?&gt;", "<br>", text, flags=re.I)
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)[^)]*\)",
                  lambda m: f'<a href="{m.group(2)}" style="color:{t["accentink"]}">{m.group(1)}</a>', text)
    text = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: f"<b>{m.group(1) or m.group(2)}</b>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])|(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])",
                  lambda m: f"<i>{m.group(1) or m.group(2)}</i>", text)
    text = re.sub(r"~~(.+?)~~", r"<s>\1</s>", text)
    code = (f'<code style="font-family:Menlo,monospace; font-size:12px; '
            f'background-color:{t["softdeep"]}; color:{t["text"]}">&nbsp;%s&nbsp;</code>')
    return re.sub(r"\x00(\d+)\x00", lambda m: code % html.escape(codes[int(m.group(1))], quote=False), text)


def _cells(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]


def _table(header: list[str], rows: list[list[str]], t: dict) -> str:
    n = max([len(header)] + [len(r) for r in rows])
    edge = t["borderstrong"]
    cell = f'border:1px solid {edge}; padding:6px; vertical-align:top'
    out = [f'<table width="100%" cellspacing="0" cellpadding="6" '
           f'style="border-collapse:collapse; border:1px solid {edge}; margin-top:6px; margin-bottom:10px">']
    if any(c for c in header):                       # an all-empty header row is only a carrier
        out.append("<tr>" + "".join(
            f'<th align="left" style="{cell}; background-color:{t["softdeep"]}; color:{t["text"]}">{_inline(c, t)}</th>'
            for c in header + [""] * (n - len(header))) + "</tr>")
    for r in rows:
        out.append("<tr>" + "".join(f'<td style="{cell}">{_inline(c, t)}</td>' for c in r + [""] * (n - len(r))) + "</tr>")
    out.append("</table>")
    return "".join(out)


def _list(items: list[tuple[int, bool, str]], t: dict) -> str:
    out, stack = [], []                                 # stack of (indent, tag)
    for indent, ordered, text in items:
        tag = "ol" if ordered else "ul"
        while stack and indent < stack[-1][0]:
            out.append(f"</li></{stack.pop()[1]}>")
        if stack and indent == stack[-1][0]:
            out.append("</li>")
        else:
            out.append(f'<{tag} style="margin-top:2px; margin-bottom:6px">')
            stack.append((indent, tag))
        m = re.match(r"^\[( |x|X)\]\s+(.*)$", text)
        if m:
            text = ("☑ " if m.group(1).lower() == "x" else "☐ ") + m.group(2)
        out.append(f"<li>{_inline(text, t)}")
    while stack:
        out.append(f"</li></{stack.pop()[1]}>")
    return "".join(out)


def to_html(md: str, t: dict) -> str:
    lines = md.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    para: list[str] = []

    def flush():
        if para:
            out.append('<p style="margin-top:0; margin-bottom:10px">' + "<br>".join(_inline(l, t) for l in para) + "</p>")
            para.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        fence = FENCE_RE.match(line)
        if fence:
            flush()
            j, buf = i + 1, []
            while j < len(lines) and not lines[j].strip().startswith(fence.group(1)):
                buf.append(lines[j])
                j += 1
            body = html.escape("\n".join(buf), quote=False)
            out.append(f'<pre style="font-family:Menlo,monospace; font-size:12px; background-color:{t["softdeep"]}; '
                       f'color:{t["text"]}; margin-top:4px; margin-bottom:10px">{body}</pre>')
            i = j + 1
            continue
        if not line.strip():
            flush()
            i += 1
            continue
        m = HEAD_RE.match(line)
        if m:
            flush()
            size = {1: 20, 2: 17, 3: 15}.get(len(m.group(1)), 14)
            out.append(f'<p style="font-size:{size}px; font-weight:600; color:{t["text"]}; '
                       f'margin-top:12px; margin-bottom:6px">{_inline(m.group(2), t)}</p>')
            i += 1
            continue
        if HR_RE.match(line):
            flush()
            out.append("<hr>")
            i += 1
            continue
        if "|" in line and i + 1 < len(lines) and "-" in lines[i + 1] and SEP_RE.match(lines[i + 1]):
            flush()
            header, j, rows = _cells(line), i + 2, []
            while j < len(lines) and lines[j].strip() and "|" in lines[j]:
                rows.append(_cells(lines[j]))
                j += 1
            out.append(_table(header, rows, t))
            i = j
            continue
        if line.lstrip().startswith(">"):
            flush()
            buf = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            out.append(f'<table cellspacing="0" cellpadding="8" width="100%" style="margin-bottom:10px"><tr>'
                       f'<td width="3" style="background-color:{t["borderstrong"]}"></td>'
                       f'<td style="color:{t["ink3"]}">{to_html(chr(10).join(buf), t)}</td></tr></table>')
            continue
        m = LIST_RE.match(line)
        if m:
            flush()
            items = []
            while i < len(lines):
                m = LIST_RE.match(lines[i])
                if m:
                    items.append((len(m.group(1).expandtabs(4)), m.group(2)[0].isdigit(), m.group(3)))
                elif lines[i].strip() and lines[i].startswith(" ") and items:
                    items[-1] = (items[-1][0], items[-1][1], items[-1][2] + "<br>" + lines[i].strip())
                else:
                    break
                i += 1
            out.append(_list(items, t))
            continue
        para.append(line)
        i += 1
    flush()
    return "".join(out)
