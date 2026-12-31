# Infantry vertex reuse, batch 3

[Every path and decision](inventory.csv) · [All 64 paired comparisons](gallery.md) · [Cache sweeps and binary hashes](results.csv) · [Alternatives by draw](trials.csv) · [Bindings and missing animation IDs](routes.json) · [DDS digests and mip coverage](textures.json)

Main `c165d23d0d66edb3781317aa9b00436aaf0a7c8e` → draft `bce02f40189dd2d716f86a2b0296d0918b42a74c`. In the [#8138 inventory](https://github.com/MillenniumDawn/Millennium-Dawn/blob/b22254f5888fc6aa57075a6f359ffe91b5e3223e/model-review/infantry-interiors/e774772b0a7e41555cc6f874e2897b3a14d3d33a/inventory.csv), take “Packing or cache”, group by body signature including rig in appearance order, put singletons first stably, then take groups 151 through 201. All 59 source hashes matched. Two singleton groups remain unchanged.

## Counting each accepted body once

These are sums for one cold draw sequence per body, using the first file in each of 49 groups. Different outfits remain separate installed files. Actual visibility, batching and hardware cache behavior are unknown.

| Measure | Main | Draft | Reduction |
|---|---:|---:|---:|
| LRU16 misses | 1,066,370 | 734,316 | 31.14% |
| FIFO16 misses | 1,065,823 | 739,615 | 30.61% |
| Modeled fetch bytes | 58,500,352 | 55,280,448 | 5.50% |
| Packed vertices | 673,187 | 672,825 | 0.054% |
| Triangles | 830,969 | 830,969 | 0% |

All 57 changed files together occupy 68,131.77 → 68,103.33 KiB (66.535 → 66.507 MiB), saving 28.44 KiB or 0.042%. On disk they contain 717,045 → 716,682 packed rows. The 363 unreferenced rows across 11 files save 29,120 bytes at actual stored strides. All rendered triangles, draws, individual paint payloads and texture files remain intact. The 5,000-triangle goal remains exceeded on 34 paths including loose unit files. The staged budget hook flagged 31. It also reported 46 pre-existing missing back_mid_head event references across three entity files. The node sets and definitions did not change.

## Candidate selection

Each draw starts cold. The repo cache simulator checked FIFO and LRU at 8, 12, 16, 24, 32, 48, 64, 96, 128 and 256 entries. The fetch estimate uses meshopt_analyzeVertexFetch at the complete stored stride, 64-byte lines and a 128 KiB direct-mapped cache. These estimates do not measure frame time, actual GPU layout or memory traffic. Independent 32 and 64 KiB fetch runs also had no draw regressions. At 256 KiB, TUR_SOF2 gained 832 bytes of traffic (0.025%) and KUR_MDinfantry_2alt gained 704 (0.047%). The former saves 25,680 installed bytes. The latter improves LRU16 by over 8%.

The 15 choices per draw include source order, first and last use with source triangle order, meshoptimizer default and strip scores, and ten FIFO sizes. Triangle reorders use first-use vertex layout. We rejected increases in any primary series per draw. Among eligible candidates the score averages ratios to main with weight four on each 16-entry series, five on fetch, one otherwise. For alpha we require the source face sequence and reject fetch-only differences below 1% without packing savings. The two German panzergrenadiers have no unreferenced rows, and improvements below 0.15% in the best source-order trial. TUR_SOF2 keeps every face in order while packing by last use. DEN_SOF1 retains three identical pairs with distinct index incidence. No referenced records were welded.

For opaque draws we preserve relative order within sets of geometrically overlapping coplanar faces. The initial unrestricted order changed equal-depth ownership on geo_infantry_SF_ARM and BUL_MDinfantry_1. The final order passed all comparisons, including the affected top and high views. The overlap test uses projected triangle interiors and a 0.000001 plane tolerance in bind coordinates. It cannot prove the engine's depth precision or future poses.

## Preservation and visual checks

- [Proof by file](proof.csv) covers a bijection over referenced records, every oriented triangle with multiplicity and original first corner, and exact restoration of the source binary by replacing only index and row streams. This preserves contacts, seams, collision, locators, transforms, rig, bounds and all shader inputs. Each candidate passed the repo check command. The before and after local entity reports match after excluding the body hash and size. All 145 effective texture files in the changed set have complete mip chains. The material list includes all draws, including multi-UV uniforms and gear.
- [Screen results](screens.csv) cover 2,826 paired renders. Six repo views at 640 and 96 pixels with culling, and 320 pixels two-sided. Bind on all 57 paths. The 25 locally animated paths also use assigned standard or bullpup idle 15, attack 32 and support attack 0 and 36. All depth, source triangle and barycentric comparisons match. The gallery compares independently shaded pairs using diffuse, tangent-space normal and specular maps. All 512 paired images match pixel for pixel. The software preview uses opaque shading even where diffuse alpha varies. The alpha draw retains exact face order.
- [Hand crops](pose.csv) show zero lost or gained hits across 25 stride-one support-attack crops. The advisory separated-corner count reads 44 → 33 because tools/assets/mesh_pose.py uses the first row at each position. Restoring original referenced order gives 44 on both sides. Independent all-pair distances matched in 100 comparisons including the final sample of each assigned clip. Existing open cuffs and finger gaps remain visible. Independent GPT-6.3 Astra High review found no blocker.
- 32 changed paths lack local assigned clips. All paths have unavailable inherited routes, including training and movement. No substitute poses were used. Weapon attachments, native shaders, lighting, filtering, transitions, equipment grip, runtime selection and FPS still need a fresh HOI4 session.

## Reproduce

Use a clean checkout at the draft commit with the source commit and pinned inventory available locally. Fetch scratch/model-review-evidence for the inventory object if needed. Copy [reproduce](reproduce) outside the checkout, then run from the repo root with g++, DejaVu Sans and the repo dependency groups. This used Python 3.14, meshoptimizer 0.2.30a0, NumPy 2.5.5, SciPy 1.18.1 and Pillow 13.0.0. The rasterizer and shading derive from the [vehicle review](https://github.com/MillenniumDawn/Millennium-Dawn/tree/b22254f5888fc6aa57075a6f359ffe91b5e3223e/model-review/8137/4190b8a6d847fd29a361d63ca5044e7f5bb98bc1/reproduce).

```sh
uv run --group dev --group runtime --group analysis --group mesh bash /path/to/reproduce/run.sh
```

Use the optional argument `build` to stop after rebuilding all meshes outside the checkout and independently verifying the draft bytes and counters. The full run also checks the assets, traces bindings, generates images and per-file CSVs, and compares the poses. Results go under `reproduce/report`.
