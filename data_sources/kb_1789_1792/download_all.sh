#!/usr/bin/env bash
# Downloads the Stockholm papers for 1789-1792 from KB, one folder per paper and year.
# Safe to re-run: pages already on disk are skipped.
cd "$(dirname "$0")/../.."
for spec in "Dagligt Allehanda:dagligt_allehanda" "Stockholmsposten:stockholmsposten" \
            "Inrikes tidningar:inrikes_tidningar" "Posttidningar:posttidningar"; do
  q="${spec%%:*}"; slug="${spec##*:}"
  for y in 1789 1790 1791 1792; do
    [ "$slug" = dagligt_allehanda ] && [ "$y" = 1792 ] && continue   # already in data_sources/da_1792
    out="data_sources/kb_1789_1792/$slug/$y/images"; mkdir -p "$out"
    echo "== $q $y -> $out ($(date +%H:%M))"
    python3 tools/fetch_kb_newspapers.py -q "$q" --from-year $y --to-year $y --max-issues 1000 \
      --delay 0.5 --output-dir "$out" 2>&1 | grep -E "^Done|rror|failed" 
    echo "   pages: $(ls "$out" | wc -l)"
  done
done
echo "ALL DONE $(date +%H:%M)"
