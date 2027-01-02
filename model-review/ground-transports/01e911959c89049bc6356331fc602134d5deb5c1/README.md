# Ground vehicle comparison gallery

Base `4272142e2697522634adc8a17551b785e6b2ed01`  
Candidate `01e911959c89049bc6356331fc602134d5deb5c1`

Top row is main. Bottom row is the candidate. Each paint links to its own matched pair. The numbers in parentheses are stored DDS payload in KiB for that paint, deduplicated by path within a paint. Textures did not change.

| Model | Triangles | Packed vertices | Mesh KiB | Paints |
|---|---:|---:|---:|---|
| CHI_medium_tank_VT_4 | 13,637 → 13,617 | 21,907 → 21,873 | 1,874.80 → 1,871.91 | [1 (266.72)](CHI_medium_tank_VT_4-0.png) |
| ZTZ88 | 7,642 → 7,640 | 11,176 → 11,166 | 966.60 → 965.79 | [1 (778.72)](ZTZ88-0.png) |
| ZTZ99A | 30,982 → 30,967 | 61,815 → 61,778 | 5,196.28 → 5,193.22 | [1 (778.72)](ZTZ99A-0.png) · [2 (778.72)](ZTZ99A-1.png) |
| CZE_medium_tank_03_T72M4CZ | 7,183 → 7,178 | 15,129 → 15,114 | 1,391.77 → 1,390.43 | [1 (2048.76)](CZE_medium_tank_03_T72M4CZ-0.png) |
| challenger2 | 39,681 → 39,634 | 64,076 → 63,985 | 5,474.87 → 5,467.21 | [1 (778.72)](challenger2-0.png) · [2 (778.72)](challenger2-1.png) |
| KF51 | 29,680 → 29,677 | 40,410 → 40,379 | 3,508.58 → 3,506.12 | [1 (778.72)](KF51-0.png) |
| Leopard2A6 | 31,819 → 31,811 | 63,901 → 63,881 | 5,369.07 → 5,367.41 | [1 (778.72)](Leopard2A6-0.png) · [2 (778.72)](Leopard2A6-1.png) · [3 (778.72)](Leopard2A6-2.png) · [4 (778.72)](Leopard2A6-3.png) · [5 (778.72)](Leopard2A6-4.png) · [6 (778.72)](Leopard2A6-5.png) |
| IRQ_medium_tank_T_55_Enigma | 21,410 → 21,404 | 43,278 → 43,260 | 3,635.40 → 3,633.93 | [1 (277.4)](IRQ_medium_tank_T_55_Enigma-0.png) |
| Type90 | 7,672 → 7,667 | 11,040 → 11,032 | 956.33 → 955.64 | [1 (266.72)](Type90-0.png) |
| RAJ_medium_tank_Arjun | 18,455 → 18,426 | 31,534 → 31,477 | 2,685.19 → 2,680.39 | [1 (320.08)](RAJ_medium_tank_Arjun-0.png) |
| T90early | 9,637 → 9,634 | 16,085 → 16,079 | 1,373.41 → 1,372.91 | [1 (778.72)](T90early-0.png) |
| M1A2SEP | 42,730 → 42,728 | 59,289 → 59,285 | 5,136.62 → 5,136.28 | [1 (1461.39)](M1A2SEP-0.png) · [2 (1461.39)](M1A2SEP-1.png) · [3 (1461.39)](M1A2SEP-2.png) |
| future_tank | 24,211 → 24,207 | 36,423 → 36,345 | 3,133.21 → 3,127.06 | [1 (778.72)](future_tank-0.png) |
| modern_train_1 | 22,638 → 22,536 | 29,884 → 29,812 | 2,601.08 → 2,594.26 | [1 (768.22)](modern_train_1-0.png) |
| geo_ivecoLMV | 2,548 → 2,539 | 3,888 → 3,886 | 365.89 → 365.61 | [1 (853.4)](geo_ivecoLMV-0.png) |
| ivecoLMV | 2,548 → 2,539 | 3,902 → 3,868 | 367.09 → 364.06 | [1 (853.4)](ivecoLMV-0.png) |
| CV9030 | 26,868 → 26,866 | 52,260 → 52,256 | 5,625.13 → 5,624.70 | [1 (778.72)](CV9030-0.png) |
| buffalo | 27,410 → 27,384 | 37,034 → 36,944 | 3,217.73 → 3,210.40 | [1 (309.4)](buffalo-0.png) |
| Zelda | 6,951 → 6,950 | 11,004 → 10,989 | 943.18 → 941.99 | [1 (778.72)](Zelda-0.png) |
| AAVP7 | 10,258 → 10,253 | 15,737 → 15,673 | 1,351.67 → 1,346.61 | [1 (437.39)](AAVP7-0.png) |
| Hummer | 15,083 → 15,055 | 33,490 → 33,490 | 2,795.10 → 2,794.77 | [1 (778.72)](Hummer-0.png) · [2 (778.72)](Hummer-1.png) |
| M113A3 | 6,174 → 6,173 | 10,239 → 10,150 | 874.29 → 867.33 | [1 (778.72)](M113A3-0.png) · [2 (778.72)](M113A3-1.png) · [3 (778.72)](M113A3-2.png) |
| M7A1 | 38,888 → 38,847 | 56,980 → 56,913 | 4,910.35 → 4,904.64 | [1 (1461.39)](M7A1-0.png) |
| MATV | 26,771 → 26,767 | 43,261 → 43,252 | 3,695.42 → 3,694.67 | [1 (608.06)](MATV-0.png) |

