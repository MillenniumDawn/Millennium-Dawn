# Infantry body comparisons for [draft #8073](https://github.com/MillenniumDawn/Millennium-Dawn/pull/8073)

The 18 bodies save 410.06 KiB across all changed asset files. All 417,448 triangles and all 343,734 referenced vertices remain. [Main at 0e8f613b](https://github.com/MillenniumDawn/Millennium-Dawn/commit/0e8f613b913d7cfdf24507ae7bebddccc0ff5b3c) and [draft at 00fba051](https://github.com/MillenniumDawn/Millennium-Dawn/commit/00fba05137dfed4f79602a3c7fcc629825296d35) are the two inputs. The original and shipping meshes are identical for this comparison, as are the proposed and submitted versions.

[Desert comparison](desert.gif) · [Idle comparison](idle.gif) · Cuffs [1–6](wrists-1.png), [7–12](wrists-2.png), [13–18](wrists-3.png)

## How to read the results

Storage counts each of the 29 changed asset files once. It excludes the changelog. For the material-only models, the table allocates each family's two duplicate maps and affected .gfx file, if any, evenly among the bodies that share them. Each of those 11 meshes grows by 8 B for the longer names. Their combined saving comes from removing eight duplicate files, after accounting for those names and 22 override strings. Per-body shares are estimates. The complete family has to change to realize its saving. The six layout-only meshes have no disk savings.

Mips are the unchanged texture payload per appearance, including diffuse, normal and specular maps. Fetch is one simulated cold draw per body with 80-byte records, 64-byte lines, a 4 KiB direct-mapped cache and zero offset. Each draw begins with an empty cache. Meshoptimizer's separate 80-byte estimate drops 18 KiB (0.065%). No tested fetch configuration regressed. Native frame time is unknown.

| Model | Storage KiB, main → draft | Saved KiB (%) | Triangles | Packed vertices | Mips KiB | Fetch KiB saved (%) | Entities |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Indian infantry I](RAJ_MDinfantry_1.png) | 1,430.77 → 1,382.65 | 48.12 (3.36%) | 16,501 | 15,063 | 778.72 | 0.00 (0.000%) | 27 |
| [Indian infantry III](RAJ_MDinfantry_3.png) | 1,925.50 → 1,877.38 | 48.12 (2.50%) | 24,732 | 20,161 | 1,120.05 | 0.00 (0.000%) | 33 |
| [Chechen infantry](CHE_MDinfantry.png) | 1,788.81 → 1,692.54 | 96.27 (5.38%) | 21,415 | 16,497 | 778.72 | 0.00 (0.000%) | 20 |
| [Greek infantry II](GRE_MDinfantry_2-2.png) | 1,559.81 → 1,559.81 | 0.00 (0.00%) | 21,068 | 16,744 | 778.72 | 12.06 (0.480%) | 12 |
| [Finnish infantry III](FIN_MDinfantry_3.png) | 1,869.03 → 1,869.03 | 0.00 (0.00%) | 24,728 | 20,153 | 1,120.05 | 20.06 (1.041%) | 6 |
| [Swedish infantry III, winter](SWE_MDinfantry_3_winter.png) | 2,950.12 → 2,950.12 | 0.00 (0.00%) | 36,487 | 32,227 | 1,461.39 | 66.69 (1.811%) | 5 |
| [Swedish infantry IV, winter](SWE_MDinfantry_4_winter.png) | 3,279.79 → 3,279.79 | 0.00 (0.00%) | 40,885 | 35,787 | 1,461.39 | 26.94 (0.711%) | 5 |
| [French special forces](FRA_SOF.png) | 2,438.87 → 2,438.87 | 0.00 (0.00%) | 29,615 | 26,714 | 778.72 | 55.44 (1.600%) | 8 |
| [Korean infantry I](KOR_MDinfantry_1.png) | 2,167.66 → 2,167.66 | 0.00 (0.00%) | 30,324 | 23,136 | 778.72 | 14.56 (0.429%) | 16 |
| [Russian special forces II](SOV_specialforce2-2.png) | 2,843.51 → 2,818.43 | 25.08 (0.88%) | 34,477 | 31,164 → 30,843 | 1,461.39 | 2.69 (0.098%) | 3 |
| [Syrian infantry I](SYR_MDinfantry_1.png) | 1,058.41 → 1,026.33 | 32.09 (3.03%) | 9,203 | 11,695 | 778.72 | 0.00 (0.000%) | 10 |
| [Syrian infantry II](SYR_MDinfantry_2.png) | 1,180.22 → 1,148.13 | 32.09 (2.72%) | 11,070 | 12,974 | 778.72 | 0.00 (0.000%) | 12 |
| [Syrian airborne I](SYR_MDparatrooper_1.png) | 1,018.40 → 986.31 | 32.09 (3.15%) | 8,708 | 11,257 | 778.72 | 0.00 (0.000%) | 12 |
| [ISI infantry I](ISI_MDinfantry_1.png) | 1,966.77 → 1,947.53 | 19.24 (0.98%) | 33,439 | 19,785 | 778.72 | 0.00 (0.000%) | 61 |
| [ISI infantry II](ISI_MDinfantry_2.png) | 939.67 → 920.43 | 19.24 (2.05%) | 13,120 | 9,686 | 778.72 | 0.00 (0.000%) | 62 |
| [ISI infantry III](ISI_MDinfantry_3.png) | 1,111.03 → 1,091.79 | 19.24 (1.73%) | 15,509 | 11,521 | 778.72 | 0.00 (0.000%) | 111 |
| [TAL infantry I](TAL_MDinfantry_1.png) | 924.06 → 904.81 | 19.24 (2.08%) | 12,554 | 9,571 | 778.72 | 0.00 (0.000%) | 6 |
| [TAL militia I](TAL_MDmilitia_1.png) | 1,979.74 → 1,960.50 | 19.24 (0.97%) | 33,613 | 19,925 | 778.72 | 0.00 (0.000%) | 3 |
| **Total** | **32,432.16 → 32,022.10** | **410.06 (1.26%)** | **417,448** | **344,060 → 343,739** | Shared | **198.44 (0.530%)** | **412** |

