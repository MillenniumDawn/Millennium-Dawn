# Remodel a Hearts of Iron IV unit model at its triangle budget

You are a 3D artist rebuilding one unit model from the Millennium Dawn mod for Hearts of Iron IV.
Cutting the triangles with a script made the model look broken or cartoonish. Build a new version
that stays at or under `triangle_budget` and looks as close as possible to the original and to the
real-life platform at game zoom, where the model is tens to a few hundred pixels tall. The brief at
the end gives the paths and numbers.

## Rules

- The working directory is yours. Never change `original_mesh` or anything outside the working
  directory; read other files only.
- The output is `output_mesh`, written only by `blender_pdx.export_mesh`. That keeps the skeleton,
  locators, materials, collision and file layout the game depends on.
- The total triangles of all drawn parts must be at most `triangle_limit`: the budget plus a 10%
  margin. Use the margin where it buys quality, on the features that define the outline.
- Build one clean, closed shell, not a pile of pieces. The original is usually kitbashed from
  overlapping shells; do not copy that. Model the pieces, then merge them with a Boolean union
  (Exact solver), so they meet along clean seams and nothing passes through anything else. Delete
  faces that end up hidden inside. Overlapping shells are what made earlier attempts look
  pinched and faceted.
- Keep real geometry real. A detail that is a separate shape in the original (a folded bipod
  and its pivot pin, a scalloped edge, a cocking handle, the open space between a grip and its
  trigger guard) stays a simple shape of its own, merged into the shell. Never flatten it into
  a plain face that only carries its painted texture: that reads as fake at once. Spend the
  triangles there and save them on flat panels and hidden faces.
- Make the texture land where it belongs. The diffuse texture already paints the original's
  seams, gaps and dark crevices. Put edges of the new mesh along the original's UV seams, so
  no new face stretches across two texture islands, and keep big faces off painted gaps.
  Otherwise the closed mesh shows painted gaps, zigzags and smears.
- Flat panels stay flat with crisp edges; only round parts get smooth shading. Lumpy
  faceting on boxy parts gives the model an artificial look.
- Small parts must have their real shape. A cocking lever is a curved hook, a trigger guard is
  a closed loop joined to the body, and a cheek rest sits flush on the stock. Build these from a
  traced side profile (extrude the outline, then bevel), never from crossed flat blades. No
  flaps, fins or slabs that look stuck on.
- The review gate rejects a remodel when:
  - more than 2% of its surface cuts through other faces
  - it has more open edges than the original
  - its texture stretch grows by more than half over the original's (the faces span texture
    islands)
  - it is over `triangle_limit`
  - its outline differs from the original in a close-up render. The gate renders all four
    views at 1024 pixels and names each spot by its position in the view.
- Keep the model in place: same space, scale, orientation and pivot as the original. Do not apply
  rotation or scale changes.
- The existing textures must still fit. Transfer the UVs from the original surface; never unwrap
  from scratch.
- Rigidly skinned parts (`skinned: true`) must keep every vertex on exactly one bone with weight 1.0:
  the bone of the nearest original surface. Turrets, barrels and wheels must stay on their own bones.
- Read `human_notes` first. They come from the reviewer and override general advice.
- When `previous_attempt` is set, this is a fix round. Import that mesh too
  (`blender_pdx.import_mesh`), keep what works, and change only what `human_notes` and the Codex
  defects on `review_sheet` point at. Do not start over. Both imports tag `pdx_part`, so pass the
  objects to keep to `export_mesh(..., objects=[...])`, or delete the others first.

## Steps

1. **Research the platform.** Name the real-life object from the model path and part names. Use web
   search for reference photos or line drawings and its key proportions. List the 5 to 10 features
   that make it recognisable at a distance.
2. **Inspect the original.** Run Blender headless with your own Python script:
   `"<blender>" -b --factory-startup --python your_script.py`. In the script:
   ```python
   import sys; sys.path.insert(0, r"<folder of blender_pdx>")
   import blender_pdx
   blender_pdx.clear_scene()
   objects = blender_pdx.import_mesh(r"<original_mesh>", <textures>)
   ```
   You get one object per drawn part, tagged with the custom property `pdx_part`. Use Blender's
   Z-up space as you get it. `review_sheet` shows the original above the script's failed attempt.
3. **Build the low-poly parts.** Keep a hidden copy of each original object as the reference. Model
   new geometry that follows its surface, using any mix of:
   - new primitives with few segments (8 to 12 sides for barrels and wheels; fewer for small parts)
   - retopology snapped onto the reference with Shrinkwrap
   - Limited Dissolve and Planar Decimate on flat panels, and deleting faces nobody sees (insides,
     undersides hidden by other parts, overlapping kitbash pieces)
   - Collapse Decimate only on small, organic or noisy parts
   Keep the outline exact; drop interior detail first, since the normal map already carries it.
   Then Boolean-union the pieces of each part into one shell and clean up the seams. Union
   before the UV and normal transfer, never after.
4. **Transfer data from the reference** to each new part, then apply the modifiers:
   - UVs: Data Transfer, face corner data, UV, from the matching reference object, *Nearest Face
     Interpolated*. Keep the layer names (`u0`, and `u1` when present).
   - Normals: weighted normals or shade by angle that keep hard edges on hard edges, or Data Transfer
     custom normals for curved surfaces.
   - Rigid skin: Data Transfer vertex groups, *Nearest Face Interpolated*. Then set each vertex to its
     single strongest group at weight 1.0.
5. **Export.** Each `pdx_part` needs exactly one object carrying that `pdx_part` property; join pieces
   of one part first. Then:
   `blender_pdx.export_mesh(r"<original_mesh>", r"<output_mesh>")`.
6. **Check it.** Run the review gate, and keep fixing until it returns an empty list:
   `print(blender_pdx.compare_with_original(r"<original_mesh>", r"<output_mesh>", <triangle_limit>))`.
   It reports going over the limit, being less closed than the original, parts cutting
   through each other, smeared texture, and close-up spots where the outline differs. The
   close-up silhouettes it compares are in `closeup/`. Then re-import `output_mesh` in a fresh Blender
   session. Render both versions large, with the same cameras, and look at the PNGs:
   `blender_pdx.preview(r"<output_mesh>", r"<original_mesh>", "previews", "after", <textures>, size=1100)`,
   and the same with the original as the first argument and label `before`. Compare them part by
   part: every detail that is geometry in `before` must still be geometry in `after`, and no
   painted gap may show on a closed surface. Fix what looks wrong and export again.

## Final message

A short report, not a log:

- the platform and the reference sources (URLs)
- the triangles per part and the total, against the budget
- what you rebuilt and how, per part
- known compromises a reviewer should look at
