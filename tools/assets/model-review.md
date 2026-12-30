# Review a graphical model

Run from the repository root with the Python `runtime` and `analysis` dependency groups.
Install the optional `mesh` group for the ray-based pose and optimization paths. The
batch renderer needs Blender on PATH or an executable in `MD_BLENDER`. The examples
use Bash. Keep reports and intermediate assets outside the game tree.

## Find sharing candidates and measure savings

Run `sharing` on selected files or folders under `gfx/`. Use forward slashes
relative to the checkout root. These commands print JSON to stdout and never
write, rank, redirect or delete game files.

```bash
tool=tools/assets/optimise_models.py
python "$tool" sharing gfx/models/buildings/landmarks/Fuji.mesh gfx/models/buildings/landmarks/milad.mesh
python "$tool" sharing --root before --pair gfx/outfits/silk.dds gfx/fabric/blue.dds
python "$tool" sharing --root before --after after \
  --pair gfx/outfits/silk.dds gfx/fabric/blue.dds \
  --pair gfx/outfits/trim.dds gfx/fabric/blue.dds
```

1. Inventory first. Compare whole DDS files including headers and stored mips.
   Meshes must round-trip byte for byte. The match digest ignores only the
   diffuse DDS name on rendered materials. Compare the original hashes and
   per-draw names. Any other difference, including a joint transform, skin
   weight, shape name, shader, collision material or UV, rules out a twin.
   Similar sizes and matching triangle counts prove nothing.
2. Choose each proposed removal and retained target explicitly. A source can
   occur once and cannot be a target. Inspect both sides of every pair.
   The manifest lists assignment owners and lines in UTF-8 `.gfx`, `.asset`,
   `.gui` and `.txt` files under `gfx/` and `interface/`, plus embedded
   diffuse, normal and specular slots in meshes for DDS pairs. These are direct
   references. Search for indirect, bare-list, generated, vanilla and external
   consumers separately. Check overrides, clones and attachments with
   `bindings` for each affected entity in each tree.
3. Compare two complete, otherwise identical checkouts. Without `--after`,
   gross is only the source bytes potentially removable. With it, net is
   the total size decrease across **all files** under `gfx/` and `interface/`,
   counting retained targets once and charging configuration and rewritten
   consumer growth. Positive deltas in `size_changes` cost bytes. Inspect
   unrelated edits and same-size changes in the diff. Record the revisions,
   gross, configuration delta and net. Keep reports outside both trees.
   Checkout savings do not predict download size, VRAM or frame time.

Stop on nonzero exit. Missing or ambiguous inputs, lost or lingering references,
changed targets, unexplained size changes and nonpositive net savings require
investigation. A diffuse-only match always holds for independent proof that each
shape and index still draws its intended shader and maps. Compare the effective
bindings and rendered outfits even if the byte savings are large. A clean
report grants no approval to apply changes.

### Verify a whole clothing map family

Trace every variant, mesh, declaration, override and linked entity before
selecting a family. Exclude the whole family if any consumer is unresolved
or overlaps a pending change. Repeat the overlap check before publishing.
Require one exact-case match for each texture in both trees. Independently
decode and compare all RGBA channels at every mip, including alpha.

