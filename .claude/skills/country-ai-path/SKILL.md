---
name: country-ai-path
description: 'Build or standardise one country''s TAG_ai_behavior AI path game rule — write the rule options and loc, wire the global flags, own the focus weights, run the AI hardening pass, and open the PR. Use when asked to give a country AI paths or fix its AI path rule, e.g. "/country-ai-path KOS" or "/country-ai-path Kosovo #1234".'
disable-model-invocation: true
---

Give one country a working AI path game rule, one country per chat. Works for a country that has
a rule to standardise and for one that has none yet.

**Syntax:** `/country-ai-path <country or TAG> [#issue]` — e.g. `/country-ai-path KOS`,
`/country-ai-path Kosovo #1234`. The country is required; an issue number is optional.
Requested arguments: $ARGUMENTS

## Context budget

Focus trees run 8k–42k lines. **Never read one end to end, and never open another country's tree to
learn a shape.** Everything you need about the tree comes from `ai_path_report.py`; grep for the
specific lines it names. Templates for every artefact are in
[references/write.md](references/write.md).

## 1. Target

Resolve the argument to a TAG: a three-letter argument is the TAG; a name is looked up in
`common/country_tags/` and `localisation/english/` (`TAG: "Name"`). No argument, or an ambiguous
name — ask, don't guess. If the user names an issue, read it: its body lists the country's known
defects and goes into the PR as `Closes #N`.

Before editing, follow the branch naming rules in `AGENTS.md`. Record existing
changes so the final diff distinguishes your edits from other work.

## 2. Facts

```bash
python tools/analysis/ai_path_report.py --tag TAG
```

The first line of the report decides which of three shapes you are in:

- **Rule exists.** Standardise it (§3–§5). The report's RULE / WIRING section lists what deviates.
- **`no TAG_ai_behavior rule`, tree found.** Build the rule from nothing: every artefact in
  [references/write.md](references/write.md) §1–§7, in that order. The report still audits the tree,
  the flags you add and the country's own mechanics, so re-run it after each artefact.
- **`no focus file found for tag TAG`.** Check the country filters per
  `.claude/docs/focus-tree-reference.md` and trace all consumers of the rule.
  A failed lookup alone does not justify deletion.
  If any path still uses it or removal is outside the request, report the mismatch and stop.
  For an obsolete rule in scope, remove only its `TAG_ai_behavior` block, its unshared
  English keys in `MD_game_rules_l_english.yml`, and its own checks in the country's events.
  Keep `factor = 5 is_historical_focus_on = yes` on the historical option of each fork and any
  situational flavour modifier, drop `factor = 1` no-ops and the `is_historical_focus_on = no`
  coin-flip nudges, and delete an `ai_chance` block with no modifier left. Non-English files keep
  their orphaned keys. If no rule exists either, say so and stop — a rule needs a tree to steer.
  Skip sections 3–5. Search for remaining references to the removed rule and keys.
  Explain why the report does not apply. Leave content validation to CI unless requested.

The report decides every mechanical question: rule and loc conformance, flag wiring, which focuses
carry path modifiers and whether they are multiplicative, path flags that appear nowhere, killswitch
orphans per rule state × historical AI on/off, mutex ties, `focus_factors` disagreements, dangerous
completion rewards, and the country's own mechanics — the burdens its history file hands it, what
relieves each, which burdens go unrelieved in some rule state, and whether each country GUI is
decision-backed or player-only. Read [references/audit.md](references/audit.md) **after** the report
— it covers only the judgment the report cannot make.

## 3. Design

The judgment calls: which fork axis and how many options, whether each branch root is reachable by
something the AI can satisfy, whether party drift smothers the ramp, what must be killswitched.
Derive the fork from the prerequisite graph and each side's `available`, never from the option
names. If the report is ambiguous, inspect the relevant branch roots and prerequisites.

## 4. Write

Every artefact from [references/write.md](references/write.md). Focus weights are not written by
hand: author the mapping and run

```bash
python tools/standardization/apply_ai_path_weights.py --tag TAG --map <mapping>
```

Add the required English keys. A `localisation-editor` can review existing values,
not add or remove keys. Fix only defects that block the requested path. Report
unrelated findings without editing them.

