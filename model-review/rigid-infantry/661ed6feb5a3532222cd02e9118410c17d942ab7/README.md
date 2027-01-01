# Rigid infantry interiors

Each comparison puts main `5454a57d35ecde71b7651fabb0cc09c3bc9f95ca` above draft `661ed6feb5a3532222cd02e9118410c17d942ab7`. All images come from the actual meshes, resolved DDS diffuse maps and local clips. All 8,766 matched pairs returned identical depth and color samples. The 100 additional 200 px wrist crops used the repository pose camera and Embree visibility at stride one on support 0.

[Per-file counts and cache sweeps](measurements.csv) · [Individual samples](screens.csv) · [Shell and paint records](shells.json) · [Wrist crops](wrists.csv) · [Local bindings](bindings.csv)

## Reading the checks

The resolver found 414 entity names and 489 distinct binding rows on the source tree. Only mesh arrays change. Ten paint and pose combinations have local assignments and 77 require stress poses. Unresolved idle targets and animation IDs (attack, support_attack, long_idle03) are inherited. The static resolver cannot establish runtime state selection.

* Each mesh has one rendered draw. The cache starts cold on each draw. FIFO and LRU use 6, 8, 12, 16, 20, 24, 32, 48, 64 and 128 slots. The meshoptimizer vertex fetch estimate uses the packed 80-byte stride. No FPS prediction or native timing.
* Original zero-based face IDs in the shell records identify the unmodified barrier and the cuts. Each barrier uses exact coincident positions and pairs each directed edge with its reverse. Every cut and its entire barrier have weight 1 on the same Hip or back_mid joint of the same part. No barrier faces are removed. Every diffuse mip in every resolved paint is opaque.
* Each cut centroid has winding number +1 in that barrier. Triangle pairs are separated by an axis gap over 0.0001 times the model diagonal, checking boxes first and then face normals and edge cross products. Thus no point of the triangle crosses the barrier. A common nonsingular orientation-preserving bone transform keeps that containment. The JSON records transform counts and determinant extrema across both local clip sets, including stress samples.
* The extra ray screen used the repository's 15 samples per face and 24 directions, with 512 directions on ITA_MDparatroopers3, AST_MDinfantry_2 and SWE_MDinfantry_5. A software depth pass tested all 289 repository restore views at 320 px with culling both on and off. Coincident face groups were kept.
* The poses use idle 15, attack 32, support attack 0 and 36. Each paint includes six views at 1024 px and 96 px, close-ups of both hands, shoulders and collar and unculled support checks. Weapon previews use the right-hand socket on attack 32. Additional checks attach each local weapon separately to other assigned sockets. Transforms and scale are offline approximations. The 96 px screen uses mip 3 and the larger previews use mip 0, with diffuse color and vertex-normal lighting.
* Stress means the assigned game clips were unavailable and a local modern infantry or bullpup set exercised the rig. Unavailable smoking props, native attachment visibility, movement clips, blending, terrain choice, normal and specular shading and in-game performance remain unverified. Existing open cuffs and finger spacing are visible in both rows. 39 bodies exceed the generic open-edge growth tolerance, all new boundaries inside the retained shells. No edits were made to hands, necks, rigging, weapons, materials, maps or bindings.

## 87 paint and pose combinations

