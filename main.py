#!/usr/bin/env python3
"""
main.py -- PII Redaction Tool CLI

Usage:
    python main.py <input_file> <output.docx> [--save-mapping FILE] [--whitelist "Name1,Name2"]

Input can be .txt, .docx, or .pdf -- text is extracted accordingly.
The redacted text is handed off to build_docx.js (docx-js) for final
Word-document rendering; see README for why that split exists.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from pii_redactor import redact_document

HERE = Path(__file__).resolve().parent


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return path.read_text(encoding="utf-8")
    if suffix == ".docx":
        import docx  # python-docx, used only for *reading* input
        d = docx.Document(str(path))
        return "\n".join(p.text for p in d.paragraphs)
    if suffix == ".pdf":
        import pdfplumber
        pages = []
        with pdfplumber.open(str(path)) as pdf:
            for page in pdf.pages:
                pages.append(page.extract_text() or "")
        return "\n".join(pages)
    raise ValueError(f"Unsupported input type: {suffix} (use .txt, .docx, or .pdf)")


def build_docx(paragraphs: list[str], output_path: Path, banner: str | None):
    payload = {
        "title": "Redacted Document",
        "banner": banner,
        "paragraphs": paragraphs,
    }
    tmp_json = output_path.with_suffix(".tmp.json")
    tmp_json.write_text(json.dumps(payload), encoding="utf-8")
    try:
        subprocess.run(
            ["node", str(HERE / "build_docx.js"), str(tmp_json), str(output_path)],
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as e:
        print("docx build failed:\n", e.stdout, e.stderr, file=sys.stderr)
        raise
    finally:
        tmp_json.unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser(description="Redact PII from a document, output as .docx")
    ap.add_argument("input_file")
    ap.add_argument("output_docx")
    ap.add_argument("--save-mapping", metavar="FILE",
                     help="Optionally persist the real->fake map for audit purposes. "
                          "Off by default -- see README for why.")
    ap.add_argument("--whitelist", default="",
                     help="Comma-separated terms to NEVER redact (e.g. the issuer's own company name).")
    ap.add_argument("--banner", default=None,
                     help="Optional note inserted at the top of the output docx.")
    args = ap.parse_args()

    input_path = Path(args.input_file)
    output_path = Path(args.output_docx)
    whitelist = {t.strip() for t in args.whitelist.split(",") if t.strip()}

    text = extract_text(input_path)
    result = redact_document(text, whitelist=whitelist)

    paragraphs = [p for p in result.redacted_text.split("\n")]
    build_docx(paragraphs, output_path, banner=args.banner)

    print(f"Read:      {input_path}")
    print(f"Wrote:     {output_path}")
    print(f"Entities redacted: {sum(result.counts_by_type.values())}")
    for t, c in sorted(result.counts_by_type.items()):
        print(f"  {t:<14} {c}")

    if args.save_mapping:
        Path(args.save_mapping).write_text(
            json.dumps(result.mapper.mapping_table(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"Mapping saved to {args.save_mapping} (contains real PII -- handle accordingly)")


if __name__ == "__main__":
    main()
