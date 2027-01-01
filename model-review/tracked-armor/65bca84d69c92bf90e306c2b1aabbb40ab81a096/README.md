# Tracked armor comparison

Main `5454a57d35ecde71b7651fabb0cc09c3bc9f95ca` is above draft `65bca84d69c92bf90e306c2b1aabbb40ab81a096` in each panel. Each view comes from the corresponding binary and its effective mod textures. Offline Mesa llvmpipe rendering uses a preview shader with tangent-space normals, specular lighting and trilinear DDS sampling. Native Clausewitz shading, track scrolling and effects need a fresh campaign.

## Measurements

[Per draw](draws.csv) · [Source face IDs, enclosing shells, mesh hashes and full cache sweeps](draws.json) · [Weight and integrity checks](checks.json) · [Bindings, sockets, paints, clips and moving joints](bindings.json) · [Texture paths and consumers](maps.json) · [#8153 cross-check](wheeled-check.json)

Each of 31 rendered parts starts with an empty cache. Each index in the submitted stream is a lookup. The draw IDs are zero-based among rendered parts. FIFO and LRU capacities are 8, 16, 24, 32, 64, 128 and 256. The fetch simulation uses interleaved records of the tabulated width and touches every aligned line spanned by each index with a separate LRU. The sweep covers 32, 128 and 512 lines at 64 and 128 bytes. These models omit batching and hardware-specific behavior.

* Removing faces alone leaves 797,492 LRU16 misses, down from 798,016. Matching identical vertex bytes in surviving order gives 794,428. Final ordering gives 789,992. On the K2 the corresponding series is 65,830 → 65,556 → 65,538 → 64,241.
* Exact record matches include position, normal, four tangent values, all UVs, bone IDs and weights. Removing 66 duplicates requires another identical oriented triangle in that draw. The other 365 deletions sit inside 29 retained oriented shells. Every edge pairs oppositely by exact endpoint positions. A solid-angle winding of one and a separating projection gap greater than 0.0001 of the part diagonal from every shell triangle put the entire deleted triangle inside. Shell and deletion share one full-weight bone. The common nonsingular transform preserves containment at every pose. Blended triangles were excluded. The repo's 512-direction escape screen and full-model restore pass further restricted cuts.
* Actual shading inputs, scales, sockets, transforms and collision are preserved. The two texture filename slots were normalized back to the original names on temporary copies for `optimise_models.py check`. For the real files, the binding resolver checked effective assignments and byte identity. There are 53 candidate entity reports and 50 direct resolutions. Three Israeli clone selections resolve to other art. No child mesh attachments were declared. The 50 distinct clip files yield 8,415 clip samples counted per vehicle.
* [All 3,780 Mesa pairs](screens.csv) match in RGBA, depth and coverage. Seven angles cover both sides, overhead and below the hull. For each pose and angle, 768 pixels uses back-face culling and LESS, 112 uses culling and LEQUAL, and 320 uses both sides and LEQUAL. Pose indices start at zero. Color and depth checks used the full buffers before cropping the panels.
* [Light projections](light-depth.csv) compare 512-pixel orthographic depths at three light directions per vehicle and clip. Front and two-sided draws all match. In 48 of 228 back-face-only projections on CZE_light_tank_01_BVP1, Magach7C, T64BM, T64BV, T84, altay, interior surfaces affect the depth behind the shell. [Additional tests](internal.csv) checked every affected pixel had unchanged coverage, a closer intact front surface and a remaining back surface farther away. This is an offline occlusion check. Native shadow bias and filtering remain unverified.

## Renders

| Model and paint | Pairs | Bound mip KiB on each side | Poses screened |
|---|---:|---:|---|
| [CZE_light_tank_01_BVP1 · 1](CZE_light_tank_01_BVP1-0.png) | 168 | 598.1 | attack 120, attack 45, bind, idle 148, move 21, move 8, retreat 64, smoke 90 |
| [chieftain · 1](chieftain-0.png) | 126 | 266.7 | attack 12, attack 33, bind, idle 100, move 10, move 26 |
| [chieftain · 2](chieftain-1.png) | 126 | 266.7 | attack 12, attack 33, bind, idle 100, move 10, move 26 |
| [GER_IFV_Marder_1A5 · 1](GER_IFV_Marder_1A5-0.png) | 126 | 352.1 | attack 12, attack 33, bind, idle 100, move 10, move 26 |
| [Magach7C · 1](Magach7C-0.png) | 126 | 3,509.4 | attack 19, attack 50, bind, idle 118, move 21, move 8 |
| [Merkavamk1 · 1](Merkavamk1-0.png) | 126 | 2,826.7 | attack 10, attack 26, bind, idle 40, move 12, move 33 |
| [Merkavamk3B · 1](Merkavamk3B-0.png) | 126 | 2,826.7 | attack 10, attack 26, bind, idle 40, move 12, move 33 |
| [Merkavamk3D · 1](Merkavamk3D-0.png) | 126 | 2,826.7 | attack 10, attack 26, bind, idle 40, move 12, move 33 |
| [Merkavamk4 · 1](Merkavamk4-0.png) | 126 | 2,826.7 | attack 10, attack 26, bind, idle 40, move 12, move 33 |
| [K1A1 · 1](K1A1-0.png) | 126 | 778.7 | attack 12, attack 33, bind, idle 100, move 10, move 26 |
| [K2 · 1](K2-0.png) | 126 | 778.7 | attack 12, attack 33, bind, idle 100, move 10, move 26 |
| [KOR_IFV_K21 · 1](KOR_IFV_K21-0.png) | 126 | 266.7 | attack 12, attack 33, bind, idle 100, move 10, move 26 |
| [m48a5k · 1](m48a5k-0.png) | 126 | 266.7 | attack 15, attack 40, bind, idle 118, move 21, move 8 |
| [T72B · 1](T72B-0.png) | 126 | 1,461.4 | attack 19, attack 50, bind, idle 148, move 10, move 26 |
| [T72B · 2](T72B-1.png) | 126 | 1,461.4 | attack 19, attack 50, bind, idle 148, move 10, move 26 |
| [T90M · 1](T90M-0.png) | 126 | 778.7 | attack 12, attack 33, bind, idle 100, move 10, move 26 |
| [T90M · 2](T90M-1.png) | 126 | 778.7 | attack 12, attack 33, bind, idle 100, move 10, move 26 |
| [altay · 1](altay-0.png) | 126 | 778.7 | attack 12, attack 33, bind, idle 100, move 10, move 26 |
| [T64BM · 1](T64BM-0.png) | 126 | 778.7 | attack 19, attack 50, bind, idle 148, move 10, move 26 |
| [T64BV · 1](T64BV-0.png) | 126 | 778.7 | attack 19, attack 50, bind, idle 148, move 10, move 26 |
| [T80BV · 1](T80BV-0.png) | 126 | 778.7 | attack 19, attack 50, bind, idle 148, move 10, move 26 |
| [T84 · 1](T84-0.png) | 126 | 778.7 | attack 19, attack 50, bind, idle 148, move 10, move 26 |
| [M1A1 · 1](M1A1-0.png) | 126 | 1,461.4 | attack 19, attack 50, bind, idle 148, move 10, move 26 |
| [M1A1 · 2](M1A1-1.png) | 126 | 1,461.4 | attack 19, attack 50, bind, idle 148, move 10, move 26 |
| [M1A2 · 1](M1A2-0.png) | 126 | 1,461.4 | attack 19, attack 50, bind, idle 148, move 10, move 26 |
| [M1A2 · 2](M1A2-1.png) | 126 | 1,461.4 | attack 19, attack 50, bind, idle 148, move 10, move 26 |
| [USA_IFV_AA7V · 1](USA_IFV_AA7V-0.png) | 126 | 437.4 | attack 12, attack 33, bind, idle 100, move 10, move 26 |
| [spzpuma · 1](spzpuma-0.png) | 126 | 778.7 | attack 12, attack 33, bind, idle 100, move 10, move 26 |
| [geo_ypr765 · 1](geo_ypr765-0.png) | 126 | 266.7 | attack 19, attack 50, bind, idle 148, move 10, move 26 |
| [geo_ypr765pri50 · 1](geo_ypr765pri50-0.png) | 84 | 266.7 | bind, idle 148, move 10, move 26 |

## Byte-identical texture sharing

| Deleted source | Unchanged destination | Bytes | Levels |
|---|---|---:|---:|
| `gfx/models/units/vehicles/SWI BEL HOL AUS/HOL_vehicle_normaltex.dds` | `gfx/models/units/tanks/generic_tank_normal_texture.dds` | 87,536 | 9 |
| `gfx/models/units/vehicles/SWI BEL HOL AUS/HOL_vehicle_speculartex.dds` | `gfx/models/units/tanks/generic_tank_specular_texture.dds` | 11,064 | 8 |
| `gfx/models/units/tanks/ISR/ISR_tank_normal_texture.dds` | `gfx/models/units/tanks/generic_tank_normal_texture.dds` | 87,536 | 9 |
| `gfx/models/units/tanks/ISR/ISR_tank_specular_texture.dds` | `gfx/models/units/tanks/generic_tank_specular_texture.dds` | 11,064 | 8 |
| `gfx/models/units/tanks/KOR/KOR__tank_normal_texture.dds` | `gfx/models/units/tanks/generic_tank_normal_texture.dds` | 87,536 | 9 |
| `gfx/models/units/tanks/KOR/KOR__tank_specular_texture.dds` | `gfx/models/units/tanks/generic_tank_specular_texture.dds` | 11,064 | 8 |
| `gfx/models/units/tanks/UKR/UKR__tank_normal_texture.dds` | `gfx/models/units/tanks/generic_tank_normal_texture.dds` | 87,536 | 9 |
| `gfx/models/units/tanks/UKR/UKR__tank_specular_texture.dds` | `gfx/models/units/tanks/generic_tank_specular_texture.dds` | 11,064 | 8 |

The five paints in [the wheeled comparison](https://github.com/MillenniumDawn/Millennium-Dawn/blob/e9483d13a1269cd5b7e2f60d0ecc2bf893652075/model-review/wheeled-vehicles/fa7069b54bdb98fc26389075cf03dfe8574d7ff3/bindings.json) use 13 distinct texture paths. All 13 SHA-256 values match on this branch. Their files and filenames are disjoint from these sources and destinations.

## Independent review of the revised head

GPT-6.3 Astra High independently checked the attributed face records, byte-preserved collision, bindings, shell clearance and cache simulations. Additional probes of the six reordered meshes exposed a one-pixel discrepancy in each axial view of the earlier Altay during attack frame 48. Two long enclosed triangles projected almost edge-on. The revised head keeps all four interior candidates longer than 5% of its part diagonal. The 126 standard Altay pairs and the depth tables were regenerated.

All 516 extra Mesa comparisons matched at the final head. They cover bind and the penultimate movement and attack frames, with ten directions at 922 and 383 pixels. Extra axial Altay tests at 383 pixels cover both depth functions with culling on and off, plus 128, 511 and 640 pixel views. The 48 back-face-only light projection differences affect 1,101 interior depth samples in the revised assets.
