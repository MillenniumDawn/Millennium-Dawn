# Static map structures

[Main](https://github.com/MillenniumDawn/Millennium-Dawn/commit/a5e703d3a8d61ac4bbcfb97b5f2521e8007cdf1a) compared with [the draft](https://github.com/MillenniumDawn/Millennium-Dawn/commit/294fdcaf4d456ef5653362693ecc6916ac1cf195) for #7289. Kenny directed the work. AI assisted with the implementation and review.

The camera moves around four static models. Main is on the left of each pair in the animation and above the draft in each still. Offline Mesa renders use the original diffuse and normal maps. The cast shadow is a geometry projection onto a plane. The terrain test clips the model against a flat or sloping plane. Neither substitutes for native lighting, a fresh campaign or terrain placement checks.

![Rotating camera over all four models](orbit.gif)

## Measurements

[Per-model data](review.json) includes SHA-256 hashes, source face indices, before and after geometry and DDS byte counts, simulated FIFO and LRU cache misses per draw, Blender BVH intersection shares and 714 paired camera and crop comparisons before GIF encoding. Cache figures assume one cold submission per draw. The per-triangle miss ratio increases slightly for the city and bunker even as their absolute misses fall.

The city block has two overlapping building draws with the same opaque material. Each of the 55 removed triangles in the second draw has a retained first-draw match, down to the corner bytes after cyclic rotation. The road draw is unchanged. MD's component count goes from 57 to 66 because some duplicate islands split within the second draw. The combined surface keeps every unique oriented triangle and its original 52 boundary edges. The remaining 178 duplicate faces include boundaries and overlaps where removal was less certain.

The port, factory and bunker keep the original vertex records used by the new triangles. The edits list identifies each source patch, its perimeter and its replacement triangles using the original indices. The comparison field gives maximum per-component interpolation differences at the vertices of intersecting projected triangles in the order XYZ, UV, normal XYZ, tangent XYZW. Position is divided by the model diagonal. The largest UV component difference was 0.00002086, about 0.011 texel on the factory diffuse. Five factory boundary pairs became five straight edges. The port and bunker retained their original boundary edges. The BVH share for the port moved from 43.80% to 43.87% after retriangulation, within MD's gate.

The 1024 px checks use the six MD cameras plus underside, low, oblique, roof, projected shadow and ground views. The comparison keys give view, culling and normal preview flags. Other keys specify azimuth, elevation and size, a patch index with camera angles, or an orbit frame. No silhouette pixels changed. The maximum RGB channel change was 2/255. The independent reviewer also checked 360 randomized views spanning 21,528,921 covered pixels and found no silhouette changes, color differences above 3/255 or depth differences above 0.00001. This is sampled offline evidence. Native shaders, snow, particles, actual placement, performance and in-game appearance remain unverified.

## City block

![City before and after](western_buildings_4_04.png)

## Port

![Port before and after](navalbase_01.png)

## Factory

![Factory before and after](factory.png)

## Bunker

![Bunker before and after](bunker.png)
