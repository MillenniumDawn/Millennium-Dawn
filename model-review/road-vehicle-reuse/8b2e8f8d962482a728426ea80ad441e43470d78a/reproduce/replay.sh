#!/usr/bin/env bash
set -euo pipefail
base=c165d23d0d66edb3781317aa9b00436aaf0a7c8e
head=8b2e8f8d962482a728426ea80ad441e43470d78a
test "$(git rev-parse HEAD)" = "$head"
export R=$(mktemp -d)
export D="$R/independent" PYTHONPATH="$PWD/tools/assets" OPENBLAS_NUM_THREADS=1
echo "Reports in $R"
mkdir -p "$R/before" "$R/after" "$R/evidence" "$D"
cp "$(dirname "$0")"/{check.py,view.py,extended.py,raster.cpp,proof.py} "$R/"
g++ -shared -fPIC -O3 "$R/raster.cpp" -o "$R/raster.so"
for path in gfx/models/units/vehicles/{geo_land_cruiser70,SOV/ural,CHI/sx2190}.mesh; do
 git show "$base:$path" > "$R/before/${path##*/}"
 git show "$head:$path" > "$R/after/${path##*/}"
 cmp "$R/after/${path##*/}" "$path"
done
entities=(landcruiser70_entity SOV_ural_entity SOV_ural_entity_desert CHI_truck_SX2190_mesh_entity)
tool=tools/assets/optimise_models.py
for e in "${entities[@]}"; do
 case "$e" in
  land*) b=geo_land_cruiser70.mesh;;
  SOV*) b=ural.mesh;;
  CHI*) b=sx2190.mesh;;
 esac
 python "$tool" bindings "$e" --tree "$base" --json --require-complete > "$R/before/$e.json"
 python "$tool" bindings "$e" --tree "$head" --json --require-complete > "$R/after/$e.json"
 python "$tool" check "$R/before/$b" "$R/after/$b" --json --cache-sweep 8,16,32,64,128,256 --preserve-charts --components --contacts --skin-seams --texture-diff --bindings "$R/before/$e.json" "$R/after/$e.json" > "$R/valid-$e.json"
done
python "$R/extended.py"
python "$R/check.py"
python "$R/proof.py" "${entities[@]}"
python "$R/view.py"
