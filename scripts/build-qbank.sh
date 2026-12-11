#!/bin/sh
# Rebuild the question bank (data/qbank.db) from every bank on this server, offline, then swap it in.
#   sources (all read-only): /mnt/files/docs/IB QUESTIONBANKS (4th/5th/6th editions), /opt/pestle/assets/jsonqb (Mortar & Pestle),
#   RevisionDojo's question files copied out of the running `rdojo` container (docker cp only reads),
#   Revision Village practice questions: a decrypted copy kept outside this repo in $WORK/sources/village
#   (made by the local, uncommitted $WORK/village/decrypt_all.py; pictures, if fetched, in $WORK/sources/village_img).
# Work files go to $WORK (default ~/qb-build, on disk; ~1.5 GB). The live app picks the new file up without a restart.
set -eu
REPO=$(cd "$(dirname "$0")/.." && pwd)
WORK=${WORK:-$HOME/qb-build}
mkdir -p "$WORK/data" "$WORK/sources/dojo"
if docker ps --format '{{.Names}}' | grep -qx rdojo; then
  rm -rf "${WORK:?}/sources/dojo/questionbank"
  docker cp rdojo:/usr/share/nginx/html/questionbank "$WORK/sources/dojo/questionbank"
  docker cp rdojo:/usr/share/nginx/html/questionbank-index.json "$WORK/sources/dojo/"
fi
if [ -f "$WORK/village/decrypt_all.py" ]; then python3 -I "$WORK/village/decrypt_all.py"; fi
mkdir -p "$WORK/sources/village" "$WORK/sources/village_img"
docker run --rm --network none --cpus 3 -m 3g \
  -v "$REPO:/src:ro" -v "/mnt/files/docs:/library:ro" -v /opt/pestle:/pestle:ro -v "$WORK/sources/dojo:/dojo:ro" -v "$WORK/sources/village:/village:ro" -v "$WORK/sources/village_img:/village_img:ro" -v "$WORK:/work" \
  -e IBGOD_DATA_DIR=/work/data -e IBGOD_LIBRARY_ROOT=/library -e PYTHONPATH=/src -e PYTHONDONTWRITEBYTECODE=1 -w /src \
  local/ibgod:latest python -m app.qbank_build --report --report-dir /work
cp "$WORK/data/qbank.db" "$REPO/data/qbank.db.tmp" && mv "$REPO/data/qbank.db.tmp" "$REPO/data/qbank.db"
echo "Installed $REPO/data/qbank.db (report: $WORK/report.md)"
