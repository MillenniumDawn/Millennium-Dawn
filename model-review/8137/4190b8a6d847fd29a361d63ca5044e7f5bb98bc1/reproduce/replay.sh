#!/usr/bin/env bash
set -euo pipefail
test "$(git rev-parse HEAD)" = 4190b8a6d847fd29a361d63ca5044e7f5bb98bc1
git diff --quiet HEAD
base=8b2e8f8d962482a728426ea80ad441e43470d78a
dir=$(cd "$(dirname "$0")" && pwd)
B=$(mktemp -d)
echo "Results in $B"
export PYTHONPATH="$PWD/tools/assets" OPENBLAS_NUM_THREADS=1 B R="$B" D="$B/independent" PYTHONDONTWRITEBYTECODE=1
mkdir -p "$B"/{original,evidence,tiles,independent}
cp "$dir"/{batch.py,views.py,verify.py,sheets.py,summary.py,raster.cpp} "$B/"
git archive "$base" gfx interface | tar -x -C "$B/original"
g++ -O3 -shared -fPIC "$B/raster.cpp" -o "$B/raster.so"
python "$B/batch.py"
python "$B/verify.py"
python "$B/summary.py"
python "$B/views.py"
python "$B/sheets.py"
python "$dir/../independent/compare.py"
python "$dir/../independent/bindings.py"
python "$dir/../independent/draw.py"
