# Infantry body comparisons

Main `0e8f613b913d7cfdf24507ae7bebddccc0ff5b3c` and draft `5a8e9f143a86c65eb7e3c0e4e05dd3cdf6f33974` have the same 415,489 triangles. The files save 319.53 KiB (1.04%). Six meshes change vertex fetch locality only. [Raw counts, hashes, references and cache profiles](measurements.json) · [Material overrides and texture hashes](textures.json)

## Reading the comparisons

Each sheet shows main above the draft in six views, then two views each of the left hand, right hand and head. The small pairs along the bottom show main on the left. The [Bulgarian idle loop](idle.gif) places main on the left. Additional appearances include [Chinese desert](CHI_MDinfantry_2-2.png), [Taiwanese marines](TAI_MDinfantry_1-2.png), Eastern European [A](EEU_MDinfantry_2-2.png) and [B](EEU_MDinfantry_2-3.png), Russian infantry [A](SOV_MDinfantry_1-2.png) and [B](SOV_MDinfantry_1-3.png), and winter [A](SOV_MDinfantry_1_winter-2.png) and [B](SOV_MDinfantry_1_winter-3.png).

The fetch column uses the full stream at 64 B per line with a 4 KiB direct-mapped cache. Negative savings indicate additional reads. The model uses one cold draw per mesh. It does not measure GPU frame time. Each material set uses 778.72 KiB of stored mip levels before and after.

| Model | Mesh KiB, main → draft | Saved KiB (%) | Triangles | Packed vertices | Fetch KiB saved (%) | Entities |
|---|---:|---:|---:|---:|---:|---:|
| [Bulgarian infantry I](BUL_MDinfantry_1.png) | 2,258.58 → 2,258.58 | 0.00 (0.000%) | 30,229 | 24,314 | 61.06 (1.686%) | 2 |
| [Chinese infantry II](CHI_MDinfantry_2.png) | 1,800.57 → 1,741.19 | 59.38 (3.298%) | 23,186 | 19,508 → 18,748 | -0.62 (-0.025%) | 11 |
| [Chinese airborne II](CHI_MDparatrooper_2.png) | 2,376.58 → 2,317.20 | 59.38 (2.498%) | 31,832 | 25,584 → 24,824 | -0.62 (-0.021%) | 5 |
| [Greek airborne I](GRE_MDairborne_1.png) | 1,487.23 → 1,487.23 | 0.00 (0.000%) | 17,468 | 16,355 | 6.62 (0.386%) | 4 |
| [Italian marines I](ITA_MDmarines1.png) | 2,036.02 → 2,036.02 | 0.00 (0.000%) | 27,204 | 21,919 | 21.00 (0.645%) | 5 |
| [Portuguese infantry I](POR_MDinfantry_1.png) | 2,254.79 → 2,229.79 | 25.00 (1.109%) | 29,673 | 24,349 → 24,029 | 0.00 (0.000%) | 4 |
| [Finnish infantry II](FIN_MDinfantry_2.png) | 1,214.92 → 1,214.92 | 0.00 (0.000%) | 16,910 | 12,953 | 8.88 (0.618%) | 6 |
| [Finnish infantry II, winter](FIN_MDinfantry_2_winter.png) | 1,279.50 → 1,279.50 | 0.00 (0.000%) | 18,087 | 13,603 | 6.88 (0.456%) | 6 |
| [Eastern European infantry II](EEU_MDinfantry_2.png) | 1,172.30 → 1,147.30 | 25.00 (2.133%) | 16,254 | 12,506 → 12,186 | 0.00 (0.000%) | 22 |
| [Estonian infantry II](EST_MDinfantry_2.png) | 2,254.79 → 2,229.79 | 25.00 (1.109%) | 29,673 | 24,349 → 24,029 | 0.00 (0.000%) | 5 |
| [German mechanized infantry I](GER_MDpanzergren_1.png) | 1,747.21 → 1,747.21 | 0.00 (0.000%) | 25,133 | 18,533 | 33.00 (1.204%) | 2 |
| [Korean infantry II](KOR_MDinfantry_2.png) | 2,461.19 → 2,460.79 | 0.39 (0.016%) | 34,285 | 26,299 → 26,294 | 38.00 (0.964%) | 5 |
| [Taiwanese infantry I](TAI_MDinfantry_1.png) | 2,294.76 → 2,294.37 | 0.39 (0.017%) | 31,837 | 24,536 → 24,531 | 64.31 (1.804%) | 16 |
| [Russian infantry I](SOV_MDinfantry_1.png) | 1,212.70 → 1,187.70 | 25.00 (2.062%) | 16,748 | 12,949 → 12,629 | 0.00 (0.000%) | 8 |
| [Russian infantry I, winter](SOV_MDinfantry_1_winter.png) | 1,219.85 → 1,194.85 | 25.00 (2.049%) | 16,838 | 13,027 → 12,707 | 0.00 (0.000%) | 8 |
| [Russian marines I](SOV_MDmarine_1.png) | 1,173.22 → 1,148.22 | 25.00 (2.131%) | 16,259 | 12,517 → 12,197 | 0.00 (0.000%) | 4 |
| [Russian marines I, winter](SOV_MDmarine_1_winter.png) | 1,180.12 → 1,155.12 | 25.00 (2.118%) | 16,348 | 12,592 → 12,272 | 0.00 (0.000%) | 4 |
| [Russian airborne I](SOV_MDparatrooper_1.png) | 1,242.75 → 1,217.75 | 25.00 (2.012%) | 17,525 | 13,217 → 12,897 | 0.00 (0.000%) | 4 |
| **Total** | **30,667.07 → 30,347.53** | **319.53 (1.04%)** | **415,489** | **329,110 → 325,020** | **238.50 (0.57%)** | **121** |

