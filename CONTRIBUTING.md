# Contributing

Thank you. You can write in English or in French. (Vous pouvez écrire en français ou en anglais.)

Two kinds of contribution: an entry that **links** to an official template, and a **community template** hosted here. If you are not sure, open the [Suggest a template](../../issues/new?template=suggest-template.yml) form and we will sort it out.

Run the checks before you open a pull request:

```sh
pip install jsonschema
python3 scripts/validate.py
python3 scripts/build_community.py --dry-run
```

## 1. Add an entry that links to an official template

Edit `index.json` and add an entry (see `schema/index.schema.json`):

- `id`: `[a-z0-9-]+`, unique (for example `neurips-2026`). The id is also the key under which the app stores the download.
- `category`: `journals`, `conferences`, `theses`, `talks` or `other`.
- `name`, `description`: English and French. `publisher`: who publishes it.
- `kind: "kit"`, with `year` (required for kits) and `download`: `url`, `format` (`zip` or `tar.gz`), `mainFile`, and `sha256` if you checked the archive.
- `licence`: `name`, `url`, and `redistributable: true` only if the licence clearly allows us to keep a copy.
- `officialPage`: always the page where the template is published. If you did not open the archive address and confirm it, set `download.url` to `null` (the app then opens the official page) rather than guess.
- `pageLimit`: only if you read it on a call for papers; give `pages`, `year` and `source`.

Only https addresses are accepted. Never add a template whose file you may not link to or whose terms forbid listing it.

## 2. Add a community template

Create `community/<id>/` (the id is lowercase letters, digits and `-`):

```
community/<id>/
  meta.json        # required, see schema/meta.schema.json
  template/        # required: the files of the project, main file at the top level or in a folder
  preview.png      # optional: page 1; CI also generates one
```

`meta.json`:

```json
{
  "name": { "fr": "…", "en": "…" },
  "description": { "fr": "…", "en": "…" },
  "author": { "name": "Your name", "url": "https://…" },
  "licence": { "name": "CC BY 4.0", "url": "https://…", "redistributable": true },
  "mainFile": "main.tex",
  "year": 2026,
  "tags": ["thesis"]
}
```

Rules for a community template:

- You wrote it, or its licence lets you and us redistribute it, and the licence is stated in `meta.json` (and in a licence file inside `template/` if the licence requires it). `redistributable` must be `true`.
- It compiles with **Tectonic** (XeTeX) from `template/` with no manual step, no shell escape, and no files outside the folder. Use only packages that Tectonic's bundle has.
- No binaries other than images and fonts you may redistribute; no symlinks; at most 20 MiB.
- Do not edit `index.json` for it. CI adds `download.url`, `sizeBytes` and `sha256` after the merge.

You can try the build locally:

```sh
TECTONIC=/path/to/tectonic scripts/compile_template.sh <id>   # writes build/check/<id>/ with the log and preview.png
```

## 3. Share a template from Overdesk

« Partager comme modèle » in the app publishes your template in your own public repository and opens the suggestion form for you. Tick the rights box and submit. After review a maintainer adds the label `approved` and a bot opens a pull request that links your repository, pinned to a commit. A later update of your repository reaches the gallery at the next monthly refresh, if it still compiles.

## What happens next

On the pull request, CI validates the index and compiles every touched community template with Tectonic, then comments the result with a log excerpt; the page-1 preview is in the run artifact. A maintainer reviews the licence and the rights, the bilingual text and the result. After the merge, a release asset is published and the index is updated by the bot. Do not rewrite the bot's commits.

## Fixing a link

Change `download.url` / `officialPage` and say where you found the new address. A weekly check (`links.yml`) opens the issue « Broken template links » when something stops answering.
