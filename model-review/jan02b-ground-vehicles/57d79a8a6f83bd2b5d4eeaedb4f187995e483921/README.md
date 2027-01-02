# Ground vehicles • review of 57d79a8a6f

This comparison covers 11 game meshes and 156 flat patches. The source is [main](https://github.com/MillenniumDawn/Millennium-Dawn/commit/a5e703d3a8d61ac4bbcfb97b5f2521e8007cdf1a). The draft is [the reviewed commit](https://github.com/MillenniumDawn/Millennium-Dawn/commit/57d79a8a6f83bd2b5d4eeaedb4f187995e483921). The PNGs place main above draft. The GIFs place main at left. Each GIF shows 16 actual samples of the assigned move clip with a shared orbiting camera and slowed playback.

![Three original and rebuilt patches](patches.png)

| Mesh | Stills | Motion | Triangles | Packed vertices | Mesh KiB saved | Bound mip KiB |
|---|---|---|---:|---:|---:|---:|
| Kentauros | [Compare](kentauros.png) | [Move](kentauros.gif) | 24,232 → 24,184 | 27,602 → 27,568 | 3.22 | 778.72 |
| CM11 | [Compare](cm11.png) | [Move](cm11.gif) | 6,758 → 6,696 | 8,373 → 8,328 | 5.30 | 266.72 |
| BTR-3 | [Compare](geo_btr3.png) | [Move](geo_btr3.gif) | 5,290 → 5,270 | 8,672 → 8,660 | 1.27 | 853.40 |
| CM32 | [Compare](cm32.png) | [Move](cm32.gif) | 3,972 → 3,942 | 7,291 → 7,141 | 14.41 | 266.72 |
| Rosomak M3 | [Compare](rosomak_m3.png) | [Move](rosomak_m3.gif) | 5,027 → 5,015 | 7,134 → 7,054 | 6.39 | 853.40 |
| K808 | [Compare](K808.png) | [Move](K808.gif) | 4,673 → 4,661 | 6,208 → 6,187 | 1.78 | 266.72 |
| ZSL92B | [Compare](zsl92b.png) | [Move](zsl92b.gif) | 3,729 → 3,693 | 5,686 → 5,621 | 6.01 | 778.72 |
| Rosomak | [Compare](rosomak.png) | [Move](rosomak.gif) | 4,885 → 4,869 | 6,547 → 6,508 | 3.23 | 853.40 |
| Piranha III C | [Compare](geo_piranha3c.png) | [Move](geo_piranha3c.gif) | 3,992 → 3,964 | 5,269 → 5,255 | 1.53 | 853.40 |
| WZ551 | [Compare](wz551.png) | [Move](wz551.gif) | 3,435 → 3,409 | 5,290 → 5,245 | 4.17 | 778.72 |
| Armenian BMP-2 | [Compare](geo_bmp2_ARM.png) | [Move](geo_bmp2_ARM.gif) | 3,854 → 3,832 | 4,995 → 4,984 | 1.12 | 1066.80 |

## Interpreting the checks

- [Mesh costs](metrics.csv) and [per-draw cache sweeps](cache.csv) model one cold submission. Fetch is a direct-mapped cache of packed records. Miss counts and line fills do not measure frame time. Mip bytes count each entity separately, so totals can include shared textures.
- [Resolved bindings](bindings.json) matched on the two revisions after omitting the mesh hash and size. [Direct attachments](attachments.csv) count vehicle slots in local entity definitions. These are references, not measured draw frequency.
- [Per-mesh checks](checks.json) include hashes, topology, Blender BVH intersections, chart diagnostics, stride-one movement crops and patch records. The patch IDs and rim indices refer to the original draw after mapping each identical vertex to its first occurrence. Triangulation preserves every perimeter edge and its winding. All new faces use source records. Each patch shares a single full-weight joint. The only vertex sharing is exact within an opaque draw.
- Winding was checked directly in all UV sets, including four uncertain UV0 results on ZSL92B. Every zero-area secondary UV in the new patches came from a constant source patch. Missing seam twins reflect identical records and removed centers. The source Kentauros retains 15 skin-weight conflicts. No new separated corners or distorted edges appeared in the movement crops.
- [Motion](motion.json) lists the 4,009 local transform samples counted per mesh and distinct clip path. Duplicate state aliases share one test. [Screens](screens.csv) include 1,720 paired Mesa renders. [Independent review](independent.csv) adds 1,428 pairs. Channel differences are measured before GIF quantization. Depth is normalized camera depth. Mask change counts compare coverage. [Shadow footprints](shadow.csv) use orthographic projection to a flat ground plane with both sides included.
- [Grazing views](grazing.csv) revisit two running-gear views where a depth sample moved by more than 0.00001. At 400 to 1,600 px, coverage remained identical and color differed by at most one level. The largest depth shift was 0.0000324 or less. Mesh silhouettes matched in every paired view.
- These are offline previews with decoded DDS maps, generated preview mip levels, approximate lighting and local animation data. They omit native particle effects, parent infantry, track shader motion, engine filtering, shadow bias and transitions. Inspect them in a fresh game. The open Armenian BMP-2 underside, CM11 turret gap and fine antenna breakup are present in the original meshes.