## What the checks cover

The ordered position, normal, tangent, UV, joint index and skin weight bytes agree at all 1,252,344 corners. There are no topology, triangle-order, collision, bounds, skeleton or socket edits. Russian special forces II drops 321 unused rows. The five unused rows on Korean infantry I remain. All 18 remain over the 5,000-triangle target.

The model checker passes all seven vertex changes. It reports the two intentional material name differences on each of the 11 map-sharing meshes. Both revisions were independently resolved for 412 entities and 505 body assignments. The 30 diffuse appearances and all their normal and specular slots match byte for byte. All 489 stored levels across 48 source paths map to unchanged bytes on 42 destination paths. This comparison includes all mip levels and alpha. No old filename references remain in the game tree.

Each body has 374 locally assigned animation frames across idle, standing attack and kneeling support. All 6,732 body frames matched at every indexed position and preview normal. The same 28 coincident positions per body have conflicting influences on both versions. The supplementary cuff sheets use the frame with the largest separation among those positions within the assigned support clip. Open sleeve interiors, angular fingers and some occluded views are present on both sides. Compare a second angle where clothing hides the wrist.

The 33 sheets cover distinct material and clip combinations, including five bind-only groups. Main is above the draft in matching rows and on the left in small pairs and GIFs. The software preview uses bilinear diffuse sampling, interpolated normals, directional light and back-face culling. 1,404 paired views and crops matched, plus 36 additional hand pairs. All 198 Blender Workbench bind-pose image pairs matched in RGBA at 320 px. The two GIFs have 94 paired frames. The GIFs sample the actual assigned clips at intervals for inspection, without native timing.

The assigned-pose command reports incomplete coverage with the completeness flag. It pairs 102 unique front-view samples. For Russian special forces II only the alternate material has local clips, so the command renders six variant samples without the candidate. A separate paired check of those exact assignments at their first and last samples completes all 108 comparisons. No opaque hits were lost or gained. External clips are unavailable, including movement, retreat, death and training. Some primary or alternate bindings also lack local idle or attack motion. No substitute clips were used. Body-only previews omit external attachments and game shader behavior. Native model selection, terrain switching, transitions, clipping with attachments, lighting and performance still require a fresh campaign.

