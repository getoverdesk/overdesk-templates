#!/usr/bin/env python3
"""Render the Markdown comment for check.yml from the output of compile_template.sh.

Usage: check_report.py <checkdir> [--run-url URL] > report.md
Exits 0 always; the workflow decides from result.txt files.
"""
import argparse
import sys
from pathlib import Path

MARKER = "<!-- overdesk-templates-check -->"
TAIL = 40


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--run-url", default="")
    args = ap.parse_args()
    base = Path(args.dir)
    rows = sorted(p for p in base.glob("*/result.txt")) if base.is_dir() else []
    out = [MARKER, "### Template check", ""]
    if not rows:
        out.append("No community template changed in this change. The index was validated.")
        print("\n".join(out))
        return 0
    out += ["| Template | Result | Preview |", "|---|---|---|"]
    details = []
    for r in rows:
        tid = r.parent.name
        ok = r.read_text().strip() == "compiled"
        preview = "preview.png in the artifact" if (r.parent / "preview.png").is_file() else "none"
        out.append(f"| `{tid}` | {'compiled' if ok else 'FAILED'} | {preview} |")
        log = (r.parent / "compile.log").read_text(errors="replace").splitlines() if (r.parent / "compile.log").is_file() else []
        errs = [l for l in log if l.startswith(("error", "!")) or "warning" in l.lower()]
        excerpt = (errs[:15] if ok else (errs[:15] + ["..."] if errs else []) + log[-TAIL:])
        if excerpt:
            details.append(f"<details><summary>Log excerpt: {tid}</summary>\n\n```\n" + "\n".join(excerpt)[:6000] + "\n```\n</details>")
    out += [""] + details
    if args.run_url:
        out += ["", f"The page-1 previews (`preview.png`), the PDFs and the full logs are in the artifact `template-check` of [this run]({args.run_url})."]
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
