# Infantry M–Z comparisons

These screenshots compare the original main commit `4272142e2697522634adc8a17551b785e6b2ed01` on the left with draft `2a953984cabb603d5fac6fc08fc928ccbce95517` on the right. The 31 bodies represent 337 locally resolved entity names. Only their mesh binaries changed. [Per-body hashes and reference entities](models.csv) identify the inputs.

## Inspect the results

[Support attack, depth, silhouette and equipment](diagnostics.png) · [36 alternate paints](paints.png)

| View | Bodies |
|---|---|
| [Sheet 1](poses-01.png) | USA_MDinfantry_3winter, USA_MDinfantry_3, USA_MDmarine_4_winter, SOV_MDparatrooper_3 |
| [Sheet 2](poses-02.png) | TAI_MDinfantry_3, TAI_MDmarine_3, TAI_SOF3, UKR_MDseparatist_3 |
| [Sheet 3](poses-03.png) | SOV_SOF1, RAJ_MDinfantry_3, PER_MDairborne_3, PER_MDinfantry_4 |
| [Sheet 4](poses-04.png) | PER_SOF_2, USA_MDmarine_2, USA_MDmarine_2_winter, USA_MDmarine_3 |
| [Sheet 5](poses-05.png) | USA_MDmarine_3_winter, POL_MDsof_2, ROM_MDinfantry_2, POR_MDinfantry_1 |
| [Sheet 6](poses-06.png) | TUN_MDinfantry_3, NKO_MDinfantry_1, ROM_MDinfantry_1, UKR_MDinfantry_1 |
| [Sheet 7](poses-07.png) | NRY_MDinfantry_2, SWE_MDinfantry_2, SWE_MDinfantry_2_winter, SOV_SOF |
| [Sheet 8](poses-08.png) | NKO_MDinfantry_2, UKR_MDseparatist_1, NKO_MDinfantry_3 |

All **8,452 paired offline renders** matched color, silhouette and depth. [7,812 body and weapon comparisons](renders.csv) cover six review angles, bare and equipped poses, 96 px map previews and targeted details. [496 two-sided hand comparisons](two-sided.csv) check whether backface culling hides openings. [144 alternate paint comparisons](paints.csv) cover two angles and two distances per additional paint. Stored mip 3 supplies the 96 px samples. Larger images use mip 0. The software renderer uses the resolved DDS diffuse, normal and specular maps. Its lighting and rifle scale are approximations.

The four main poses use modern infantry idle 15, attack 32 and kneeling support attack 0 and 36, plus bind, halfway blends and two synthetic leg strides. The local poses are assigned on 16 bodies, available on a subset of variants for three more and stress tests for 12 that rely entirely on external GER clips. The stride tests cannot reproduce native running. Rifle previews use a representative right-hand attachment. The game, its shader behavior, external clips, complete weapon state changes and actual runtime performance remain untested.

### Existing defects

The Soviet paratrooper's assigned support attack exposes a hollow left cuff and stretched finger edges. US infantry show the same source issues in stress poses. The five US Marine bodies have closer sleeve contact and blocky fingers. On TUN_MDinfantry_3 the AUG foregrip sits behind the support hand on both versions in substituted modern clips. Check that grip in the native GER animations. The [186 separate wrist screens](wrists.csv) use the repository pose camera and one ray per pixel in 224 × 224 crops on both hands at support 0 and 36 and attack 32. No crop lost or gained coverage. The pre-existing split-corner counts and distorted edge counts also match. In 26 originals some vertices are weighted to equipment sockets that reach zero scale. Their face records are unchanged.

### Why the cuts stay hidden

[Shell and cut IDs](shells.json) use zero-based main triangle numbers. Each retained shell has opposite directed edge pairs at coincident positions. Every deleted triangle is separated from the shell surface by more than 0.005% of the model diagonal and has a centroid winding number of +1. All corners on both surfaces have full weight on the same back_mid joint. This keeps the separation under shared, nonsingular joint motion. All 748 local samples per body preserved the joint's orientation. [Binding details](bindings.json) include socket and material data, the inherited unresolved links and the checks for all 741 diffuse mip levels. [Texture totals](bindings.csv) count distinct assigned body DDS payloads including stored mips, excluding headers and attachments.

- [Visibility](restore.csv) covers 289 directions per body, both culling modes, using each cut set's projected area on the repository 320 px grid. We put back nine flagged triangles on RAJ_MDinfantry_3, PER_MDairborne_3 and PER_SOF_2. No final cut showed in the repeat check.
- [Shell rays](rays.csv) use 15 samples per triangle and 512 directions. On 26 of 51,402,240 rays, the traversal step skipped a front surface just behind a backface. [Double-precision intersections and a second front-only check](retests.csv) confirmed the blocking front surface in all 26 cases.
- [Boundary accounting](boundaries.csv) identifies 4,654 new internal edges and 855 old edges removed. Ten meshes exceed the default open-edge growth threshold. Every new edge lies on an enclosed triangle.

### Cost and validation

[Per-body measurements](measurements.csv) · [Totals](totals.json) · [Repository mesh checks](checks.csv)

Each body has a single rendered draw. Cache simulations start cold on every draw. FIFO and LRU misses decrease at capacities 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 128 and 256. Fewer triangles account for an estimated 6,517 fewer LRU16 misses at the old rate, offset by 1,583 from a higher miss rate. Modeled fetch uses meshoptimizer's direct-mapped 128 KiB simulation, 64-byte lines and 80-byte vertex records. No native timing was measured.