## Every comparison

- RAJ_MDinfantry_1   [RAJ_MDinfantry_1_diffuse](RAJ_MDinfantry_1.png) · [RAJ_MDinfantry_2_diffuse](RAJ_MDinfantry_1-2.png) · [RAJ_MDinfantry_2_diffuse_desert](RAJ_MDinfantry_1-3.png)
- RAJ_MDinfantry_3   [RAJ_MDinfantry_3_diffuse](RAJ_MDinfantry_3.png) · [RAJ_MDinfantry_3_diffuse_desert](RAJ_MDinfantry_3-2.png) · [RAJ_MDinfantry_3_diffuse (bind only)](RAJ_MDinfantry_3-3.png) · [RAJ_MDinfantry_3_diffuse_desert (bind only)](RAJ_MDinfantry_3-4.png) · [RAJ_MDinfantry_4_diffuse (bind only)](RAJ_MDinfantry_3-5.png)
- CHE_MDinfantry   [CHE_infantry_diffuse](CHE_MDinfantry.png) · [CHE_infantry_diffuse_alt1](CHE_MDinfantry-2.png)
- GRE_MDinfantry_2   [GRE_MDinfantry_2_diffuse (bind only)](GRE_MDinfantry_2.png) · [GRE_MDinfantry_2_diffuse](GRE_MDinfantry_2-2.png)
- FIN_MDinfantry_3   [FIN_MDinfantry_3_diffuse](FIN_MDinfantry_3.png)
- SWE_MDinfantry_3_winter   [SWE_MDinfantry_3_diffuse_winter](SWE_MDinfantry_3_winter.png) · [SWE_MDinfantry_3_diffuse_winter_alt1](SWE_MDinfantry_3_winter-2.png)
- SWE_MDinfantry_4_winter   [SWE_MDinfantry_4_diffuse_winter](SWE_MDinfantry_4_winter.png) · [SWE_MDinfantry_4_diffuse_winter_alt1](SWE_MDinfantry_4_winter-2.png)
- FRA_SOF   [FRA_SOF_diffuse](FRA_SOF.png) · [FRA_SOF_diffuse_desert](FRA_SOF-2.png)
- KOR_MDinfantry_1   [KOR_MDinfantry_1_diffuse](KOR_MDinfantry_1.png)
- SOV_specialforce2   [SOV_SOF2_diffuse (bind only)](SOV_specialforce2.png) · [SOV_SOF2_diffuse_alt1](SOV_specialforce2-2.png)
- SYR_MDinfantry_1   [SYR_MDinfantry_1_diffuse](SYR_MDinfantry_1.png)
- SYR_MDinfantry_2   [SYR_MDinfantry_2_diffuse](SYR_MDinfantry_2.png)
- SYR_MDparatrooper_1   [SYR_MDparatrooper_1_diffuse](SYR_MDparatrooper_1.png)
- ISI_MDinfantry_1   [ISI_MDinfantry_1_diffuse](ISI_MDinfantry_1.png) · [TUA_MDinfantry_1_diffuse](ISI_MDinfantry_1-2.png)
- ISI_MDinfantry_2   [ISI_MDinfantry_2_diffuse](ISI_MDinfantry_2.png)
- ISI_MDinfantry_3   [ISI_MDinfantry_3_diffuse](ISI_MDinfantry_3.png) · [ISI_MDinfantry_3_diffuse_alt1](ISI_MDinfantry_3-2.png) · [ISI_MDinfantry_4_diffuse](ISI_MDinfantry_3-3.png)
- TAL_MDinfantry_1   [TAL_MDinfantry_1_diffuse](TAL_MDinfantry_1.png)
- TAL_MDmilitia_1   [TAL_MDmilitia_1_diffuse](TAL_MDmilitia_1.png)

## Machine-readable evidence

[Before and after hashes, sizes and cache profiles](measurements.json) · [Frame comparisons, seam details and gate output](review.json) · [Resolved entities, aliases and mip hashes](references.json) · [All 333 selected and held paths](inventory.json)
