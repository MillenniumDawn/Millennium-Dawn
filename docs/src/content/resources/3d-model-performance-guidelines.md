---
title: 3D Model Performance Guidelines
description: Mesh, texture, triangle, and redistribution requirements for Millennium Dawn 3D models
---

Build for a mid-range laptop, not a NASA supercomputer. These budgets are targets, not laws. If an asset genuinely needs to exceed a budget, ask a CM (DROID, Bird, or Doolittle) before you start, not after it is finished. For on-map models, consult with a CM.

## Permissions and Redistribution

Use only models for which you have express permission from the rights holder or a license that allows use in Millennium Dawn and redistribution, including through our public GitHub repository. This also applies to the model's textures and any modified versions you distribute. Being able to download or purchase an asset does not by itself grant redistribution rights.

Provide the source, creator, and license or written permission when submitting an asset. If redistribution rights are unclear, ask a CM before using it. Do not submit an asset whose terms prohibit public redistribution.

## Why This Matters

- Every model is multiplied. Unit models are drawn repeatedly for visible divisions, ships, and aircraft. A model that costs three times more can be felt hundreds of times over in a late-game world war.
- MD is already heavy. The mod adds many unit, ship, and aircraft models beyond vanilla, so every new asset has to justify its cost.
- Players' hardware varies. Budget for a mid-range laptop.
- The cost is more than polygons. Texture size, material count, bones, attachments, and particles all add up. Any one of them can sink an otherwise lean model.

## Mesh

- Never export the high-poly mesh. Bake its detail into a normal map and ship only the retopologized low-poly mesh.
- Apply or remove Subdivision modifiers. A forgotten Subdivision modifier can quadruple the triangle count at export.
- Delete faces nobody sees. Undersides of vehicles, hull interiors, and faces hidden inside other parts cost the same as visible ones.
- Merge duplicate vertices. Run Merge by Distance before export to remove doubled vertices from mirroring and booleans.
- Use triangles or quads, not n-gons. N-gons triangulate unpredictably on export and can produce shading errors.
- Keep geometry manifold where needed for baking. Fix unintended holes and remove stray internal faces that cause baking errors or waste triangles.
- Use one object and one material where possible. Separate meshes or materials add draw calls, so join parts unless they need to animate independently.
- Apply transforms before export. Use Ctrl+A on location, rotation, and scale, with -Y forward and +Z up, so the model does not need a giant scale value in the `.gfx` file.

## Textures

- Default to 1024×1024. This covers infantry, vehicles, and aircraft. Small attachments and props should use 512×512 or smaller.
- Use power-of-two sizes only: 256, 512, 1024, or 2048. This lets the engine compress and mipmap them correctly. Nothing goes above 2048.
- Save as compressed DDS with mipmaps. Use DXT1/BC1 for maps without meaningful alpha and DXT5/BC3 where alpha carries data. Never ship uncompressed DDS for 3D model textures.
- Use the legacy DDS header. The DX10 header is not supported, so do not save BC7 or any format your exporter labels sRGB.
- Give every texture a unique file name. A mesh stores only the name, and the game looks it up anywhere under `gfx/`, so two different textures with one name collide.
- Pack channels correctly. Follow the Clausewitz layout: normal X/Y in R and A of the normal map; specular in G, metalness in B, and gloss in A of the specular map. This avoids extra textures.
- Reuse textures across variants. Country camouflage variants should share the mesh, normal map, and specular map, swapping only the diffuse texture.
- Share atlases for families of models. Related vehicles or ships can share one texture set instead of each loading its own.
- Do not waste UV space. Large empty areas in the UV layout are paid-for pixels. Pack islands efficiently, leaving padding for mipmaps, before raising the resolution.

## Triangle Limits

Count triangles in the exported low-poly mesh, not faces in the source model. Collision meshes do not count.

| Model Type       | Triangle Target |
| ---------------- | --------------- |
| Weapons          | 2,000           |
| Armor & Vehicles | 5,000           |
| Ships            | 8,000           |
| Aircraft         | 6,000           |
| Infantry         | 5,000           |

## Mesh Data

