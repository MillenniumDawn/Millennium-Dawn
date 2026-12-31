# Vehicle texture checks for [#8137](https://github.com/MillenniumDawn/Millennium-Dawn/pull/8137)

The texture changes in `4190b8a6d847fd29a361d63ca5044e7f5bb98bc1` save **2,590,150 installed bytes (2.47 MiB)** against `8b2e8f8d962482a728426ea80ad441e43470d78a`. All 19 models have the same geometry and UVs. The [three earlier vehicle meshes and their cache results](https://github.com/MillenniumDawn/Millennium-Dawn/tree/8bc0fe6782a75ff3c5c54d12a239c60086407079/model-review/road-vehicle-reuse/8b2e8f8d962482a728426ea80ad441e43470d78a) remain unchanged at this head. These are offline checks. Native shader appearance, runtime loading, effects, switching between LODs and frame time still need the game.

## Before and after

Each sheet shows the prior draft above the updated draft for each paint. Four of five views are shown per variant. All five were checked before cropping or resizing. The fifth looks down from 84 degrees. [View log](views.json) records azimuth, elevation, render width, culling, mip level, pose, frame and covered pixel count. All 145 pairs matched in RGB, depth and draw identity. The CPU renderer approximates material lighting with trilinear samples from the bound diffuse, normal and specular maps. The mip settings were 0, 0.5, 1.5, 2.5 and 3.5.

| Sheet | Models in display order |
|---|---|
| [1](sheet-1.png) | CZE_medium_tank_02_T72M1, CZE_medium_tank_03_T72M4CZ, CZE_medium_tank_04_T72_Scarab, KOR_IFV_K21 |
| [2](sheet-2.png) | CHI_IFV_VN_17, CHI_medium_tank_VT_4, IRQ_medium_tank_T_55_Enigma |
| [3](sheet-3.png) | bmp1, seven material variants |
| [4](sheet-4.png) | bmp2, five material variants |
| [5](sheet-5.png) | mtlb, BTR80A, CV9030, xa186 |
| [6](sheet-6.png) | Bardehlas, Namer, Zelda |
| [7](sheet-7.png) | geo_vamtac, kentauros, ITA_Puma_6x6_APC |

Two side views on sheet 5, mtlb and BTR80A, show bind pose because an idle file is bound under multiple IDs. The independent GPT-6.3 Astra High review checked the actual idle pose for both. It also reloaded the compressed textures using Mesa llvmpipe and compared 87 pairs covering 29 bind, 29 moving and 29 idle views. All RGBA pixels matched. See the [independent log](independent/visual2.log) and bind views with the prior draft on the left and the update on the right in [A](independent/sheet0.png), [B](independent/sheet1.png) and [C](independent/sheet2.png).

## Accounting and scope

- [Inventory](inventory.json) lists mod paths, source and target consumers, mesh slots and replacements. [Bindings](verified.json) record 60 effective entities, 29 material combinations, 49 unchanged clip files, 53 original DDS paths and 44 resulting paths. All 520 stored source mip levels matched their destination in RGBA in both decoders.
- All 4,194,302 texels of the six repacked diffuse files were opaque. Their original color blocks are retained. Equal endpoints have no transparent selectors. The two 1024-wide files save 699,064 bytes each. Four 512-wide files save 174,776 bytes each. The shared wheels are counted once across three models.
- [Sharing report](sharing.json) comes from the repository sharing command with the ten duplicate removals isolated before diffuse changes. Across twelve meshes, 11 normal and 12 specular slots use existing byte-identical files. Removing duplicates saves 493,000 bytes less 82 bytes of longer references. Reversing only those strings restores each original mesh exactly.
- [Sizes](metrics.json) use ordered triples of prior bytes, updated bytes and savings. Each scope counts each full path once, including headers. The scopes overlap. The combined 31-path row includes the previous three meshes at their original sizes. Figures measure installed file bytes and exclude compression for downloads, allocator overhead or runtime assumptions.

## Replay

Use a clean checkout of `4190b8a6d847fd29a361d63ca5044e7f5bb98bc1` with both ancestor commits available. Copy this evidence directory outside the checkout and run `bash /path/to/reproduce/replay.sh` from the mod root. Use the project Python environment with NumPy and Pillow, g++, DejaVu Sans, Mesa EGL and OpenGL on Linux. Allow space for a temporary gfx and interface archive. The script prints the temporary results path and leaves the checkout untouched. It regenerates the inventory, binding comparisons, measurements and paired images. The isolated sharing command output is retained separately.
