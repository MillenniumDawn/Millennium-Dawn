# Five city models

The reviewed files save **52.98 KiB** and preserve every triangle. This directory compares [source 679febcc](https://github.com/MillenniumDawn/Millennium-Dawn/commit/679febcc9c1ba957596cd57cc4c029d57d885087) with [candidate dc2d3869](https://github.com/MillenniumDawn/Millennium-Dawn/commit/dc2d3869f6b7625a32543d9c1e15a9b06c0fdb8d). Native HOI4 acceptance is pending.

[Overview and crops](comparison.png) · [City block and Capitol](buildings.gif) · [Three skyscrapers](towers.gif) · [Metrics](metrics.json) · [Inventory](inventory.json)

| Model and eight paired views | Installed KiB | Reduction | Triangles | GPU vertices | Bound mip KiB |
|---|---:|---:|---:|---:|---:|
| [Western block, both copies and mapitems.gfx](western.png) | 78.634 → 41.306 | 47.47% | 400 | 690 | 16.148 |
| [Capitol roof texture](capitol.png) | 10.805 → 0.305 | 97.18% | 1,086 | 3,058 | 138.898 → 128.398 |
| [Skyscraper 1](skyscraper1.png) | 7.735 → 7.407 | 4.24% | 86 | 137 → 130 | 256.219 |
| [Skyscraper 2](skyscraper2.png) | 27.770 → 27.488 | 1.01% | 271 | 517 → 511 | 256.219 |
| [Skyscraper 3](skyscraper3.png) | 21.493 → 16.946 | 21.15% | 156 | 413 → 316 | 256.219 |
| Selected files including the retained Western mesh once | 146.437 → 93.452 | 36.18% | 1,999 | 4,815 → 4,705 | |

The six changed paths alone go from 111,721 to 57,465 bytes. All totals use actual lengths. Per-model mip payload excludes headers. Shared maps count once within each model. No native memory, download-size, load-time or FPS measurement was made.

## Reproduce

Use a clean Linux checkout at the pinned candidate with the base commit available, repository Python groups dev, runtime, analysis and mesh, a C++17 compiler, Bash, Git and DejaVu Sans. Allow at least 6 GiB of temporary space. Keep this directory outside the checkout. From the repo root, run the following commands, replacing the example evidence path.

```bash
bash /path/to/evidence/reproduce/replay.sh
python -m pytest tools/tests/assets tools/tests/validation/validate_mesh_textures_test.py
```

The replay extracts the base graphics and interface tree, rebuilds the proposals outside the checkout, resolves both versions, runs the model gates and creates the paired images. It uses the recorded row permutations in layout.json. The verifier checks those permutations, all final file bytes, the before and after bindings, coverage reports and simulation results. The local run passed all 881 selected tests and the staged hooks. The steps ran independently during preparation. The replay wrapper combines the commands.

## Read the exceptions

- [Sharing report](sharing.json). The scanner groups by basename, so it treats two explicit paths as ambiguous, attributes both sets of references to both paths, then counts the retained name as a remaining source and double-counts expected references. The two source binaries have identical SHA-256. The full-path check in verify.py requires exactly two consumers before and after. Only gfx/entities/mapitems.gfx line 152 changes, at a cost of 6 bytes including removal of two trailing tabs. Its scale stays 1 and cull distance stays 850. The separate procedural declaration at gfx/entities/buildings.gfx line 36 and the scale 1.8, damage states and locators in buildings.asset stay intact. The other four size flags come from the three towers and the roof. Exact path accounting reconciles all ten holds. External mods and native fallback behavior were unavailable.
- [Motion reports](checks/motion.json). All ten bindings use static meshes without assigned clips. Nine are complete on each side. The destroyed Capitol's inherited next state attack is unresolved in gfx/entities/landmarks.asset at line 494. Its coverage and assigned-pose checks return 1 on both versions. Both materials, including the roof override, resolve on both versions.
- The three exact-dedup controls return 1 because angular welds change normals and tangents. Standard checks clear all five meshes. Ordered positions, UV0, tangent signs, draws, metadata, bounds and collision data match byte for byte. No source row splits. The maximum changes are 0.009524° for normals and 0.009515° for tangents. Mixed signs or a projected interpolated normal, tangent or cross-product lower bound under 0.5 lock the entire triangle. A trial without the locks touched 5 suspect faces on tower 1 and 23 on tower 3. Those changes were rejected. Tower 3 retains two inherited duplicate faces, two non-manifold edges and four flipped edges.
- The first compact layout increased the main simulated cache reads from 910 to 926. The final layout reduces them to 886 with 48-byte rows, a cold 16-entry transformed-vertex LRU and 32 aligned 64-byte LRU lines. Across 840 simulations used for selection, 725 improve, 80 tie and 35 regress by one or two reads on tower 2. FIFO and LRU transformed-vertex misses never increase at 8, 16, 24, 32, 64, 128 or 256 entries. These are offline simulations.
- The [40-mesh and 50-texture shortlist](inventory.json) excludes recent overlapping work and unsupported categories. [Hidden-face screening](checks/interiors.txt) found zero cuts on 13 of 16 models and only 1, 10 and 16 triangles on the others. No cuts shipped. The Western normal map has opaque alpha throughout, but a format change would affect excluded road blocks and 12 earlier house variants without complete local bindings. The common landmark normal also has out-of-scope consumers. Big Ben's raw textures are outside its active declaration. The Capitol roof kept the five smallest BC1 levels unchanged. Every source block is identical, with RGBA (99, 146, 123, 255) at every level.

## Render interpretation

The diagnostic rasterizer reads each side independently. Its 400 paired orthographic projections use the six repository views, a 6° low view and a 40° oblique view. The 48, 128, 384 and 1,024 pixel frames test map-size proxies and close inspection with culling on and off. The 384 pixel pass also tests −1 mip bias. Each view uses trilinear DDS sampling, mapped normals from R and A, and two diffuse lighting directions. The GIFs add 24 paired angles per model. The PNGs and GIFs use matching display curves.

Across 23,006,722 foreground samples, coverage, winning face, draw, depth, UV and sampled diffuse, normal and specular channels match exactly. The maximum mapped-normal drift is 0.009518° and the largest lit-channel delta is 0.009854 on a 0–255 scale. Rounding changes 152 samples by one step in at least one light. The Capitol roof accounts for 1,686,166 samples. These projections omit the game shader, snow, live terrain, effects and native LOD selection. In fresh campaigns compare the towers and city blocks at map and maximum zoom, the roof through light and mip transitions and the Western building's normal and damaged states before approval.
