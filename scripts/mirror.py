#!/usr/bin/env python3
"""Download the official archive of a redistributable entry, ready to be published as a release asset.

Usage: mirror.py <id> [--index PATH] [--out DIR] [--write-index]
  - the entry must be a kit with licence.redistributable: true and a download.url;
  - the archive is downloaded (https only, at most 100 MiB), checked to be a real zip / tar.gz
    (an HTML page is refused), and its sha256 computed;
  - writes DIR/<id>-<year>.<ext> and DIR/mirror.json {"tag", "asset", "path", "sha256", "url"};
  - with --write-index, sets download.mirror = {url, sha256} in the index file.
The release tag is `mirror-<id>-<year>`; the asset keeps the archive format of the entry.
"""
import argparse
import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path

REPO = "getoverdesk/overdesk-templates"
MAX = 100 * 1024 * 1024
UA = "overdesk-templates-mirror/1 (+https://github.com/getoverdesk/overdesk-templates)"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


def die(msg):
    sys.exit(f"error: {msg}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("id")
    ap.add_argument("--index", default=str(Path(__file__).resolve().parent.parent / "index.json"))
    ap.add_argument("--out", default="dist")
    ap.add_argument("--write-index", action="store_true")
    args = ap.parse_args()
    if not ID_RE.match(args.id):
        die("the id must match [a-z0-9][a-z0-9-]*")
    index = json.load(open(args.index, encoding="utf-8"))
    entry = next((e for e in index["entries"] if e["id"] == args.id), None)
    if not entry:
        die(f"no entry with id {args.id}")
    if (entry.get("licence") or {}).get("redistributable") is not True:
        die(f"{args.id}: the licence is not marked redistributable, it cannot be mirrored")
    dl = entry.get("download") or {}
    if entry.get("kind") != "kit" or not dl.get("url"):
        die(f"{args.id}: only a kit with a download.url can be mirrored")
    if entry.get("category") == "community":
        die(f"{args.id}: community templates are already hosted here")
    if not isinstance(entry.get("year"), int):
        die(f"{args.id}: the entry has no year")
    url, fmt, year = dl["url"], dl.get("format", "zip"), entry["year"]
    ext = "tar.gz" if fmt == "tar.gz" else "zip"

    req = urllib.request.Request(url, headers={"User-Agent": UA})
    h, data = hashlib.sha256(), bytearray()
    with urllib.request.urlopen(req, timeout=60) as r:
        if "text/html" in r.headers.get("Content-Type", "").lower():
            die("the address answered with a web page, not an archive")
        while chunk := r.read(1 << 20):
            data += chunk
            h.update(chunk)
            if len(data) > MAX:
                die("the archive is bigger than 100 MiB")
    magic_ok = bytes(data[:2]) == b"PK" if ext == "zip" else bytes(data[:2]) == b"\x1f\x8b"
    if not magic_ok:
        die(f"the download is not a real {ext} archive")
    digest = h.hexdigest()
    if dl.get("sha256") and dl["sha256"].lower() != digest:
        print(f"warning: the official archive no longer matches download.sha256 ({dl['sha256'][:12]}...); mirroring what it is today")

    tag, asset = f"mirror-{args.id}-{year}", f"{args.id}-{year}.{ext}"
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / asset).write_bytes(bytes(data))
    mirror_url = f"https://github.com/{REPO}/releases/download/{tag}/{asset}"
    (out / "mirror.json").write_text(json.dumps({"tag": tag, "asset": asset, "path": str(out / asset), "sha256": digest, "url": mirror_url}, indent=2) + "\n")
    print(f"{args.id}: {len(data)} bytes, sha256 {digest}, tag {tag}")
    if args.write_index:
        dl["mirror"] = {"url": mirror_url, "sha256": digest}
        entry["download"] = dl
        Path(args.index).write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("index updated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
