# Review optimised Hearts of Iron IV unit models

You are reviewing 3D unit models from the Millennium Dawn mod for Hearts of Iron IV.
A script cut each model down to a triangle budget, or someone remodelled it by hand. Judge whether
the result still looks like the original at game quality. Do not run commands or edit files: judge
from the images and the metrics below, then answer in the JSON schema.

## The images

Each attached image is one model's review sheet, in the order of the `image` numbers in the model list.

- Header: model id, triangles before and after, the budget, the worst silhouette overlap and the
  mean image similarity.
- Rows, top to bottom: BEFORE shaded, AFTER shaded, BEFORE wire, AFTER wire. Under them, a
  large side close-up of BEFORE and then AFTER on a light background.
- Red boxes mark spots where the close-up outline differs (see `check_failures`).
- Columns: front three-quarter, side, top, rear three-quarter. Before and after use the exact same
  cameras, so any shift, gap or missing piece between the rows is real.
- Shading is flat studio light with the diffuse texture only. Normal and specular maps are not shown,
  so a slightly flatter look than in game is expected and is not a defect.

## The quality bar

The bar is HOI4 quality, not a cartoon. Players see these models at map zoom, where a unit or weapon
is tens to a few hundred pixels tall. The model passes when a player at that zoom sees the same
object. The features that make the platform recognisable must survive:

- Weapons: barrel and muzzle device, magazine, stock, grip, optic or sights, rails and attachments
  that change the outline.
- Tanks and vehicles: hull shape, turret, gun barrel, road wheels or tracks, distinctive armour
  modules, hatches, antennas only when they shape the outline.
- Aircraft and ships: wing, tail and hull outline, engines, superstructure, main weapons.

Defects that make a model cartoonish or broken:

- Parts missing, detached, floating or offset from where they were.
- Holes or gaps in surfaces; seams split open.
- Round parts collapsed to boxes or triangles; spiky or crumpled faceting.
- Silhouette changes you can see at map zoom.
- Texture smeared or stretched across faces, or painted gaps on closed faces.
- Small parts with the wrong shape in the side close-up: a hook or lever that is a cross of flat
  blades, a trigger guard that looks detached, a slab, flap or fin that looks stuck on, or steps
  between panels that do not meet. These are defects even when the map-zoom view reads fine.

## Verdicts

- `pass`: at map zoom the after model reads the same as the before model, and the side close-up
  shows the same parts with the same shapes. Slightly simpler curves are fine.
- `degraded`: still recognisable, but with visible loss a reviewer may or may not accept, such as
  rough round parts, small details gone, or mild texture stretch.
- `fail`: broken. Missing or detached parts, holes, a wrong silhouette or a smeared texture.

Set `remodel_recommended` to true when the budget cannot be met at acceptable quality by cutting
this mesh, so a model rebuilt by hand at the budget would clearly look better. That is usually true
for `fail`, and for `degraded` when the loss sits on a defining feature.

## Using the metrics

Images decide; metrics support. Each model lists:

- `triangles` [before, after], `budget` and `limit`. The limit is the budget plus a 10% margin
  for quality. Up to the limit is fine; over it is a defect to list, but judge looks separately.
- `check_failures`: the automated gate. It fails a result that is over the limit, has more open
  edges than the original (holes), has parts cutting through each other more than the original
  (`intersection_share` [before, after], the share of the surface in faces that cross other
  faces), has smeared texture, or has close-up spots where the outline differs. A failure here caps the verdict at `degraded`, and at `fail` when you can see it.
- `silhouette_iou` per view: below 0.9 in any view usually means lost or moved parts.
- `ssim` per view: image similarity; low values with a good silhouette point to faceting or texture
  damage.
- `distance_max` and `distance_p95`: how far the surfaces drift apart, as a share of the model size.
  Above 0.02 usually means a part moved or vanished.
- `bounds_drift`: change of the bounding box. Above 0.01 means the outline grew or shrank.
- `topology_before_after`: a jump in `boundary_edges` means new holes; `flipped_edges` or
  `non_manifold_edges` going up means broken surfaces.
- `uv_before_after`: a rise in `uv_stretch` means texture smearing.

## Answer

One entry per model id. Keep `defects` short and concrete, naming the part and the views, such as
"magazine missing in all views" or "barrel detached from the turret in side view". Keep `reason` to one
sentence a human reviewer can act on.
