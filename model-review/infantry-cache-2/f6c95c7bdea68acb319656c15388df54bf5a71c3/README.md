# Infantry vertex reuse, batch 2

The [75 assigned bodies](measurements.csv) all reduced simulated fetch traffic. Each body represents one physical mesh. There were no holds. The PR changes no triangles, textures, declarations or weapons. Its 76 rendered draws contain 1,665,777 triangles. [Each alternative](alternatives.csv) is scored per draw. [Paint and animation routes](routes.json) include unavailable animation IDs. A body can appear in several paints, but counts only once.

Main is `c165d23d0d66edb3781317aa9b00436aaf0a7c8e`. The draft is `f6c95c7bdea68acb319656c15388df54bf5a71c3`. From [the inventory](https://github.com/MillenniumDawn/Millennium-Dawn/blob/b22254f5888fc6aa57075a6f359ffe91b5e3223e/model-review/infantry-interiors/e774772b0a7e41555cc6f874e2897b3a14d3d33a/inventory.csv), keep Packing or cache rows and group by body signature including rig in first appearance order. Put singleton groups first without disturbing the order within either partition. Take groups 76 through 150. All main SHA-256 values matched.

## What to inspect

Each pair shows main on the left and draft on the right. Body sheets show front and rear views, wrists and fingers, additional paints and available poses. The [map sheets](map-01.png) show front and rear views of all 105 effective paint combinations in the order listed below and in routes.json within each body.

[Map 1](map-01.png) · [Map 2](map-02.png) · [Map 3](map-03.png) · [Map 4](map-04.png) · [Map 5](map-05.png) · [Map 6](map-06.png) · [Map 7](map-07.png) · [Map 8](map-08.png) · [Map 9](map-09.png)

| Body and sheet | Triangles | Packed vertices | 4 KiB fetch saved | Local clips |
|---|---:|---:|---:|---:|
| [76 SYR_MDparatrooper_1](body-76.png) | 8,708 | 11,257 → 11,257 | 11.57% | 3 |
| [77 EUU_MDinfantry_3_desert](body-77.png) | 34,077 | 33,498 → 33,498 | 1.03% | 0 |
| [78 GER_MDinfantry_2](body-78.png) | 24,606 | 23,412 → 23,412 | 1.66% | 3 |
| [79 IRQ_MDinfantry_2](body-79.png) | 19,835 | 15,425 → 15,425 | 11.24% | 3 |
| [80 TAI_MDinfantry_3](body-80.png) | 24,699 | 19,565 → 19,560 | 11.58% | 0 |
| [81 AFR_MDinfantry_4](body-81.png) | 33,942 | 26,420 → 26,420 | 43.73% | 3 |
| [82 ARM_MDinfantry_2](body-82.png) | 8,331 | 6,759 → 6,759 | 34.30% | 3 |
| [83 CAN_MDinfantry_1_winter](body-83.png) | 31,069 | 23,347 → 23,347 | 35.19% | 3 |
| [84 DEN_SOF](body-84.png) | 26,685 | 20,143 → 20,143 | 1.47% | 3 |
| [85 ENG_MDmarine1](body-85.png) | 27,195 | 20,391 → 20,391 | 8.27% | 6 |
| [86 LIT_MDinfantry_2](body-86.png) | 13,763 | 11,260 → 11,260 | 21.75% | 3 |
| [87 ISR_MDparatrooper_1](body-87.png) | 24,132 | 22,058 → 22,058 | 40.76% | 3 |
| [88 TAI_MDinfantry_2](body-88.png) | 32,427 | 23,473 → 23,468 | 42.22% | 3 |
| [89 AFG_MDinfantry_1](body-89.png) | 9,416 | 11,756 → 11,756 | 10.60% | 3 |
| [90 SYR_MDinfantry_1](body-90.png) | 9,203 | 11,695 → 11,695 | 14.04% | 3 |
| [91 AFR_insurgent](body-91.png) | 16,302 | 12,099 → 12,099 | 10.80% | 3 |
| [92 CAN_MDinfantry_2_winter](body-92.png) | 41,209 | 30,590 → 30,590 | 1.52% | 3 |
| [93 ITA_MDinfantry2](body-93.png) | 19,158 | 17,620 → 17,620 | 20.18% | 3 |
| [94 SPR_MDinfantry_2](body-94.png) | 24,755 | 23,583 → 23,583 | 1.72% | 3 |
| [95 UKR_MDseparatist_2](body-95.png) | 17,056 | 12,376 → 12,376 | 13.23% | 3 |
| [96 FRA_SOF](body-96.png) | 29,615 | 26,714 → 26,714 | 35.91% | 3 |
| [97 SOV_MDinfantry_1](body-97.png) | 16,748 | 12,629 → 12,628 | 15.98% | 3 |
| [98 SOV_MDinfantry_1_winter](body-98.png) | 16,838 | 12,707 → 12,706 | 15.53% | 3 |
| [99 CHI_MDinfantry_3](body-99.png) | 18,768 | 13,984 → 13,978 | 16.19% | 3 |
| [100 ARM_SOF3](body-100.png) | 40,902 | 35,371 → 35,050 | 1.16% | 0 |
| [101 NKO_MDinfantry_3](body-101.png) | 18,612 | 13,858 → 13,852 | 16.74% | 3 |
| [102 POL_MDsof_1](body-102.png) | 16,734 | 13,967 → 13,967 | 11.15% | 3 |
| [103 FIN_MDinfantry_2](body-103.png) | 16,910 | 12,953 → 12,953 | 21.74% | 3 |
| [104 FIN_MDinfantry_2_winter](body-104.png) | 18,087 | 13,603 → 13,603 | 21.19% | 3 |
| [105 FIN_MDinfantry_3](body-105.png) | 24,728 | 20,153 → 20,153 | 11.02% | 3 |
| [106 FIN_MDinfantry_3_winter](body-106.png) | 25,905 | 20,803 → 20,803 | 11.58% | 3 |
| [107 KOR_MDinfantry_3](body-107.png) | 27,600 | 23,025 → 23,020 | 13.86% | 3 |
| [108 KOR_SOF1](body-108.png) | 14,863 | 10,485 → 10,480 | 17.89% | 0 |
| [109 PAK_MDinfantry_2](body-109.png) | 10,179 | 8,165 → 8,165 | 35.53% | 3 |
| [110 TAL_MDinfantry_1](body-110.png) | 12,554 | 9,571 → 9,571 | 13.73% | 3 |
| [111 UKR_MDinfantry_2](body-111.png) | 16,254 | 12,185 → 12,185 | 13.48% | 3 |
| [112 UKR_MDinfantry_3](body-112.png) | 18,929 | 14,210 → 14,210 | 18.41% | 3 |
| [113 US_SOF_winter](body-113.png) | 20,267 | 14,759 → 14,759 | 1.69% | 0 |
| [114 GEO_MDinfantry_2](body-114.png) | 14,092 | 10,835 → 10,835 | 2.53% | 3 |
| [115 CAN_MDinfantry_3_winter](body-115.png) | 38,713 | 30,401 → 30,401 | 1.41% | 3 |
| [116 ITA_MDmarines1](body-116.png) | 27,204 | 21,919 → 21,919 | 43.09% | 3 |
| [117 ITA_MDparatroopers1](body-117.png) | 18,222 | 16,836 → 16,836 | 20.42% | 3 |
| [118 SWE_MDinfantry_2](body-118.png) | 17,631 | 16,518 → 16,518 | 20.59% | 3 |
| [119 SWE_MDinfantry_2_winter](body-119.png) | 18,948 | 17,352 → 17,352 | 19.79% | 3 |
| [120 EEU_MDinfantry_3](body-120.png) | 14,699 | 13,292 → 13,292 | 19.27% | 3 |
| [121 ENG_MDmarine3](body-121.png) | 37,199 | 32,047 → 32,047 | 0.85% | 0 |
| [122 ENG_MDmarine3_winter](body-122.png) | 38,465 | 32,747 → 32,747 | 1.12% | 0 |
| [123 LAT_MDinfantry_2](body-123.png) | 24,728 | 20,153 → 20,153 | 11.62% | 3 |
| [124 KOR_MDinfantry_2](body-124.png) | 34,285 | 26,294 → 26,294 | 42.33% | 3 |
| [125 TAI_MDmarine_3](body-125.png) | 25,290 | 19,904 → 19,899 | 11.43% | 0 |
| [126 HEZ_MDinfantry](body-126.png) | 22,661 | 18,504 → 18,504 | 7.60% | 3 |
| [127 KUR_MDinfantry_3alt](body-127.png) | 38,956 | 39,737 → 39,737 | 21.06% | 0 |
| [128 UKR_MDseparatist_3](body-128.png) | 19,296 | 17,115 → 17,115 | 16.85% | 3 |
| [129 geo_infantry_AST](body-129.png) | 4,710 | 3,618 → 3,618 | 57.09% | 0 |
| [130 GRE_MDairborne_1](body-130.png) | 17,468 | 16,355 → 16,355 | 20.84% | 3 |
| [131 ITA_MDmarines2](body-131.png) | 19,526 | 18,070 → 18,070 | 20.23% | 3 |
| [132 ITA_MDmarines2_winter](body-132.png) | 20,451 | 18,629 → 18,629 | 19.60% | 3 |
| [133 ITA_MDparatroopers1_winter](body-133.png) | 19,375 | 17,635 → 17,635 | 20.23% | 3 |
| [134 ITA_SOF1](body-134.png) | 17,253 | 16,534 → 16,534 | 10.31% | 3 |
| [135 PER_MDairborne_3](body-135.png) | 25,332 | 20,861 → 20,861 | 14.78% | 3 |
| [136 SOV_MDmarine_1](body-136.png) | 16,259 | 12,197 → 12,196 | 14.02% | 3 |
| [137 SOV_MDmarine_1_winter](body-137.png) | 16,348 | 12,272 → 12,271 | 14.40% | 3 |
| [138 SOV_MDparatrooper_1](body-138.png) | 17,525 | 12,897 → 12,896 | 14.04% | 3 |
| [139 BLR_MDinfantry](body-139.png) | 7,128 | 5,923 → 5,602 | 18.82% | 0 |
| [140 CAN_SOF3](body-140.png) | 34,528 | 30,921 → 30,921 | 6.43% | 0 |
| [141 CHI_MDinfantry_3_winter](body-141.png) | 20,249 | 14,984 → 14,978 | 16.09% | 3 |
| [142 GRE_SOF](body-142.png) | 12,612 | 9,899 → 9,899 | 13.78% | 3 |
| [143 ITA_SOF1_winter](body-143.png) | 21,730 | 18,988 → 18,988 | 10.11% | 3 |
| [144 POL_MDsof_3](body-144.png) | 34,528 | 30,921 → 30,921 | 6.65% | 0 |
| [145 KOR_SOF3](body-145.png) | 39,808 | 33,778 → 33,773 | 7.68% | 0 |
| [146 TAI_SOF3](body-146.png) | 28,531 | 24,792 → 24,787 | 9.82% | 0 |
| [147 PER_MDinfantry_4](body-147.png) | 14,720 | 11,793 → 11,793 | 18.85% | 3 |
| [148 SOV_MDinfantry_2](body-148.png) | 16,090 | 12,019 → 12,019 | 13.71% | 3 |
| [149 SOV_MDinfantry_3](body-149.png) | 25,679 | 21,766 → 21,766 | 8.82% | 3 |
| [150 SOV_specialforce2](body-150.png) | 34,477 | 30,843 → 30,843 | 6.69% | 3 |

## How to interpret the results

- Simulate one cold submission per draw, with FIFO and LRU post-transform caches of 8, 16, 32, 64, 128 and 256 vertices. Fetch uses direct-mapped 4, 8 and 16 KiB caches with 64-byte lines, starting at byte zero and using the sum of all stored vertex attribute widths as interleaved stride. Real buffer layouts and workloads can differ. The data make no FPS prediction.
- Compare the original index stream, first-use remapping, meshoptimizer default, strip and seven FIFO targets. Reject regressions in any sampled counter. Rank by the sum of relative costs for FIFO16, LRU16 and 4 KiB fetch, plus one tenth of the sum across all counters. The 66 opaque bodies use default cache ordering and first-use remapping. All texture routes resolve to PdxMeshAdvanced. For any diffuse with nonopaque alpha at any mip, keep the exact triangle sequence. For those nine bodies also compare reverse traversal and layouts grouping rows often read near each other. A cluster suffix denotes the reference window. Each group of four 80-byte rows spans five aligned cache lines.
- Keep all 14 repeated referenced rows distinct. Remove only the 700 unused rows. Compare the complete oriented corner multiset with multiplicity and invert the per-draw index mapping, checking that every used source ID remains distinct. Restoring the original arrays and indices must reproduce the entire main file byte for byte. This preserves UV splits, normals, tangent frames, weights, all draw boundaries, contacts, rig, sockets, collision, material metadata and stored bounds.
- Recheck the main and draft bindings independently. 696 matching variant records differed only by mesh size or digest. The routes include declarations and local entities. They do not predict which entity is selected in game. Texture totals in the CSV count mip bytes per look on both sides and exclude headers.
- Run the repository check command on both binaries, compare all cache results against the alternative measurements and check for new skin seams. There are 2,017 inherited coincident-position groups with different weights. The Australian rig still uses head where four event references expect back_mid_head. Seventy-four bodies remain over 5,000 triangles.
- Sample first, middle and last frames for each of 183 local body and clip pairings on 60 bodies. Compare deformed positions and normals after inverse mapping. Render the middle sample plus bind views. Check bind depth in six standard views at 1024 pixels. For 633 close and pose pairs and 210 map pairs, the sampled depth, interpolated normals and diffuse RGB matched exactly. Rendered previews use back-face culling, nearest diffuse sampling and opaque depth. They omit native shaders, blending, mip choice, weapons and other attachments. Fifteen bodies have no local assigned clips. All bodies have missing assignments including movement and training. Native playback, transitions, culling, contact under equipment, shimmer and frame time remain untested.

## Reproduce

Use a clean draft checkout with the main commit available. Copy this directory to a new scratch folder named `evidence` outside the checkout. Set `D` to its parent. Run the following from the repository root with its dev, runtime, analysis and mesh groups installed. This run used meshoptimizer 0.2.30a0, NumPy 2.5.5, SciPy 1.18.1 and Pillow 13.0.0. The review scripts write only under the scratch folder. Keep the published CSV separately to compare hashes.

```bash
set -eu
E="$D/evidence"
export PYTHONPATH="$PWD/tools/assets:$PWD/tools"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
mkdir -p "$D/before" "$D/after"
while IFS= read -r path; do
    git show "c165d23d0d66edb3781317aa9b00436aaf0a7c8e:$path" > "$D/before/${path##*/}"
done < "$E/paths"
g++ -O3 -shared -fPIC "$E/metrics.cpp" -o "$D/metrics.so"
g++ -O3 -shared -fPIC -ffp-contract=off "$E/raster.cpp" -o "$D/raster.so"
python "$E/pack.py"
python "$E/verify.py"
python "$E/check.py"
python "$E/report.py"
python "$E/render.py"
python "$E/maps.py"
```

To regenerate the binding inventory separately, run `python "$E/bind.py" A` from the clean main checkout and `python "$E/bind.py" B` from the draft. Compare the two resulting binding JSON files after omitting only the primary mesh size and SHA-256. Run `python "$E/routes.py"` on main to regenerate the paint, clip and alpha data.

A single comparison can also be run with the repository entry point.

```bash
python tools/assets/optimise_models.py check "$D/before/GER_MDinfantry_2.mesh" \
    gfx/models/units/infantry/GER/GER_MDinfantry_2.mesh \
    --json --skin-seams --cache-sweep 8,16,32,64,128,256
```
