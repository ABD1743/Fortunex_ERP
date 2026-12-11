"""RTF to text and tables without an extra library.

Ported from the ERP Automation Hub (``app/rtf.py``, used for the Wal-Mart .rtf POs). It handles:

- groups, and destinations that are not text (font, colour and style tables, document information,
  pictures, embedded objects, field instructions, headers and footers);
- ``\\'hh`` bytes in the file's code page (``\\ansicpg``);
- ``\\uN`` unicode with its ``\\ucN`` fallback characters;
- tabs, line and paragraph breaks, non-breaking spaces and escaped braces.
"""

from __future__ import annotations

import codecs
import re

TOKEN = re.compile(
    r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z'])|([{}])|[\r\n]+|([^\\{}\r\n]+)"
)
SKIP = frozenset(
    [
        "fonttbl",
        "colortbl",
        "stylesheet",
        "info",
        "pict",
        "object",
        "themedata",
        "colorschememapping",
        "datastore",
        "xmlnstbl",
        "listtable",
        "listoverridetable",
        "rsidtbl",
        "generator",
        "latentstyles",
        "header",
        "footer",
        "headerl",
        "headerr",
        "headerf",
        "footerl",
        "footerr",
        "footerf",
        "fldinst",
        "filetbl",
        "revtbl",
        "pgdsctbl",
        "nonshppict",
        "shpinst",
        "sp",
        "bkmkstart",
        "bkmkend",
        "xe",
        "tc",
        "mmathPr",
        "falt",
        "panose",
        "objdata",
        "blipuid",
        "wgrffmtfilter",
        "listtext",
        "pntext",
        "pntxta",
        "pntxtb",
        "fldtype",
        "docvar",
        "userprops",
    ]
)
BREAK = {"par", "line", "sect", "page"}


def parse(raw: str) -> tuple[list[str], list[list[list[str]]]]:
    """RTF source → (text lines, tables as rows of cells)."""
    lines: list[str] = []
    tables: list[list[list[str]]] = []
    rows: list[list[str]] = []
    row: list[str] = []
    buf: list[str] = []
    stack: list[tuple[bool, int]] = []
    skip, uc, pending, intbl = False, 1, 0, False
    codec = "cp1252"

    def flush_line() -> None:
        text = re.sub(r"[ \t\u00a0]+", " ", "".join(buf)).strip()
        buf.clear()
        if text:
            lines.append(text)

    def close_table() -> None:
        if rows:
            tables.append([r[:] for r in rows])
            rows.clear()

    def brk() -> None:
        if skip:
            return
        if intbl or row:
            buf.append(" ")
        else:
            close_table()
            flush_line()

    def add(s: str) -> None:
        nonlocal pending
        if skip:
            return
        if pending:
            n = min(pending, len(s))
            s, pending = s[n:], pending - n
        if s:
            buf.append(s)

    for m in TOKEN.finditer(raw):
        word, arg, hexc, sym, brace, text = m.groups()
        if brace == "{":
            stack.append((skip, uc))
            continue
        if brace == "}":
            if stack:
                skip, uc = stack.pop()
            continue
        if word:
            if word in SKIP:
                skip = True
            elif word == "ansicpg" and arg:
                try:
                    codecs.lookup(f"cp{arg}")
                    codec = f"cp{arg}"
                except LookupError:
                    pass
            elif word == "uc" and arg:
                uc = int(arg)
            elif word == "u" and arg:
                n = int(arg)
                add(chr(n + 65536 if n < 0 else n))
                pending = uc if not skip else pending
            elif word == "tab":
                add("\t")
            elif word == "intbl":
                intbl = True
            elif word == "pard":
                intbl = False
            elif word == "cell" and not skip:
                row.append(re.sub(r"\s+", " ", "".join(buf)).strip())
                buf.clear()
            elif word == "row" and not skip:
                if row:
                    rows.append(row[:])
                row.clear()
                buf.clear()
            elif word in BREAK:
                brk()
            continue
        if hexc:
            if pending:
                pending -= 1
                continue
            add(bytes([int(hexc, 16)]).decode(codec, errors="replace"))
            continue
        if sym:
            if sym == "*":
                skip = True
            elif sym in "\\{}":
                add(sym)
            elif sym == "~":
                add("\u00a0")
            elif sym == "_":
                add("-")
            elif sym in "\r\n":
                brk()  # a backslash before a line end is \par
            continue
        if text:
            add(text)
    if row:
        rows.append(row[:])
    close_table()
    flush_line()
    return lines, tables
