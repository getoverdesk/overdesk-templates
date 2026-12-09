# How the gallery works (maintainers)

Technical notes for maintainers: how templates are hosted, how CI updates `index.json`, and the review process. Contributors only need [CONTRIBUTING.md](../CONTRIBUTING.md).

## How the app uses it

Overdesk ships with a copy of the index, so the gallery works offline. About once a day it fetches
`https://raw.githubusercontent.com/getoverdesk/overdesk-templates/main/index.json`, validates it with the same rules as `scripts/validate.py`, and uses it if its `updated` date is newer. A broken or unreachable index is ignored. The index can only point to downloads and to skeletons the app already has; it never ships code. A kit is downloaded on demand, checked against its sha256, and opened as a normal project. If the download fails, the app falls back to `download.mirror` (when there is one) and then to the official page.

## Three ways a template is hosted

**1. Linked.** The entry points to the official archive (`download.url`) and to the official page (`officialPage`). Nothing is copied. This is the default for journal and conference kits: the owner stays the source of truth and the sha256 can be pinned once the file is checked. When the licence allows redistribution (`licence.redistributable: true`), a maintainer can add a **mirror**: an Overdesk copy used only when the official address fails. Run the `Mirror an official archive` workflow with the entry id; it publishes the archive as a release asset `mirror-<id>-<year>` and sets `download.mirror` with its sha256.

**2. Hosted here (community).** The files live in `community/<id>/template/`. When a change is merged, CI builds `<id>.zip` and publishes it as a **GitHub release asset**; the entry gets
`https://github.com/getoverdesk/overdesk-templates/releases/download/community-<id>-<shortsha>/<id>.zip` and its sha256.

**3. Community, linked to the author's repository.** The app's « Partager comme modèle » publishes a template in the person's own public GitHub repository, with an `overdesk-template.json` (a `meta.json`, validated by `schema/meta.schema.json`), and opens a pre-filled « Suggest a template » issue. When a maintainer reads it and adds the label `approved`, `linked.yml` runs `scripts/add_linked.py` on the issue's link: it reads the repository's default branch head, validates the metadata, downloads `https://codeload.github.com/<login>/<repo>/zip/<sha>` (pinned to that commit, 20 MiB cap), computes `sizeBytes` and `sha256`, compiles the template with Tectonic, renders `preview.png`, and opens a **pull request** on `index.json` (the preview is an artifact of the run; the result is commented on the issue). The id is the slug, or `<login>-<slug>` if taken. Because the zip is pinned to a commit, a later push by the author changes nothing in the gallery until a maintainer re-runs the script; a **monthly refresh** (`--refresh`) re-pins every linked entry to the current head, only when the new version still validates and compiles, in one pull request. Try it with `python3 scripts/add_linked.py <repo url> --dry-run`. The author's `redistributable: true` is their own statement; the reviewer checks it.

### Why release assets (and not a zip of a path)

GitHub has no « zip of a folder » address: `codeload.github.com/<owner>/<repo>/zip/<ref>` always returns the **whole repository**, so one template would drag every other one with it, and it changes whenever anything changes. Raw file URLs would need one request per file and a file list. A repository per template does not scale. A release asset is one small zip per template with a stable, immutable address (the tag contains the commit), a size, and a sha256 the app verifies. The zip is built deterministically (sorted names, fixed timestamps, stored without compression), so unchanged templates keep the same sha256 and no new release is made. Limit: the zip is at most 20 MiB. Release assets only download once the repository is public.

### How `index.json` is updated by CI

On a push to `main`, `publish.yml` builds the zips, creates the releases, then **commits `index.json` directly** as `github-actions[bot]` with `[skip ci]`. A pull request from the bot would need a human click for a change that no human decides (the content was already reviewed in the merged PR), would delay the gallery, and needs the repository setting « Allow GitHub Actions to create pull requests ». The risks are covered: the commit only touches `index.json`, `validate.py` runs before and after, and runs are serialized by a concurrency group. If you protect `main`, allow the Actions bot to bypass the rule for this one file. Mirrors are updated the same way.

**Why linked templates use a pull request instead.** `publish.yml` only republishes files that a maintainer already reviewed in a merged PR, so a direct commit adds no new content. `linked.yml` brings in content nobody on the team has seen (someone else's repository, at a commit chosen by the script), so a human must look at the diff, the licence and the preview before it reaches the gallery. Note: a PR opened with the default `GITHUB_TOKEN` does not start `check.yml`; the workflow has already validated and compiled the template itself, and the repository setting « Allow GitHub Actions to create and approve pull requests » must be on.

Use `python3 scripts/build_community.py --dry-run` to see what would be built and published, without writing anything.

## Review process

1. A suggestion (form or PR) comes in. CI validates the index, and compiles every touched community template with Tectonic; the result, a log excerpt and a page-1 preview are posted on the PR.
2. A maintainer checks the licence, the rights, the quality of the metadata in both languages, and that the template compiles and looks right.
3. After the merge, `publish.yml` publishes the zip and updates the index; the app picks it up within a day.
4. Every Monday, `links.yml` checks all addresses and keeps one issue, « Broken template links », with a checklist; it closes the issue when everything is fine.

