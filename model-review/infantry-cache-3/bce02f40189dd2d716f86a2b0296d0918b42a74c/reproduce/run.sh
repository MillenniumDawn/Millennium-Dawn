#!/usr/bin/env bash
set -euo pipefail
test "$(git rev-parse HEAD)" = bce02f40189dd2d716f86a2b0296d0918b42a74c
git diff --exit-code HEAD -- gfx tools >/dev/null
R="$(realpath "$(dirname "$0")")"
export PYTHONPATH="$PWD/tools/assets:$PWD/tools:$PWD/tools/validation:$R"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
mkdir -p "$R/report" "$R/original"
git show b22254f5888fc6aa57075a6f359ffe91b5e3223e:model-review/infantry-interiors/e774772b0a7e41555cc6f874e2897b3a14d3d33a/inventory.csv > "$R/inventory.csv"
python - <<'PY'
from select3 import *
import subprocess
for r in rows:
 f=r['Main file']
 data=subprocess.check_output(['git','show','c165d23d0d66edb3781317aa9b00436aaf0a7c8e:'+f])
 assert hashlib.sha256(data).hexdigest()==r['Main SHA-256']
 (base/'original'/Path(f).name).write_bytes(data)
PY
for name in cache overlaps raster reviewer/count; do
 g++ -O3 -shared -fPIC "$R/$name.cpp" -o "$R/$name.so"
done
for stage in bind routes rebind build reviewer/checkall; do python "$R/$stage.py"; done
if [[ ${1:-full} == build ]];then exit 0;fi
for stage in check verify posecheck screen panels summary reviewer/views reviewer/strain;do python "$R/$stage.py";done
