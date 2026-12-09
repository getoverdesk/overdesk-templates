#!/usr/bin/env python3
"""Add (or re-pin) a *linked* community template: one that lives in its author's own public GitHub repository.

Usage:
  add_linked.py https://github.com/<login>/<repo> [--out DIR] [--dry-run] [--skip-compile]
  add_linked.py --refresh [--out DIR] [--dry-run] [--skip-compile]

For a repository the script:
  1. reads the default branch head (GitHub API) and fetches overdesk-template.json at that commit;
  2. validates it with schema/meta.schema.json (the file is a community meta.json);
  3. downloads https://codeload.github.com/<login>/<repo>/zip/<sha> (at most 20 MiB), computes sizeBytes and sha256;
  4. extracts it (safely), compiles it with scripts/compile_template.sh and keeps preview.png;
  5. builds the index entry (category community, author, officialPage = the repository) and writes it into
     index.json, then validates the index. The zip is pinned to the commit, so an author's later push changes
     nothing until a maintainer runs this again (--refresh does it for every linked entry).

--refresh re-pins every linked entry (download.url on codeload.github.com) to the current head of its
repository, but only when the new version validates and still compiles; otherwise the entry is left as it was
and the reason is reported. Nothing is written with --dry-run.
Env: GITHUB_TOKEN (optional, raises the API rate limit), TECTONIC (path to the binary).
Writes OUT/result.json (and OUT/refresh.md with --refresh); exit 1 when an addition failed.
"""
import argparse
import datetime
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_community as bc  # noqa: E402
import validate as vd  # noqa: E402

