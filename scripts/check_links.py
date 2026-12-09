#!/usr/bin/env python3
"""Check every address of index.json: download.url, download.mirror.url, officialPage.

Usage: check_links.py [--index PATH] [--out DIR]
Writes DIR/links.json ({"broken": [...], "unsure": [...], "checked": N}) and DIR/links.md
(a task list). Always exits 0: the workflow decides what to do with the result.

  broken: HTTP 4xx (not 408/429), HTTP 5xx that persists after the retries, or an HTML page where an
          archive is expected (download.url, download.mirror.url).
  unsure: timeouts, DNS or connection errors, 408/429 that persist after the retries. Listed, never
          counted as broken: a flaky network must not open an issue.
Each address is tried up to 3 times (2 retries, waits of 2 s then 6 s) when the failure may be transient.
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

UA = "overdesk-templates-linkcheck/1 (+https://github.com/getoverdesk/overdesk-templates)"
BACKOFF = [2, 6]
TIMEOUT = 25


def fetch(url, method):
    req = urllib.request.Request(url, method=method, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        head = r.read(1024) if method == "GET" else b""
        return r.status, r.headers.get("Content-Type", ""), head


def once(url, expect_archive):
    """(status|None, problem|None). A problem is 'error text'; status None means no HTTP answer."""
    last = None
    for method in ("HEAD", "GET"):
        try:
            if expect_archive and method == "HEAD":
                continue  # an archive is sniffed with GET anyway
            status, ctype, head = fetch(url, method)
            if expect_archive:
                sniff = head.lstrip()[:15].lower()
                if "text/html" in ctype.lower() or sniff.startswith((b"<!doctype", b"<html")):
                    return status, "HTML page where an archive is expected"
            return status, None
        except urllib.error.HTTPError as e:
            last = (e.code, None)
            if method == "HEAD":
                continue  # some servers refuse HEAD: ask again with GET
            return e.code, None
        except Exception as e:  # timeouts, DNS, TLS, resets
            return None, f"{type(e).__name__}: {e}"[:160]
    return last if last else (None, "no answer")


def check(item):
    url, expect_archive = item["url"], item["archive"]
    status, problem = None, None
    for attempt in range(3):
        status, problem = once(url, expect_archive)
        transient = (status is None) or status in (408, 429) or status >= 500
        if problem and status is not None and status < 400:
            transient = False  # HTML: not transient
        if not transient or attempt == 2:
            break
        time.sleep(BACKOFF[attempt])
    result = dict(item, status=status, note=problem)
    if problem and status is not None and status < 400:
        result["verdict"] = "broken"
    elif status is None or status in (408, 429):
        result["verdict"] = "unsure"
    elif status >= 400:
        result["verdict"] = "broken"
    else:
        result["verdict"] = "ok"
    return result


def collect(index):
    items = []
    for e in index.get("entries", []):
        eid = e["id"]
        d = e.get("download") or {}
        if d.get("url"):
            items.append({"id": eid, "field": "download.url", "url": d["url"], "archive": True})
        if (d.get("mirror") or {}).get("url"):
            items.append({"id": eid, "field": "download.mirror", "url": d["mirror"]["url"], "archive": True})
        if e.get("officialPage"):
            items.append({"id": eid, "field": "officialPage", "url": e["officialPage"], "archive": False})
    return items


def describe(r):
    what = r["note"] or (f"HTTP {r['status']}" if r["status"] else "no answer")
    if r["status"] and r["note"] and r["status"] >= 400:
        what = f"HTTP {r['status']}"
    return f"**{r['id']}** `{r['field']}`: {what}: <{r['url']}>"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default=str(Path(__file__).resolve().parent.parent / "index.json"))
    ap.add_argument("--out", default="build/links")
    args = ap.parse_args()
    index = json.load(open(args.index, encoding="utf-8"))
    items = collect(index)
    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(check, items))
    broken = [r for r in results if r["verdict"] == "broken"]
    unsure = [r for r in results if r["verdict"] == "unsure"]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "links.json").write_text(json.dumps({"checked": len(results), "broken": broken, "unsure": unsure}, indent=2) + "\n")
    md = []
    if broken:
        md.append("These addresses answered with an error, or with a web page instead of an archive:\n")
        md += [f"- [ ] {describe(r)}" for r in broken]
    if unsure:
        md.append("\nCould not be checked (network trouble or rate limit, retried twice; not counted as broken):\n")
        md += [f"- {describe(r)}" for r in unsure]
    (out / "links.md").write_text("\n".join(md) + ("\n" if md else ""))
    print(f"checked {len(results)} addresses: {len(broken)} broken, {len(unsure)} unsure")
    for r in broken + unsure:
        print(f"  {r['verdict']}: {describe(r)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
