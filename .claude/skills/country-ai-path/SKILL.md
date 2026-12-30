---
name: country-ai-path
description: Build or fix one country's AI path game rule, flags, focus weights and historical behavior.
disable-model-invocation: true
---

# Country AI path

Arguments: $ARGUMENTS (`<TAG or country> [#issue]`). Verify one country in
`common/country_tags/` and English localisation. Ask if missing or ambiguous.
Read a supplied issue. Branch per `AGENTS.md` and protect existing changes.

## Diagnose

Run `python3 tools/analysis/ai_path_report.py --tag TAG`. Read the reported
sections and the specific definitions they name. Never load a whole focus tree
or another country's tree as a template.

- Rule and tree: fix deviations in the rule and wiring.
- Tree but no rule: build it using [write templates](references/write.md) sections
  1 through 7 in order, rerunning the report after each part.
- No tree found: check country filters per `.claude/docs/focus-tree-reference.md`
  and trace all consumers. Stop if there is no rule, anything still depends on
  it, or deletion is out of scope. A failed lookup is not evidence of obsolescence.
  For confirmed obsolete rules in scope, remove only the rule, its unshared
  English keys and its own checks in country events. Keep `factor = 5` for
  `is_historical_focus_on = yes` on historical forks and situational weights.
  Drop `factor = 1` no-ops and nonhistorical coin-flip nudges. Omit empty
  `ai_chance` blocks. Check for references, explain why the report no longer
  applies and proceed to publication.

## Design and implement

After the report, use [audit](references/audit.md) for judgment calls. Derive
forks from prerequisites and availability, not names. Check reachability, drift,
elections and failure paths. Read only the matching [templates](references/write.md).

1. Follow sections 1 to 4 for option order, English text, global flags and
   triggers. Replace legacy shapes. Include history in the random roll. Use
   `has_global_flag` downstream so random rolls work too. Keep `NO_PATH`
   unscripted with an enabled strategy plan and usable base weights. The
   `localisation-editor` can review existing values, not add or remove keys.
2. Map ownership per section 5, then run
   `python3 tools/standardization/apply_ai_path_weights.py --tag TAG --map <mapping>`.
   Do not edit path weights by hand. Under historical AI, favor history and
   block alternate roots unless the selected path owns them.
3. Preserve a way to resolve each burden in every rule state. Reassign or
   exempt stranded focuses. Weight crisis responses. Use section 6 for an
   AI-only decision when the only cure is player-only or has zero weight.
4. Check `ai_is_threatened` on combat focuses per “Threat and unit caps” in
   `.claude/docs/ai-strategy-reference.md`, staffing on construction and
   spending guards per `.claude/docs/search-filters.md`. Apply in focus
   weights and gates. Do not add war blocks to `common/ai_strategy/` (section 7).
5. For a dated government timeline, follow section 8 and schedule changes in
   `00_yearly_effects.txt`. Extend existing election logic rather than stacking
   walkers. Never inline `create_country_leader` or pass `change_leader_temp = 1`.
   Do not turn an undated successor list into a timeline. Explain that in the PR.

## Verify and publish

Repeat the report with historical AI on and off covered in its matrix. Require:

- Clean rule and wiring, no unreferenced flags, additive path modifiers or orphans.
- Live cures in every state, no flat-base crisis focuses or inaccessible cure
  decisions without another AI route. Report bonuses classified as `nothing relieves`.
- In-range roster indices, bounded party changes and the right person on each date.

Review the diff, particularly `common/ai_strategy/`. Fix only blockers for the
requested path. Report unrelated findings. Leave content validation to CI unless
requested. Follow [open-pr](../open-pr/SKILL.md) with any issue number. Extend
the shared Content entry only for a player-facing rule change, not tuning.