**Rule standard.** Exactly `HISTORICAL` + one option per alt-history path + `RANDOM_PATH` +
`NO_PATH`, and `NO_PATH` is the `default = { }` block, listed last — a country the player never
configures runs unscripted. No `DEFAULT`, no `RANDOM`; merge any duplicate `DEFAULT`/`HISTORICAL`.
Write the options fresh — don't recycle a stub's names or bucket count. The historical option's
displayed text is literally `"Historical"`; its `_desc` carries the country's history. Player-facing
names, no internal jargon, no "random" in a path name. Every `_desc` exactly two sentences, present
tense about the country, no hard dates, `§8…§!` on party names. Both files are ordered alphabetically
by displayed country name: a new rule block goes at that position in `00_game_rules.txt`, its loc
block at the same position in `MD_game_rules_l_english.yml`, and a country sub-rule (`BLR_union_state_ai_behavior`
is the shape) sits directly after the country's main rule in `RULE_GROUP_AI_BEHAVIOR`.

**Wiring.** Rule → `set_global_flag = TAG_<PATH>_FOCUS_PATH` in `999_game_rules_on_actions.txt`.
`RANDOM_PATH`'s `random_list` includes the historical bucket; `NO_PATH` gets no branch. Convert
country flags to global. Gate on `has_global_flag`, never `has_game_rule`, everywhere including
events and strategy plans — otherwise a RANDOM roll enables the flags but not the plan. Verify
`NO_PATH` leaves a working AI: an unconditionally-enabled strategy plan and a sane focus
`ai_will_do` base.

**Historical government.** Read the report's `government` section. On a **dated timeline** verdict,
write the walker ([references/write.md](references/write.md) §8) and its `00_yearly_effects.txt`
schedule lines, so historical AI delivers the historical head of government and not just the
historical party. On an **undated successor roster**, write nothing and say so in the PR — the ramp
decisions already deliver the party, and a walker over an undated roster installs the wrong person.
Never pass `change_leader_temp = 1`; never inline `create_country_leader`.

**AI hardening pass**, mandatory. `ai_is_threatened` weighting on combat-capacity focuses
(`.claude/docs/ai-strategy-reference.md`, "Threat and unit caps"); check staffing for
construction and bankruptcy guards for actual spending per `.claude/docs/search-filters.md`.
The pass lives in focus
weights, `available` and guards only: **write no `common/ai_strategy/` war block** — the general
war-goal declaration suite already covers it ([references/write.md](references/write.md) §7). Under
historical AI the AI must stick to history: killswitch non-historical branch roots, boost the
historical branch.

The country must also stay able to fix itself. Every burden it starts with keeps a live cure in every
rule state you leave standing — if killswitching a branch takes the last one, re-own the cure focus
or exempt it. Where a burden's only relief is a player-only mechanic, an `is_ai = no` decision or a
`base = 0` one, give the AI the same outcome through its `TAG_ai_path_category`
([references/write.md](references/write.md) §6). Crisis focuses get a real weighting modifier, not
the default base.

## 5. Verify

Re-run `ai_path_report.py --tag TAG`: 0 orphans in every state, no additive path modifiers, no
unreferenced flags, rule and wiring clean, a clean `mechanics` section (no burden whose cures are all
dead in a state, no cure focus at flat base, no AI-untakeable cure decision left without an AI route;
the `nothing relieves` line is inventory, not a failure — say in the PR which entries you judged
bonuses), and a clean `government` section (every walker branch asserts an in-range roster index, no
`change_leader_temp`, no unbounded party change, every scheduled date resolves to the person history
had). Leave content validators to CI unless the user requests them.

Review your diff for accidental changes, especially under `common/ai_strategy/`.
Correct only edits you introduced. Never delete, stash, or revert someone else's work.

## 6. Finish

Follow [open-pr](../open-pr/SKILL.md) for the changelog and PR. Pass the issue
number when supplied. Extend the shared Content entry only if the player-facing
rule changed, not for AI-only tuning.

## House rules

- Countries converted before this standard carry older shapes (`_AI_FOCUS` flags, evocative
  historical titles); don't copy them, and don't open their files to learn a shape.
- Scope hooks with `pre-commit run --files <paths>`.
