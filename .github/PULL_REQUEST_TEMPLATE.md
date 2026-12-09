## What does this change? (Que change cette PR ?)

<!-- A new community template, a fix to one, an index entry, a script? -->

## Checklist

- [ ] `python3 scripts/validate.py` passes.
- [ ] For a template under `community/<id>/`: it compiles with Tectonic, and `meta.json` has the name and description in English and French, the author, the licence, the main file and the tags.
- [ ] The licence is stated in `meta.json` and allows redistribution (`"redistributable": true`); I have the right to share these files.
- [ ] I did not edit `download.url`, `sha256` or `sizeBytes` by hand for a community template (CI fills them in after merge).
- [ ] For an entry that links to an official site: `officialPage` and `licence` are set, and I opened the link.
