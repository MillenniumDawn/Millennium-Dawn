---
name: optimise-model
description: "Bring 3D unit models under their triangle budget at HOI4 quality (#7289). Runs the scripted cut, renders before/after sheets in Blender, gets a Codex verdict, shows both to the human, offers a Codex remodel in Blender from real-life references, then applies accepted models and runs the automated checks. Usage: /optimise-model weapons/HK416A7.mesh tanks/GER/ FRA_weapon_FamasF1_mesh"
disable-model-invocation: true
---

# Optimise model

Arguments: $ARGUMENTS. These are `.mesh` files, folders (repo-relative or relative to
`gfx/models/units/`) or `pdxmesh` names. With none, ask which models to do.

All steps go through `tools/assets/optimise_models.py` (shown below as `OM`). Work stays in
`.optimise-model/<run>/` (gitignored) until `apply`. Prompts and the schema live next to this file
in `references/`.

## 0. Preflight

- `python -c "import numpy, scipy, PIL, meshoptimizer"`. If that fails, tell the user to run
  `pip install scipy pillow meshoptimizer==0.2.30a0`, then stop.
- Blender comes from `MD_BLENDER`, `blender` on PATH, or the default 5.1 install path. `render`
  stops with a clear message when it is missing.
- `codex --version`. Without Codex, skip review and remodel, and say so.

## 1. Prepare

`python OM prepare <inputs> [--run NAME]`

- Identical geometry is optimised once and copied to its twins at `apply`.
- Batches hold 5 models of one category. That is the balance between Codex overhead per call
  and image detail per model.
- Budgets come from `model_standards.py`. Infantry, loose unit meshes and buildings get the 8,000
  cap proposed in #6545; `--budget N` overrides both.
- Every model may use a 10% margin over its budget when that keeps it looking right. The limit is
  the budget plus the margin (1,100 for a weapon), and models already within it are skipped.

Report the batches in one short table, then work through them one at a time.

## 2. Each batch N

1. `python OM optimise RUN --batch N`: the guarded simplifier, then the hard cap if the model is
   still over the limit.
2. `python OM render RUN --batch N`: Blender renders, metrics, `sheets/<id>.png`, and the
   review gate. The gate fails a result that:
   - is over the limit
   - has more open edges than the original (holes)
   - has parts cutting through each other. A cut mesh may not do this more than its kitbashed
     original. A remodel must be one clean shell, with at most 2% of its surface cutting
     through other faces.
   - has smeared texture: stretch more than half again the original's. That shows as painted
     gaps, zigzags or smears on a closed surface.
   - has a different shape up close. All views are rendered at 1024 pixels and the outlines are
     compared cell by cell. Spots that differ get red boxes on the picture.

   The gate result is shown in a green or red band on the picture.
3. `python OM review RUN --batch N --prompt .claude/skills/optimise-model/references/codex-review.md --schema .claude/skills/optimise-model/references/verdict.schema.json`.
   Exit 3 means there is no Codex; carry on without a verdict.
4. Each model now has one picture, `sheets/<id>.png`. It shows before above after, shaded and
   wireframe, from four angles, then a large side close-up of both, with the triangle counts,
   the checks and the Codex verdict in its header.
   Send every picture of the batch to the user with SendUserFile, and also Read them yourself.
   Add a one-line note only where you disagree with Codex.
5. Show a table: id, triangles before, after and budget, the Codex verdict, remodel advice, and
   the reason. Then ask per model with AskUserQuestion (at most 4 questions per call). Never
   decide for the human: the pictures come before any automated check. The options are:
   - **Accept**.
   - **Remodel**: Codex fixes or rebuilds the model now. The user may add notes.
   - **Rebuild later**: the result is too broken to fix in this session. The model goes on the
     backlog issue (step 4).
   - **Reject**: leave the model as it is.

## 3. Remodel (on request)

The FAMAS F1 (#7289) is the reference result: one clean closed shell at the limit, every small
part (cocking hook, trigger guard, bipod, scallops) built as its real shape, the texture landing
where it belongs, and no close-up spots. Hold every remodel to that.

`python OM remodel RUN ID --prompt .claude/skills/optimise-model/references/codex-remodel.md [--notes "<user notes>"]`

- A model whose last result came from a remodel gets a fix round. Codex starts from that attempt
  and changes only what the notes and the defects point at. Put the user's exact remarks in
  `--notes`, including where the problem sits ("the stock-to-receiver junction, rear
  three-quarter view").
- Add `--fresh` to start over from the original when the last remodel is the wrong base.
- Codex must pass the same review gate in Blender (`blender_pdx.compare_with_original`) before
  it finishes.

- Run it in the background with no timeout, or the longest one allowed; it takes minutes. If the
  wrapper stops before Codex is done, wait until `remodel/<id>/remodel.mesh` exists, then run
  `python OM remodel RUN ID --adopt`.
- Codex (gpt-6.2-astra) researches the real platform, rebuilds the model in headless Blender at
  budget, and transfers UVs and rigid weights from the original. The export keeps the skeleton,
  locators and materials.
- The driver refuses models with a deforming skin, such as infantry, because their animations
  would break. Say so and offer Accept or Reject on the script result instead.
- When it finishes, run `render` and `review` with `--ids ID`, send the new picture, and ask again.
  Look at the side close-up yourself and put what is wrong there in the next round's notes, by
  part and view.
- After three remodel rounds of one model, offer **Rebuild later** instead of a fourth.

## 4. Rebuild later

`python OM backlog RUN ID...`

- This adds the models to the one open GitHub issue titled "3D models that need a full rebuild",
  and creates that issue the first time.
- Each model gets one checklist line: triangles, path, identical copies, budget and the Codex
  reason. A model already on the list is not added again.
- This splits the work. Models that can be fixed are finished in the session; full rebuilds are
  picked up from the backlog later, by an artist or a new `/optimise-model` session.
- Report the issue link.

## 5. Apply accepted models

`python OM apply RUN ID...`

- This copies the models (and their identical twins) into `gfx/`.
- Then it runs the integrity check against the original (parts, materials, joints, locators,
  skin) and `audit_models`.
- A model that fails integrity or the review gate is not written. Neither is one that changed
  after its last render.
- Then run `python tools/validation/validate_mesh_textures.py --no-color` and report anything new.

## 6. Report

- BLUF: what was applied, rejected, remodelled or put on the backlog, with the triangle savings.
- List anything still over budget.
- Remind the user to check the applied models in game.
- Commit, push or touch `Changelog.txt` only when the user asks.