## Review method

- The 121 effective entity bindings match across revisions except for the mesh hashes and sizes. All 40 unique body textures match across 395 stored mip levels. Alternate choices that occupy the same material slot were compared individually.
- Each vertex record holds 80 bytes. All 1,246,467 ordered corners have identical indexed position, shading normal, tangent, UV, joint and weight bytes. All other binary data outside the arrays and indices match. All 14 modeled FIFO and LRU transform counts match. The 27 direct-mapped fetch configurations combine 32, 64 and 128 B lines with 1, 4 and 16 KiB capacity and the full index stream or LRU16/32 misses. The meshoptimizer measurement is separate. The two Chinese files trade 0.625 KiB of extra reads each in the selected simulation for 59.375 KiB less storage each.
- The 6,732 paired mesh frames compare posed positions and normals at every indexed corner. Each mesh has 180 local idle frames, 97 attack frames and 97 support frames. Maximum split means the greatest separation between differently weighted vertices at an initially coincident position on the same rig. The maximum occurred at attack 32 for the two Chinese meshes and support 54 for the rest. The open cuff interiors and angular fingers are inherited.
- Software renders use opaque orthographic projection, nearest diffuse sampling, interpolated posed normals and fixed lighting. Each of the 26 appearances has six recorded poses, including bind, four assigned samples and the maximum split. Each uses six 192 px whole-body views, twelve 256 px detail views and three 196 px unculled detail checks. Including 18 idle frames, all 3,294 pairs match in RGB and depth over 95,726,069 covered pixel samples per side. All 108 Blender Workbench pairs match in RGBA. The project tools report zero lost or gained hits in 108 paired local samples and zero affected samples across 72 targeted hand crops.
- The external movement, march, retreat, death and exercise clips are unavailable. Assigned coverage remains incomplete. No substitute clips were used. The previews omit separate attachments. Verify native shading, attachment visibility, actual movement, sprite selection and transitions in a fresh game before merge.

BLUF
