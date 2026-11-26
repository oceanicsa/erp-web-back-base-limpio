#!/usr/bin/env python3
"""Rough inventory of user-facing Spanish literals not wrapped in gettext."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "ewoa"

SPANISH = re.compile(r"[áéíóúñÁÉÍÓÚÑ]")
STRING_LIT = re.compile(
    r"""(?:detail|message|raise\s+\w+|ValidationError)\s*\(\s*["']([^"']{8,})["']""",
    re.MULTILINE,
)
PDF_DEFAULT = re.compile(r'\|default:"([^"]{4,})"')

SKIP = re.compile(r"^(_\(|gettext|f[\"']|http|/api|\.pdf|mdi-)", re.I)


def scan_py(path: Path) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    text = path.read_text(encoding="utf-8", errors="replace")
    for i, line in enumerate(text.splitlines(), 1):
        if "_(" in line or "gettext" in line:
            continue
        for m in STRING_LIT.finditer(line):
            val = m.group(1)
            if SPANISH.search(val) or " no " in val.lower():
                hits.append((i, val[:100]))
    return hits


def scan_html(path: Path) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    text = path.read_text(encoding="utf-8", errors="replace")
    for i, line in enumerate(text.splitlines(), 1):
        for m in PDF_DEFAULT.finditer(line):
            val = m.group(1)
            if SPANISH.search(val) or val[0].isupper():
                hits.append((i, val[:100]))
    return hits


def main() -> int:
    py_hits = 0
    html_hits = 0
    for path in sorted(ROOT.rglob("*.py")):
        if "migrations" in path.parts or "tests" in path.parts:
            continue
        file_hits = scan_py(path)
        if file_hits:
            py_hits += len(file_hits)
            rel = path.relative_to(ROOT.parent)
            print(f"{rel} ({len(file_hits)})")
            for ln, sample in file_hits[:2]:
                print(f"  L{ln}: {sample}")

    pdf_root = ROOT / "pdf_templates" / "templates"
    if pdf_root.exists():
        for path in sorted(pdf_root.rglob("*.html")):
            file_hits = scan_html(path)
            if file_hits:
                html_hits += len(file_hits)
                rel = path.relative_to(ROOT.parent)
                print(f"{rel} ({len(file_hits)} defaults)")

    print(f"\nSummary: py_samples={py_hits} pdf_default_samples={html_hits}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
