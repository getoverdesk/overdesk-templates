#!/usr/bin/env bash
# Compile one community template with Tectonic and render page 1 as a PNG.
#   scripts/compile_template.sh <id> [outdir]
# Env: TECTONIC (path to the binary, default: tectonic on PATH).
#      TEMPLATE_DIR and MAIN_FILE (both): compile that folder instead of community/<id>/template
#      (used by add_linked.py for a template that lives in someone else's repository).
# Writes <outdir>/<id>/{compile.log,result.txt,main.pdf,preview.png}; exit 0 when it compiled.
# Never builds in /tmp: the work folder lives under <outdir> (default: build/check).
set -u
id="${1:?usage: compile_template.sh <id> [outdir]}"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
out="$(realpath -m "${2:-$root/build/check}")/$id"
tectonic="${TECTONIC:-tectonic}"
src="$root/community/$id"

rm -rf "$out"; mkdir -p "$out/work"
if [ -n "${TEMPLATE_DIR:-}" ] && [ -n "${MAIN_FILE:-}" ]; then
  tdir="$TEMPLATE_DIR"; main="$MAIN_FILE"
elif [ ! -f "$src/meta.json" ]; then echo "no such template: $id" | tee "$out/compile.log"; echo failed > "$out/result.txt"; exit 2; fi
if [ -z "${tdir:-}" ]; then
  tdir="$src/template"
  main="$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["mainFile"])' "$src/meta.json")" || { echo "unreadable meta.json" >"$out/compile.log"; echo failed >"$out/result.txt"; exit 2; }
fi

mkdir -p "$out/work/_out"; cp -R "$tdir/." "$out/work/"
status=0
( cd "$out/work" && timeout 600 "$tectonic" -X compile --keep-logs --outdir "$out/work/_out" "$main" ) >"$out/compile.log" 2>&1 || status=$?

pdf="$out/work/_out/$(basename "${main%.tex}").pdf"
if [ "$status" -eq 0 ] && [ -f "$pdf" ]; then
  cp "$pdf" "$out/main.pdf"
  if pdftoppm -png -f 1 -l 1 -r 80 -singlefile "$out/main.pdf" "$out/preview" 2>>"$out/compile.log"; then :; else echo "pdftoppm failed" >>"$out/compile.log"; fi
  echo compiled >"$out/result.txt"
else
  echo failed >"$out/result.txt"
  status_code=$status
  status=1
  echo "---- $id: Tectonic failed (exit $status_code), last lines of the log ----"
  tail -n 40 "$out/compile.log"
  echo "---- end of log ----"
fi
rm -rf "$out/work"
echo "$id: $(cat "$out/result.txt")"
exit "$status"