ROOT = bc.ROOT
MAX_ZIP = bc.MAX_ZIP_BYTES
MAX_UNZIPPED = 100 * 1024 * 1024
MAX_FILES = 5000
UA = "overdesk-templates-add-linked/1 (+https://github.com/getoverdesk/overdesk-templates)"
REPO_RE = re.compile(r"^https://github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100}?)(?:\.git)?/?$")
CODELOAD_RE = re.compile(r"^https://codeload\.github\.com/([^/]+)/([^/]+)/zip/([0-9a-f]{40})$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


class Refused(Exception):
    pass


def http(url, limit, accept=None):
    headers = {"User-Agent": UA}
    if accept:
        headers["Accept"] = accept
    tok = os.environ.get("GITHUB_TOKEN")
    if tok and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {tok}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
            data = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        raise Refused(f"{url}: HTTP {e.code}")
    except Exception as e:
        raise Refused(f"{url}: {type(e).__name__}: {e}")
    if len(data) > limit:
        raise Refused(f"{url}: bigger than {limit // (1024 * 1024) or 1} MiB")
    return data


def parse_repo(url):
    m = REPO_RE.match(url.strip())
    if not m:
        raise Refused("not a GitHub repository address (expected https://github.com/<login>/<repo>)")
    return m.group(1), m.group(2)


def head_sha(login, repo):
    info = json.loads(http(f"https://api.github.com/repos/{login}/{repo}", 1 << 20, "application/vnd.github+json"))
    if info.get("private"):
        raise Refused("the repository is not public")
    branch = info["default_branch"]
    ref = json.loads(http(f"https://api.github.com/repos/{login}/{repo}/commits/{branch}", 4 << 20, "application/vnd.github+json"))
    return info.get("full_name", f"{login}/{repo}"), ref["sha"]


def fetch_meta(login, repo, sha):
    override = os.environ.get("ADD_LINKED_META_FILE")  # tests only: use this file instead of the repository's
    raw = Path(override).read_bytes() if override else http(f"https://raw.githubusercontent.com/{login}/{repo}/{sha}/overdesk-template.json", 64 * 1024)
    try:
        meta = json.loads(raw)
    except ValueError as e:
        raise Refused(f"overdesk-template.json is not valid JSON ({e})")
    errs = vd.schema_errors(ROOT / "schema" / "meta.schema.json", meta, "overdesk-template.json")
    if errs:
        raise Refused("overdesk-template.json does not match meta.schema.json:\n  " + "\n  ".join(errs))
    return meta


def safe_extract(data, dest):
    """Extract a codeload zip into dest, dropping its single wrapping folder. Refuses traversal, symlinks, bombs."""
    z = zipfile.ZipFile(io.BytesIO(data))
    infos = z.infolist()
    if len(infos) > MAX_FILES:
        raise Refused(f"more than {MAX_FILES} files")
    if sum(i.file_size for i in infos) > MAX_UNZIPPED:
        raise Refused("the unpacked size is over 100 MiB")
    dest.mkdir(parents=True, exist_ok=True)
    for i in infos:
        name = i.filename
        parts = name.split("/")[1:]  # drop <repo>-<sha>/
        if not parts or parts == [""] or i.is_dir():
            continue
        if ((i.external_attr >> 16) & 0o170000) == 0o120000:
            continue  # symlink: skipped, as the app does
        if any(p in ("", ".", "..") for p in parts) or "\\" in name or name.startswith("/"):
            raise Refused(f"unsafe path in the archive: {name}")
        if parts[0] == ".git" or parts[0] == ".github":
            continue
        target = dest.joinpath(*parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(z.read(i))


def compile_it(src, main, out_dir, cid):
    env = dict(os.environ, TEMPLATE_DIR=str(src.resolve()), MAIN_FILE=main)
    r = subprocess.run([str(ROOT / "scripts" / "compile_template.sh"), cid, str(out_dir)], env=env, capture_output=True, text=True)
    return r.returncode == 0, out_dir / cid


def slugify(repo):
    s = re.sub(r"[^a-z0-9]+", "-", repo.lower()).strip("-")
    s = re.sub(r"-overdesk-template$", "", s) or "template"
    return s[:64].strip("-") or "template"


def choose_id(index, login, repo, repo_url):
    taken = {e["id"]: e for e in index["entries"]}
    folders = {p.name for p in (ROOT / "community").glob("*") if p.is_dir()}
    slug = slugify(repo)
    for cid in (slug, f"{login.lower()}-{slug}"[:64].strip("-")):
        if not ID_RE.match(cid):
            continue
        e = taken.get(cid)
        if e is None and cid not in folders:
            return cid
        if e is not None and e.get("officialPage", "").rstrip("/").lower() == repo_url.rstrip("/").lower():
            return cid  # same repository: update in place
    raise Refused("no free id for this repository")


def existing_for_repo(index, repo_url):
    for e in index["entries"]:
        if e.get("category") == "community" and e.get("officialPage", "").rstrip("/").lower() == repo_url.rstrip("/").lower():
            return e["id"]
    return None


def build_entry(cid, meta, repo_url, login, repo, sha, data):
    entry = bc.make_entry(cid, meta)
    entry["officialPage"] = repo_url
    entry["download"] = {
        "url": f"https://codeload.github.com/{login}/{repo}/zip/{sha}",
        "format": "zip",
        "sizeBytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "mainFile": meta["mainFile"],
    }
    return entry


def process(index, repo_url, out, skip_compile, fixed_id=None):
    """Returns (entry, info). Raises Refused."""
    login, repo = parse_repo(repo_url)
    repo_url = f"https://github.com/{login}/{repo}"
    full, sha = head_sha(login, repo)
    login, repo = full.split("/", 1)
    repo_url = f"https://github.com/{login}/{repo}"
    meta = fetch_meta(login, repo, sha)
    data = http(f"https://codeload.github.com/{login}/{repo}/zip/{sha}", MAX_ZIP)
    try:
        cid = fixed_id or existing_for_repo(index, repo_url) or choose_id(index, login, repo, repo_url)
    except Refused:
        raise
    src = out / "src" / cid
    if src.exists():
        import shutil
        shutil.rmtree(src)
    try:
        safe_extract(data, src)
    except zipfile.BadZipFile:
        raise Refused("the download is not a zip archive")
    if not (src / meta["mainFile"]).is_file():
        raise Refused(f"mainFile {meta['mainFile']} is not in the repository")
    compiled = None
    if not skip_compile:
        compiled, cdir = compile_it(src, meta["mainFile"], out / "compile", cid)
        if not compiled:
            log = (cdir / "compile.log").read_text(errors="replace").splitlines()[-25:]
            raise Refused("it does not compile with Tectonic:\n  " + "\n  ".join(log))
    entry = build_entry(cid, meta, repo_url, login, repo, sha, data)
    return entry, {"id": cid, "repo": repo_url, "sha": sha, "compiled": compiled, "sizeBytes": len(data), "sha256": entry["download"]["sha256"]}


def write_index(path, index, today=None):
    index["updated"] = today or datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    Path(path).write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def check_index(index):
    errs = vd.index_errors(index)
    if errs:
        raise Refused("the index would be invalid:\n  " + "\n  ".join(errs))


def upsert(index, entry):
    for i, e in enumerate(index["entries"]):
        if e["id"] == entry["id"]:
            index["entries"][i] = entry
            return "updated"
    index["entries"].append(entry)
    return "added"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", nargs="?")
    ap.add_argument("--index", default=str(ROOT / "index.json"))
    ap.add_argument("--out", default=str(ROOT / "build" / "linked"))
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-compile", action="store_true")
    ap.add_argument("--today", default=None)
    args = ap.parse_args()
    if bool(args.repo) == args.refresh:
        ap.error("give a repository address, or --refresh")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    index = json.load(open(args.index, encoding="utf-8"))

    if args.refresh:
        lines, changed = [], 0
        for e in list(index["entries"]):
            m = CODELOAD_RE.match(((e.get("download") or {}).get("url")) or "")
            if e.get("category") != "community" or not m:
                continue
            old_sha = m.group(3)
            try:
                entry, info = process(index, e["officialPage"], out, args.skip_compile, fixed_id=e["id"])
                if info["sha"] == old_sha:
                    lines.append(f"- `{e['id']}`: already at the head ({old_sha[:7]})")
                    continue
                trial = json.loads(json.dumps(index))
                upsert(trial, entry)
                check_index(trial)
                upsert(index, entry)
                changed += 1
                lines.append(f"- `{e['id']}`: re-pinned {old_sha[:7]} to {info['sha'][:7]}, compiles: {info['compiled']}")
            except Refused as ex:
                lines.append(f"- `{e['id']}`: left as it was. {str(ex).splitlines()[0]}")
        (out / "refresh.md").write_text("\n".join(lines) + "\n")
        (out / "result.json").write_text(json.dumps({"mode": "refresh", "changed": changed}) + "\n")
        print("\n".join(lines) or "no linked entry")
        if changed and not args.dry_run:
            check_index(index)
            write_index(args.index, index, args.today)
        print(f"{changed} entr{'y' if changed == 1 else 'ies'} re-pinned" + (" (dry run, nothing written)" if args.dry_run else ""))
        return 0

    try:
        entry, info = process(index, args.repo, out, args.skip_compile)
        trial = json.loads(json.dumps(index))
        state = upsert(trial, entry)
        check_index(trial)
    except Refused as ex:
        (out / "result.json").write_text(json.dumps({"status": "failed", "message": str(ex)}, indent=2) + "\n")
        print(f"refused: {ex}")
        return 1
    if args.dry_run:
        print(json.dumps(entry, indent=2, ensure_ascii=False))
        print(f"\ndry run: would be {state}, nothing written")
    else:
        write_index(args.index, trial, args.today)
        print(f"{state}: {info['id']}")
    (out / "result.json").write_text(json.dumps(dict(info, status="ok", action=state, dryRun=args.dry_run, name=entry["name"]["en"]), indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
