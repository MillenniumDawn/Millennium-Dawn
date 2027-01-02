# Infantry comparisons for 43d44ddad4

Main at `a5e703d3a8d61ac4bbcfb97b5f2521e8007cdf1a` is above the draft at `43d44ddad4f61bf519d2326fc8c7454f0a959532` on each sheet. The GIFs put main on the left.

[Italian winter body, paratrooper paint](ITA_MDmarines3_winter.gif) · [Animated paratrooper](ISR_MDparatrooper_3.gif) · [Mesh costs and caches](measurements.csv) · [Pixel tests](views.csv) · [Wrist crops](wrists.csv) · [Inherited separation](original-defects.csv) · [Earlier grips](history.csv) · [Local bindings](bindings.json) · [Face IDs](shells.json)

The sheets show attack 32, support attack 36 for the grips and belt, attack 32 for cuffs, support attack 0 for the collar and legs, idle 15 for the back, and a synthetic halfway transition. Each GIF plays 34 distinct sampled or blended poses, then reverses. See [each rendered paint](looks.csv) for clip assignment. Paint zero is the sheet. The winter Italian marine mesh uses its paratrooper paint override in the sheet and GIF. Where the selected definition references external clips, a local assignment from another consumer of the same body is a stress test. The 96-pixel map proxy is enlarged. Mesa draws the skin, stored diffuse, tangent-space normal and specular mips with approximate lights, alpha cutoff and right-hand gear. Native animation selection, movement, shadows, material behavior and attachment placement remain unverified.

Every retained triangle has its original corner data in original order. All face IDs are zero-based on main. A cut may be enclosed by more than one shell. The per-body texture column uses the embedded maps and counts their mip bytes once per model. Cache counts are simulated cold per draw. The entity totals include clones and variants, not simultaneous spawns.

On 32 bodies the poses retain separated fingers. Some cuffs are open on main and the draft. The history table compares the oriented position, joint and weight records of hand-influenced faces with `0a6ef7eec9c90ab8753ac1afeb7a5d2ac0ae9440`. No wrist or finger repairs are included. The wrist table uses 200 × 200 stride-one opaque crops of support attack 36. The sources list missing local animations with a leading exclamation mark.

| Comparison | Triangles before | After | Removed | Packed vertices saved | KiB saved |
|---|---:|---:|---:|---:|---:|
| [JAP_MDinfantry_1](JAP_MDinfantry_1.png) | 25,860 | 24,630 | 1,230 | 817 | 78.24 |
| [ITA_MDmarines3_winter](ITA_MDmarines3_winter.png) | 44,046 | 43,072 | 974 | 635 | 61.02 |
| [ITA_MDinfantry3_bersaglieri_winter](ITA_MDinfantry3_bersaglieri_winter.png) | 31,851 | 30,939 | 912 | 584 | 56.31 |
| [ITA_MDinfantry3_bersaglieri](ITA_MDinfantry3_bersaglieri.png) | 30,604 | 29,704 | 900 | 574 | 55.39 |
| [ITA_MDmarines3](ITA_MDmarines3.png) | 41,340 | 40,520 | 820 | 536 | 51.48 |
| [NRY_SOF](NRY_SOF.png) | 26,689 | 25,961 | 728 | 437 | 42.67 |
| [ISR_MDparatrooper_3](ISR_MDparatrooper_3.png) | 32,366 | 31,920 | 446 | 205 | 21.24 |
| [PER_SOF_3](PER_SOF_3.png) | 50,977 | 50,581 | 396 | 172 | 18.08 |
| [SWE_MDinfantry_4](SWE_MDinfantry_4.png) | 37,804 | 37,623 | 181 | 51 | 6.11 |
| [EST_MDinfantry_2](EST_MDinfantry_2.png) | 29,673 | 29,505 | 168 | 111 | 10.64 |
| [SWI_MDinfantry1](SWI_MDinfantry1.png) | 29,133 | 28,969 | 164 | 84 | 8.48 |
| [SWE_MDinfantry_3](SWE_MDinfantry_3.png) | 33,587 | 33,432 | 155 | 56 | 6.19 |
| [TUR_MDinfantry_4](TUR_MDinfantry_4.png) | 32,268 | 32,122 | 146 | 90 | 8.74 |
| [AFR_SOF1](AFR_SOF1.png) | 42,197 | 42,053 | 144 | 50 | 5.59 |
| [GER_SOF1](GER_SOF1.png) | 38,795 | 38,651 | 144 | 50 | 5.59 |
| [SWE_MDinfantry_3_winter](SWE_MDinfantry_3_winter.png) | 34,891 | 34,747 | 144 | 50 | 5.59 |
| [SWE_MDinfantry_4_winter](SWE_MDinfantry_4_winter.png) | 39,270 | 39,145 | 125 | 43 | 4.82 |
| [CHI_MDinfantry_2](CHI_MDinfantry_2.png) | 22,546 | 22,423 | 123 | 67 | 6.68 |
| [CHI_MDparatrooper_2](CHI_MDparatrooper_2.png) | 31,192 | 31,069 | 123 | 67 | 6.68 |
| [JAP_MDparatrooper_1](JAP_MDparatrooper_1.png) | 26,535 | 26,438 | 97 | 67 | 6.37 |
| [POL_MDinfantry_1](POL_MDinfantry_1.png) | 27,279 | 27,183 | 96 | 37 | 4.02 |
| [IRQ_MDinfantry_1](IRQ_MDinfantry_1.png) | 12,948 | 12,864 | 84 | 42 | 4.27 |
| [SOV_MDparatrooper_4](SOV_MDparatrooper_4.png) | 39,212 | 39,129 | 83 | 45 | 4.49 |
| [SOV_MDinfantry_4](SOV_MDinfantry_4.png) | 35,195 | 35,116 | 79 | 77 | 6.94 |
| [AFR_MDinfantry_5](AFR_MDinfantry_5.png) | 24,737 | 24,659 | 78 | 47 | 4.59 |
| [AFR_MDinfantry_6](AFR_MDinfantry_6.png) | 31,844 | 31,768 | 76 | 44 | 4.33 |
| [EEU_MDinfantry_1](EEU_MDinfantry_1.png) | 10,044 | 9,969 | 75 | 37 | 3.77 |
| [GEO_MDinfantry_1](GEO_MDinfantry_1.png) | 10,046 | 9,971 | 75 | 37 | 3.77 |
| [NKO_MDinfantry_4](NKO_MDinfantry_4.png) | 17,016 | 16,945 | 71 | 23 | 2.63 |
| [ASA_MDinfantry_3](ASA_MDinfantry_3.png) | 18,940 | 18,870 | 70 | 76 | 6.76 |
| [ITA_MDparatroopers1](ITA_MDparatroopers1.png) | 18,222 | 18,154 | 68 | 72 | 6.42 |
| [TUR_MDinfantry_2](TUR_MDinfantry_2.png) | 33,010 | 32,947 | 63 | 72 | 6.36 |
| [CHI_MDinfantry_4](CHI_MDinfantry_4.png) | 19,991 | 19,928 | 63 | 20 | 2.30 |
| [CHI_MDSOF4](CHI_MDSOF4.png) | 44,058 | 44,003 | 55 | 9 | 1.35 |
