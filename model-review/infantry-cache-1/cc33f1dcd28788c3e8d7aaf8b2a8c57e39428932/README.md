# Infantry vertex reuse, batch 1

This comparison covers all 75 assigned body and rig groups, one file per group. Each image shows the source on the left and the candidate on the right. The [gallery](#paired-previews) contains all 75 bodies and 60 examples with an attachment.

- [Measurements and SHA-256 hashes](measurements.csv) count each draw once. Positive percentages mean less work or storage.
- [Cache and fetch sensitivity](sensitivity.csv) extends the per-draw comparison across more cache capacities and line sizes.
- [Alternative orders](alternatives.csv) lists the main trials. The selected row uses the final vertex layout. The last fetch column measures the same triangle sequence with original record numbers.
- [Paints](paints.csv) lists the 151 material combinations resolved across the 75 bodies. [Animations](animations.csv) identifies the available and missing assignments and the example attachment for each body.

## Reproduce the comparison

Compare `c165d23d0d66edb3781317aa9b00436aaf0a7c8e` against `cc33f1dcd28788c3e8d7aaf8b2a8c57e39428932`. Use the Python dependency groups dev, runtime, analysis and mesh. From the candidate checkout, repeat the following with each Main file in measurements.csv. Check the file hashes first.

~~~bash
path='gfx/models/units/infantry/MID/MID_MDinfantry_6.mesh'
base=c165d23d0d66edb3781317aa9b00436aaf0a7c8e
work=$(mktemp -d)
git show "$base:$path" > "$work/main.mesh"
python tools/assets/optimise_models.py check "$work/main.mesh" "$path" --cache-sweep 8,12,16,24,32 --skin-seams --json
python tools/assets/optimise_models.py pose gfx/models/units/infantry/modern_infantry_support_attack.anim 0 "$work/main.mesh" "$path" --view front --crop 704 324 761 397
~~~

The pose example applies to MID_MDinfantry_6. For other meshes use their own resolved clips and framing. The assignment comes from the [source inventory](https://github.com/MillenniumDawn/Millennium-Dawn/blob/b22254f5888fc6aa57075a6f359ffe91b5e3223e/model-review/infantry-interiors/e774772b0a7e41555cc6f874e2897b3a14d3d33a/inventory.csv). Filter to Packing or cache, group by Body signature including rig in first appearance order and take the first 75 singletons.

## Ordering and safety

All 75 bodies have one PdxMeshAdvanced draw each. Resolve each consumer with mesh_bindings, including clones and meshsettings. Inspect every stored diffuse mip for every effective paint. If a mip contains alpha below 255, pin triangles whose UV rectangle includes such a texel. Use floor of minimum and maximum UV times the actual image size, expand by four texels on each side, include both vertical conventions and pin every rectangle extending outside the image. Keep all 108,558 pinned triangles in their exact slots. Never move a triangle across a pinned slot. NRY_SOF2 keeps its entire triangle sequence.

Use meshoptimizer 0.2.30a0. Compare unchanged order, optimize_vertex_cache (adaptive), strip and FIFO sizes 8, 12, 16, 24 and 32 within each unpinned run of 24 triangles or more. The winning triangle order is adaptive on 74 files. Compact 80-byte records within the draw by first use on the 62 fully opaque files. For the 13 alpha-sensitive files sort referenced source indices stably by floor((first + last) / 512), where first and last are the zero-based corner offsets in the final index stream. This groups midpoints into 256-corner intervals. Within each interval retain source index order. This avoids the small-cache fetch regressions seen when sorting solely by exact midpoint. The trial labels stable, mid and bucket refer to original index order, exact midpoint and bucketed midpoint. Original-bucket256 changes vertex numbering only.

Remove the 1,003 unused records in 12 bodies. Retain both redundant referenced records on US_SOF to keep distinct vertex incidence. Relabel all indices and carry the original position, normal, tangent with handedness, UV, four joint indices and four weights bit for bit. Undo the mapping and compare the multiset of ordered triples of original indices per draw and per movable run, including multiplicity. Compare all non-array bytes, rig, sockets, bounds, collision and extrema. This preserves joint influences, seams, body contacts and geometry under any identical skinning transform. The repository cache report counts removed unused records as a layout change. All 75 retain the same oriented corners. Its UV occupancy estimate uses order-dependent random surface sampling. Raw UVs match exactly.

## Measurement limits

Count misses cold per draw. LRU refreshes on hit, FIFO only on insertion. For fetch bytes use meshopt_analyzeVertexFetch with an 80-byte interleaved record. The equivalent direct-mapped model starts empty. For each index i, visit every cache line covering bytes 80i through 80i + 79 in order. Charge one line on a miss and replace the line at its line number modulo slot count. The primary model uses 64-byte lines and 128 KiB. The independent sweep uses 32, 64 and 128-byte lines with 16, 32, 64, 128 and 256 KiB. None of the tested configurations regressed on any file. Actual hardware, batching, streaming and FPS remain unmeasured. Installed bytes cover only the 75 files. Embedded texture bytes are per mesh and may count shared maps more than once.

## Paired previews

Software previews use mesh_pose.surface and the six mesh_pack cameras with source framing, back-face culling, a depth buffer, diffuse nearest sampling, interpolated vertex lighting and alpha cutoff 128. Check alpha-bearing looks again as opaque. Use 512 px for full views, 96 px with stored mip 3 where available for map views, and 420 px for hand crops from both sides. Primary paints use bind and assigned idle 15, attack 32 and support attack 0 and 36 when available. Additional paints use support attack 36 or bind. Compare color, coverage and depth before resizing and JPEG encoding. All 5,607 body pairs matched. For the 60 locally animated bodies also compare posed positions, normals and UVs at the start, midpoint, end and the designated interior sample of each assigned clip.

The 480 equipment pairs place one resolved unchanged weapon on Right_Hand_node at support attack 36. Compare both grips and the six views. These static previews cannot verify native weapon visibility, animation, shading, filtering, motion or fallback selection. Fifteen bodies have only bind poses locally. All 75 have unresolved or inherited animation assignments. No substitute animations were used. Existing seams, overlap and triangle-budget exceptions remain.

| Group | Main and candidate | Equipment |
| --- | --- | --- |
| 1 | [ISI_MDinfantry_3](01.jpg) | [Grip](01-grip.jpg) |
| 2 | [MID_MDinfantry_6](02.jpg) | [Grip](02-grip.jpg) |
| 3 | [Generic_MDinfantry1](03.jpg) | [Grip](03-grip.jpg) |
| 4 | [BRA_MDinfantry_1](04.jpg) | [Grip](04-grip.jpg) |
| 5 | [ISI_MDinfantry_2](05.jpg) | [Grip](05-grip.jpg) |
| 6 | [ISI_MDinfantry_1](06.jpg) | [Grip](06-grip.jpg) |
| 7 | [ROM_MDinfantry_1](07.jpg) | [Grip](07-grip.jpg) |
| 8 | [KUR_MDinfantry_1](08.jpg) | [Grip](08-grip.jpg) |
| 9 | [LAT_MDinfantry_1](09.jpg) | [Grip](09-grip.jpg) |
| 10 | [MID_MDinfantry_1](10.jpg) | [Grip](10-grip.jpg) |
| 11 | [NRY_SOF2](11.jpg) | Bind only |
| 12 | [FRA_MDinfantry_1](12.jpg) | [Grip](12-grip.jpg) |
| 13 | [POL_MDinfantry_1](13.jpg) | [Grip](13-grip.jpg) |
| 14 | [MID_MDinfantry_4](14.jpg) | [Grip](14-grip.jpg) |
| 15 | [IRQ_DEM_MDinfantry_1](15.jpg) | [Grip](15-grip.jpg) |
| 16 | [VIE_MDinfantry_1](16.jpg) | [Grip](16-grip.jpg) |
| 17 | [GER_MDinfantry_1](17.jpg) | [Grip](17-grip.jpg) |
| 18 | [USA_MDinfantry_1](18.jpg) | [Grip](18-grip.jpg) |
| 19 | [LAT_MDinfantry_3](19.jpg) | [Grip](19-grip.jpg) |
| 20 | [SPR_MDinfantry_1](20.jpg) | [Grip](20-grip.jpg) |
| 21 | [ARM_MDinfantry_1](21.jpg) | [Grip](21-grip.jpg) |
| 22 | [ASA_MDinfantry_3](22.jpg) | [Grip](22-grip.jpg) |
| 23 | [US_SOF](23.jpg) | Bind only |
| 24 | [RAJ_MDinfantry_3](24.jpg) | [Grip](24-grip.jpg) |
| 25 | [TUN_MDinfantry_3](25.jpg) | Bind only |
| 26 | [ARM_MDinfantry_3](26.jpg) | [Grip](26-grip.jpg) |
| 27 | [EGY_MDinfantry_2](27.jpg) | [Grip](27-grip.jpg) |
| 28 | [EEU_SOF1](28.jpg) | [Grip](28-grip.jpg) |
| 29 | [ROM_MDinfantry_2](29.jpg) | [Grip](29-grip.jpg) |
| 30 | [CAN_MDinfantry_1](30.jpg) | [Grip](30-grip.jpg) |
| 31 | [EEU_MDinfantry_1](31.jpg) | [Grip](31-grip.jpg) |
| 32 | [SAM_MDinfantry_1](32.jpg) | [Grip](32-grip.jpg) |
| 33 | [USA_MDinfantry_4](33.jpg) | Bind only |
| 34 | [TUR_MDinfantry_2](34.jpg) | [Grip](34-grip.jpg) |
| 35 | [NKO_MDinfantry_2](35.jpg) | [Grip](35-grip.jpg) |
| 36 | [EEU_MDinfantry_2](36.jpg) | [Grip](36-grip.jpg) |
| 37 | [EUU_MDinfantry_3](37.jpg) | Bind only |
| 38 | [IRQ_MDinfantry_3](38.jpg) | [Grip](38-grip.jpg) |
| 39 | [PAK_MDinfantry_1](39.jpg) | [Grip](39-grip.jpg) |
| 40 | [AFR_MDinfantry_1](40.jpg) | [Grip](40-grip.jpg) |
| 41 | [CHE_MDinfantry](41.jpg) | [Grip](41-grip.jpg) |
| 42 | [GEO_MDinfantry_1](42.jpg) | [Grip](42-grip.jpg) |
| 43 | [CHI_MDinfantry_1](43.jpg) | [Grip](43-grip.jpg) |
| 44 | [GER_SOF](44.jpg) | [Grip](44-grip.jpg) |
| 45 | [AST_MDinfantry_1](45.jpg) | Bind only |
| 46 | [USA_MDinfantry_1winter](46.jpg) | [Grip](46-grip.jpg) |
| 47 | [UKR_MDseparatist_1](47.jpg) | [Grip](47-grip.jpg) |
| 48 | [FIN_MDinfantry_1](48.jpg) | [Grip](48-grip.jpg) |
| 49 | [KOR_MDinfantry_1](49.jpg) | [Grip](49-grip.jpg) |
| 50 | [TAI_MDinfantry_1](50.jpg) | [Grip](50-grip.jpg) |
| 51 | [AFG_MDinfantry_2](51.jpg) | [Grip](51-grip.jpg) |
| 52 | [MID_MDinfantry_2](52.jpg) | [Grip](52-grip.jpg) |
| 53 | [DEN_MDinfantry_2](53.jpg) | [Grip](53-grip.jpg) |
| 54 | [NRY_MDinfantry_2](54.jpg) | [Grip](54-grip.jpg) |
| 55 | [BRA_MDinfantry_2](55.jpg) | [Grip](55-grip.jpg) |
| 56 | [UKR_MDinfantry_1](56.jpg) | [Grip](56-grip.jpg) |
| 57 | [AFR_insurgentinf](57.jpg) | Bind only |
| 58 | [FIN_MDinfantry_1_winter](58.jpg) | [Grip](58-grip.jpg) |
| 59 | [FIN_MDinfantry_4](59.jpg) | [Grip](59-grip.jpg) |
| 60 | [FIN_MDinfantry_4_winter](60.jpg) | [Grip](60-grip.jpg) |
| 61 | [NRY_MDinfantry_3](61.jpg) | Bind only |
| 62 | [NRY_MDinfantry_3_winter](62.jpg) | Bind only |
| 63 | [KUR_MDinfantry_3](63.jpg) | Bind only |
| 64 | [EEU_specialforce2](64.jpg) | Bind only |
| 65 | [TUR_MDinfantry_1](65.jpg) | [Grip](65-grip.jpg) |
| 66 | [ASA_MDinfantry_5](66.jpg) | Bind only |
| 67 | [NKO_MDinfantry_1](67.jpg) | [Grip](67-grip.jpg) |
| 68 | [DEN_MDinfantry_4](68.jpg) | Bind only |
| 69 | [IRQ_MDinfantry_1](69.jpg) | [Grip](69-grip.jpg) |
| 70 | [AFG_MDinfantry_4](70.jpg) | Bind only |
| 71 | [EGY_MDinfantry_1](71.jpg) | [Grip](71-grip.jpg) |
| 72 | [PAK_MDinfantry_3](72.jpg) | Bind only |
| 73 | [SAM_MDinfantry_3](73.jpg) | [Grip](73-grip.jpg) |
| 74 | [ITA_MDinfantry1](74.jpg) | [Grip](74-grip.jpg) |
| 75 | [SYR_MDinfantry_2](75.jpg) | [Grip](75-grip.jpg) |
