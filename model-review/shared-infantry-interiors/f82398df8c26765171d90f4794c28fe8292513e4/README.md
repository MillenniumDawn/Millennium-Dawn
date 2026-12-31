# Infantry interiors, group 3

Each image shows main `36c338dcf12ec4bfe3385d6f3a1d66f4cb351cee` above draft `f82398df8c26765171d90f4794c28fe8292513e4`. These offline comparisons use only mod assets. Every saved pair has identical model pixels.

| Body | Triangles | Packed vertices | Body DDS KiB on either side | Matched views |
|---|---:|---:|---:|---|
| AFR_SOF1 | 43,791 → 42,197 | 38,919 → 37,939 | 1,461.4 | [Paint 1](view-180-1.png) · [Grip](gear-180.png) |
| USA_MDinfantry_1 | 32,297 → 31,637 | 25,977 → 25,597 | 4,533.5 | [Paint 1](view-19-1.png) · [Paint 2](view-19-2.png) · [Paint 3](view-19-3.png) · [Paint 4](view-19-4.png) · [Paint 5](view-19-5.png) · [Paint 6](view-19-6.png) · [Grip](gear-19.png) |
| USA_MDinfantry_1winter | 33,721 → 33,061 | 26,777 → 26,397 | 1,802.8 | [Paint 1](view-52-1.png) · [Paint 2](view-52-2.png) · [Grip](gear-52.png) |
| Generic_MDinfantry1 | 29,726 → 29,067 | 23,789 → 23,408 | 1,461.4 | [Paint 1](view-02-1.png) · [Paint 2](view-02-2.png) · [Grip](gear-02.png) |
| BRA_MDinfantry_2 | 30,950 → 30,291 | 24,571 → 24,191 | 778.7 | [Paint 1](view-64-1.png) · [Grip](gear-64.png) |
| AFR_MDinfantry_4 | 33,942 → 33,283 | 26,420 → 26,040 | 778.7 | [Paint 1](view-94-1.png) · [Grip](gear-94.png) |
| MID_MDinfantry_4 | 29,232 → 28,575 | 23,223 → 22,844 | 2,826.8 | [Paint 1](view-14-1.png) · [Paint 2](view-14-2.png) · [Paint 3](view-14-3.png) · [Paint 4](view-14-4.png) · [Grip](gear-14.png) |
| EGY_MDinfantry_2 | 32,138 → 31,484 | 25,744 → 25,370 | 778.7 | [Paint 1](view-30-1.png) · [Grip](gear-30.png) |
| BRA_MDinfantry_1 | 28,502 → 27,852 | 22,812 → 22,437 | 2,826.8 | [Paint 1](view-03-1.png) · [Paint 2](view-03-2.png) · [Paint 3](view-03-3.png) · [Paint 4](view-03-4.png) · [Grip](gear-03.png) |
| CAN_MDinfantry_3 | 47,378 → 46,820 | 36,748 → 36,375 | 1,120.1 | [Paint 1](view-135-1.png) · [Grip](gear-135.png) |
| CAN_MDinfantry_1 | 29,803 → 29,250 | 22,647 → 22,310 | 1,461.4 | [Paint 1](view-35-1.png) · [Paint 2](view-35-2.png) · [Grip](gear-35.png) |
| CAN_MDinfantry_1_winter | 31,069 → 30,516 | 23,347 → 23,010 | 778.7 | [Paint 1](view-96-1.png) · [Grip](gear-96.png) |
| CAN_MDinfantry_3_winter | 38,713 → 38,200 | 30,401 → 30,038 | 1,120.1 | [Paint 1](view-137-1.png) · [Grip](gear-137.png) |
| CAN_MDinfantry_3_desert | 38,678 → 38,166 | 30,644 → 30,284 | 1,120.1 | [Paint 1](view-136-1.png) · [Grip](gear-136.png) |
| AFR_MDinfantry_6 | 32,334 → 31,844 | 28,783 → 28,434 | 1,461.4 | [Paint 1](view-89-1.png) · [Grip](gear-89.png) |
| MID_MDinfantry_3 | 15,977 → 15,489 | 14,542 → 14,096 | 2,144.1 | [Paint 1](view-09-1.png) · [Paint 2](view-09-2.png) · [Paint 3](view-09-3.png) · [Grip](gear-09.png) |
| TUN_MDinfantry_1 | 16,026 → 15,538 | 14,566 → 14,120 | 778.7 | [Paint 1](view-80-1.png) · [Grip](gear-80.png) |
| AFR_MDinfantry_3 | 18,308 → 17,820 | 15,629 → 15,183 | 778.7 | [Paint 1](view-112-1.png) · [Grip](gear-112.png) |
| SAM_MDinfantry_2 | 16,183 → 15,695 | 14,763 → 14,317 | 778.7 | [Paint 1](view-153-1.png) · [Grip](gear-153.png) |
| AFR_MDinfantry_5 | 25,188 → 24,737 | 21,138 → 20,796 | 1,461.4 | [Paint 1](view-132-1.png) · [Grip](gear-132.png) |
| SAM_MDinfantry_4 | 22,475 → 22,077 | 19,454 → 19,072 | 1,461.4 | [Paint 1](view-82-1.png) · [Grip](gear-82.png) |

## How to read the comparisons

- [Body paints](paints.csv) use stored diffuse, normal and specular DDS levels. Costs count each mapped file once per body across its variants, so different bodies can count a shared map again. 1 of 37 paint comparisons use a stress pose because the mod lacks a matching local clip on that paint route. The remaining sheets use assigned clips. [Weapon previews](gear.csv) place one resolved weapon on each body's right-hand joint in three assigned frames. Engine visibility and state transitions need an in-game check.
- [Visibility](screens.csv) compares 1,890 pairs across six directions at 96 and 640 pixels with culling, and at 320 pixels with both sides drawn. Bind, idle 15, attack 32 and support 0 and 36 have identical depth, source triangle and barycentric samples. [Wrist crops](pose.csv) use the repository pose command at stride one. [Bindings](bindings.json) include local clip paths and missing external clips.
- [Measurements](measurements.csv) include the mesh-check embedded DDS bytes and the resolved body costs under `texture_bytes_each`. Cold FIFO and LRU misses use ten capacities from 8 to 256. Fetch models an 80-byte record in a direct-mapped 128 KiB cache with 64-byte lines. [Independent checks](verified.csv) include alternate fetch capacities and geometric signatures. [Motion](motion.csv) covers 7,854 sampled rigid transforms across all assigned local frames. Only the listed poses were rendered. No native timing was measured.
- [Enclosures](enclosures.json) lists pairs of zero-based source triangle lists per body. The first list forms an unchanged closed shell, the second lists the removed triangles inside it. Both use the same single back_mid joint at full weight. The independent check tested signed winding and triangle separation. The cuts add 4,042 internal boundary edges. Total open-edge length stays within the repository tolerance on every body. All bodies remain above 5,000 triangles.
