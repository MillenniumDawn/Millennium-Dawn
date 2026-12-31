# Independent static city model review

The five reviewed changes pass the static visual checks. The first angular weld and the first vertex layout were rejected. Keep native verification open. The software previews cannot establish game rendering, visibility, animation transitions, memory residency or frame rate.

## Replay

Use an MD checkout containing the candidate and base commit `679febcc9c1ba957596cd57cc4c029d57d885087`. Run from the checkout root. Copy these review scripts into a writable directory outside the repository and set `review` to that directory. Use the repository's runtime and analysis dependencies with Pillow, NumPy and SciPy. Scripts use assertions, so keep Python optimization disabled.

```bash
export OPENBLAS_NUM_THREADS=1
sha256sum -c "$review/accepted.sha256"
python -B "$review/consumers.py"
python -B "$review/independent.py"
python -B "$review/rejected.py"
python -B "$review/holdout.py"
python -B "$review/projections.py"
python -B "$review/panels.py"
```

The first five Python commands default to the working tree and also accept a candidate Git revision. The projection and panel commands write PNGs beside the scripts. For optional detail crops, run `python -B "$review/crops.py" "$renders"` against the primary renderer's directory containing the 1024 px before and after pairs. These crops preserve the original pixel scale.

## Findings

- Western 4_02 has two separate consumers. The full paths in `gfx/entities/buildings.gfx:36` and `gfx/entities/mapitems.gfx:152` refer to identical source bytes. Both now point to the retained Western subfolder. The basename-only scan pools these references. The exact-path check confirms both assignments and preserves the two declarations, the procedural city's two damage locators, ambient cull distance, textures, materials and scales. There are 38 ambient placements, plus procedural use in `map/cities.txt:20`. External mods and the native loader were unavailable.
- The Capitol roof has the same opaque RGBA value (99, 146, 123, 255) at every texel of every source and candidate mip. The five retained BC1 levels match the original compressed blocks. Both Capitol variants bind the same two draws and maps. Nine of ten entity reports are complete. The destroyed Capitol targets an undefined `attack` state at `gfx/entities/landmarks.asset:494` in both trees. The consumer check requires that exact inherited issue and no others. No reviewed mesh is skinned or has assigned clips.
- The towers preserve every ordered position, UV, winding and tangent sign. No changed triangle has mixed signs. Every retained row comes from the source. Non-vertex metadata and bounding data match byte for byte. The welds change shading frames slightly, so strict exact-dedup is expected to fail. The 58 changed faces were checked on the full 64-division barycentric grid, including 124,410 samples across nine normal-map levels. Peak observed mapped-normal change was under 0.00953°. The rejected trial changed a sample on tower 3 face 127 by 2.447° near a tangent cancellation. The final candidate restores that entire triangle and the two tower 1 examples.
- The primary renderer's eight azimuth/elevation pairs and ten unscaled crops show no new gaps, clipped edges, texture loss, shading artifacts or lost rooftop details. The 10 crops match pixel for pixel. [Structures](structures.png) and [towers](towers.png) show a separate software projection at a common map-unit scale. The independent pass tested seven model/scale combinations from four directions, including below, at 24, 69 and 107 pixels per unit. These are diagnostic scales. It matched 511,870 visible samples, including 42,247 roof samples, with identical surface ownership, depths, second surfaces, coverage, UVs and sampled maps. One tower 2 pixel changed by one channel level. This pass uses the MD layer rasterizer, independent DDS decoding, nearest mip with a slight bias, bilinear texels and a different light. The Western RGB normal preview is a stress case.
- The cold LRU example uses 48-byte packed vertices, a 16-entry transform cache and 32 aligned 64-byte cache lines. The three tower draws total 910 to 886 simulated line fills and 1,211 to 1,201 simulated transform misses. The 280 configurations per tower used for layout tuning had 35 regressions, all on tower 2. The 490 additional configurations per tower had 8, 64 and 0 regressions respectively. Maximum increases were one fill on tower 1 and two on tower 2. See [the tuning sweep](independent.txt) and [the separate sweep](holdout.txt).

Verify a fresh game at map and maximum zoom, including motion, snow and lighting, both Capitol states, procedural city damage particles and ambient culling. Check missing resource and state diagnostics against the baseline.
