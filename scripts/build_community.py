#!/usr/bin/env python3
"""Turn community/*/meta.json into index entries, and community/*/template/ into release zips.

For each community template this script:
  1. builds a deterministic zip of template/ (sorted names, fixed timestamps, no compression),
     so the same files always give the same sha256;
  2. builds the index entry from meta.json;
  3. points download.url at the GitHub release asset
       https://github.com/<repo>/releases/download/community-<id>-<shortsha>/<id>.zip
     when the zip is new (its sha256 differs from the one already in the index), and keeps the
     existing download block when the zip did not change (no needless release, stable URL).

Usage:
  python3 scripts/build_community.py --dry-run              # print what would happen, write nothing
  python3 scripts/build_community.py --out dist             # write dist/<id>.zip and dist/plan.json
  python3 scripts/build_community.py --out dist --write-index   # ... and merge the entries into index.json
  Options: --only ID [ID ...]   --sha SHORTSHA (default: git HEAD)   --today YYYY-MM-DD

dist/plan.json lists the zips that need a release: [{"id", "tag", "asset", "path", "sha256"}].
The publish workflow creates those releases, then commits the updated index.json.
"""
import argparse
import datetime
import hashlib
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "getoverdesk/overdesk-templates"
MAX_ZIP_BYTES = 20 * 1024 * 1024
FIXED_TIME = (2020, 1, 1, 0, 0, 0)
SKIP_NAMES = {".DS_Store", "Thumbs.db"}
SKIP_DIRS = {".git", "_out", "__MACOSX"}


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def short_sha(explicit):
    if explicit:
        return explicit[:7]
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short=7", "HEAD"], capture_output=True, text=True, check=True)
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "local"


def template_files(tdir):
    files = []
    for p in tdir.rglob("*"):
        rel = p.relative_to(tdir)
        if p.is_symlink():
            sys.exit(f"{p}: symlinks are not allowed")
        if not p.is_file() or p.name in SKIP_NAMES or any(part in SKIP_DIRS for part in rel.parts):
            continue
        files.append((rel.as_posix(), p))
    return sorted(files, key=lambda t: t[0].encode("utf-8"))


def build_zip(tdir):
    """The zip, as bytes. Files at the root of the archive, no wrapping folder."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for name, p in template_files(tdir):
            info = zipfile.ZipInfo(name, FIXED_TIME)
            info.compress_type = zipfile.ZIP_STORED
            info.external_attr = 0o644 << 16
            info.create_system = 3
            z.writestr(info, p.read_bytes())
    data = buf.getvalue()
    if len(data) > MAX_ZIP_BYTES:
        sys.exit(f"{tdir}: the zip is {len(data)} bytes, the limit is {MAX_ZIP_BYTES}")
    return data


def make_entry(cid, meta):
    entry = {
        "id": cid,
        "category": "community",
        "name": meta["name"],
        "publisher": meta["author"]["name"],
        "description": meta["description"],
        "kind": "kit",
        "licence": meta["licence"],
        "officialPage": f"https://github.com/{REPO}/tree/main/community/{cid}",
        "year": meta["year"],
    }
    if meta.get("pageLimit"):
        entry["pageLimit"] = meta["pageLimit"]
    entry["author"] = meta["author"]
    entry["tags"] = meta["tags"]
    return entry


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--index", default=str(ROOT / "index.json"))
    ap.add_argument("--out", default=str(ROOT / "dist"))
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--sha", default=None)
    ap.add_argument("--today", default=None)
    ap.add_argument("--dry-run", action="store_true", help="write nothing, print the plan and the entries")
    ap.add_argument("--write-index", action="store_true", help="merge the entries into the index file")
    args = ap.parse_args()

    index = load(args.index)
    existing = {e["id"]: e for e in index["entries"]}
    sha = short_sha(args.sha)
    out = Path(args.out)
    plan, new_entries = [], []

    folders = sorted(p for p in (ROOT / "community").glob("*/") if (p / "meta.json").is_file())
    for d in folders:
        cid = d.name
        if args.only is not None and cid not in args.only:
            continue
        meta = load(d / "meta.json")
        data = build_zip(d / "template")
        digest = hashlib.sha256(data).hexdigest()
        entry = make_entry(cid, meta)
        old_dl = (existing.get(cid) or {}).get("download") or {}
        if old_dl.get("sha256") == digest and old_dl.get("url"):
            entry["download"] = old_dl
            state = "unchanged"
        else:
            tag = f"community-{cid}-{sha}"
            entry["download"] = {
                "url": f"https://github.com/{REPO}/releases/download/{tag}/{cid}.zip",
                "format": "zip",
                "sizeBytes": len(data),
                "sha256": digest,
                "mainFile": meta["mainFile"],
            }
            plan.append({"id": cid, "tag": tag, "asset": f"{cid}.zip", "path": str(out / f"{cid}.zip"), "sha256": digest})
            if not args.dry_run:
                out.mkdir(parents=True, exist_ok=True)
                (out / f"{cid}.zip").write_bytes(data)
            state = "new release"
        entry["download"].setdefault("mainFile", meta["mainFile"])
        new_entries.append(entry)
        print(f"{cid}: {len(data)} bytes, sha256 {digest[:12]}..., {state}")

    for cid, e in existing.items():
        if e.get("category") == "community" and not (ROOT / "community" / cid / "meta.json").is_file():
            print(f"warning: {cid} is in the index but has no community/{cid}/meta.json (left as is)")

    if args.dry_run:
        print("\n-- dry run: nothing written --")
        print("release plan:", json.dumps([{k: v for k, v in p.items() if k != "path"} for p in plan], indent=2))
        for e in new_entries:
            print(json.dumps(e, indent=2, ensure_ascii=False))
        return 0

    out.mkdir(parents=True, exist_ok=True)
    (out / "plan.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")

    if args.write_index:
        by_id = {e["id"]: e for e in new_entries}
        merged = [by_id.pop(e["id"], e) for e in index["entries"]]
        merged += [by_id[k] for k in sorted(by_id)]
        if merged != index["entries"]:
            index["entries"] = merged
            index["updated"] = args.today or datetime.datetime.now(datetime.timezone.utc).date().isoformat()
            Path(args.index).write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"index updated ({index['updated']})")
        else:
            print("index already up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