For a filename-only change, restore just the original length-prefixed
material strings in memory. Require every reconstructed mesh to match its
source byte for byte. Compare effective bindings for every affected entity.
A specular-only override must keep its distinct normal. Count all actual
mesh and configuration growth. Longer names cost 1,294 mesh bytes and
966 configuration bytes in [#8079](https://github.com/MillenniumDawn/Millennium-Dawn/pull/8079).

## Verify an exact static vertex weld

```bash
python tools/assets/optimise_models.py check split.mesh welded.mesh --exact-dedup --json
```

Use this gate on a reviewed static object with duplicate vertices. It requires
a smaller binary and fewer GPU vertices, with no draw growing or source vertex
splitting. Every ordered triangle corner must retain its exact position, UV sets,
normal, tangent and handedness. Metadata and collision data must remain byte
identical. Incomplete or unknown vertex layouts, unused vertices and rigs stop
this check. Existing integrity and weight checks still apply.

Review a static weld with angular tolerances separately. Compare each merged
corner directly to the retained vertex within its draw. Chaining nearby
matches can exceed the tolerance. Require exact positions, all UV sets and
tangent handedness. Bound normal and tangent angles independently. Expand
the final indices and repeat these checks in triangle order. Verify bounds,
component faces and all non-vertex metadata separately. Measure worst-case
mapped normal drift against agreed limits. Reject further cuts that lose
face correspondence for negligible savings.

A planar cut needs separate evidence. Compare oriented boundaries per plane and
draw, then review coverage, depth, material ownership and mapped normals at low
and steep angles, with culling on and off. Use the checks and detail crops below.
Reject local shading drift even if the silhouette matches. Record rejected trials
and their worst local errors. In a fresh game verify close and map-scale views,
lighting, mip transitions and motion before accepting either route.

### Review UV translations on uniform maps separately

UV or tangent changes fail `--exact-dedup`. For a static object, consider
translating UV islands and sharing compatible corners only after resolving
every consumer and decoding every stored mip of every effective map. Each
level must be spatially constant in all channels. Hold on unresolved inputs,
patterns or planned patterned replacements. Preserve ordered positions,
normals, tangent handedness, UV edge vectors and signed orientation.

Sample interpolated tangent frames and mapped normals **inside** changed
triangles under multiple lights. Reject local shading defects. A corner-only
test missed an 11° interior error in [#8078](https://github.com/MillenniumDawn/Millennium-Dawn/pull/8078).
Levels can differ from one another even when each is uniform. Shrinking the
diffuse can move the transition between colors. Compare the full zoom range
in game for color shifts, shimmer and lighting before acceptance.

## Resolve each version independently

```bash
tool=tools/assets/optimise_models.py
entity=building_landmark_tomb_of_cyrus_the_great
python "$tool" bindings "$entity" --tree origin/main --json > source.json
python "$tool" bindings "$entity" --json > candidate.json
python "$tool" coverage candidate.json --view front --view left --max-samples 3
python "$tool" pose --bindings candidate.json --all-assigned --require-complete
```

Use `--root DIR` for another local checkout and omit `--tree` for working files.
An optional `--game-root DIR` resolves accessible unpacked dependencies locally.
Use only trusted local manifests, which name files and repositories. Recreate them
after edits. Inspect definition lines, clone chains, states, selectors, overrides,
attachments and unresolved records. A missing external path without an installation
can mean unavailable game data. Never infer an unused model from an unresolved name.

`bindings` reports dependencies. `coverage` and the assigned form of `pose` exercise
the scheduled samples of the assigned clips. A static model can report
`not_applicable`. Compare the scheduled frames and the successful samples with each
clip's full frame count. Completeness applies to this bounded schedule, up to 32
samples per clip and 256 unique sample/view evaluations. Add `--require-complete`
to return nonzero for incomplete reports. Use `--compare CANDIDATE.mesh` on assigned
`pose` for a primary mesh comparison. A positional `pose CLIP SAMPLE A.mesh B.mesh`
remains a separate stress test. Visibility, scale, LOD selection, attachment
composition and transitions require the game.

## Compare the final binary files

```bash
python "$tool" check A.mesh B.mesh --json --preserve-charts --components --contacts \
  --cache-sweep 8,16,32,64,128,256 --texture-diff --bindings source.json candidate.json > checks.json
python "$tool" check A.mesh B.mesh --skin-seams --socket-joint SocketName \
  --clip local.anim --sample 0 --sample 1 --json
```

The additional findings are advisory. Existing integrity and weight failures still
return nonzero. A failed diagnostic or malformed input does not constitute a pass.

- **Charts** use per-draw UV sets, continuous edges and signed areas. Inspect
  `charts.parts` for ambiguous mappings, issue examples, SVG overlays and frame
  changes. Check the original before flagging intentional tiling, stacking, mirrored
  charts, other legacy exceptions or a deliberate rebake.
- **Components** use shared geometric edges within a draw. Inspect split, merged,
  disappeared and uncertain matches, dimension deltas and duplicate faces.
  `--contacts` includes component analysis and compares pair identities, including
  point touches. Check truncated or incomplete bounds before interpreting totals.
- **Seams** group exact coincident bind positions on compatible rigs and combine
  repeated joint slots. Review minority weights, missing twins and new versus
  inherited conflicts. Supply socket joint names explicitly. The optional clip
  measures the farthest pair among distinct weight vectors on the requested
  zero-based samples. Nearby vertices and separate layers need visual inspection.
- **Textures** use embedded slots by default. Supply two manifests for effective
  overrides, each matching its input mesh hash. Inspect slot status and
  `textures.inspected_payload_bytes` separately from the legacy embedded-only
  weight totals. Payload excludes headers. Inspect the per-hash level chain even
  when both sides are identical. Supported legacy BC1/2/3 and 24/32-bit files are
  decoded up to 4096 pixels per axis. Compare like-numbered mips and matching
  dimensions after a level drop. Deltas use bilinear alignment, adjacent-texel
  contrast, RGBA, crossings at alpha 128 and normal angle from R/A. Specular,
  metalness and gloss occupy G/B/A. These are full-image diagnostics that can
  include padding. Inspect the visible patch separately.
- **Cache** replays FIFO and LRU, cold per draw. Compare absolute misses, misses
  per triangle and referenced vertex, byte counts and geometry deltas. A change
  can win at 16 and lose at 128. Exact oriented corner multisets compare attributes
  independently of vertex numbering. Sampled UV coverage can change with face
  order. Check transparency ordering separately. Only matched native profiling
  can establish frame time.

### Review a top mip removal

Record each revision's DDS dimensions, top-level linear size and mip count.
For BC textures, halve each dimension with integer division down to one,
then round up to whole 4 × 4 blocks for storage. For example, 2,048 × 1,747
becomes 1,024 × 873. Compare every retained compressed block byte for byte
with its corresponding source level, including the partial edge blocks.

Use matched cameras and compute texture footprints from UV derivatives at
each revision's own resolution. Sample both chains with trilinear filtering.
Check coverage, visible surface ownership, depth, close crops and edge
contrast at map scale and maximum zoom. Stress a negative mip bias too.
In [#8080](https://github.com/MillenniumDawn/Millennium-Dawn/pull/8080)
it exposed stronger softening even with identical retained blocks. A second
level drop failed the close-view comparison. Require in-game acceptance at
maximum zoom before merging.

## Inspect fine detail and layer order

Make three JSON files. Adjust every draw, landmark, face, camera and sample to the
model being reviewed. Draw keys are strings and indices start at zero.

`regions.json`

```json
{
  "edge": {
    "vertices": { "0": [0, 1, 2] },
    "views": ["front", "oblique"],
    "padding": 0.08,
    "group": "outer"
  }
}
```

`views.json` adds azimuth and elevation in degrees to the six standard views.

```json
{ "oblique": [28, 14] }
```

`layers.json`

```json
{
  "groups": {
    "outer": { "source": { "0": "all" }, "candidate": { "0": "all" } },
    "lining": { "source": { "1": "all" } }
  },
  "pairs": [["outer", "lining"]],
  "relative_tolerance": 0.002
}
```

```bash
python "$tool" detail A.mesh B.mesh --control shipping=shipping.mesh --control pr=pr.mesh \
  --regions regions.json --stress-views views.json --layers layers.json --depth \
  --diffuse source:0=source.dds --diffuse candidate:0=candidate.dds --output new-review
```

Use a new output directory. Choose unique names even when case is ignored.
Reserve `map` for thumbnails, `source` and `candidate` for the two input versions,
and the six standard view names for their built-in angles.

Without a region file the entire source is compared.
Source vertices follow the source pose. Alternatively use a fixed model-space
`"bounds": [minX,minY,minZ,maxX,maxY,maxZ]`. Omit `group` for the full visible mask.
Freeze semantic face sets on the source with nonempty arrays of face IDs or `"all"`.
Omitted versions attempt exact rest-corner correspondence in the same unique
shape. Supply explicit assignments after edits and inspect unmapped or ambiguous
counts. Add `--clip local.anim --sample 0 --sample 1` for posed crops, or
`--attachment trim=trim.mesh --attachments both` for a **pre-positioned static**
occluder. It stays fixed through motion. Draw 0 of that attachment is `trim:0`.

A `not_sampled` crop gives no evidence of visible detail preservation. Check
coverage for both versions and try another angle, wider bounds or a finer grid.
A group can be hidden behind another surface even when the crop contains pixels.
Coverage on just one side can reveal a loss or gain. At identical depths the
software preview keeps the first face drawn. Inspect ties separately in game.

For a visible group, the change mask marks its side of a boundary and includes
exposed contact changes with its paired layers, even where the partner draws
first. A fully occluded group remains `not_sampled`. The summary prefers sampled
crops, then the largest affected count. Incomplete results win ties with complete
results. Check individual crops for other mapping or intersection limits.

Compare the PNGs, masks, thumbnails and `report.json` together. Review lost and
gained samples, gap widths, signed area, color, depth and normal edges even at
near-perfect global overlap. A thin bar or a finger gap can disappear against
backing without changing overall coverage. Treat sampling-sensitive changes as
a request for another angle or higher resolution. Inspect visible reversals
separately from hidden crossings, near touches, backfaces and ties. Coplanar
and edge-only contacts can escape the segment test. Crops are opaque software
projections, with optional nearest UV0 diffuse previews. Check culling, shading,
silhouettes, finger definition, cuff contact, alpha, mip choice, shimmer and
attachment placement in motion at gameplay scale and close up in a fresh game.

## Apply only the reviewed selection

```bash
python "$tool" prepare gfx/models/example.mesh --run example
python "$tool" optimise example
python "$tool" render example
python "$tool" apply example example --verify-only
python "$tool" apply example example
```

Use the run and item IDs printed by `prepare`. It skips models already within the
limit. Inspect the Blender sheets and metrics before applying. Blender's diffuse
preview and the independent binding report serve different purposes. An override
in the report does not imply Blender rendered that override.

After you apply part of a batch, `optimise` and `render` skip the applied groups.
You can repeat `apply` with the same IDs. It checks completed destinations against
the reviewed outputs and skips writing them. To revisit an applied model,
prepare a new run from its current files. If an older run has conflicting IDs
or output paths, prepare it again so each destination has separate evidence.

Matching geometry and limits share one optimization. Every destination needs its own
metrics, source and output hashes. Copies have IDs like `example-copy-1`. Render
builds their staged meshes from the primary candidate and their own materials and
rigs. Inspect their sheets too. A single, fully resolved static entity with matching
effective materials, declaration fields, binary inputs and settings can reuse the
primary sheet. That copy's metrics link to the exact primary metrics hash. Animated,
ambiguous and unresolved destinations get separate reviews. A Blender sheet
cannot establish that an assigned animation or unresolved binding is correct.

Both apply modes preflight the entire selection. Completed groups must match
their saved review and staged files. Pending groups also check live sources,
twins, tracked textures, bindings, renderer and camera. A mismatch or failed
gate blocks the selection before writes. For example, if a pending model uses
an attachment that was just applied, render and review the pending model again.
Prepare a fresh run for changed sources or pre-provenance runs. A valid source
image set can be reused across candidate edits.

`--verify-only` leaves the models and run unchanged. Apply records completion
and each destination's metrics hash in the manifest after the model and all
its copies are written. If interrupted,
retry `apply` with `--verify-only` first. Each unfinished destination must still
match its prepared source or its exact reviewed output. Repeat without the flag
to finish the group before running `optimise` or `render` again. Each file is
replaced atomically, but the batch can stop partway through. Keep concurrent
edits away from the selected paths during apply.

For models that depend on one another, apply the attachment first and review
the dependent group against it. If an interruption leaves a partially written
group with a stale dependency, verification stops. Before rendering again,
restore only that unfinished group's already replaced files from the run's
`before/` directory. Check that each still matches its reviewed `after/` file
and that the original matches its recorded source hash. Preserve independent
edits and prepare a new run if either check fails.
