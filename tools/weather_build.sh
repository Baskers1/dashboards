#!/usr/bin/env bash
# Build one weather page with scripts only, no AI:
#   tools/weather_build.sh <area> <dashboards-data clone> <folder of the page now served> <out folder>
# The same steps as the hourly Claude tasks: join the served page, refresh its data, build, split. Every step is one of
# the tested scripts in dashboards-data/src. Exit 0: built. Exit 4: the area's data is too old to build from (normal
# at night, when the iMac scrapers rest). Any other code is a real failure.
set -euo pipefail
area=$1; snap=$(cd "$2" && pwd); cur=$(cd "$3" && pwd); mkdir -p "$4"; out=$(cd "$4" && pwd)
case $area in plymouth) file=plymouth-ivybridge ;; *) file=$area ;; esac
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
cp -r "$snap/src/." "$work/"
if grep -q '/\* pd-loader \*/' "$cur/index.html"; then
  python3 -I "$work/tools/page_split_join.py" join "$cur/index.html" "$cur/data.json" "$work/current.html"
else
  cp "$cur/index.html" "$work/current.html"
fi
cd "$work/weather-template"
code=0
python3 refresh_data.py "$area" "$work/current.html" "$snap/data/$file.json" "$work/data.json" || code=$?
if [ "$code" -eq 2 ]; then exit 4; elif [ "$code" -ne 0 ]; then exit "$code"; fi
python3 build.py "$area" "$work/data.json" "$work/out"
[ "$(wc -c < "$work/out/index.html")" -gt 100000 ] || { echo "$area: page is under 100,000 bytes" >&2; exit 1; }
python3 -I "$work/tools/page_split_join.py" split --all-scripts "$work/out/index.html" "$out"
# the photos are not rebuilt: use the ones already served, so the browser check sees the whole page
[ -d "$cur/heroes" ] && cp -r "$cur/heroes" "$out/" || true