A bad export or a converted model can carry broken data that a 3D tool does not show. The checks below catch each of these.

- Every normal and tangent has length 1. None is zero or invalid.
- No triangle has zero area.
- On a skinned mesh, every vertex is weighted to a bone, its weights sum to 1, and every bone index exists in the skeleton.
- Every rendered material names its diffuse, normal, and specular texture, and each name matches one file. No other art under `gfx/` uses the same file name.

## Checking a Model

Run the audit on the folder you worked in. It reports broken mesh data, triangle counts over the target, and textures that are uncompressed, lack mipmaps, are not power-of-two, or exceed 2048. Broken mesh data blocks commits. Wrong DDS formats and missing mipmaps block commits and pull requests that change those textures. Triangle counts and texture sizes only warn at commit time.

```bash
python3 tools/assets/audit_models.py gfx/models/units/tanks/SOV
```

Fix what it finds with the tools below. The mesh tool takes mesh files, never folders, and prints what would change until you add `--write`.

```bash
# Repair normals, tangents, and bone weights. No vertex moves.
python3 tools/assets/optimize_mesh.py --repair-only --write gfx/models/units/tanks/SOV/T72A.mesh

# Also remove triangles, toward the target for the model's folder
python3 tools/assets/optimize_mesh.py --write gfx/models/units/tanks/SOV/T72A.mesh

# Compress the textures and add mipmaps
python3 tools/assets/dds_standardize.py --fix --write gfx/models/units/tanks/SOV

# Check that every material finds its textures
python3 tools/validation/validate_mesh_textures.py --no-color
```

- **Repair** is safe for the shape: positions, UVs, and valid data stay exactly as they were.
- **Simplifying** keeps every surviving vertex in place and keeps the result within 1% of the model's size, so thin parts such as antennas survive. It leaves meshes under 1,000 triangles alone. It can stop above the target when the guard would be broken.
- **`--max-triangles N`** is the last resort for a model still over `N`. It cuts every part in proportion and can stretch textures on boxy models.
- Compressing a texture is lossy. Adding mipmaps is not: the full-size image is kept as it is.

Work on one model at a time and look at each result in game before you commit it. Do not run these tools over the whole model tree.

## Assisted Pipeline

`tools/assets/optimise_models.py` runs the steps above in batches of five models. It needs Blender.

1. It cuts each model in a work folder. `gfx/` stays untouched. The cut aims at the limit, which is the budget plus 10%. When you apply a result over the budget, the tool says so.
2. Blender renders each model before and after, from six fixed angles, with and without wireframe, plus a large side close-up. The views cover both sides and a steep top-down angle. Blender hides back faces so you can spot holes that only a back face covered.
3. Each model gets one picture with the renders, the measurements, and the review gate result.
4. You look at the picture and decide whether to apply the result.
5. Applied models are copied into `gfx/`. Then the integrity check and the audit run. A result that changed since it was rendered, or that fails the review gate, is not applied.

The measurements are:

- **Silhouette overlap** per view. Below 0.9 usually means a part is lost or has moved.
- **Image similarity (SSIM)**.
- **Surface distance** in both directions.
- **Bounding box drift**.
- **Topology checks**, as in Blender's 3D-Print Toolbox: holes, non-manifold or flipped edges, and duplicate, degenerate, or loose geometry.
- **UV checks**: UVs out of bounds, and texture stretch.
- **Weight**: GPU vertices, vertices per triangle, inverted faces, duplicate faces, texture memory, and how much of the texture the UVs use.

A review gate blocks a result that:

- is more than 10% over budget,
- has more open edges than the original,
- stretches the texture more than half again as much as the original, which paints gaps or zigzags onto closed faces,
- has a different outline up close: all six views are rendered at 1024 pixels and compared cell by cell, and spots that differ get red boxes,
- has parts cutting through each other. This uses a Blender BVH overlap test.
  - A cut mesh may not cut through itself more than its original, since most originals are built from overlapping pieces.
  - A mesh rebuilt from scratch must be one clean shell: at most 2% of its surface may cut through other faces.
