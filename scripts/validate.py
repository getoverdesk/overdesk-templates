#!/usr/bin/env python3
"""Validate index.json (and community/*/meta.json) against the schemas and the repo rules.

Usage: python3 scripts/validate.py [--index PATH]
Needs the `jsonschema` package (pip install jsonschema). Exit code 1 when something is wrong.

Rules beyond the JSON Schema:
  - ids are unique;
  - every address is https (no http:// anywhere in the file);
  - a mirror only when licence.redistributable is true;
  - a community entry has an author;
  - a kit has a year and a download; a skeleton has a skeleton id and no download;
  - community/<id>/ folders are well formed (meta.json valid, main file exists, id is a valid slug).
Warnings (not errors): a community folder with no entry yet (the publish workflow adds it).
"""
import argparse
import json
import re
import sys
from pathlib import Path

try:
    from jsonschema import Draft202012Validator
except ImportError:  # pragma: no cover
    sys.exit("jsonschema is missing: pip install jsonschema")

ROOT = Path(__file__).resolve().parent.parent
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def schema_errors(schema_path, doc, label):
    v = Draft202012Validator(load(schema_path))
    out = []
    for e in sorted(v.iter_errors(doc), key=lambda e: list(map(str, e.absolute_path))):
        where = "/".join(map(str, e.absolute_path)) or "(root)"
        out.append(f"{label}: {where}: {e.message[:200]}")
    return out


def walk_strings(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from walk_strings(v, f"{path}/{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk_strings(v, f"{path}/{i}")
    elif isinstance(node, str):
        yield path, node


def index_errors(index):
    errs = []
    errs += schema_errors(ROOT / "schema" / "index.schema.json", index, "index.json")
    for path, s in walk_strings(index):
        if re.match(r"^http://", s, re.I):
            errs.append(f"index.json: {path}: http:// is not allowed, use https://")
    seen = set()
    entries = index.get("entries", []) if isinstance(index, dict) else []
    for e in entries:
        if not isinstance(e, dict):
            continue
        eid = e.get("id", "?")
        if eid in seen:
            errs.append(f"{eid}: the id is used twice")
        seen.add(eid)
        dl = e.get("download") or {}
        lic = e.get("licence") or {}
        if dl.get("mirror") and lic.get("redistributable") is not True:
            errs.append(f"{eid}: a mirror needs licence.redistributable: true")
        if e.get("category") == "community" and not (e.get("author") or {}).get("name"):
            errs.append(f"{eid}: a community entry needs author.name")
        if e.get("kind") == "kit":
            if not isinstance(e.get("year"), int):
                errs.append(f"{eid}: a kit needs a year")
            if not e.get("download"):
                errs.append(f"{eid}: a kit needs download")
        if e.get("kind") == "skeleton" and e.get("download"):
            errs.append(f"{eid}: a skeleton has no download")
        if e.get("category") == "community" and dl and not dl.get("url"):
            errs.append(f"{eid}: a community entry needs download.url")
        if e.get("category") == "community" and dl and not dl.get("sha256"):
            errs.append(f"{eid}: a community entry needs download.sha256")
    return errs


def community_errors(index):
    errs, warns = [], []
    ids = {e.get("id") for e in index.get("entries", []) if isinstance(e, dict)}
    base = ROOT / "community"
    for d in sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []:
        label = f"community/{d.name}"
        if not ID_RE.match(d.name):
            errs.append(f"{label}: the folder name must match {ID_RE.pattern}")
        meta_path = d / "meta.json"
        if not meta_path.is_file():
            errs.append(f"{label}: meta.json is missing")
            continue
        try:
            meta = load(meta_path)
        except ValueError as ex:
            errs.append(f"{label}/meta.json: not valid JSON ({ex})")
            continue
        errs += schema_errors(ROOT / "schema" / "meta.schema.json", meta, f"{label}/meta.json")
        tdir = d / "template"
        if not tdir.is_dir():
            errs.append(f"{label}: template/ is missing")
        elif isinstance(meta, dict) and isinstance(meta.get("mainFile"), str):
            if not (tdir / meta["mainFile"]).is_file():
                errs.append(f"{label}: mainFile {meta['mainFile']} is not in template/")
        if tdir.is_dir():
            for p in tdir.rglob("*"):
                if p.is_symlink():
                    errs.append(f"{label}: symlinks are not allowed ({p.relative_to(d)})")
        if d.name not in ids:
            warns.append(f"{label}: no entry in index.json yet (the publish workflow adds it)")
    return errs, warns


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default=str(ROOT / "index.json"))
    args = ap.parse_args()
    try:
        index = load(args.index)
    except (OSError, ValueError) as ex:
        sys.exit(f"cannot read {args.index}: {ex}")
    errs = index_errors(index)
    c_errs, warns = community_errors(index if isinstance(index, dict) else {})
    errs += c_errs
    for w in warns:
        print(f"warning: {w}")
    if errs:
        for e in errs:
            print(f"error: {e}")
        print(f"\n{len(errs)} problem(s).")
        return 1
    n = len(index.get("entries", []))
    print(f"ok: {n} entries, {len(list((ROOT / 'community').glob('*/meta.json')))} community template(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
