# Four wheeled vehicles

Each pair shows main `5454a57d35ecde71b7651fabb0cc09c3bc9f95ca` above draft `fa7069b54bdb98fc26389075cf03dfe8574d7ff3`. The [VBCI 2 and SX2190](comparison-1.png) and [Boxer and LAV-25](comparison-2.png) panels pair a front view, a full-resolution wheel crop, an underside view and a 96 px map proxy. These are offline Mesa renders from mod data.

| Paint | Rest | Idle | Movement | Attack |
|---|---|---|---|---|
| VBCI 2 | [Bind](vbci2_entity-bind.png) | [15](vbci2_entity-idle15.png) | [9](vbci2_entity-move9.png), [27](vbci2_entity-move27.png) | [32](vbci2_entity-attack32.png) |
| SX2190 | [Bind](chi_truck_sx2190_mesh_entity-bind.png) | [15](chi_truck_sx2190_mesh_entity-idle15.png) | [9](chi_truck_sx2190_mesh_entity-move9.png), [27](chi_truck_sx2190_mesh_entity-move27.png) | Uses idle |
| Boxer | [Bind](boxer_vehicle_entity-bind.png) | [15](boxer_vehicle_entity-idle15.png) | [9](boxer_vehicle_entity-move9.png), [27](boxer_vehicle_entity-move27.png) | Uses idle |
| LAV-25 | [Bind](lav25_vehicle_entity-bind.png) | [15](lav25_vehicle_entity-idle15.png) | [9](lav25_vehicle_entity-move9.png), [27](lav25_vehicle_entity-move27.png) | [32](lav25_vehicle_entity-attack32.png) |
| LAV-25 Australia | [Bind](ast_lav25_vehicle_entity-bind.png) | [15](ast_lav25_vehicle_entity-idle15.png) | [9](ast_lav25_vehicle_entity-move9.png), [27](ast_lav25_vehicle_entity-move27.png) | [32](ast_lav25_vehicle_entity-attack32.png) |

## Geometry and movement

[Models](models.json) lists both SHA-256 values, counts, original face indices removed and per-draw simulations. Only the four rendered streams change. Every surviving triangle keeps all three 80-byte records in order. Replacing those mesh arrays with their source versions restores the original files byte for byte.

[Enclosures](enclosures.json) maps 540 interior triangles to 32 intact outward-wound surfaces by zero-based source face index. Each shell has oppositely paired edges at exact positions. A winding of one at an interior sample and strict separating axes between each cut triangle and every shell triangle keep the entire triangle inside. The clearance threshold is 0.01% of the model diagonal. Every corner in a cut and its shell is rigid on the same joint in the same draw. This protects the cut through any shared nonsingular rigid motion. The repository's 512-direction escape test rejected four extra VBCI 2 candidates. The 289-view restore pass checked both culling modes. The other 307 removals were later LAV-25 copies with all three full records identical in order to retained triangles.

[Motion](motion.csv) records the determinant range across all joints for all 1,428 assigned clip samples, with locator counts. [Direct attachments](attachments.csv) lists 272 source lines without expanding clones. [Bindings](bindings.json) records main's five entity routes with clips, scales, locators and materials. The draft resolved identically except for mesh hashes and lengths. [Stored levels](mips.json) covers 124 mip levels from 13 unchanged DDS files. All five diffuse chains are opaque.

## Validation

[All 552 image pairs](screens.csv) matched in RGB and depth. Each pose used the six repository angles plus a low cabin view and an underside view. The same source camera was used for 1024 and 96 px with back faces culled and 384 px with both sides drawn. Lighting approximates the shader using diffuse, normal and specular DDS data. The pose sheets show thumbnails of the 1024 px pass. The repository pose command also compared a 256 px side crop in movement frame 9.

The [SX2190](sx2190-checks.json) and [Boxer](boxer-checks.json) gain 174 and 46 internal boundary edges. [VBCI 2](VBCI2-checks.json) and [LAV-25](lav25-checks.json) lose 126 and two respectively. All open-edge lengths stay within the review tolerance. The skin seam diagnostics count lost corners and groups as vertices disappear or identical records are shared. Every surviving corner retains the original weights and other attributes. All four remain above the 5,000 triangle target.

## Cost per draw

[Stage comparisons](ablation.csv) use a cold cache for each rendered draw. There is one draw per file. Count each mesh once across paints. The cuts stage retains original IDs. Compact removes unused records in original order. Weld shares identical complete records. The draft uses source order for VBCI 2 and first-use packing elsewhere. All stages preserve surviving face order.

| Stage | Triangles | LRU16 misses | Misses per triangle | 64-byte fetch fills |
|---|---:|---:|---:|---:|
| Main | 75,427 | 157,955 | 2.09414 | 197,034 |
| Remove faces and compact | 74,580 | 155,718 | 2.08793 | 194,265 |
| Share identical records and pack | 74,580 | 155,060 | 2.07911 | 193,343 |

The reductions are 2,237 LRU16 misses from cutting and 658 from reuse. Renumbering alone has no effect on LRU misses. Fetch uses an aligned 80-byte vertex stream and a direct-mapped 128 KiB cache. The 25 profiles per mesh cover 10 FIFO and LRU capacities and five fetch capacities. These are simulations. Native timing, campaign selector and map behavior, motorized parent placement, particles, shadows and transitions still require HOI4. The parent motorized frame mesh is external to this checkout.