- adds GPU vertices, duplicate faces, or texture memory. The gate also fails if a named texture is missing or unreadable.
- adds inverted faces numbering more than 0.2% of the result's triangles.

### Checking a Model Made Another Way

A mesh made in Blender, rebaked, or cut by your own script gets the same weight and integrity checks with `check`. It needs no Blender. It looks up the textures each mesh names, next to the mesh first and then under `gfx/`, so put a new texture next to the new mesh.

```bash
python3 tools/assets/optimise_models.py check gfx/models/units/HACS/HACS_BF38.mesh work/HACS_BF38.mesh
```

It prints triangles, GPU vertices, vertices per triangle, inverted and duplicate faces, texture use and texture memory, before and after, then every failure. Passing `check` does not replace the renders: look at the model too.

The scripts are `tools/assets/optimise_models.py`, `blender_pdx.py`, `mesh_pack.py`, and `mesh_review.py`.

## Cutting an Existing Model

Most of the models over budget came from outside the team and are not worth rebuilding by hand. These rules come from the cuts done for issue #7289 and the reviews of them.

### What Counts as Weight

Triangles are only one part of the cost. A cut that lowers triangles but raises any of these is heavier in game:

- **GPU vertices.** A vertex is split wherever its faces disagree on UVs or normals, and every split vertex is drawn on its own. A cut that gives each triangle its own UV island can end up with more vertices than the original. Aim for fewer than 1.5 vertices per triangle.
- **Texture memory.** A 2048 texture with mipmaps takes four times the memory of a 1024 one. A new UV layout that leaves most of the texture empty pays for pixels nobody sees.
- **Faces that show nothing.** Interiors, faces inside other parts and doubled faces cost the same as visible ones.

### Pick the Route

Try these in order and stop at the first that looks right.

1. **The assisted pipeline.** It works for most vehicles, ships and planes with clean, connected geometry.
2. **Remove hidden faces only.** Many models carry interiors that no camera can see. The tool keeps faces hidden only by back faces because they can show when back-face culling is on. See **Removing Hidden Faces** below.
3. **Cut each piece on its own.** Infantry and kitbashed models are built from many overlapping pieces, and a single cut tears them at the joins. Cut each connected piece separately and give the pieces that matter more triangles.
4. **Rebuild and rebake.** Remesh the model, then bake its old texture onto new UVs. Use this only when the other routes fail. Keep the texture at the size the original had, and check the result with `check` for vertices and texture memory.

### Removing Hidden Faces

Run this before any other cut. It prints what would go until you add `--write`, and it needs the `mesh` group.

```bash
python3 tools/assets/mesh_interiors.py gfx/models/units/vehicles/USA/MATV.mesh
python3 tools/assets/mesh_interiors.py --write gfx/models/units/vehicles/USA/MATV.mesh
```

On a skinned model, the tool tests faces attached entirely to one bone against others on that same bone in the same part. It keeps faces with blended vertices. After the ray test it checks the original from 289 views and puts back removed faces it sees. Sampling can still miss a narrow gap, so render the result too. A cut can leave open edges where hidden faces met visible ones. If the gate flags them, check that the renders match the original and explain the finding in the pull request.

### Keep These Whole

Players notice damage in these places first. Keep them whole or give them extra triangles, even if the model ends up over budget. Say so in the pull request.

- Faces, mouths, hands, and helmet rims.
- Thin parts such as barrels, antennas, headset booms and cables.
- Layered gear such as armor plates, helmet covers and masks. If you cut the piece underneath, it shows through the piece on top.

On a skinned model, remove a hidden face only when it stays hidden in every animation frame, not just in the rest pose.

### Check Animated Seams

Keep the higher-fidelity piece when a cut leaves daylight through clothing or separates a hand in motion. A small wrist can disappear while the whole silhouette still matches closely. A defect can also be present in the original.

