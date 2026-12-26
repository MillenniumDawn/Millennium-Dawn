# Model Optimization

Read with the contributor guide [3D Model Performance
Guidelines](../../docs/src/content/resources/3d-model-performance-guidelines.md), which holds the budgets, the routes and the pull request checklist. This page adds what
an agent needs to run the tools and avoid the mistakes made on issue #7289.

## Tools

All in `tools/assets/`.

| Task                                   | Command or module                            |
| -------------------------------------- | -------------------------------------------- |
| Find broken data and over-budget files | `audit_models.py <folder>`                   |
| Batch cut with renders and a gate      | `optimise_models.py prepare/optimise/render` |
| Check a mesh made any other way        | `optimise_models.py check ORIGINAL RESULT`   |
| Repair or cut one mesh                 | `optimize_mesh.py [--write] FILE`            |
| Remove hidden faces                    | `mesh_interiors.py [--write] FILE`           |
| Read or write `.mesh` data             | `pdx_mesh.py`, `mesh_pack.py`                |
| Gate, weight and integrity checks      | `mesh_review.py`                             |
| Blender import, export and renders     | `blender_pdx.py` (runs inside Blender)       |

Budgets, error limits and texture rules live only in `model_standards.py`.

Install the `analysis`, `runtime` and `mesh` groups. The model tool tests skip, not
fail, when numpy, scipy or meshoptimizer are missing, so a local pass without them
proves nothing. Run them with all four groups:

```bash
uv run --group dev --group runtime --group analysis --group mesh \
  python -m pytest tools/tests/assets
```

`render` needs Blender. Without a Blender install, `pip install bpy` plus the EGL
libraries (`libegl1`, `libegl-mesa0`, `libgl1-mesa-dri`) and `EGL_PLATFORM=surfaceless`
work. Point `MD_BLENDER` at a wrapper that runs `python3 <script> -- <args>`.

## Weight

- Gate on GPU vertices and texture memory, not only triangles. `check` and the render
  gate fail a result that raises either.
- Per-triangle UV islands from smart UV projection triple the vertex count. Keep the
  original UVs unless the route is a rebake, and then keep the original texture size.
- Index order matters for vertex cost. meshoptimizer's `optimize_vertex_cache` alone
  can cut as-shipped vertex work on a badly ordered original with no geometry change.

## Hidden Faces

- The game is assumed to cull back faces (unverified in game). Review renders cull
  them too, from the six views in `mesh_pack.VIEWS`.
- A face is hidden only when every ray from it is blocked by a front face. Counting
  back faces as blockers removed visible windshields and decks in the first interior pass.
- Many originals carry reversed duplicate faces to be two-sided. Treat such a pair as
  one opaque surface.
- Run hidden-face removal after any keep-whole step, or the kept piece brings its
  hidden faces back (heads under masks kept about 3,000 hidden triangles).
- On skinned models, test per rigid group (one part, one dominant bone) with only that
  group as occluders, and leave faces on blended vertices alone.
- Sampled ray tests miss narrow gaps. Confirm with a pixel check of the original from
  many views and restore every removed face that shows.
- `mesh_interiors.py` does all of the above. Use it instead of a one-off cull script.

## Cutting

- Infantry and kitbashes: cut each connected piece on its own at one shared error,
  lock borders on large pieces, keep the head and hands whole, boost pieces under spots
  that look wrong up close.
- Copy the original shading normals onto kept vertices after a cut, and fix faces whose
  winding opposes their normals. Inverted faces render dark and vanish when culled.
- Voxel remeshing squares thin barrels. Keep thin front pieces as originals, simplified
  on their own.
- Check skinned models in posed frames from their `.anim` files, not only bind pose.
- MD normal maps store X in R and G, 0 in B and Y in A.

## Pull Requests

- One `Performance` changelog line per model: "Rebuilt the X at N triangles (was M)
  (Issue #N)."
- Put before and after renders in the PR body, plus triangles, GPU vertices and texture
  memory for each model.
