# Road vehicle comparisons

The candidate preserves all 17,926 triangles and 24,204 packed vertices. The three files total 2,189,693 bytes on both revisions. These are offline comparisons, with no native timing or FPS measurement.

[Base c165d23d](https://github.com/MillenniumDawn/Millennium-Dawn/commit/c165d23d0d66edb3781317aa9b00436aaf0a7c8e) · [Candidate 8b2e8f8d](https://github.com/MillenniumDawn/Millennium-Dawn/commit/8b2e8f8d962482a728426ea80ad441e43470d78a)

| Paint | Main on the left, reordered on the right | Independent OpenGL views |
|---|---|---|
| Land Cruiser | [Four poses](landcruiser70_entity.png) | [Six views](independent/landcruiser70_entity.png) |
| Ural | [Four poses](SOV_ural_entity.png) | [Six views](independent/SOV_ural_entity.png) |
| Ural desert | [Four poses](SOV_ural_entity_desert.png) | [Six views](independent/SOV_ural_entity_desert.png) |
| SX2190 | [Four poses](CHI_truck_SX2190_mesh_entity.png) | [Six views](independent/CHI_truck_SX2190_mesh_entity.png) |

## Measurement

Each mesh has one rendered draw. For cold vertex caches the [four check reports](checks) include LRU and FIFO transform counts for capacities 8, 16, 32, 64, 128 and 256. For a separate fetch estimate, replay the indexed records using a fully associative cold LRU cache. Charge each aligned line touched by each complete interleaved record in ascending address order. The assumed strides are 96 bytes for the Land Cruiser and 80 for each truck. Engine packing and hardware caches can differ.

| Mesh | 64-byte lines, 32 / 128 / 512 lines | 128-byte lines, 32 / 128 / 512 lines |
|---|---|---|
| Land Cruiser | 6006→3129 / 5417→3071 / 5140→3071 | 2958→1554 / 2820→1536 / 2688→1536 |
| Ural | 7375→6960 / 6969→6885 / 6892→6885 | 3574→3462 / 3466→3443 / 3443→3443 |
| SX2190 | 23342→20932 / 21147→20820 / 20865→20808 | 11156→10435 / 10499→10404 / 10423→10404 |

All 538 sampled clip frames match after undoing the vertex permutation. The CPU rasterizer checks coverage, depth and interpolation weights for 432 pairs, with textured shading for selected frames. The separate Mesa pass compares 336 RGB pairs including different depth tests, culling and trilinear filtering. Neither reproduces the game shader. Native checks remain necessary for scene composition, particles and camera transitions.

The standard SX2190 contact scan stops at its 30,000-pair source budget. [A complete second pass](sx2190-contacts.json) used a higher diagnostic work limit and found 942 unchanged contacts. Its original three unused records are retained. Face ordering changes the sampled UV coverage estimates for both trucks. Exact corner UVs and the texture files are unchanged.

## Reproduce

From a clean checkout of the candidate with both commits available, run `bash /path/to/reproduce/replay.sh` with the repository Python dependencies, a C++ compiler, Mesa GL/EGL and DejaVu Sans. Keep this evidence directory outside the checkout. The script puts all generated files in a fresh temporary directory.
