#!/usr/bin/env bash
# Start at the repository root on the reviewed head with the four dependency groups installed.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=$(mktemp -d)
echo "Evidence will be written under $out"
base=679febcc9c1ba957596cd57cc4c029d57d885087
head=dc2d3869f6b7625a32543d9c1e15a9b06c0fdb8d
test "$(git rev-parse HEAD)" = "$head"
git diff --quiet "$head" -- gfx interface
export OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
cp "$here"/*.py "$here"/*.cpp "$here"/layout.json "$out/"
python "$out/build.py" "$out/rebuilt"
python "$out/inventory.py" > "$out/inventory.json"
mkdir "$out/source"
git archive "$base" gfx interface | tar -x -C "$out/source"
python tools/assets/optimise_models.py sharing --root "$out/source" --after . \
  --pair gfx/models/buildings/western_buildings_4_02.mesh gfx/models/buildings/Western/western_buildings_4_02.mesh > "$out/sharing.json" || test "$?" = 1
cmp "$here/../sharing.json" "$out/sharing.json"
python "$out/bind.py" "$out/before" base
python "$out/bind.py" "$out/after"
python "$out/gates.py" "$out"
g++ -std=c++17 -O3 -shared -fPIC "$out/sample.cpp" -o "$out/sample.so"
python "$out/render.py" "$out"
python "$out/sheets.py" "$out"
python "$out/verify.py" "$out" > "$out/metrics.json"
echo "Compare $out/metrics.json with $here/../metrics.json. Raster and floating point results can vary slightly across systems."