| Mesh | Diffuse | Poses | Comparisons |
|---|---|---|---|
| ITA_MDparatroopers3 | ITA_MDparatroopers3_diffuse | Assigned | [Body](ITA_MDparatroopers3-1.png) · [Cuffs](ITA_MDparatroopers3-1-detail.png) · [Weapons](ITA_MDparatroopers3-1-gear.png) · [Map](ITA_MDparatroopers3-1-map.png) |
| GER_MDparatrooper_3 | GER_MDparatrooper_3_diffuse | Stress | [Body](GER_MDparatrooper_3-1.png) · [Cuffs](GER_MDparatrooper_3-1-detail.png) · [Weapons](GER_MDparatrooper_3-1-gear.png) · [Map](GER_MDparatrooper_3-1-map.png) |
| GER_MDparatrooper_3 | GER_MDparatrooper_3_diffuse_desert | Stress | [Body](GER_MDparatrooper_3-2.png) · [Cuffs](GER_MDparatrooper_3-2-detail.png) · [Weapons](GER_MDparatrooper_3-2-gear.png) · [Map](GER_MDparatrooper_3-2-map.png) |
| GER_MDparatrooper_3 | GER_MDparatrooper_4_diffuse | Stress | [Body](GER_MDparatrooper_3-3.png) · [Cuffs](GER_MDparatrooper_3-3-detail.png) · [Weapons](GER_MDparatrooper_3-3-gear.png) · [Map](GER_MDparatrooper_3-3-map.png) |
| FRA_SOF1 | FRA_SOF1_diffuse | Stress | [Body](FRA_SOF1-1.png) · [Cuffs](FRA_SOF1-1-detail.png) · [Weapons](FRA_SOF1-1-gear.png) · [Map](FRA_SOF1-1-map.png) |
| FRA_SOF1 | FRA_SOF1_diffuse_desert | Stress | [Body](FRA_SOF1-2.png) · [Cuffs](FRA_SOF1-2-detail.png) · [Weapons](FRA_SOF1-2-gear.png) · [Map](FRA_SOF1-2-map.png) |
| AST_MDinfantry_2 | AST_MDinfantry_2_diffuse | Stress | [Body](AST_MDinfantry_2-1.png) · [Cuffs](AST_MDinfantry_2-1-detail.png) · [Weapons](AST_MDinfantry_2-1-gear.png) · [Map](AST_MDinfantry_2-1-map.png) |
| SWE_MDinfantry_5 | SWE_MDinfantry_5_diffuse | Stress | [Body](SWE_MDinfantry_5-1.png) · [Cuffs](SWE_MDinfantry_5-1-detail.png) · [Weapons](SWE_MDinfantry_5-1-gear.png) · [Map](SWE_MDinfantry_5-1-map.png) |
| SWE_MDinfantry_5 | SWE_MDinfantry_5_diffuse_alt1 | Stress | [Body](SWE_MDinfantry_5-2.png) · [Cuffs](SWE_MDinfantry_5-2-detail.png) · [Weapons](SWE_MDinfantry_5-2-gear.png) · [Map](SWE_MDinfantry_5-2-map.png) |
| ISR_MDSOF_2 | ISR_MDSOF_2_diffuse | Stress | [Body](ISR_MDSOF_2-1.png) · [Cuffs](ISR_MDSOF_2-1-detail.png) · [Weapons](ISR_MDSOF_2-1-gear.png) · [Map](ISR_MDSOF_2-1-map.png) |
| TUR_SOF1 | TUR_SOF1_diffuse | Stress | [Body](TUR_SOF1-1.png) · [Cuffs](TUR_SOF1-1-detail.png) · [Weapons](TUR_SOF1-1-gear.png) · [Map](TUR_SOF1-1-map.png) |
| SWE_MDinfantry_5_winter | SWE_MDinfantry_5_diffuse_winter | Stress | [Body](SWE_MDinfantry_5_winter-1.png) · [Cuffs](SWE_MDinfantry_5_winter-1-detail.png) · [Weapons](SWE_MDinfantry_5_winter-1-gear.png) · [Map](SWE_MDinfantry_5_winter-1-map.png) |
| SWE_MDinfantry_5_winter | SWE_MDinfantry_5_diffuse_winter_alt1 | Stress | [Body](SWE_MDinfantry_5_winter-2.png) · [Cuffs](SWE_MDinfantry_5_winter-2-detail.png) · [Weapons](SWE_MDinfantry_5_winter-2-gear.png) · [Map](SWE_MDinfantry_5_winter-2-map.png) |
| AST_MDinfantry_3 | AST_MDinfantry_3_diffuse | Stress | [Body](AST_MDinfantry_3-1.png) · [Cuffs](AST_MDinfantry_3-1-detail.png) · [Weapons](AST_MDinfantry_3-1-gear.png) · [Map](AST_MDinfantry_3-1-map.png) |
| SPR_MDinfantry_3 | SPR_MDinfantry_3_diffuse | Stress | [Body](SPR_MDinfantry_3-1.png) · [Cuffs](SPR_MDinfantry_3-1-detail.png) · [Weapons](SPR_MDinfantry_3-1-gear.png) · [Map](SPR_MDinfantry_3-1-map.png) |
| US_SOF1 | AFG_SOF1_diffuse | Stress | [Body](US_SOF1-1.png) · [Cuffs](US_SOF1-1-detail.png) · [Weapons](US_SOF1-1-gear.png) · [Map](US_SOF1-1-map.png) |
| US_SOF1 | US_SOF1_diffuse | Stress | [Body](US_SOF1-2.png) · [Cuffs](US_SOF1-2-detail.png) · [Weapons](US_SOF1-2-gear.png) · [Map](US_SOF1-2-map.png) |
| HOL_MDinfantry_3 | HOL_MDinfantry_3_diffuse | Stress | [Body](HOL_MDinfantry_3-1.png) · [Cuffs](HOL_MDinfantry_3-1-detail.png) · [Weapons](HOL_MDinfantry_3-1-gear.png) · [Map](HOL_MDinfantry_3-1-map.png) |
| KOR_SOF2 | KOR_SOF2_diffuse | Stress | [Body](KOR_SOF2-1.png) · [Cuffs](KOR_SOF2-1-detail.png) · [Weapons](KOR_SOF2-1-gear.png) · [Map](KOR_SOF2-1-map.png) |
| KOR_SOF2 | TAI_SOF2_diffuse | Stress | [Body](KOR_SOF2-2.png) · [Cuffs](KOR_SOF2-2-detail.png) · [Weapons](KOR_SOF2-2-gear.png) · [Map](KOR_SOF2-2-map.png) |
| FRA_MDparatrooper_4_winter | FRA_MDparatrooper_4_diffuse_winter | Stress | [Body](FRA_MDparatrooper_4_winter-1.png) · [Cuffs](FRA_MDparatrooper_4_winter-1-detail.png) · [Weapons](FRA_MDparatrooper_4_winter-1-gear.png) · [Map](FRA_MDparatrooper_4_winter-1-map.png) |
| EUU_MDinfantry_2 | EUU_MDinfantry_2_diffuse | Stress | [Body](EUU_MDinfantry_2-1.png) · [Cuffs](EUU_MDinfantry_2-1-detail.png) · [Weapons](EUU_MDinfantry_2-1-gear.png) · [Map](EUU_MDinfantry_2-1-map.png) |
| FRA_MDinfantry_4 | FRA_MDinfantry_4_diffuse | Stress | [Body](FRA_MDinfantry_4-1.png) · [Cuffs](FRA_MDinfantry_4-1-detail.png) · [Weapons](FRA_MDinfantry_4-1-gear.png) · [Map](FRA_MDinfantry_4-1-map.png) |
| FRA_MDparatrooper_4 | FRA_MDparatrooper_4_diffuse | Stress | [Body](FRA_MDparatrooper_4-1.png) · [Cuffs](FRA_MDparatrooper_4-1-detail.png) · [Weapons](FRA_MDparatrooper_4-1-gear.png) · [Map](FRA_MDparatrooper_4-1-map.png) |
| CAN_MDinfantry_4 | CAN_MDinfantry_4_diffuse | Stress | [Body](CAN_MDinfantry_4-1.png) · [Cuffs](CAN_MDinfantry_4-1-detail.png) · [Weapons](CAN_MDinfantry_4-1-gear.png) · [Map](CAN_MDinfantry_4-1-map.png) |
| CAN_MDinfantry_4_winter | CAN_MDinfantry_4_diffuse_winter | Stress | [Body](CAN_MDinfantry_4_winter-1.png) · [Cuffs](CAN_MDinfantry_4_winter-1-detail.png) · [Weapons](CAN_MDinfantry_4_winter-1-gear.png) · [Map](CAN_MDinfantry_4_winter-1-map.png) |
| HOL_MDinfantry_2 | HOL_MDinfantry_2_diffuse | Stress | [Body](HOL_MDinfantry_2-1.png) · [Cuffs](HOL_MDinfantry_2-1-detail.png) · [Weapons](HOL_MDinfantry_2-1-gear.png) · [Map](HOL_MDinfantry_2-1-map.png) |
| HOL_MDinfantry_2 | HOL_MDinfantry_2_diffuse_desert | Stress | [Body](HOL_MDinfantry_2-2.png) · [Cuffs](HOL_MDinfantry_2-2-detail.png) · [Weapons](HOL_MDinfantry_2-2-gear.png) · [Map](HOL_MDinfantry_2-2-map.png) |
| FRA_MDinfantry_3_winter | FRA_MDinfantry_3_diffuse_winter | Stress | [Body](FRA_MDinfantry_3_winter-1.png) · [Cuffs](FRA_MDinfantry_3_winter-1-detail.png) · [Weapons](FRA_MDinfantry_3_winter-1-gear.png) · [Map](FRA_MDinfantry_3_winter-1-map.png) |
| FRA_MDinfantry_3 | FRA_MDinfantry_3_diffuse | Stress | [Body](FRA_MDinfantry_3-1.png) · [Cuffs](FRA_MDinfantry_3-1-detail.png) · [Weapons](FRA_MDinfantry_3-1-gear.png) · [Map](FRA_MDinfantry_3-1-map.png) |
| FRA_MDinfantry_3 | FRA_MDinfantry_3_diffuse_desert | Stress | [Body](FRA_MDinfantry_3-2.png) · [Cuffs](FRA_MDinfantry_3-2-detail.png) · [Weapons](FRA_MDinfantry_3-2-gear.png) · [Map](FRA_MDinfantry_3-2-map.png) |
| FRA_MDinfantry_3 | FRA_MDinfantry_3_diffuse_desert_alt1 | Stress | [Body](FRA_MDinfantry_3-3.png) · [Cuffs](FRA_MDinfantry_3-3-detail.png) · [Weapons](FRA_MDinfantry_3-3-gear.png) · [Map](FRA_MDinfantry_3-3-map.png) |
| ISR_MDinfantry_4 | ISR_MDinfantry_4_diffuse | Stress | [Body](ISR_MDinfantry_4-1.png) · [Cuffs](ISR_MDinfantry_4-1-detail.png) · [Weapons](ISR_MDinfantry_4-1-gear.png) · [Map](ISR_MDinfantry_4-1-map.png) |
| ISR_MDinfantry_3 | ISR_MDinfantry_3_diffuse | Stress | [Body](ISR_MDinfantry_3-1.png) · [Cuffs](ISR_MDinfantry_3-1-detail.png) · [Weapons](ISR_MDinfantry_3-1-gear.png) · [Map](ISR_MDinfantry_3-1-map.png) |
| GEO_MDinfantry_3 | GEO_MDinfantry_3_diffuse | Stress | [Body](GEO_MDinfantry_3-1.png) · [Cuffs](GEO_MDinfantry_3-1-detail.png) · [Weapons](GEO_MDinfantry_3-1-gear.png) · [Map](GEO_MDinfantry_3-1-map.png) |
| USA_MDparatrooper_2 | USA_MDparatrooper_2_diffuse | Stress | [Body](USA_MDparatrooper_2-1.png) · [Cuffs](USA_MDparatrooper_2-1-detail.png) · [Weapons](USA_MDparatrooper_2-1-gear.png) · [Map](USA_MDparatrooper_2-1-map.png) |
| USA_MDparatrooper_2 | USA_MDparatrooper_2_diffuse_alt1 | Stress | [Body](USA_MDparatrooper_2-2.png) · [Cuffs](USA_MDparatrooper_2-2-detail.png) · [Weapons](USA_MDparatrooper_2-2-gear.png) · [Map](USA_MDparatrooper_2-2-map.png) |
| USA_MDparatrooper_2 | USA_MDparatrooper_2_diffuse_desert | Stress | [Body](USA_MDparatrooper_2-3.png) · [Cuffs](USA_MDparatrooper_2-3-detail.png) · [Weapons](USA_MDparatrooper_2-3-gear.png) · [Map](USA_MDparatrooper_2-3-map.png) |
| USA_MDparatrooper_2 | USA_MDparatrooper_2_diffuse_desert_alt1 | Stress | [Body](USA_MDparatrooper_2-4.png) · [Cuffs](USA_MDparatrooper_2-4-detail.png) · [Weapons](USA_MDparatrooper_2-4-gear.png) · [Map](USA_MDparatrooper_2-4-map.png) |
| USA_MDinfantry_2 | USA_MDinfantry_2_diffuse | Stress | [Body](USA_MDinfantry_2-1.png) · [Cuffs](USA_MDinfantry_2-1-detail.png) · [Weapons](USA_MDinfantry_2-1-gear.png) · [Map](USA_MDinfantry_2-1-map.png) |
| USA_MDinfantry_2 | USA_MDinfantry_2_diffuse_alt1 | Stress | [Body](USA_MDinfantry_2-2.png) · [Cuffs](USA_MDinfantry_2-2-detail.png) · [Weapons](USA_MDinfantry_2-2-gear.png) · [Map](USA_MDinfantry_2-2-map.png) |
| USA_MDinfantry_2 | USA_MDinfantry_2_diffuse_desert | Stress | [Body](USA_MDinfantry_2-3.png) · [Cuffs](USA_MDinfantry_2-3-detail.png) · [Weapons](USA_MDinfantry_2-3-gear.png) · [Map](USA_MDinfantry_2-3-map.png) |
| USA_MDinfantry_2 | USA_MDinfantry_2_diffuse_desert_alt1 | Stress | [Body](USA_MDinfantry_2-4.png) · [Cuffs](USA_MDinfantry_2-4-detail.png) · [Weapons](USA_MDinfantry_2-4-gear.png) · [Map](USA_MDinfantry_2-4-map.png) |
| SOV_MDmarine_5 | SOV_MDmarine_5_diffuse | Stress | [Body](SOV_MDmarine_5-1.png) · [Cuffs](SOV_MDmarine_5-1-detail.png) · [Weapons](SOV_MDmarine_5-1-gear.png) · [Map](SOV_MDmarine_5-1-map.png) |
| SOV_MDmarine_5 | SOV_MDmarine_5_diffuse_winter | Stress | [Body](SOV_MDmarine_5-2.png) · [Cuffs](SOV_MDmarine_5-2-detail.png) · [Weapons](SOV_MDmarine_5-2-gear.png) · [Map](SOV_MDmarine_5-2-map.png) |
| SOV_MDinfantry_5 | SOV_MDinfantry_5_diffuse | Stress | [Body](SOV_MDinfantry_5-1.png) · [Cuffs](SOV_MDinfantry_5-1-detail.png) · [Weapons](SOV_MDinfantry_5-1-gear.png) · [Map](SOV_MDinfantry_5-1-map.png) |
| SOV_MDinfantry_5 | SOV_MDinfantry_5_diffuse_winter | Stress | [Body](SOV_MDinfantry_5-2.png) · [Cuffs](SOV_MDinfantry_5-2-detail.png) · [Weapons](SOV_MDinfantry_5-2-gear.png) · [Map](SOV_MDinfantry_5-2-map.png) |
| POL_MDinfantry_2 | POL_MDinfantry_2_diffuse | Stress | [Body](POL_MDinfantry_2-1.png) · [Cuffs](POL_MDinfantry_2-1-detail.png) · [Weapons](POL_MDinfantry_2-1-gear.png) · [Map](POL_MDinfantry_2-1-map.png) |
| POL_MDinfantry_2 | POL_MDinfantry_2_diffuse_desert | Stress | [Body](POL_MDinfantry_2-2.png) · [Cuffs](POL_MDinfantry_2-2-detail.png) · [Weapons](POL_MDinfantry_2-2-gear.png) · [Map](POL_MDinfantry_2-2-map.png) |
| POL_MDinfantry_3 | POL_MDinfantry_3_diffuse | Stress | [Body](POL_MDinfantry_3-1.png) · [Cuffs](POL_MDinfantry_3-1-detail.png) · [Weapons](POL_MDinfantry_3-1-gear.png) · [Map](POL_MDinfantry_3-1-map.png) |
| POL_MDinfantry_3 | POL_MDinfantry_3_diffuse_desert | Stress | [Body](POL_MDinfantry_3-2.png) · [Cuffs](POL_MDinfantry_3-2-detail.png) · [Weapons](POL_MDinfantry_3-2-gear.png) · [Map](POL_MDinfantry_3-2-map.png) |
| EEU_MDinfantry_4 | EEU_MDinfantry_4_diffuse_desert | Assigned | [Body](EEU_MDinfantry_4-1.png) · [Cuffs](EEU_MDinfantry_4-1-detail.png) · [Weapons](EEU_MDinfantry_4-1-gear.png) · [Map](EEU_MDinfantry_4-1-map.png) |
| EEU_MDinfantry_4 | EEU_MDinfantry_4_diffuse_desert | Stress | [Body](EEU_MDinfantry_4-2.png) · [Cuffs](EEU_MDinfantry_4-2-detail.png) · [Weapons](EEU_MDinfantry_4-2-gear.png) · [Map](EEU_MDinfantry_4-2-map.png) |
| EEU_MDinfantry_4 | EEU_MDinfantry_4_diffuse | Assigned | [Body](EEU_MDinfantry_4-3.png) · [Cuffs](EEU_MDinfantry_4-3-detail.png) · [Weapons](EEU_MDinfantry_4-3-gear.png) · [Map](EEU_MDinfantry_4-3-map.png) |
| EEU_MDinfantry_4 | EEU_MDinfantry_4_diffuse | Stress | [Body](EEU_MDinfantry_4-4.png) · [Cuffs](EEU_MDinfantry_4-4-detail.png) · [Weapons](EEU_MDinfantry_4-4-gear.png) · [Map](EEU_MDinfantry_4-4-map.png) |
| SOV_MDmarine_4 | SOV_MDmarine_4_diffuse | Stress | [Body](SOV_MDmarine_4-1.png) · [Cuffs](SOV_MDmarine_4-1-detail.png) · [Weapons](SOV_MDmarine_4-1-gear.png) · [Map](SOV_MDmarine_4-1-map.png) |
| SOV_MDmarine_4 | SOV_MDinfantry_4_diffuse_desert | Stress | [Body](SOV_MDmarine_4-2.png) · [Cuffs](SOV_MDmarine_4-2-detail.png) · [Weapons](SOV_MDmarine_4-2-gear.png) · [Map](SOV_MDmarine_4-2-map.png) |
| SOV_MDmarine_4 | SOV_MDinfantry_4_diffuse_winter | Stress | [Body](SOV_MDmarine_4-3.png) · [Cuffs](SOV_MDmarine_4-3-detail.png) · [Weapons](SOV_MDmarine_4-3-gear.png) · [Map](SOV_MDmarine_4-3-map.png) |
| UKR_MDseparatist_4 | UKR_MDseparatist_4_diffuse | Assigned | [Body](UKR_MDseparatist_4-1.png) · [Cuffs](UKR_MDseparatist_4-1-detail.png) · [Weapons](UKR_MDseparatist_4-1-gear.png) · [Map](UKR_MDseparatist_4-1-map.png) |
| UKR_MDseparatist_4 | UKR_MDseparatist_4alt1_diffuse | Assigned | [Body](UKR_MDseparatist_4-2.png) · [Cuffs](UKR_MDseparatist_4-2-detail.png) · [Weapons](UKR_MDseparatist_4-2-gear.png) · [Map](UKR_MDseparatist_4-2-map.png) |
| ITA_MDmarines1 | ITA_MDmarines1_diffuse | Assigned | [Body](ITA_MDmarines1-1.png) · [Cuffs](ITA_MDmarines1-1-detail.png) · [Weapons](ITA_MDmarines1-1-gear.png) · [Map](ITA_MDmarines1-1-map.png) |
| AST_MDinfantry_1 | AST_MDinfantry_1_diffuse | Stress | [Body](AST_MDinfantry_1-1.png) · [Cuffs](AST_MDinfantry_1-1-detail.png) · [Weapons](AST_MDinfantry_1-1-gear.png) · [Map](AST_MDinfantry_1-1-map.png) |
| AFG_MDinfantry_2 | AFG_MDinfantry_2_diffuse | Assigned | [Body](AFG_MDinfantry_2-1.png) · [Cuffs](AFG_MDinfantry_2-1-detail.png) · [Weapons](AFG_MDinfantry_2-1-gear.png) · [Map](AFG_MDinfantry_2-1-map.png) |
| AFG_MDinfantry_2 | AFG_MDinfantry_3_diffuse | Assigned | [Body](AFG_MDinfantry_2-2.png) · [Cuffs](AFG_MDinfantry_2-2-detail.png) · [Weapons](AFG_MDinfantry_2-2-gear.png) · [Map](AFG_MDinfantry_2-2-map.png) |
| USA_MDmarine_4 | USA_MDmarine_4_diffuse | Stress | [Body](USA_MDmarine_4-1.png) · [Cuffs](USA_MDmarine_4-1-detail.png) · [Weapons](USA_MDmarine_4-1-gear.png) · [Map](USA_MDmarine_4-1-map.png) |
| USA_MDmarine_4 | USA_MDmarine_4_diffuse_alt1 | Stress | [Body](USA_MDmarine_4-2.png) · [Cuffs](USA_MDmarine_4-2-detail.png) · [Weapons](USA_MDmarine_4-2-gear.png) · [Map](USA_MDmarine_4-2-map.png) |
| USA_MDmarine_4 | USA_MDmarine_4_diffuse_desert | Stress | [Body](USA_MDmarine_4-3.png) · [Cuffs](USA_MDmarine_4-3-detail.png) · [Weapons](USA_MDmarine_4-3-gear.png) · [Map](USA_MDmarine_4-3-map.png) |
| USA_MDmarine_4 | USA_MDmarine_4_diffuse_desert_alt1 | Stress | [Body](USA_MDmarine_4-4.png) · [Cuffs](USA_MDmarine_4-4-detail.png) · [Weapons](USA_MDmarine_4-4-gear.png) · [Map](USA_MDmarine_4-4-map.png) |
| FRA_SOF2 | FRA_SOF2_diffuse | Stress | [Body](FRA_SOF2-1.png) · [Cuffs](FRA_SOF2-1-detail.png) · [Weapons](FRA_SOF2-1-gear.png) · [Map](FRA_SOF2-1-map.png) |
| FRA_SOF2 | FRA_SOF2_diffuse_alt1 | Stress | [Body](FRA_SOF2-2.png) · [Cuffs](FRA_SOF2-2-detail.png) · [Weapons](FRA_SOF2-2-gear.png) · [Map](FRA_SOF2-2-map.png) |
| FRA_SOF2 | FRA_SOF3_diffuse | Stress | [Body](FRA_SOF2-3.png) · [Cuffs](FRA_SOF2-3-detail.png) · [Weapons](FRA_SOF2-3-gear.png) · [Map](FRA_SOF2-3-map.png) |
| FRA_SOF2 | JAP_SOF2_diffuse | Stress | [Body](FRA_SOF2-4.png) · [Cuffs](FRA_SOF2-4-detail.png) · [Weapons](FRA_SOF2-4-gear.png) · [Map](FRA_SOF2-4-map.png) |
| FRA_SOF2 | GEN_SOF2_diffuse | Stress | [Body](FRA_SOF2-5.png) · [Cuffs](FRA_SOF2-5-detail.png) · [Weapons](FRA_SOF2-5-gear.png) · [Map](FRA_SOF2-5-map.png) |
| GER_SOF2 | GER_SOF2_diffuse | Stress | [Body](GER_SOF2-1.png) · [Cuffs](GER_SOF2-1-detail.png) · [Weapons](GER_SOF2-1-gear.png) · [Map](GER_SOF2-1-map.png) |
| JAP_MDinfantry_3 | JAP_MDinfantry_3_diffuse | Stress | [Body](JAP_MDinfantry_3-1.png) · [Cuffs](JAP_MDinfantry_3-1-detail.png) · [Weapons](JAP_MDinfantry_3-1-gear.png) · [Map](JAP_MDinfantry_3-1-map.png) |
| CAN_SOF3 | CAN_SOF3_diffuse | Stress | [Body](CAN_SOF3-1.png) · [Cuffs](CAN_SOF3-1-detail.png) · [Weapons](CAN_SOF3-1-gear.png) · [Map](CAN_SOF3-1-map.png) |
| POL_MDsof_3 | POL_MDsof_3_diffuse | Stress | [Body](POL_MDsof_3-1.png) · [Cuffs](POL_MDsof_3-1-detail.png) · [Weapons](POL_MDsof_3-1-gear.png) · [Map](POL_MDsof_3-1-map.png) |
| JAP_MDparatrooper_2 | JAP_MDparatrooper_2_diffuse | Stress | [Body](JAP_MDparatrooper_2-1.png) · [Cuffs](JAP_MDparatrooper_2-1-detail.png) · [Weapons](JAP_MDparatrooper_2-1-gear.png) · [Map](JAP_MDparatrooper_2-1-map.png) |
| ISR_MDinfantry_2 | ISR_MDinfantry_2_diffuse | Assigned | [Body](ISR_MDinfantry_2-1.png) · [Cuffs](ISR_MDinfantry_2-1-detail.png) · [Weapons](ISR_MDinfantry_2-1-gear.png) · [Map](ISR_MDinfantry_2-1-map.png) |
| ISR_MDparatrooper_2 | ISR_MDparatrooper_2_diffuse | Assigned | [Body](ISR_MDparatrooper_2-1.png) · [Cuffs](ISR_MDparatrooper_2-1-detail.png) · [Weapons](ISR_MDparatrooper_2-1-gear.png) · [Map](ISR_MDparatrooper_2-1-map.png) |
| PER_MDairborne_4 | PER_MDairborne_4_diffuse | Stress | [Body](PER_MDairborne_4-1.png) · [Cuffs](PER_MDairborne_4-1-detail.png) · [Weapons](PER_MDairborne_4-1-gear.png) · [Map](PER_MDairborne_4-1-map.png) |
| PER_MDairborne_4 | PER_MDairborne_4_diffuse_alt1 | Stress | [Body](PER_MDairborne_4-2.png) · [Cuffs](PER_MDairborne_4-2-detail.png) · [Weapons](PER_MDairborne_4-2-gear.png) · [Map](PER_MDairborne_4-2-map.png) |
| PER_MDinfantry_5 | PER_MDinfantry_5_diffuse | Stress | [Body](PER_MDinfantry_5-1.png) · [Cuffs](PER_MDinfantry_5-1-detail.png) · [Weapons](PER_MDinfantry_5-1-gear.png) · [Map](PER_MDinfantry_5-1-map.png) |
| PER_MDinfantry_5 | PER_MDinfantry_5_diffuse_alt1 | Stress | [Body](PER_MDinfantry_5-2.png) · [Cuffs](PER_MDinfantry_5-2-detail.png) · [Weapons](PER_MDinfantry_5-2-gear.png) · [Map](PER_MDinfantry_5-2-map.png) |
| SOV_MDparatrooper_5 | SOV_MDparatrooper_5_diffuse | Stress | [Body](SOV_MDparatrooper_5-1.png) · [Cuffs](SOV_MDparatrooper_5-1-detail.png) · [Weapons](SOV_MDparatrooper_5-1-gear.png) · [Map](SOV_MDparatrooper_5-1-map.png) |
| SOV_MDparatrooper_5 | SOV_MDparatrooper_5_diffuse_winter | Stress | [Body](SOV_MDparatrooper_5-2.png) · [Cuffs](SOV_MDparatrooper_5-2-detail.png) · [Weapons](SOV_MDparatrooper_5-2-gear.png) · [Map](SOV_MDparatrooper_5-2-map.png) |
| JAP_MDparatrooper_3 | JAP_MDparatrooper_3_diffuse | Stress | [Body](JAP_MDparatrooper_3-1.png) · [Cuffs](JAP_MDparatrooper_3-1-detail.png) · [Weapons](JAP_MDparatrooper_3-1-gear.png) · [Map](JAP_MDparatrooper_3-1-map.png) |