1. Save the **pre-optimization source**, **shipping model**, **current PR head** and **proposed repair** separately. Record their commits. Resolve each entity's mesh, material overrides, clips, attachment nodes and scale in its own tree. Verify diffuse, normal and specular maps, alpha channels and stored mip levels. Report ambiguous or missing references.
2. Start with a few high-flexion frames. Include both sides of a grip, idle, movement, standing attack, kneeling support attack and transitions. For the modern infantry clips try zero-based support attack samples 0 and 36, attack 32 and idle 15. Use the actual assigned clips where available. Label a substituted pose as a stress test.
3. Match framing, lighting, culling, resolution and mip sampling within each row. Compare all six review views, including both sides and above, at normal map zoom and close up. Look into both cuffs. Check fingers, palms, wrists, sleeve linings, armpits, collar, neck, vest edges, straps, bent knees and boots. Turn equipment off to expose occluded gaps, then attach the correct gear to check the grip and clipping.
4. Compare opaque masks on a contrasting background with textured renders. If a gap disappears with culling off, inspect face orientation and missing front surfaces. If it appears only with materials, check alpha, UVs and overrides. An open grip, space between fingers or a separate clothing layer can be intentional. Inspect coincident corners that separate in motion and vertices weighted to animated equipment sockets. Preserve valid UV splits and opposite-winding pairs. Avoid filling openings indiscriminately.
5. Restore damaged pieces from source or repair the proven seam locally. Verify winding, normals, tangents, UVs, joint indices, normalized weights, skeleton, animation links, attachment transforms and LODs. Repeat the same crops and map views. Reject new clipping or shading defects. Include before and after images, local pixel counts and the geometry and texture costs in the PR.

#### Screen One Pose

With the mesh and analysis dependencies installed, run this read-only command on extracted files. Put the original first so all comparisons use its posed camera.

```bash
python3 tools/assets/optimise_models.py pose modern_infantry_support_attack.anim 0 source.mesh main.mesh current.mesh repair.mesh --view front
```

The first pass samples every fourth pixel on a 1024 × 1024 frame. Recheck a reported area by adding `--crop 704 324 761 397` for the raised wrist of `MID_MDinfantry_6` in this pose. Coordinates start at the top left. Right and bottom are exclusive. Choose fresh bounds for a different model, view or sample.

- `lost` counts source hits that became background. `gained` counts the reverse. Compare both counts with the exposed areas in `loss_regions`. A displaced surface can increase both.
- `enclosed_background` and `isolated_foreground` also run on the source. Inspect these regions even when the two versions match. `backface_only` counts misses that hit geometry with culling off.
- `separated_corners` and `distorted_face_edges` cover the whole posed mesh, even for a crop. They can flag layered clothing. Removed vertices leave no pair to compare, so zero splits cannot clear a visible hole.

These are **advisory** opaque geometry checks. They omit textures, attachments, shader behavior and animation blending. Keep the regular review gates and verify the result in a fresh game before accepting it.

### Before You Open the Pull Request

- `check` passes, or the pull request explains each failure.
- You looked at the renders from all six views with back faces hidden, and at close-ups of the places in **Keep These Whole**.
- For an animated model, you looked at posed frames, not only the rest pose.
- The pull request body lists triangles, GPU vertices and texture memory, before and after.

The game is assumed to skip back faces, as the review renders do. This has not yet been checked in game. If you see a hole in game that the renders did not show, report it.

### When You Touch a Model

Do all of these in the same change, so the model is not opened twice. It does not matter whether a person, an AI remodel, or the scripted cut makes the new mesh. It is done when it meets the budget and passes the review gate.

- **Textures:** cap them at 512 px for weapons and attachments and 1024 px for everything else. Run `python3 tools/assets/dds_standardize.py --fix --max-size 512 <textures>` (or `1024`), then add `--write`.
- **Variants:** a family of variants shares one mesh. Point each variant entity's `pdxmesh` at it and delete the old meshes. Small cosmetic parts, such as a suppressor, may be dropped.
- **Flat maps:** point flat normal and specular maps at the shared files from `gfx/models/README.md` (`basic_normal.dds` and `basic_specular.dds` for units). Delete the old copy when nothing else uses it.

The numbers these tools use live in `tools/assets/model_standards.py`. Change that file and this page together.

See [Art Standards](/dev-resources/art-standards/) for file placement and naming.