## Evidence guide

The Mesa viewer reads the actual mesh files, effective diffuse, tangent-space normal and specular maps, and stored DDS mips. It uses a directional light and alpha cutoff of 0.5. It approximates shading outside HOI4. It does not reproduce engine particles, attached infantry, terrain, shadow filters or the animated track shader.

- [Model measurements](metrics.csv) and [draw records](models.json) include hashes, removed zero-based triangle IDs, shell witnesses, record width, ordering, cold FIFO and LRU sweeps and simulated direct-mapped line fills. In each part, `removed` is the final list. Empty cut lists mark rejected shell candidates. The clearance threshold `eps` is 0.015% of that part’s bounding-box diagonal. Every removal is fully enclosed on the same rigid joint or repeats all ordered packed corners of an earlier triangle.
- [Bindings](bindings.json), [direct attachment references](attachments.csv), [mip checks](dds.json) and [shell opacity checks](alpha.json) cover the model dependencies. The opacity file lists minima over each enclosing surface’s UV bounds plus bilinear taps for textures with some transparent pixels. Keys use model, original draw and shell list index. M7A1 shells 3 to 5 were rejected. The resolver folds the two Iveco names together. Both original declarations were checked separately.
- [Animation audit](motion.json) lists local frame counts and minimum joint determinants. The peak sample maximizes local transform difference from bind. Movement includes a second sample one third into the clip. The transition interpolates idle and movement with a rotation midpoint. Stress applies an extra 87° wheel or rod turn, partial turret rotation and a small body roll where the named joints exist. Hummer, MATV and the train use synthetic local transforms because native clips are external. The train is unconditionally weighted to its root and remains static in those views.
- [Paired renders](screens.csv) include the six standard angles, underside, running gear and upper detail crops, plus 96 px map distance. The [additional sweep](angles.csv) tests another 48 view and pose combinations per mesh with culling enabled and disabled. A row marked `back` culls back faces. A row marked `both` draws both sides. Rows marked `front` draw back faces alone for an interior light-depth diagnostic. Every changed depth there lay behind a closer unchanged front surface. [Silhouette and depth examples](depth.png) use the transition pose.
- [Integrity checks](checks.json) compare triangles, vertices, UV coverage and boundary metrics. [Movement crops](crops.json) compare 256 px side regions with the repository ray screen. Meshes with no local animation are excluded from those crops.
