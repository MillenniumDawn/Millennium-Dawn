# Validator Check Notes

What each validator enforces where the reason is not obvious from its code: engine
behavior, exemptions, and known gaps. Search for the script or category name. Do not
read this file whole. Wiring and strictness are in `validator_batches.py`, and open
backlogs live in GitHub issues, not here. Pipeline rules:
[Validation Pipeline](validation-pipeline.md).

## Encoding and loc format

- `fix_loc_yaml.py` fixes on commit. `validate_localisation.py` reuses its checks and
  reports YAML errors in the localisation results, including for contributors without
  hooks. `validate_localization_encoding.py`,
  `validate_mod_encoding.py`, and `validate_txt_encoding.py` run in CI for the same reason.
- `validate_txt_encoding.py` scans shipped `.txt` roots only. Script `.txt` must not
  carry a BOM.
- `validate_defines.py` reads the live install on commit and `vanilla_defines.txt` in CI.

## validate_ai_path_rules.py

- `ai-path-rule-missing`, `ai-path-rule-incomplete` (WARNING): a focus tree whose
  `country` block names exactly one tag that owns a state at start needs a
  `TAG_ai_behavior` rule with a `HISTORICAL` option and a `default` block.
- Out of scope: shared trees, and tags that only spawn later.

## validate_ai.py

- `ai-strategy-in-effect` (WARNING; files in `strategy_in_effect_exempt` are skipped): move `add_ai_strategy` calls to an `enable`-gated
  strategy in `common/ai_strategy/`. Skips previews in `effect_tooltip`
  and calls whose `id` is `ROOT`, `PREV` or `FROM`, known only at runtime.
- `ai-player-only-category` (WARNING): a flat `is_ai = no` in a category's `allowed`
  excludes later players. Move it to `visible`. Keep the startup gate before a game-rule
  read, including one in a scripted trigger, and for mission exceptions listed in
  `validate_ai.player_only_allowed_exempt`.
- `ai-root-cooldown-not-in-available` (WARNING): a targeted decision sets a timed
  country flag on ROOT in `complete_effect` and excludes it in `target_root_trigger`
  but not `available`. Checks direct flag reads and writes, not scripted calls or
  flags shared across decisions. A recheck inside `hidden_trigger` counts.
- Weight order covers event `ai_chance`, decision/GUI `ai_will_do` and diplomatic `ai_desire`.
- `ai-weight-zero-then-add` (WARNING): modifiers run in order, so a positive `add`
  can restore a zeroed weight. Opposite boolean guards in the same scope cannot
  both apply. Other relationships, including numeric bounds and flag values,
  remain unknown and need review.

## validate_influence_reads.py

- `influence-read-self` (WARNING): the influencer and array owner resolve to the
  same country. This is a review candidate, not a claim about diplomatic intent.
- `influence-read-unresolved` (WARNING): the caller, sender, or target cannot be
  bound. Unknown FROM is not proof that the engine leaves the sender unset.
- Models the ROOT, PREV, and sender helper families in
  `00_influence_scripted_triggers.txt`, the EU `FROM_is_top3_influencer` helper,
  and the two HOL ranking helpers. `influence_less_*` reads the ROOT array for
  THIS, the reverse of `influence_higher_*`. Contract tests read their definitions.
- Tracks literal country scopes, ROOT, THIS, PREV/FROM chains, neutral wrappers,
  and calls through scripted effects and triggers. Focuses, achievements,
  decisions, country history, and country/news event definitions supply country
  contexts. A positive local `tag` guard can bind a runtime tag;
  `original_tag` is only a label, not proof of a literal runtime tag.
- Effect-fired events receive the firing block's ROOT as FROM, not its innermost
  selected country. Event pools, automatic firing, unsupported dispatches, and
  definitions without a known caller keep unknown contexts alongside known ones.
  Broadcast events also have an unspecified audience context.
- A decision's ROOT is its actor. Country-targeted decisions bind FROM to each
  literal target, or to an unnamed country for `target_array` and dynamic targets.
  `allowed` and `target_root_trigger` run before FROM is bound. State targets
  remain unknown. A scope loop member is treated as a country inside an `if`
  whose `limit` directly checks `exists = yes`, a country-only trigger.
  Unmodeled and variable/event-target scopes remain conservative. Templates and
  effect previews are skipped. This is not a reachability solver or an audit of
  arbitrary array reads.
  Each definition keeps at most 64 distinct contexts before adding an unknown
  context; recursive calls are deduplicated. Scope chains retain the depth used
  by the parsed sources.
- Ordinary JSON contains warning candidates only. `<output>.bindings.jsonl` and
  the text log expose every resolved or unresolved pair without turning valid
  bindings into baseline issues. CI runs this separately from influence writes,
  without `--strict`; even direct `--strict` runs do not gate on these warnings.
- Reviewed baseline at `a0585a7e5d`: #6198's old read was CHI ROOT into the USA
  array; its replacement is USA PREV into the KOR array. #6197's old achievement
  read had an unresolved sender into five foreign arrays; the replacement uses
  the achieving ROOT (original_tag HOL). The live-source regressions pin these
  corrected bindings. This baseline covers those sites, not a full-repository
  adjudication. No native-game test supports stricter enforcement.

## validate_influence_calls.py

- `influence-self-target` (WARNING): `change_influence_percentage` inside
  `every_country`, `random_country`, or an array or collection loop aims at the
  iterated country while ROOT stays the influencer, so ROOT's own pass hits error 5001. A guard suppresses the warning only if it cannot pass for ROOT. The
  scanner follows `AND`, `OR`, `NOT`, and `hidden_trigger` without changing scope.
  It recognizes `tag = ROOT`, direct self-relations, and an explicit comparison
  of the numeric loop element to `ROOT.id`. A literal tag, a `PREV` relationship,
  or an unrelated reference to ROOT does not prove that ROOT is excluded. A
  collection filter counts only if no later operator can add ROOT again.
  A set `tag_index` or a scope change inside the loop ends the check. Membership is
  not modelled, so an array ROOT never joins still reports. WARNING until the
  backlog (#7619 follow-up) is cleared.

## validate_building_guards.py

- Every building check runs here, in one walk over `common/`, `events/`, and
  `history/`. Province buildings (`level_cap = { province_max = N }`) and coastal
  buildings (`only_costal = yes`) are read from `common/buildings/`, so no list is
  kept by hand. These checks run in CI only, not on commit.
- `damage_building` or `remove_building` against a building the state lacks spams
  `error.log`. The guard must name the same building as the effect's `type`.
- Accepted guards: a count comparison in an enclosing `limit` (also on `random_owned_state`
  and similar, and through `meta_effect` wrappers), `non_damaged_building_level`,
  `any_province_building_level`, `has_building`, `num_of_buildings`, a `random_list`
  bucket zeroed by `modifier = { factor = 0  X < N }`, or an `any_core_state`-style
  pre-selection.
- Not guards: a `limit` on something else (an idea, a flag), and `trigger`, `available`,
  `visible`, `allowed`. `effect_tooltip` subtrees are skipped.
- `random-building-slot-guard` (WARNING): a direct `add_building_construction`
  of a shared-slot building (`level_cap = { shares_slots = yes }`) in
  `random_owned_state`, `random_controlled_state`, `random_owned_controlled_state`,
  or `random_core_state`, or in `every_owned_state` or `every_controlled_state` with
  `random_select_amount`, has no proven free shared slot. Proof is
  `free_building_slots` for any shared-slot building with `size > 0` or `size >= 1`
  in the selector's own `limit` (also inside `AND`), or a scripted trigger such as
  `free_shared_building_slots`. An earlier `add_extra_state_shared_building_slots`
  also counts. A removal frees a shared slot when the `limit` proves the building
  is present. The warning points out slot grants that run after construction and
  reports a same-building upper bound as context. Province buildings, nested
  effects, and other selectors are outside this check. One free slot does not
  prove every level fits.
- `event-building-destination` (WARNING): for a direct country event option that
  builds one level in a random owned or controlled state, the event or option
  trigger must guarantee one state that meets the whole selector limit. Every
  possible pick must be owned and controlled with an unlocked slot for that
  building, or gain a slot before building. A grant or proven removal cannot make
  a state pass the earlier selection. Checks coast, region and queued construction
  filters. `event-building-unresolved` (WARNING) flags unknown state filters or
  slot sources. The check skips multi-build selectors and does not follow event
  callers or prove delivery. Check the state's building count in game.
- `building-missing-province` (ERROR): `add_building_construction` of a province
  building with no `province` key. The engine rejects the effect.
- `province-id-in-selector-block` (ERROR): `province = { province = <id> }` inside
  `add_building_construction`. The block takes a selector, so nothing is built.
- `coastal-building-not-coastal` (ERROR): a coastal province building sits in a
  province that `map/definition.csv` does not mark as coastal land, or that is not
  listed there. It reads `history/states/` `buildings = { 1234 = { ... } }` blocks and
  `add_building_construction` with a numeric `province` or `province = { id = ... }`.
  Provinces picked at runtime (`all_provinces`, `limit_to_coastal`, variables) are not
  checked. State-level coastal buildings such as `dockyard` have no province to check.
- `reactor-owner-without-nuclear-status` (ERROR): a tag starting with a
  `nuclear_reactor` grants no non-default `nuclear_status` idea in its
  `history/countries/` file. Skipped when no `nuclear_status` group exists.
- `granted-building-without-project` (ERROR): a tag starting with a building that a
  special project's `set_building_level` grants never completes that project in its
  country file.
- `map/definition.csv` is in the CI workspace and selects the validator through the
  `map-definition` group. A staged change to it or to `common/buildings/` rescans every
  file. A staged run always reads the state, country, idea, and project files the
  ownership checks join, and reports their findings.

## validate_characters.py

- `trait-role-mismatch` (ERROR): a unit leader trait from the wrong branch (`land`,
  `navy`, `operative`) loads silently and never applies. Only the branch is compared.
  Corps commander traits on field marshals are not a finding, since vanilla does it.
- `undefined-unit-leader-trait` (WARNING). `common/unit_leader` is `replace_path`'d, so
  the mod's files are the whole trait universe.
- Advisor slots: each slot owns a pool file in `common/country_leader/`
  (`01_high_command_traits.txt`, `01_army_chief_traits.txt`, `01_navy_chief_traits.txt`,
  `01_air_chief_traits.txt`). A trait belongs to the pool of its file, not its name
  prefix. New pool: add the file and one `SLOT_POOL_FILES` entry.
- `advisor-trait-slot-mismatch`, `undefined-advisor-trait`, `unit-leader-trait-on-advisor`,
  `advisor-trait-on-unit-leader`, `advisor-pool-file-missing` are ERROR. Chiefs scale
  5/10/15% and high command 4/8/12%, so a crossed assignment is a sprite and tier defect.
- `TAG_`-prefixed traits are exempt from the slot check. Traits outside the four pool
  files are unclassified. `country_leader` blocks are not scanned.

## validate_countries.py

- `country-names-missing` (ERROR): every tag defined before `dynamic_tags = yes` needs a
  top-level block in `common/names/`, or the game logs an error and uses `default`
  names. Aliases are not checked.
- `graphical-culture-unregistered` (WARNING): a top-level `graphical_culture` value in a
  country file is listed in `common/graphicalculturetype.txt`. Only bare identifiers
  count, and the registry is read as a bare identifier per line.
- `graphical-culture-registry-missing` (WARNING): the registry file is absent, so the
  above cannot be judged.
- `country-leader-effect-missing` (ERROR): every tag defined before `dynamic_tags = yes`
  needs a top-level `set_leader_<TAG>` in `common/scripted_effects/`. `set_leader` builds
  that name with a meta_effect, and an undefined one logs `Unknown effect-type` when it
  runs. An empty body is enough: the game then generates the leader.

## validate_decisions.py

- `missing-decision-log` (ERROR): a `complete_effect` with effects but no `log =`.
- `redundant-fire-only-once` (ERROR): `fire_only_once = no` is the engine default.
  Delete the line.
- `undefined-unlock-tooltip-target` (ERROR): `unlock_decision_tooltip` and
  `unlock_decision_category_tooltip` name a definition the engine looks up at render. A
  stale name leaves the tooltip empty while the unlock still happens. The category form
  takes the bare token only.
- `untargeted-decision-activation` (WARNING): `activate_decision` names a decision with
  `targets`, `target_trigger`, `target_array` or `state_target`. WARNING until the
  Dutch Suriname calls fixed in #7674 reach main, then ERROR.
- `validate_formable_commitment_sync` (ERROR): contract in `formable-reference.md`.
- `decision-cosmetic-targeting` (WARNING): explicit country targeting is a review
  candidate when the script does not use `FROM` or a `war_with_target_on_*` hint.
  A single target named by a matching uppercase country token in the decision ID
  is explicit enough. State/map targeting, script-only `allowed = { always = no }`,
  target arrays, and dynamic country variants are skipped. Comments and quoted text
  such as logs do not count as script use. This is advisory: localisation and called
  scripts may consume `FROM`, and a single-target decision may depend on it too.
  Verify those dependencies and visibility before removing targeting. The check
  neither follows those references nor rewrites decisions or creates icons.
- `decision-state-timer-lock` (WARNING): a state decision with a positive literal
  `days_remove` tests a state flag in `target_trigger` on `FROM` while holding a
  country flag lock. The check matches the gate in `available` to opposite direct
  writes in `complete_effect` and `remove_effect`. A state flag in `visible` alone
  does not count. Move the target during the timer in game to verify that cleanup
  runs once and the new controlled target becomes usable.
- `decision-available-repeats-root-trigger` (WARNING): a depth-0 `available` line that
  exactly matches a depth-0 `target_root_trigger` line, after whitespace is collapsed.
  `target_root_trigger` runs once a day, and `available` runs every tick for every
  target. This is advisory. If another country can change that ROOT state mid-day, the
  copy guards the rest of the day, as with `EUU_voting_rights_suspended` in the EU
  council decisions. Keep such a copy, for example as `hidden_trigger`. A cooldown
  the decision sets on ROOT needs the recheck and is not a repeat. Script-only
  `allowed = { always = no }` decisions are skipped.
- `decision-root-trigger-reads-from` (WARNING): `target_root_trigger` runs before a target
  is bound, so a `FROM` read there checks nothing. Scripted triggers it calls are
  followed. Move the condition into `target_trigger`. Script-only
  `allowed = { always = no }` decisions are skipped.
- `decision-target-state-not-in-available` (WARNING): a flag or idea that
  `complete_effect` writes inside `FROM`, making an opposite-polarity read in
  `target_trigger` fail, and that `available` does not read. `target_trigger` runs once
  a day, so the decision can be taken again on the same target until the next pass.
  Re-check the state in `available`, inside `hidden_trigger` if it is not player-facing,
  as the EU council decisions do. A `days_re_enable` or `fire_only_once = yes` decision carries a verify
  note: the same country cannot repeat it, so it matters only if a second country can
  take it. When it is also locked to one runtime `tag` (in `allowed`,
  `target_root_trigger`, or the category `allowed`), nobody can and it is skipped.
  `original_tag` admits civil-war split-offs, so it keeps the verify note. Script-only
  `allowed = { always = no }` decisions are skipped. Known gaps: variables and other
  state, reads through scripted triggers, and sibling decisions that share one flag.
- `validate_random_seed` (ERROR): covers `random_list` and bare `random`. Exempts
  `fire_only_once = yes`. Only an absent `fixed_random_seed` is a finding.
- `missing-decision-localisation` (WARNING): a name key, `name`/`desc` override, or
  `custom_cost_text` that resolves to nothing. `<id>_desc` is not required.
- `ai-only-decision-localisation` (WARNING): a key that exists for an AI-only decision or
  category. AI-only means an unconditional depth-0 `is_ai = yes` in `visible`,
  `available`, or `allowed`, or a category gated that way. `is_ai = yes` nested in `OR`,
  `if`, or a tag scope is conditional. `custom_cost_text` and categories named by
  `unlock_decision_category_tooltip` are exempt.
- `missing-decision-icon` (WARNING, opt-in `--missing-icons`, passed in CI): a decision
  `icon = X` passes if `X`, `GFX_decision_X`, or `GFX_X` exists. A category `icon = X`
  takes `GFX_decision_category_` instead. A category `picture` is the full sprite name.
  Without an install, vanilla names come from `vanilla_sprites.txt`. The flag also
  drives the focus-tree check.
- `unannounced-decision-category` (WARNING, opt-in `--unannounced-categories`, passed in
  CI): a category whose `visible` waits on a flag, focus, idea, or variable, with no
  `unlock_decision_category_tooltip` naming it and no `unlock_decision_tooltip` naming
  one of its decisions. History mentions do not exempt a category.
  `unannounced_category_exempt` in the config records each exception and its reason:
  startup gates, shared state with no single owning-country unlock effect, and balance
  of power categories that have no name key to render.
- `decision-id-case` (WARNING, `--id-case`, on in CI): keep ordinary words after the
  directive lowercase. The check accepts whole registered tags and tag aliases,
  formable codes from the formable catalogue, abbreviations from English party and
  organization names, and `validate_decisions.id_case_abbreviations`
  from `validation_config.json`. Multiple abbreviations can appear in the same ID.
  The separate cosmetic targeting check still verifies the decision's country target.
- A `Decision <id>` or `Mission <id>` log naming another decision is caught by
  `_check_decision_log_id` in `check_common_mistakes.py`, not here.
  `tools/linting/fix_log_ids.py` rewrites it.
- `decision-icon-slot-mismatch` (ERROR): the decision UI draws icons at native texture
  size, so art for one slot renders wrong in another. Bands by longest edge: decision icon
  up to 36, category icon 48 to 79, picture 80 and up. Sizes in the gaps are not reported.
  `slot_exempt_sprites` in the config are accepted anywhere.
  `tools/assets/resize_decision_icons.py --dry-run` shows the fix: it resizes in place
  when nothing else uses the texture, else writes a resized sibling and repoints. It
  skips vanilla art.
- `decision-icon-unmeasured` (WARNING): an icon whose texture is not on disk, so its
  slot size is unchecked. In CI this means the art lives outside the shipped trees
  (see `validation-pipeline.md`); confirm the size locally.
- `category-desc-image-overlap` (WARNING): a category `<id>_desc` that opens with a
  `£icon` draws the art at native size and can cover the header. Minimum leading `\n`:
  `ceil((height / 2 - 22) / 16)`. Not confirmed pixel for pixel in game.
- `decision-ai-will-do-ignores-cost` (ERROR): the decision twin of
  `event-ai-chance-ignores-cost`, with the same known gaps. A finding behind a treasury
  `custom_cost_trigger` carries a "verify" note, because the engine already stops a
  country that cannot pay. A decision that must stay unguarded, such as a deadline the
  AI cannot miss, needs a reason in `ai_cost_exempt`. An exemption skips the whole
  decision, not one cost, so re-check its reason when the decision gains a new cost.
- `decision-unneeded-treasury-guard` (WARNING): the decision twin of
  `event-unneeded-treasury-guard`, read over the whole decision, with the "Who pays"
  rules and gaps under `validate_events.py`. `cost` and `ai_hint_pp_cost` are political power prices, a treasury custom cost
  is money, and the `modifier` block can commit money. FROM is the target.
- AI reach: this check and the AI factor check skip a decision the AI cannot see. That
  is an unconditional `is_ai = no` or `always = no` in the decision's `visible` or
  `available`, or in its category's own `visible`, `available`, or `allowed`. The match
  may sit inside `hidden_trigger` or a tooltip wrapper, as in
  `hidden_trigger = { always = no }`. Under a tag scope, `OR`, `NOT`, `AND`, or `if` it
  is conditional, so the decision stays reachable.
- `decision-custom-cost-not-charged` (WARNING): a `custom_cost_trigger` that checks
  treasury, political power, command power, manpower, or equipment needs a matching
  charge in `complete_effect`. A charge found only in `remove_effect` is reported as
  late; timeout and cancellation payments do not satisfy the check either. All five
  resource kinds follow scripted effects in the choosing country's scope, including
  nested math and equipment transfers. Previews, quoted text, foreign-country writes,
  literal `always = no` branches, and zero-chance random blocks do not count as payment.
  Amounts, equipment types, and dynamic branch coverage are not compared. Other custom
  resource variables and scripted cost triggers still need manual review.
- `decision-days-remove-without-effect` (WARNING): a `days_remove` timer that nothing
  reads. A `remove_effect`, a top-level `modifier`, `targeted_modifier`,
  `war_with_on_remove`, or `war_with_target_on_remove`, or a `has_decision` naming the
  decision anywhere in shipped script exempts it. Repeatable
  decisions that use the timer as a cooldown are reported too; `days_re_enable` is the
  cooldown. Missions are skipped, though some set `days_remove`. Known gap: a
  `has_decision` in the decision's own block also exempts it.
- `decision-money-charged-late` (ERROR): money a non-mission `remove_effect` charges,
  by the cost rules of `decision-ai-will-do-ignores-cost`, directly or through the
  scripted effects it calls. Building payments are not followed, since they are paid on
  delivery: an effect that holds `add_building_construction`, `add_offsite_building`, or
  `skip_payment`, or calls one that does. A treasury custom cost that
  `decision-custom-cost-not-charged` already reports as late is not repeated. An
  outcome rather than a price, such as an annexation inheriting debt or a charge per
  subject converted at the end, needs a reason in `late_charge_exempt`, which also
  skips the whole decision. `timeout_effect` and `cancel_effect` are not read. Known
  gap: a building built in the decision itself and paid through a separate effect still
  counts (Syria's cotton investment is exempt for this).
- `decision-treasury-gate-below-charge` (WARNING): the highest literal `treasury > N` in
  `available` and `custom_cost_trigger` against the literal `treasury_change` charges at
  the top level of `complete_effect`. A scripted trigger's minimum comes from its body,
  not its name. Only `hidden_trigger` and the
  tooltip wrappers are looked through. A gate within 0.1 of the charge, such as `> 1.4`
  for 1.5, is how the mod writes `>=` and passes. Known gaps: the long `var = treasury`
  form, `NOT = { treasury < N }`, a gate inside `OR` or `AND`, and a charge inside an
  `if` or built from a variable.
- `decision-trigger-reads-temp-variable` (WARNING): `custom_cost_trigger`, `available`,
  or `visible` reads a name in a `check_variable` that the decision's effects set only
  with `*_temp_variable`. A name the trigger sets, or that any scripted trigger sets as
  a temp variable, is exempt, since scripted triggers can calculate their own temps.
  Known gaps: a name set persistently elsewhere in the mod still counts as temp,
  and a value read inside a math block is not seen.
- `decision-duplicate-log` (WARNING): more than one `log` at an effect block's own level,
  reported by the same pass as `decision-log-not-first`.
- `decision-check-covered-by-category` (WARNING): a depth-0 line in a decision's
  `visible`, `target_root_trigger`, or `available` that its category's `visible` or
  `allowed` also holds. A hidden category hides its decisions from players and the AI.
  Lines match whole, with whitespace collapsed. Lines that read `FROM` are skipped, and
  so are missions, which still tick in a hidden category. A state target reads `visible`
  and `available` on the state, so only its `target_root_trigger` is compared. A tag pin
  in `visible` or `available` that the category `allowed` holds is left to the tag
  re-check. Known gap: the category `allowed` runs once at game start, so it covers only
  lines that cannot change. A dynamic line there is its own bug.
- `decision-category-gate-candidate` (WARNING, report-only): a category whose decisions,
  two or more, all share a line in `visible` or `target_root_trigger`. Checks that only
  appear in `available` on a decision control selection and stay on that decision.
  Categories with missions or `visible_when_empty = yes` are excluded because
  moving a gate can hide the category UI even if its mission timers still tick.
  A decision's `visible` checks are not move or removal candidates when
  `cancel_if_not_visible = yes` uses them to cancel the active decision.
  Review active decisions before moving a shared visibility check.
- Decision staffing guards are not checked. A money guard does not prove that
  the target state can staff a building; scripted building chains need a separate
  target-state analysis.

## validate_dynamic_modifier_guards.py

- `remove_dynamic_modifier` on a scope not carrying the modifier logs an error and does
  nothing. The removal must sit under a `limit` holding `has_dynamic_modifier` for the
  same modifier, at any depth, same-scope or re-entering the target scope.
- A flag, idea, or variable proxy is still a finding. `trigger`, `available`, `visible`,
  and `allowed` are not guards. The error ignores `has_dynamic_modifier`'s `scope =`.
- `unproven-remove-dynamic-modifier-guard` (WARNING): a limit names the modifier but
  does not prove it on the removal's scope with the same `scope =`. Only the current
  scope and literal state IDs match. `ROOT`, `PREV`, country tags, `random_list`
  buckets, and earlier sibling effects are not followed, so a warning is a review lead.

## validate_equipment_upkeep.py

- Every land equipment archetype needs a deployed and a stockpile term in
  `equipment_operative_cost` (ERROR).
- Every sub_unit needs a term in its personnel count in `update_military_rate` (ERROR).
  Ships go in `navy_count` and battalions in `land_count`. Aircraft need a deployed and a
  stockpile term in `airforce_count`.
- Not checked: missiles, which are charged per launch site, `group = support` companies,
  which are charged only through their equipment, and whether a weight is right.
- Exemptions are `upkeep_exempt` and `unit_count_exempt` in `validation_config.json`. An
  exempt name that gains a term is a WARNING.

## validate_equipment_variants.py

- `equipment-variant-unavailable` (ERROR): an effect sequence creates a named variant
  without an assured enabling technology, then uses it in `add_equipment_production`,
  `create_ship`, or `add_equipment_to_stockpile`. Technologies resolve through
  `enable_equipments`, not by matching ids.
- It follows effect order, direct technology guards, conditional grants, and
  `allow_without_tech = yes`. Country history through the earliest bookmark supplies
  starting technologies only for proven recipients. Tooltip effects and foreign scopes
  cannot supply an unlock. Starting-history DLC branches support both nested and
  sibling `else`/`else_if` forms.
- Scripted-effect calls share the caller's country, guards, technologies, and pending
  variants, including nested calls across files. Definitions are checked through their
  callers, not as separate executions. Recursive calls stop at an active effect.
  Changes to effect definitions rescan callers, and findings identify the creation and
  consumption files.
- It does not follow unrelated event or focus chains, substitute scripted-effect
  parameters, or resolve dynamic names, so findings need review.

## validate_history.py

- Faction opinion variables (ERROR): country history `set_variable` writes that use a
  bare internal faction id (from `common/ideas/00_law_internal_factions_ideas.txt`)
  instead of `<id>_opinion`. `setup_init_factions` defaults a missing
  `<id>_opinion` to 50, so the intended starting opinion is silently lost.
  Both `id = N` and `var = id value = N` forms are checked; comments and quoted
  strings are ignored.
- `history-influence-order` (WARNING): country history writes to `influence_array`
  or `influence_array_val` need preceding `init_influence` and following
  `sort_influence` (or its `recalculate_influence` wrapper). A later initialization
  clears earlier writes; a sort before a later write is premature.
- Checks track explicit country scopes, ROOT/THIS, hidden effects, and conditional
  paths. Dated setups remain independent. Comments, tooltip blocks, unrelated
  arrays, and countries without foreign influence writes do not require setup.
  Arbitrary scripted effects and dynamic country scopes are not expanded.
- Warning-only while the audited content backlog in #5825 remains. The existing
  history CI batch selects this check for country-history changes.

## validate_events.py

- `date-gated-not-scheduled` (ERROR): MD fires historical events from
  `common/scripted_effects/00_yearly_effects.txt`, and the event's own `date >` is only
  a guard. An event with the guard and no schedule is dead content. Exempt: events
  reachable from a scheduled ancestor, fires from focuses or decisions, `random_events`
  pools, and chance-rolled `random` polls. A `date <` bound alone is an expiry guard.
- `scheduled-event-date-bound` (ERROR): a `date` comparison in an event's own
  trigger is redundant when only the yearly effects fire it. The yearly slot fixes
  the schedule; a `date <` bound can silently drop a fire when `random_days`
  spills past it. Events with another fire path (focus, decision, chain, or
  on_action `random_events` pool) may need the guard and are exempt.
- `event-fire-type-mismatch`, `malformed-event-fire` (ERROR).
- `event-option-log-without-effect` (ERROR): an option with a log but no effects is
  dead code. Tooltips count as effects. `fix_event_option_logs.py` removes dead logs.
- `event-option-log-id` (ERROR): log the option's own id, not a neighboring option's.
  Version strings and dotted scopes are not event ids. Exemptions live in
  `validation_config.json` `option_log_id_exempt`.
- `event-option-duplicate-name` (ERROR): an option with no `trigger` always
  displays, so reusing a sibling option's `name` shows two identical labels (or
  two labels for one choice). Options with mutually exclusive triggers may share
  a name on purpose; that case is not reported.
- `event-ai-chance-ignores-cost` (WARNING): authoring rules and cost kinds are in
  `event-reference.md`, "Cost-aware AI weights". A literal country scope is the
  receiver when a conjunctive event trigger requires `tag = TAG`, even with other
  conditions. `original_tag`, foreign-scope tags, and tags mentioned only inside
  `OR` or `NOT` do not prove the receiver.
  - Display-only `effect_tooltip` costs and temp writes do not execute.
  - Both AI cost checks skip events whose option tag gates are pairwise disjoint.
    Conjunctive `tag` or `original_tag` requirements and direct `NOT` exclusions can
    prove that no receiver sees two options. Different identity fields, `OR` gates,
    and foreign-country checks do not prove a split.
  - Skipped: an option at `base = 0` with no `add` while another option can win, and
    a cost kind every option always pays, or every option pays only sometimes. A kind
    some options always pay and others only sometimes pay is not shared. An
    `if`/`else` chain or `random_list` whose every arm charges counts as always, and
    so does a charge behind the `MD_skip_treasury_cost` flag or an unset
    `skip_payment`. Tax rate is never shared, since options can move it apart.
  - Unequal shared literal prices need a guard above the cheapest AI-eligible
    choice, provided no option has a `trigger`. This covers direct stat losses and
    literal `add_to_variable` / `subtract_from_variable` money changes. Decimal sums
    keep equivalent fractional prices equal. A base-zero choice without an `add`
    cannot supply the cheaper fallback.
  - Unmeasured prices keep the shared-kind exemption: scripted or computed costs,
    conditional branches, option trigger gates, mixed gains and charges, and balance
    rewrites or clamps. A kind every option pays only sometimes is still skipped,
    even at different odds. Charges that depend on a variable set in each arm stay
    conditional. Costs behind conditions that can never hold still count. Stored negative values built from math or arrays, unsubstituted
    `[TOKEN]` values, custom cost-guard triggers, delayed event-chain costs,
    nonconjunctive recipient gates, caller-derived recipients, and single-option
    events. Review these manually.
- `event-unneeded-treasury-guard` (WARNING, opt-in with `--check-ai-chance-costs`): an
  `ai_chance` modifier that lowers the weight on bankruptcy or a high deficit, on an
  option that costs the choosing country no money. A political power cost justifies
  the bankruptcy check only. The chooser's tag comes from the event or option
  `trigger`. Payers and commitments follow "Who pays" below.
- Who pays (all three unneeded-treasury-guard checks): only the chooser's costs count.
  - Payers: ROOT is the chooser, and so is its own tag. FROM, country iterators, and other
    tags are other payers. With no known tag, any literal tag may be the chooser. A state
    scope charges its parent. Previews never execute, and `skip_payment = 1` waives a
    later build, even inside a moved scope block.
  - Commitments (`script_commits_money`): a war, which also costs its target; a money
    modifier moved the costly way, which means cost or interest up, tax or income down,
    matching `color_type`; a value that is not a literal; and idea changes whose net in
    one block raises a money modifier or a spending law level (`spending_new_level` in
    the idea's `on_add`). Adding an idea that gates a raise of `additional_expenses_rate`
    in a scripted effect commits money too (`mark_running_expense_ideas`), and so does
    one that gates a raise of a plain variable later added to the rate, such as a
    subtotal. Removing one, a `NOT` gate, a nested `else`, and a subtotal fed from a
    file that never names the rate do not count.
    The `spending_law_scripted_change` flag alone commits nothing,
    and `tax_rate_change_multiplier_modifier` prices political power, not money.
  - Chains: fired events and called effects are followed to a fixed point. A fired
    event's FROM is its sender, and an explicit ROOT in a scripted effect is the
    caller's ROOT. Another country's choice charges the chooser if any option does. A
    follow-up the chooser answers itself charges only when every free pick does (no
    `trigger`, not `base = 0`). Branches and event triggers count as possible. A dynamic
    event id counts as a cost, while an undefined id and a cycle with no charge are free.
  - Known gaps: receiver identity from callers, partner-event branches gated on the
    receiver's tag, income an idea earns through money-system script that reads
    `has_idea`, and tax rate changes, which count in either direction.
- `event-corruption-pp-cost` (WARNING, opt-in with
  `--check-corruption-pp-costs`, passed in CI): event options with a literal negative
  `add_political_power` and `decrease_corruption` in the choosing country, without a
  recognized local guard. Each decrease refunds 150 PP at level 1, so only a charge
  above 150 PP per decrease is reported. Event/option triggers and nested `if`
  limits can supply a lower corruption-level bound; fewer decreases must run than
  that bound. A direct
  level-1 exclusion supplies a bound of 2, so repeated decreases still need review.
  Entry bounds are discarded when event `immediate` effects can change corruption.
  Option bounds are discarded when a literal corruption-idea change precedes a
  decrease in that option. Nested `if` bounds expire after a corruption-idea change
  before a later decrease; a guard evaluated after an earlier change can establish a
  fresh bound. Every relevant operation must be guarded before nested limits suppress
  an option. Numeric state scopes are excluded; only explicit `ROOT` effects are
  followed back to the choosing country. Numeric weights directly under `random_list`
  remain in the choosing country's scope. Run:

  ```sh
  python3 tools/validation/validate_events.py --path . --check-corruption-pp-costs \
    --workers 1 --no-color --no-cache --output /tmp/event-corruption-audit.txt
  ```

  This runs all event checks; review the `event-corruption-pp-cost` diagnostics.
  Findings are review candidates, not proven content bugs. Dynamic PP costs,
  scripted-effect bodies, caller conditions, surrounding conditions in foreign scopes,
  and indirect corruption mutations are not followed. Mutually exclusive branches are
  aggregated. These gaps keep the check at WARNING. No decisions are checked.

- `news-option-coverage` (WARNING): a visible `major = yes` news event must give
  each recipient exactly one option. Checks broadcasts with no event `trigger`
  or `show_major`. Options may be unconditional or use literal `tag` or
  `original_tag` tests and direct `NOT` exclusions, using the same identity field
  throughout. It checks each named tag and everyone else. Mixed identity fields,
  other predicates, and in-game recipient reachability are not evaluated.
- `event-option-coverage-unproved` (WARNING): every option has a `trigger` and the
  check cannot prove that one of them always shows. The event's own `trigger` counts as
  known, since the engine checks it on every fire. Two limits: it proves nothing for a
  `major` event, whose options other countries read, and after an `immediate` only its
  `tag` and `original_tag` checks still count. When only the callers guarantee an
  option, put the condition in the event trigger, or add a reason to
  `option_coverage_exempt`.
- `event-option-shared-trigger` (WARNING): every option repeats one condition. Move it to
  the event `trigger`, or drop it when the event trigger already requires it, directly
  or through a scripted trigger. Conditions compare per scope, so the same check in two
  states is not shared. Not checked: `major` events, events with an `immediate`, dice
  rolls, temp variables, and conditions that match in meaning but not in text.
- Other gaps from #5738 are not checked:
  - Double building charges need both payments resolved to the same country and
    reachable path. Adjacent costs alone do not prove a double charge.
  - Receiver identity inferred from event callers needs all call paths, including
    scripted effects and scope changes. `korea.60` through `korea.63` have no literal
    receiver tag gate, so the cost check cannot prove their receivers.
  - Flag-loop reachability needs all flag setters and executable caller guards.
    References alone cannot prove that a cycle is unreachable.
- Event pictures: both event windows draw `event_picture` at native size.
  `event-picture-format-mismatch` (ERROR) classifies by aspect ratio, not name: country
  art up to 1.45, news art from 2.0. The band between is not reported. For a sprite
  shared by both windows, split it into a `news_`-prefixed and an unprefixed pair
  instead of editing call sites.
- `hidden-event-picture`, `news-event-picture-omitted`,
  `placeholder-event-picture` (ERROR). Only pictures at depth 0 of the event body count,
  so leader portraits inside `immediate` do not.

## validate_file_paths.py

- Windows resolves paths case-insensitively and Linux does not. A mod path that differs
  from a vanilla path only in case replaces it on Windows and loads beside it on Linux,
  so the platforms hash different file sets and cannot play multiplayer together.
- The checksummed set is `common/**/{*.txt,*.lua}`, `events/**/*.txt`,
  `history/**/*.txt`, and `map/**/{*.txt,*.map,*.bmp,*.csv}`. Collisions inside a
  `replace_path`'d directory are WARNING. `replace_path` is not recursive.
- It reads path names from the git index against `vanilla_paths.txt`. The in-mod case
  check overlaps the `check-case-conflict` hook on purpose.
- `source-art-format` (ERROR): under `gfx/`, `.psd`, `.xcf`, and `.tif` cannot load, and
  `.png` and `.jpg` load uncompressed without mipmaps. Convert with
  `tools/assets/md_art_convert.py`. `map/` is out of scope.
- `scripted-loc-file-prefix` (WARNING): tracked `.txt` files directly under
  `common/scripted_localisation/` lack a two-digit `NN_` prefix. This is an initial
  slice of #1572; it does not check tag ownership, suffixes, or other directories.

## validate_focus_tree.py

- `relative-position-forward-ref`, `relative-position-missing-target` (ERROR): the engine
  resolves focus positions in file order. Targets in another file are not checked.
- Focus geometry (WARNING): see the
  [coordinate policy](../../tools/validation/README.md#focus-coordinate-warnings).
- `missing-focus-log` (WARNING): a focus whose `completion_reward` (joint variants
  included) or `select_effect` runs something, with no `log` in any of them. A focus
  with no effect block, or one holding only a log, is not reported. Joint focuses log
  in each joint reward block that runs something.
- `focus-allow-branch-leak` (WARNING): a focus with its own `allow_branch` under an
  ancestor whose `allow_branch` can hide the branch, without repeating its conditions.
  A condition the ancestor checks only under the `obsolete_focus_branches_visibility`
  HIDE rule is also met when the child checks it without that rule.
- `unneeded-treasury-guard` (WARNING): the focus twin of
  `event-unneeded-treasury-guard`, over the completion rewards. The focus `cost` is
  completion time, never a price. A literal political power loss justifies the
  bankruptcy check. A literal `debt_change` cut is free, and a tax rate effect counts
  as a cost. A building effect after `skip_payment = 1` in the same or an enclosing
  block costs nothing. The owner's tags come from the tree's `country` block. Payers,
  commitments, and chains follow "Who pays" under `validate_events.py`; a treasury
  check scoped to a foreign payer is matched only to costs in that payer's scope.
  Known gap: an event chain charge never raises `missing-bankruptcy-guard`.
- `pp-malus-completion-reward` (WARNING): a literal `add_political_power` loss in a
  reward. Every eligible path through `available` must require enough PP from the
  payer to cover the literal debits that can execute together. The validator uses
  direct trigger and effect structure for this check. Indirect scripted branches
  can require manual review.
- `split-treasury-charges` (WARNING): one reward shows two or more owner treasury
  charges. It counts `modify_treasury_effect` and building effects that read
  `skip_payment`. A `modify_treasury_effect` applying a positive literal is income
  and is not counted. Branches, previews, and hidden blocks render apart, so charges there
  are not counted. Known gap: an expenditure preset beside a building effect is not
  counted.

## validate_ai_path_rules.py

- `common/national_focus/eritrea_puppet.txt` contains Ethiopia's Eritrean federation-
  puppet content. Its owner factor is 0 plus 1 for ERI, below `generic_focus`'s day-one
  factor of 2, so it does not need an ERI day-one AI path rule.

## validate_gfx_references.py

- The unused-sprite check is opt-in behind `--report-unused`. `MD_GFX_HIDE_UNUSED=1`
  hides the orphan list and keeps the case and duplicate findings.
- Sprite names the engine builds from mod data are resolved into the reference set, so a
  sprite still reports once its backing declaration is deleted: `GFX_<FOCUS_FILTER_X>`,
  `GFX_EMI_<module>`, `GFX_SMI_<module>`,
  `GFX_unit_<subunit|category>_icon_{small,medium}[_white|_black]`,
  `GFX_<TAG|graphical_culture>_ace_<m|f>_<n>`, bare decision icons as
  `GFX_decision_<icon>` and `GFX_decision_category_<icon>`, and anything a `[...]`
  template in scripted loc or a scripted-GUI `image` can build. A template with under four
  literal characters after `GFX_` is rejected, except `GFX_[?x.GetTokenKey]`, which
  resolves `GFX_<token>` for every synchronized dynamic token. Known gap: a sprite that
  shares a token's name never reports, whichever variable holds the token.
- True exemptions: equipment, tech, and designer icons, and any name vanilla also defines.
- `sprite-ref-case` (ERROR): an English `£name` that matches a sprite only
  case-insensitively, so the icon is missing on Linux. `undefined-loc-sprite` (ERROR): an
  English `£name` that matches no sprite at all. A `£` before a digit is the pound sign.
  `unused-sprite-case` (WARNING): a sprite whose only reference is miscased.
- `sprite-texture-folder` (WARNING): idea and decision sprites are checked against their
  respective texture folders. `GFX_idea_x` may share the keyboard glyph at
  `gfx/texticons/keys_and_clicks/x.dds`.
- `duplicate-sprite`, `case-variant-sprite` (ERROR): the message says whether the blocks
  share a texture. Unquoted `texturefile` values are read the same as quoted ones.
- `missing-designer-icon` (WARNING): an equipment module, or a module category, with
  neither a `GFX_EMI_<name>` nor a `GFX_SMI_<name>` sprite in the mod or vanilla. A
  category counts only when a hull slot offers it next to another one, because the
  designer shows no category in a single-category slot. A category with no modules still
  reports: draw the icon or drop it from the slots. Known gaps: a module's `gfx =`
  fallback icon is not read, and neither are categories that only an equipped module
  unlocks.
- `untracked-placeholder-art` (WARNING): an uppercase `TODO` or `PLACEHOLDER` comment in
  `interface/**/*.gfx` with no issue number, such as `(#1234)`, on the same line.
- `raw-icon-path` (ERROR): `icon =` inside `create_equipment_variant`, or an entry in a
  `graphic_db` `icons = { }` block, that is a texture path instead of a `GFX_` sprite.
  Quoted and unquoted, slash or backslash. Comments and focus-tree `icon =` are ignored.
  `_documentation.info` is not scanned. Raw plane paths crash the macOS air battle window.
- `undefined-font` (ERROR): a `.gui` font naming no `bitmapfont` renders in the default
  face. Vanilla names come from an install or `vanilla_fonts.txt`.
- Sprite names in generator-managed `.gfx` files come from the texture filename. Rename
  the texture and update `texturefile`, not the entry.
- `dropped-vanilla-sprite` (ERROR), `dropped-engine-sprite` and
  `dropped-engine-gui-element` (WARNING): an MD file at a vanilla interface path replaces
  that file, so only `vanilla_ui_paths.txt` knows what it dropped. "Engine-named" means
  the exact NUL-terminated string is in the game binary. Names the engine builds at run
  time, and names stored only as the tail of a longer string, are missed. Non-`GFX_`
  sprite names (`resource_item_background`) are not read. Sprites the engine resolves
  from MD declarations (equipment, tech, `GFX_EMI_`, focus-filter icons) do not count as
  uses. A window counts as kept when any MD `.gui` defines it. Skipped under `--staged`.
  Script usage needs a render field or an equipment icon pool. A mention in a log
  or a decision `key` outside an icon block is not a render reference.
  Deliberate drops go in `dropped_gui_elements`.

## validate_ideas.py

- `idea-id-case` (WARNING, opt-in `--id-case`, passed in CI): keep ordinary words
  lowercase after a prefix registered in `common/country_tags/`. Shared IDs without
  a registered tag prefix and character `idea_token` entries are outside the check.
  The decision abbreviation rules also apply. Additional idea abbreviations and
  numbered spellings have reasons in `validate_ideas.id_case_abbreviations` in
  `validation_config.json`. Standalone single-letter suffixes such as `_I`, `_A`,
  and `_B` still warn. The CI report compares findings with main so existing
  warnings can be distinguished from new ones.
- Missing-icon audit (WARNING, always on): the sprite is undefined, exists only under a
  different case, or is a WIP icon pending art (`sprite_index.is_wip_texture`, which
  the focus and decision icon checks share). A mod WIP sprite that shadows a vanilla
  sprite name still reports.
- `missing-idea-localisation` (ERROR, behind `--missing-name-loc`): an idea whose name
  key has no English loc shows its raw id in every tooltip that grants it. The key is the
  `name = X` override when set, otherwise the idea id. Hidden categories and character
  `idea_token` entries are exempt. The CI core batch and the nightly run pass the flag.
  The commit hook does not, so there is no local signal.
- `missing-starting-desc` (WARNING, opt-in `--missing-starting-desc`, passed in CI): a
  national spirit granted with `add_ideas` or `add_timed_idea` in `history/countries/`
  whose `X_desc` is missing or blank. The game shows nothing in its place. Grants from
  `on_startup` and scripted effects are not followed, and spirits added later in the game
  are not checked.
- `loc-key-collision` (WARNING): an idea's `name = X` override resolves its name to `X`
  and its description to `X_desc`. When `X` is also a focus or decision id and resolves
  in English loc, one string silently overrides the other. Intentional sharing is allowed.
- `idea-quality` (WARNING): an idea `equipment_bonus` without `instant = yes` applies only
  to variants created afterwards. Exempt name prefixes go in
  `equipment_bonus_instant_exempt`.
- `idea-quality` (WARNING): `weekly_war_support` and `weekly_stability` in a top-level
  `modifier` on a `country` idea need a permanent grant to tick as intended. The check
  reads static `add_idea(s)` and `add_timed_idea` call sites across `common/`, `events/`,
  and `history/`; display-only `effect_tooltip` references are ignored. Timed-only ideas
  are skipped, while mixed grants are reported. A definition with no statically resolved
  grant is advisory because dynamic references and grants from outside those trees
  cannot establish permanence.
- `bonus-type-archetype-stack` (ERROR, also in `validate_mios.py`): a nested
  `equipment_bonus` naming a type category (`carrier`) and a child archetype of that type
  with the same modifier stacks twice. Helicopter operators are `type = carrier`.
  Distinct stats on the child are allowed.
- `equipment-bonus-overlap` (WARNING): an idea's `equipment_bonus` or an
  `add_equipment_bonus` effect grants the same stat to an archetype and its descendant
  in one bonus block. This includes `duplicate_archetypes`, such as amphibious chassis.
  Effects also warn on overlapping type categories and their children. Sibling targets
  and entries that share only `instant` do not stack.

## validate_localisation.py and validate_scripted_localisation.py

- `loc-yaml-*` (ERROR): tabs, curly quotes, version-number keys, missing colon spacing,
  excess indentation, missing closing quotes, and unescaped inner quotes. These check
  raw English lines, including comments and files exempt from other content checks.
  Findings use repository-relative paths for PR file matching, links, and annotations.
- `loc-em-dash`, `loc-backtick-apostrophe` (WARNING), and `loc-unbalanced-quote` (ERROR)
  scan only the quoted values in `localisation/english/`. Inch marks and quotes spanning
  paragraphs are expected false positives of the quote check.
- `loc-stray-dollar` (ERROR): a `$` that is neither `$$` nor part of a `$KEY$` or
  `$KEY|format$` reference, pairing `$` left to right as the engine does. The engine
  logs `Unmatched '$'` in `text.log` whenever such text is drawn. Keys an
  `interface/*.gui` element names as `pdx_tooltip` or `pdx_tooltip_delayed` are skipped:
  GUI tooltips do not log a lone `$`.
- `loc-gui-tooltip-dollar` (ERROR): `$$` in a key named as a GUI `pdx_tooltip` or
  `pdx_tooltip_delayed`. GUI tooltips print it as two dollar signs (seen in game on
  1.20.1), so that text writes a single `$`. Keys reached only through scripted
  localisation are not GUI tooltip keys.
- `loc-spaced-en-dash` (WARNING): a spaced en dash ( – ) used in place of an em dash. A
  dash between two numbers is a range and is skipped. Official names go in
  `spaced_en_dash_exemptions` (by loc key) or `spaced_en_dash_exempt_files` (by file) in
  `validation_config.json`.
- `loc-typo-watchlist` (ERROR): `typo-watchlist.md` entries in prose, excluding keys and
  runtime references. `it's` and `civilisation` are excluded as context-dependent.
- Prose warnings (repeated word, tripled letter, exact placeholder, dangling
  description): see `localisation-rules.md`.
- `loc-getter-spelling` (WARNING): a `[SCOPE.Member]` whose member is not a defined
  scripted loc is checked against `loc_objects_documentation.md`. Built-in getters match
  case-insensitively in game, so a case variant is a style finding. An unknown getter
  renders empty and logs nothing.

## validate_math_expressions.py

- `math-sibling-operator`, `math-from-read`, `math-limit-trigger` (ERROR). The traps are
  in `hoi4-data-structures.md`. Plain `set_temp_variable = { x = FROM.y }` copies are
  valid. Only expressions in variable effects are scanned, not `check_expr`.
- `math-divisor-zero` (WARNING): the inferred range of a `divide` operand in a
  variable expression includes zero, not necessarily a runtime failure. The scan
  follows nested operands, ordered `min`, `max`, `clamp`, addition, subtraction
  and scaling by a known number. It recognizes literal constants, direct assignments
  and simple guards, including a math `if` comparing a variable to zero, the `else`
  of a lower-bound check, an `if`/`else` chain that assigns in every arm, and
  `array^num` after an add to that array. Every `OR` arm must prove the guard.
  A guard holds through later blocks and loops that do not write the variable. A scope
  change keeps it only for `global.` variables and names the file writes only as temps.
  A write, including a loop's default `v` and `i`, or an unknown call drops it.
  `math-divisor-unresolved` (WARNING) means the scan could not bound the operand,
  for example an unknown macro. It does not follow initialization in other scripts.
- `ai-weight-temp-variable` (WARNING): a temp-variable write inside `ai_will_do`,
  `ai_chance`, or a scorer `score` block in `common/scorers/`. Follows scripted-trigger calls,
  including nested and negated calls, and reports once per weight block. Does not
  follow dynamically generated `meta_trigger` calls.
- `clamp-min-above-max` (ERROR, opt-in `--clamp-bounds`, passed in CI): a `clamp`,
  `clamp_variable`, or `clamp_temp_variable` whose literal `min` is above its literal
  `max`. A bound that is a variable, an `@constant`, or an expression block is not
  judged, so a swapped pair with one of those still passes.

## validate_mesh_textures.py

- Commit-stage only, since the CI workspace ships no meshes. `mesh-texture-empty`,
  `mesh-texture-missing` (ERROR). Lookup rules: `entity-system.md`. The missing-name
  check needs a HoI4 install and logs a skip without one.
- `mesh-texture-name-clash` (WARNING): a name a rendered material uses that two or
  more MD files under `gfx/` carry with different content, reported once per name.
  Identical copies pass. MD files only, not vanilla. Any staged `gfx/` file runs the
  hook, since a new icon can clash. WARNING while `black.dds` and `C7NLD.dds` (a tech
  icon and a model texture each) are renamed in a backlog PR, then ERROR.

## validate_asset_data.py

- `texture-not-dds-data` (ERROR): a `.dds` under `gfx/` or `map/` holding PNG, JPEG,
  TGA or data too short for a DDS header.
- `texture-art-standard`: legacy header, format, mipmaps and portrait size from
  `tools/assets/model_standards.py`. ERROR for staged and PR-changed DDS files,
  WARNING in a full scan. Flat event pictures and large portraits can stay
  uncompressed. Headers cannot prove alpha usage or compression quality. Use the
  printed `dds_standardize.py` preview, or re-export from source when it cannot fix
  the file. The DDS checks need neither numpy nor Pillow.
- Portraits under `gfx/leaders/` must be 156x210 or 38x51. `dds_standardize.py` never
  changes the size, so crop to shape and resize from source. The check cannot tell
  which of the two sizes a file should be, and it does not see a script that newly
  points at an old off-size file. Art drawn by a custom GUI panel is exempt through
  `PORTRAIT_SIZE_RULES`. Confirm that no character or leader uses a file before adding it.
- The commit hook also runs `tools/assets/audit_models.py` for files under
  `gfx/models/`. Broken mesh data is an ERROR. Triangle count and texture size
  findings are WARNINGs. These checks need numpy and log a skip without it.
  Fix mesh data with `tools/assets/optimize_mesh.py --repair-only`.

## validate_mio_icons.py

- The engine draws an equipment group as `GFX_<group>` and an archetype or type category
  under `equipment_type` as `GFX_military_industrial_organization_<token>`. A missing
  group sprite logs an error on every MIO refresh.
- `mio-equipment-group-icon` fires once at the group definition, `mio-equipment-type-icon`
  on each org block naming a non-group token. Both ERROR. `limit_to_equipment_type`
  carries no icon.

## validate_mios.py

- Gates: org-id format, `allowed = { original_tag = TAG }`, non-empty `on_complete`,
  initial-trait naming, and trait-grid x above 9. Negative x is the standard
  first column. `generic_` orgs and `generic_` initial traits are exempt.
- `mio-upgrade-payment-scope` (ERROR) catches payments that
  change scope, run conditionally, or bypass the standard MIO payment effects.
  `mio-upgrade-payment` catches guards without a payment and unsupported payment
  sequences. `mio-upgrade-available` and `mio-upgrade-ai-weight` require the guard
  for the ordered charges in both `available` and a zero-weight modifier after
  any `base` or `add` operations. The check reads effective payment and guard
  blocks through `include` and `override_trait`.
- `initial-trait-missing` (ERROR): neither the org nor its `include` chain has an
  `initial_trait`. The AI crashes the game when it rates such an org as a designer. An
  unknown or circular `include` supplies none, and `delete_included_values` can remove
  the inherited one. `replace_path` hides the vanilla orgs, so they are never a target.
- `mio-allowed-game-rule` (ERROR): `allowed` reads `has_game_rule`, directly or through
  a scripted trigger. The engine creates each MIO once at game start, before the chosen
  rules apply, so the check sees the default option and the MIO can exist for no
  country even with the rule on. Put rule checks in `visible`.
- Trait geometry (ERROR): `trait-geometry-parent-row` (child on or above its parent's
  row), `trait-geometry-mutex-row` (mutually exclusive traits on different rows),
  `trait-geometry-mutex-parents` (a `parent` or `all_parents` list naming two mutually
  exclusive traits locks the child out, `any_parent` is the fix). Unresolvable anchors
  and cycles report nothing.
- `trait-unreachable` (WARNING): no compatible set of ancestors satisfies this
  trait's required parents and `any_parent` alternatives. The check follows
  `include` and `add_trait` across files and prunes supersets. Missing or
  ambiguous tokens, cycles, counted parents, removals, overrides and searches
  exceeding 64 builds are unknown, not conflicts. A direct geometry error
  suppresses a second warning for the same exclusive parents.
- A staged base change rechecks trait reachability and overridden payment and
  affordability blocks in unchanged derived organizations.
- Localisation (ERROR): `header-text-not-tokenized` (a literal quoted `tree_header_text`
  is printed verbatim and cannot be translated), `header-text-loc-missing`,
  `trait-loc-missing`. Key resolution mirrors the engine: `TAG_<key>` wins, else the
  bare key.
- Dead `equipment_bonus` (ERROR): a bonus is a percentage of the equipment's base stat,
  so a stat the target never declares, or declares as 0, does nothing.
  `mio-bonus-no-base-stat`: nothing in scope declares it. `mio-bonus-partial-base-stat`:
  only part of the scope does. The partial check skips `initial_trait`, which cannot be
  split. `mio-equipment-type-unknown` (WARNING) suppresses the bonus check for its block.
  - Scope in `organizations/`: the trait's `limit_to_equipment_type`, else the org's
    `equipment_type`, else that of the org named by `include`.
  - Scope in `policies/` and company traits: each named block is its own scope. A
    policy's `same_as_mio` block reaches the attached MIO's departments, so it gets no
    check. Outside `policies/` it is an unknown type.
  - `NON_STAT_BONUS_KEYS` excludes the per-archetype production keys.
    `zero_base_exempt_stats` in the config is empty on purpose: confirm in game before
    adding a stat. The naval `*_factor` keys stay out of it. Vanilla declares their base
    on hulls and modules, and MD declares none, so they are dead here.
  - The stat index (`equipment_stats.py`) counts a stat only with a non-zero value, and
    scopes modules to the slots a hull accepts.
- Naval production bonus: ships are built in dockyards, which have no production
  efficiency, so `production_efficiency_gain_factor`, `production_efficiency_cap_factor`,
  and `production_conversion_speed_factor` do nothing on a ship.
  `mio-production-bonus-naval` (ERROR): everything the trait reaches is naval.
  `mio-production-bonus-partial-naval` (WARNING): mixed scope, a coverage note.
  `policies/` is out of scope because `same_as_mio` is not statically resolvable.
- `mio-design-team-type-uncovered` (WARNING): a `create_equipment_variant` names
  `design_team = mio:<org>` whose `equipment_type` does not cover the variant's
  archetype after `mio_cat_*` expansion, so the engine ignores the designer. A type
  the equipment index cannot resolve (a vanilla designer airframe) is skipped. A
  staged org edit does not rescan unstaged references; the full CI run does.
- A staged change in `policies/`, `common/country_leader/`, `common/units/equipment/`,
  `common/equipment_groups/`, or English loc rescans every org.

## validate_modifiers.py

- `zero-modifier` (WARNING): a literal zero in a modifier or equipment-bonus payload.
  Variables are not evaluated, and `hidden_modifier` blocks are not scanned.
- No pre-commit hook, so `common/dynamic_modifiers/` edits get no local signal.
- `redundant-enable-gate` (ERROR): a top-level `always = yes`, `original_tag`, or `tag` in
  a dynamic modifier's own `enable`. See `common/dynamic_modifiers/README.md`.
- `dynamic-modifier-name-loc` (ERROR): a dynamic modifier needs a bare-name English key.
- `dynamic-modifier-enable-block` (WARNING): the whole `enable` block is re-evaluated per
  tick per holder. The state usually belongs in the effect that adds or removes the
  modifier. `unknown-modifier` (WARNING) has known false positives.
- `unused-dynamic-modifier` (WARNING): no `add_dynamic_modifier` or building
  `state_damage_modifier` in `common/`, `events/`, or `history/` names the definition.
  In a `for_each_loop`, `modifier = [F]_dynamic_modifier` counts only for literal
  `token:` entries added to the loop's array with `add_to_array`. The `meta_effect`
  must bind `F` to the loop value's `GetTokenKey`. Bare or unresolved placeholders
  do not count as grants.
- Single-source caps (WARNING) come from the ordered `modifier_caps` rows in
  `validation_config.json`. The first row whose `match` glob covers a key decides it, so
  a specific row goes above the general `*_factor` / `*_modifier` 30% row. `skip` rows
  exempt AI weights and `interest_rate_multiplier_modifier`, a number of percentage points.
  Each row keeps its own category: `weekly-stability-war-support-over-cap`,
  `income-over-25-percent`, `worker-requirement-over-cap`,
  `excessive-modifier-over-30-percent`, and the `--unbalanced-modifiers` rows
  `unbalanced-roi` and `unbalanced-productivity`. These are balance review prompts, not
  hard caps (Issues #6371, #6494, #4370).
- A `bonus` row counts the direction a key's definition `color_type` colors green:
  positive for `good`, negative for `bad`. A definition without `color_type` is `bad`,
  the engine default. Keys MD does not define, and `neutral` ones, fall back to the key
  name: negative is the bonus for keys containing `cost`, starting with `expected_`,
  ending in `fuel_consumption_factor` or a worker or workforce requirement suffix, or
  listed maluses such as `consumer_goods_factor`. An `either` row counts both
  directions; its `bonus_cap` sets the bonus side apart, so worker requirement cuts still
  warn past 30% while increases warn past 40%. The 30% row is `percent_only`:
  it skips keys defined with `value_type = number`, including flat renewable capacity
  and expected-spending tiers.
- An idea only granted through `add_timed_idea`, or a dynamic modifier only added with
  `days`, is skipped unless the row is `timed` (income, ROI, productivity). Any untimed
  grant, or no grant at all, keeps the source in scope. Grants are read from `common/`,
  `events/`, and `history/`.
- A `variables` row (worker requirement) also checks literal `set_variable`,
  `add_to_variable`, and `subtract_from_variable` changes to a variable that a dynamic
  modifier reads for a matching key. Computed values and stacked totals are not checked.
- Document an intentional bonus as `owner::key` with a reason in the row's `exceptions`
  list. The owner is the idea, trait, or modifier name. Do not blanket-exempt existing
  bonuses; review and explain each one. For an intentional variable write, use
  `repository/path::operation::variable::value`, with forward slashes and a
  number such as `-0.75`.
- `--modifier-cap PATTERN=CAP` adds a search row ahead of the config rows: either
  direction, variable-fed values and timed-only grants included, reported as
  `modifier-cap-search`. It takes over the keys it matches for that run.

## validate_on_actions.py

- `deterministic-date-poll` (ERROR): `date >` polling from `on_daily`, `on_weekly`, or
  `on_monthly`. Historical events belong in `00_yearly_effects.txt`. Chance-rolled polls
  are exempt.

## validate_oob_units.py and validate_ai_equipment.py

- Every `create_equipment_variant` is slot-checked through `equipment_module_slots.py`
  (ERROR): unknown hulls, slots, and modules, slot categories, required slots, hull
  `module_count_limit`, `forbid_equipment_type`, archetypes as `type`, `modules` on a
  non-modular type, a `type_override` module whose type `allowed_types` omits, and
  undefined, unsupported, or out-of-range upgrades. A weighted AI upgrade checks its level
  with and without one `modifier`. Several modifiers or a `factor` stay unresolved.
  `validate_ai_equipment.py` applies the same rules to `target_variant` designs. An AI
  archetype `type` only warns: the engine rule is documented for the effect alone.
- WARNING, because only the designer tool or a module's script states the effect:
  `role_icon_index` outside its strip, `forbid_equipment_type_exact_match_for_category`
  conflicts, ship `upgrades`, and a `name_group` for another country.
- `name_group` and `model` must resolve (ERROR). `model` reads `gfx/entities`, `.asset`
  and `.gfx` under `gfx/models`, and `vanilla_entities.txt`, case-insensitively. Without
  `gfx/entities`, as in staged worktrees, the model check is skipped. The manifest only
  covers DLC the refreshing machine owns, like the sprite manifest.
- `validate_start_variants` covers histories and the OOBs they load by the first
  bookmark. Hull technology missing at the start (WARNING) counts every branch that
  could grant it, and `allow_without_tech` exempts. A variant only events, decisions, or
  focuses create is an ERROR. A scripted-effect definition proves nothing either way.
  Full scans only.
- A stockpile with no `producer` applies to all creators, per the effect docs, so any
  country's design satisfies it (WARNING when none does). The start check passes it when
  any creator has the design and its technology at the start.
- `parent_version` is not resolved. A clean run on a `parent_version > 0` design is not
  proof the runtime design is legal. `_flag_required_slots` treats an omitted required
  slot as empty, but the engine inherits it from the parent. No design hits this today.
- Explicit variant definitions are cached per source file by content and indexed by
  producer, equipment type, and name. English default model names stay separate.
  Staged edits widen reference checks only when the resulting identities or
  producer/DLC/date context change. Equipment and English name edits still widen them.
- `duplicate-equipment-variant` (WARNING): repeated explicit creation of the same
  producer, equipment type, and name in potentially overlapping contexts. The finding
  cites both sites. Different producers or types, mutually exclusive DLC/if branches,
  event options, random outcomes, and tooltip-only effects do not count. Unresolved
  producers and dynamic names or types are not checked. Separate events can overlap,
  but the check does not prove both execute, so this is advisory.
- `validate_ai_equipment.py` runs without `--strict` locally and with it in CI.
- `ai-equipment-incompatible-ammo` (WARNING) checks each weapon alternative
  against the requested ammo choices, rather than borrowing compatibility from
  another alternative in the same slot. It expands literal modules, categories,
  repeated `module` selectors, and `any_of` lists. Hull allowances and other
  equipped weapons can still permit the ammunition; forbidden weapon choices
  do not count. Existing literal slot contradictions remain ERROR without a
  second advisory for the same contradiction.
  - This runs in the normal AI slot-check phase, without `--check-buildability`.
    Future designs, disabled priorities, and numeric equipment upgrades do not
    suppress structural ammo checks. It does not prove the engine's choice order.
  - Unsupported ammo selections are analysis records, not warnings. These include
    current-dependent refits, comparisons, inherited module context, unplaced
    requirements, implicit `allowed_modules` filling, and missing weapon-specific
    allowances. A dynamic pick or `allowed_modules` filler suspends the check only if
    it can touch the ammo: the ammo slot itself, or a module that widens it. Forbidden
    modules cannot widen other slots, including through a category selector.
  - Regression source: `USA_apc_design/modern_apc_default` before
    `aaa631c76f29834b10b967c75baf833a1fbed566`. Its autocannon/MG alternatives
    were paired with MG-only ammo. The union of both weapons' slot unlocks hid
    the autocannon mismatch. The historical pattern now warns; the corrected
    autocannon/ammo pairing passes against the current equipment definitions.
    Regressions also pin selectors followed by scalar ammo assignments, so
    stripping a nested block cannot consume the following slot.
- `--check-buildability` adds advisory starting-research checks in the existing CI
  batch and main baseline. Commit hooks leave it off. Changes to AI designs,
  country histories, technologies, technology folders, equipment definitions,
  bookmarks, scripted effects, or special projects select that batch.
  - `ai-buildability-missing-unlock` (WARNING) identifies the country, design,
    role, pinned module or category candidates, missing enabling technologies,
    start date, and DLC context. It requires a researched starting hull, a proven
    enabled design, and priorities bounded above zero. An unknown modifier that
    only multiplies a positive weight by another positive weight does not suspend
    this proof. Nonpositive starting priorities are deferred, not unsupported or
    proven unusable fallbacks. An unresearched successor hull or false enable
    condition is not a starting defect. Pins in optional slots still constrain
    the target variant; this is not limited to hull slots marked `required`.
  - A researched alternative or category member can satisfy a slot. Researched
    selections are checked with the existing slot rules, including count limits
    and module-dependent slot categories. A usable role candidate from another
    permitted group is named as a fallback; blocked groups do not count. This
    proves a candidate exists, not that the engine will choose it over competing
    priorities. A bad pin is still reported when a fallback exists.
  - Starting research reuses the date-aware equipment-variant context reader.
    It applies undated setup and dated setup through the earliest bookmark,
    expands research-granting scripted effects, and keeps guaranteed and possible
    research separate. Unknown conditional or foreign-scope grants cannot prove
    a fallback usable or a module unavailable. Tooltip-only effects and trigger
    metadata do not grant research. DLC configurations stay separate; unrelated
    technology gates do not consume the configuration budget. Unlocks come from
    explicit technology definitions. Registered `duplicate_archetypes` clones use
    their source hull's unlock unless the clone has its own definition or unlock.
    No hull-name inference is used.
  - Unknown cases are analysis records, not content warnings: dynamic conditions,
    ambiguous or unbounded priorities, missing unlock sources, module comparisons,
    current-dependent refits, unplaced requirements, and equipment upgrades.
    Selection is bounded at 256 researched combinations per design and 64 DLC
    configurations per country. Exhausting a bound is unresolved, not a
    buildability failure. Modules with no recorded unlocking technology are not
    assumed free. Non-modular hull availability is outside this module check.
    Special-project completions are not simulated; their possible technology,
    hull, and module rewards prevent a confident missing-unlock verdict unless
    a researched unlock already proves availability. Implicit slot filling,
    runtime on-actions, technology sharing, and engine refit choices are not
    simulated.
  - With `--output report.log`, `report.json` remains the normal issue list.
    `report.analysis.jsonl` contains deterministic assessment records, with
    country, design, role, starting date, full DLC configurations, status, and
    fallback context where applicable. `unknown`, `deferred`, `future`,
    `not-applicable`, `usable`, and `checked` do not inflate warning counts.
    The console summarizes these separately. Batch artifacts and
    `run_all_validators.py --persist-results` preserve the analysis sidecar;
    issue and baseline readers do not treat it as an issue list. Unreadable
    inputs still produce `ai-buildability-input-unavailable` (WARNING).
  - Baseline game data for #6287: main
    `f2578bb8c776c43a0ea5c5029a0da483d14023e0`. The reviewed full scan produced
    229 missing-unlock warnings at 139 design sites, zero errors, and zero proved
    incompatible-ammo warnings. All 109 previous missing-unlock records remain;
    corrected priority and hull handling expose 120 additional records. The
    7,874 unresolved starting assessments at 286 sites and 60 unresolved ammo
    assessments remain explicit analysis limits, not gameplay defects. Moving
    those records out of warning totals is a reporting correction, not a game fix.
    Live regressions cover the historical USA APC and Greek/Turkish sources;
    Algeria, Argentina, and Australia fixtures also check that researching the
    named enabling technology removes that module's missing-unlock claim.
    No native-game build test was run, and not every warning site was individually
    adjudicated. A clean supported subset is not an engine-buildability claim.
- Unit references (ERROR): names in the `regiments`, `regimental_support`, and
  `support` blocks of a `division_template` or AI `target_template` must match a
  `common/units` sub-unit exactly, case included. Every template source is read, plus
  `common/ai_templates`.
- `create_unit` is checked for state scope, `owner`, block keys, a single-line division
  string that parses, zero or near-zero factors, and template order.
- `missing-equipment-factor` (WARNING): the division string sets no `start_equipment_factor`.
- `out-of-bounds-division` (WARNING): the parser rejects German and Danish letters
  (`äöüßæøå`) in the division string, even inside quotes. Other accents render.
- `missing-template-ensure` (WARNING): a `create_unit` naming a template that
  `delete_unit_template_and_units` removes anywhere needs the template created earlier
  or a `has_template` guard. A scripted effect that creates or guards it also counts.
- `airborne-template-not-parachutable` (WARNING): a `division_template` whose name
  matches para, airborne, VDV, or desant lists a sub-unit without
  `can_be_parachuted = yes`, which stops the whole division from paradropping.
  Deliberate air-assault templates are listed in `air_assault_templates` in the
  config as `<file>:<template name>`. Staged mode checks only staged template files, so a `common/units/`
  flag change surfaces on the full CI run.
- `template-slot` (ERROR): a `division_template` skips a row or column, puts two units
  on one slot, places a unit off the designer grid, or has a unit with no readable
  `x`/`y`. The designer hides the unit and locks the template for editing.
  `regimental_support` may skip columns, but each of its columns needs the same
  `regiments` column, and each row needs the battalions
  `REGIMENTAL_SUPPORT_REQUIRED_BATTALIONS` sets for it.
- `template-locked-row` (WARNING): a `regiments` unit sits on a row past
  `MIN_DIVISION_BRIGADE_HEIGHT`. Those rows stay locked until the country has
  `additional_brigade_column_size`. One finding per template. A tag's starting
  subdoctrines (`set_sub_doctrine` at the top level of its `history/countries` file)
  open rows for its `history/units/TAG_*` files and for templates scoped to it. So do
  their mastery rewards, once top-level `add_mastery` blocks with a literal `amount`
  and only a `sub_doctrine` filter reach the reward. Reward thresholds add up in
  order. Dated history and ideas are not counted. Tracked in #5451. A December 2026
  probe showed the game keeps locked-row battalions in history and scripted templates,
  so trimming one changes the division. What the designer shows was not tested.
- Both read the grid from `NDefines.NMilitary` in `common/defines/*.lua`, falling back
  to the vanilla values in `_VANILLA_TEMPLATE_DEFINES`. Not checked: Army HQ template
  sizes. Staged mode checks only staged template files, so a define or doctrine change
  surfaces on the full CI run.
- `template-misplaced-support` (WARNING): a `support` block lists a sub-unit with
  `divisional = no`, or a `regimental_support` block lists one with `regimental = no`.
  Division and AI target templates are both read. The game keeps such a unit in
  history and scripted templates, so this is a flag rule, not a dropped unit. Whether
  the player or AI designer accepts it there is unverified. AI-built templates in the
  probe save never put one in `support`. A `common/units/` flag change surfaces on the
  full CI run only.
- `template-incompatible-regimental-support` (ERROR): a `regimental_support` company
  sets `allowed_battalion_groups`, and no battalion in its `regiments` column has one
  of those `group` values. The game drops it from history and scripted templates, and
  the rows below stay where they were, which leaves a row gap. One allowed battalion
  anywhere in the column keeps it. An AI `target_template` passes when any of its
  regiments has an allowed group, because the AI picks the column. Companies without
  the list, columns with an ungrouped battalion, and missing columns (`template-slot`)
  are skipped. `allowed_battalion_groups` on a divisional `support` company is not
  enforced by the game, so it is not checked. A `common/units/` change surfaces on the
  full CI run only.
- Evidence for these engine rules and the locked-row one: a December 2026 hlab probe
  (USA and NKO, #5453) created test templates on startup and read them back, with the
  starting OOBs, from the 2000.02.02 save.
- `airbase-over-capacity` (WARNING): the planes `history/units` `air_wings` place in a
  state exceed its undated `air_base` level times `NBuildings.AIRBASE_CAPACITY_MULT`
  (vanilla 200, one slot per plane). Totals add every country's OOB, so each file
  sharing an overfull base gets its own finding. Every file with `air_wings` counts as
  a starting placement; today all are `set_air_oob` targets. Staged mode reports only
  staged OOB files, so a state or define change surfaces on the full CI run. WARNING
  until the starting backlog clears.

## validate_party_loc.py

- Format categories are WARNING. `party-loc-unknown-tag` is ERROR.
- The default run scopes format checks to the tags the branch touched. `--all` sweeps
  everything, `--tag TAG` audits one nation. Missing slots are never reported.
- Full `run_all_validators.py` runs, including main's baseline, pass `--all`, so a PR's
  scoped findings in a touched tag match main's results instead of reading NEW.

## validate_scientist_traits.py

- A trait's medal resolves to `icon = X`, else `GFX_<token>`. The sprite index is
  MD-only, because MD replaces `interface/unitleaderwindow.gfx` and vanilla's
  `GFX_scientist_trait_*` names are dead in game.
- `shadowed-scientist-trait-icon` (vanilla ships the art, re-declare the `spriteType`),
  `missing-scientist-trait-icon`, `stale-scientist-trait-icon-todo`. All WARNING.

## validate_simplifications.py

- `simplification` (WARNING): a repeated clause in `OR` is dead weight or a
  copy-paste where one copy was meant to differ.
- `simplification` (WARNING): a `THIS = { ... }` block runs in the scope it is
  already in, so unwrap it. A body that reads `PREV` is skipped, because the wrapper
  pushes a scope and `PREV` inside it is the current scope.
- `simplification` (WARNING): three or more adjacent `if` blocks that each compare
  one variable with a constant and add a constant to another fold into one math
  expression with comparator terms. An `else_if` chain and a step that adds to the
  variable it tests are skipped, because later steps would read the changed value.
  The message keeps each step's own comparator: `>` is `greater_than`, `<` is
  `less_than`.
- `simplification` (WARNING): three or more adjacent `if` / `else_if` branches over
  `has_idea` that only add or set a value, when every idea in the category sets the
  same variable to a constant in `on_add`. Read the variable instead. Skipped:
  - A ladder that writes that variable. It is the initializer.
  - Values that are not numbers on one line through those levels, or that do not
    use the same effect and variable in every branch. Ideas that all set one level
    give no line. A named constant such as
    `@gdp_health_01_factor`, a variable, a `tooltip =` form the parser cannot read,
    or irregular steps would need a lookup table, which is not a simplification.
  - Known gaps: other writers of the variable are not checked, so confirm the ideas
    are its only writer. Coverage is not checked either. A trailing `else`, a level
    the ladder skips, and a country that holds none of the ideas must give what the
    line gives there. `set_law_vars` sets the law variables to 1 for a country that
    holds none, while the ladder adds nothing.

## validate_tech_localisation.py

- `missing-tech-loc` (ERROR): a visible tech has no English name or description.
  Visible means it has a `folder`, or a visible tech lists it in `sub_technologies`.
- A tech without its own key takes the text of the equipment it enables. Which of
  several equipments the game picks is not known, so all of them need text.
- An empty key counts as missing, even when the equipment has text. The game shows the
  blank.
- An empty country override is flagged on its loc line. Delete the line to get the
  generic text back.
- Vanilla loc is not read. A tech that would show vanilla text needs its own key.
- Known gap: a value that only points at another key (`$key$`) counts as text, even
  when that key is empty.

## validate_special_projects.py

- A project's `visible`, `available`, and `special_project_parent` decide what
  unlocks it. `OR` branches and if/else branches are separate ways in; a lone `if`
  body is required. `NOT`, `NOR`, `NAND`, `count_triggers`, and `limit` never are.
  Tag, flag, and building checks are ignored, so a branch with only those does not
  excuse the others.
- `sp-unlock-tooltip-missing` (WARNING): no member of a way in shows
  `SP_UNLOCK_PROJECT` for the project. One member is enough. A parent project's
  `project_output` tooltip and a focus's `complete_special_project` count. Ways with
  no tech or focus, such as parent-only or flag-only projects, are skipped.
- `sp-unlock-tooltip-misplaced` (WARNING): the tooltip names a project its tech,
  focus, or project does not unlock, or a project that does not exist. `PROJECT`
  takes the bare id; `sp:` reads as unknown.
- Known gaps: tooltips in events, decisions, and scripted effects are not read, and a
  tooltip inside a conditional `if` counts as shown. The DLC guard of a tooltip is
  not checked.
- `sp-inherit-missing` (ERROR): a project any country can research has no line in
  `inherit_special_projects_from_prev`
  (`common/scripted_effects/00_special_project_effects.txt`). Add the line when adding
  a project. A project is open when its `allowed` holds only `always = yes` and
  `has_dlc`, alone or under `NOT`, `OR`, and `AND`. Any other trigger, a comparison,
  or `always = no` anywhere, even under `NOT`, ties it to a country.
- `sp-inherit-locked` (ERROR): the effect names a project that is not open.
- `sp-inherit-unknown` (ERROR): the effect names a project that does not exist.
- `sp-inherit-effect-missing` (ERROR): the effect or its file is gone.
- `sp-allowed-game-rule` (ERROR): `allowed` reads `has_game_rule`, directly or through
  a scripted trigger such as `EH_scenario_enabled`. The engine fills the project pool
  from `allowed` once at game start and reads only `tag`, `original_tag`, and `has_dlc`
  there, so a rule check sees the default option. Event Horizon projects gated this way
  existed for no country with the scenario on. Put rule checks in `visible`.
- Known gap: a project id defined in two files is checked once per definition.

## validate_script_bundles.py

- Reads the script tests in `tests/`. Every finding is an ERROR. The rules for writing
  a test are in `tests/_documentation.info`.
- Known gaps:
  - The closing-date check accepts a date that sits beside other conditions, so it does
    not prove a test always resolves.
  - A scripted trigger outside a country block has no scope and never holds. That is
    not reported.
  - A focus, flag, variable, or trigger whose name is a word in the engine documentation
    is not checked.

## validate_scripted_params.py

- Contracts come from the `# Parameters:` block above a scripted effect, plus the
  `HARDCODED_CONTRACTS` table in the validator. Declare a parameter in the block to
  have its required temp variables checked. Effects without a contract still get the
  unsupported-argument checks below.
- `content/tool_data_drift_test.py` pins the four money and party popularity blocks. A
  blank line inside a block, or a renamed header, silently drops the contract.
- `unsupported-effect-arguments` (WARNING): a known scripted effect called with a
  block such as `HLS_holy_wargoal = { TARGET = FRA }` instead of `= yes`.
- `unsupported-effect-placeholder` (WARNING): an unquoted `$NAME$` in a scripted
  effect definition. Use scopes, temp variables, or `meta_effect` instead. Definitions,
  comments, quoted strings, native effect blocks, and scripted trigger parameters are
  not flagged. Both unsupported-syntax checks stay advisory pending backlog triage.
- `call-shares-line` (ERROR): a contracted call sharing its line with another statement.
  Single-call wrappers and trailing comments are accepted.
- `influence-gain-over-cap` and `influence-gain-under-floor` (WARNING): a literal
  `percent_change` above 20, or above 0 and below 0.25, visible at a
  `change_influence_percentage` call. The base is the last
  `set_temp_variable = { percent_change = N }` in scope within 20 lines of the call.
  Losses, variables, and expressions are not checked. Known gaps: `add_to`,
  `subtract_from`, `multiply`, and `divide` after the set are not applied to the base,
  and the effect clamps the base times its influence modifiers, so a flagged literal can
  still land in range and an unflagged one can land outside it.
- `influence-self-default` (ERROR): a `change_influence_percentage` call whose nearest
  scope block is `TAG = { }`, with `tag_index` set to that tag and no `influence_target`.
  The target defaults to THIS, so the tag influences itself. Only a tag block counts;
  any other scope change stops the check. `change_influence_percentage` restores the
  caller's `tag_index` and `influence_target`, so a default never carries into the next
  call, but an explicit value does.
- `missing-required-param` (ERROR): a call with a required parameter not set first.
  `set_temp_variable`, its `var = NAME` long form, `set_temp_variable_to_random`,
  `add_to_temp_variable`, and `subtract_from_temp_variable` all count as setting it.
- `variable-input-after-call` (ERROR): a real variable an effect marks `(variable)` is
  written after the effect's last call in the same scope and effect block. Known gaps:
  writes inside scripted effects the caller runs are not followed, and an `else` arm
  that writes counts as following a call in its `if`.
- `orphan-param-setter` (ERROR): a `set_temp_variable`, `add_to_temp_variable`, or
  `subtract_from_temp_variable` of a declared parameter, required or optional, that
  nothing uses afterwards in the same effect block, or that is overwritten at the same
  depth before its first use. The `var = NAME` long form counts.
  - A use is a call to any scripted effect or trigger that reads the parameter before
    writing it, contracted or not, or a direct read. `multiply_temp_variable` and the
    other statements that only change it are not uses. A write nested in a branch of
    the callee is ignored, since it may not run.
  - `move_party_popularity` writes `party_popularity_increase` itself, so it does not
    consume a caller's value.
  - Not reported: a reset to `0`, a setter in a scripted effect's own body, and a
    setter outside the blocks in `EFFECT_BLOCK_KEYWORDS`, `effect_tooltip`, and
    scripted GUI `*_click`.
  - A setter inside `effect_tooltip` must be used inside it. A runtime setter that only
    feeds a later `effect_tooltip` preview is accepted.
  - Known gap: a use in a sibling `if` or `else` arm counts.
- A staged change under `common/scripted_effects/`, `common/scripted_triggers/`,
  `common/country_tags/`, or `common/country_tag_aliases/` rescans every caller.
- See the [layout policy](../../tools/validation/README.md#scripted-effect-call-layout).

## validate_technologies.py

- `doctrine-slot-trigger` (ERROR): each doctrine folder maps to a
  `has_free_<folder>_doctrine_slot` trigger in `FREE_SLOT_TRIGGERS`. The trigger is
  `OR = { <no grand doctrine check> AND = { has_doctrine = X OR = { NOT = {
  has_subdoctrine_in_track = T } ... } } ... }`, with one branch per grand doctrine
  listing each distinct track. A new folder, grand doctrine or track fails until the
  trigger matches. Reads both sides in full, also in staged mode.
- Known gap: `has_subdoctrine_in_track` is true when any slot of a track is filled,
  so a doubled track with one free slot reads as full.

## validate_style.py and check_common_mistakes.py

- The style check is diff-scoped in the core job. Common mistakes run full-repo in the
  core batch through `validate_common_mistakes.py` and report ERROR, with
  `shadowed-branch` as its own category. It scans `common`, `events`, `history`, and
  `music`.
- Equipment designer `graphic_db` files get brace matching only. Their layout predates
  the other style rules, and one unclosed tag block nests every later tag's icon pool.
- Shadowed branches: the parser blanks quoted strings, so a limit with a quoted value
  never matches another. Only strict `>` and `<` bounds are ordered. Leader files are
  skipped, since the rotation check already reports their duplicate branches.
- `state-loop-after-annex` (WARNING): an owned or controlled state loop runs after a
  child scope's `annex_country = { target = PREV }` annexed the country. Only a direct
  `annex_country` child of that scope counts; one inside an `if` is a known gap.
  WARNING until the Event Horizon fix in #7688 reaches main.
- `uppercase-loop-name` (ERROR): a `value`, `index` or `break` name with an uppercase
  letter in an effect loop. The engine reads such a name as 0. `any_of` and `all_of` are
  not checked, since they read either case.
- `scope-loop-fixed-roll` (ERROR): an unseeded roll, `random_neighbor_state` or
  `random_scope_in_array` inside `for_each_scope_loop`, directly or up to three scripted
  effects deep. Display-only `effect_tooltip` subtrees are skipped. Focus rewards and
  deeper chains, which lead into new-country setup, run once and are skipped. Other
  `random_*` scopes are not checked, since many only look up the one match for their
  `limit`.
- `shared_focus_prefixes` in the config exempts `EH_` focus ids.
- The decision log id check also reads a log with no `Decision` word, when the string is
  only the standard prefix, filler words, and one id. Longer text is skipped, so a log
  such as `... <other_decision> setup finished` is a known gap. `Mission` works like
  `Decision`, and an id that runs into `[?...]` is built at runtime and skipped.
- The idea log id check reads stock `on_add` and `on_remove` wordings only (`Idea X added`,
  `add idea X`, `remove idea X`, `add X`, `X idea added`). A hand-written message is a known
  gap. `tools/linting/fix_log_ids.py` fixes the id.
- An effect block whose only content is a `log` line is dead: delete the block. The
  standardizers and `tools/logging_tool.py` never inject a log into an empty block.
- `operation-rule-target` (WARNING): an operation's `allowed` rule list excludes
  an option under which `available` explicitly permits a human or AI target.
  Checks inline alternatives and simple rule branches in scripted triggers.
  `FROM` is the target, not the actor. Staging a trigger rechecks operations.
  Ambiguous policies are skipped. Other eligibility checks are held true, so
  verify actual preparation in game.
- `unneeded-idea-log` (WARNING): an idea `on_add` or `on_remove` log beside nothing but
  `custom_effect_tooltip` or `effect_tooltip`. The idea standardizer no longer injects one
  there, but it does not remove an existing one.
- Name checks resolve against mod data: equipment `type =` (with `duplicate_archetypes`
  clones expanded across numbered variants), `equipment_bonus` types,
  `has_active_mission` and `has_active_decision`, `add_opinion_modifier`, and
  `add_relation_modifier`.
- Structural checks: a `limit` directly under `else` and a `#` comment swallowed into a
  `log` string. Building checks live in `validate_building_guards.py`.
- The four `mutual_*` trade agreement and investment treaty opinion modifiers belong to
  `set_improved_trade_agreement` and `set_mutual_investment_treaty` in
  `00_economic_effects.txt`. Applying or checking them anywhere else is an ERROR, since a
  bare modifier skips the partner arrays.
- `add_to_variable` and `subtract_from_variable` on an internal faction's `<id>_opinion`
  are errors outside `history/` and `common/scripted_effects/00_internal_faction_effects.txt`.
  The ids come from `ideas.internal_factions`. Set `temp_opinion` to the signed change
  and call `change_<id>_opinion = yes` (`change_the_wahabi_ulema_opinion` for Wahhabi
  Ulema) so the limits, effects and tooltip all use the same change.
- `indent-depth` (ERROR): a line whose leading tabs differ from its brace depth, one
  finding per run of lines off by the same amount. It uses the `reindent_by_brace_depth`
  rule, so `tools/linting/fix_styling.py --fix-indent <files>` or a standardizer run
  clears it. The scan strips comments, so comment-only lines are not checked. Four
  leading spaces stay the `indent-brackets` ERROR.
- `idea-newline-gap` (WARNING): `newline = yes` right after a `swap_ideas`
  block. `add_ideas` and `add_timed_idea` need theirs. Known gap: a law or budget effect that
  swaps ideas (`increase_healthcare_privatization`) is not recognized.

## validate_technologies.py

- `tech-year-header` (ERROR): a tech's `start_year` is 10 years or more off the year
  header its card sits under in `interface/countrytechtreeview.gui`. The card position
  comes from the gridbox of its root tech, the slot size, and the `position`. The name
  of an `@2015` constant proves nothing: it can point at the column headed 2025. Fix
  whichever of the year, the position, or the header is wrong.
- `tech-year-position` (ERROR): the year constant in a tech's `position` is not its
  `start_year`. This also covers tabs whose headers are out of reach.
- `tech-year-header-conflict` (ERROR): two headers in one row or column of a folder show
  different years, such as a second year column left behind by an edit.
- Cards placed between two headers are up to five years off either one and pass.
- Known gaps: a header more than 30 pixels from the card is not compared. That covers
  most of the artillery tab and the late rows of the NSB armor tab, where headers and
  rows drift apart. Equipment `year` is not compared with `start_year`.

## validate_dynamic_tokens.py

- `unregistered-dynamic-token` (ERROR): every `token:X` literal and every `@X` target of a
  token game variable must be in `common/synchronized_dynamic_tokens/MD_tokens.txt`, or
  the engine logs an OOS warning per use. `@` after any other name is a scope.
  Runtime-built names are ignored. New tokens go in `MD_tokens.txt`, not
  `_ENGINE_KNOWN_TOKENS`. This validator checks staged references at commit time;
  `validate_variables.py` shares its scanner in CI.

## validate_variables.py

- Flags set but never read, read but never set, or cleared but never set (ERROR,
  category `variables`). `flag_@SCOPE` matches the same flag under another scope and the
  plain name with a tag, `flag_USA`. `flag_@USA` and `flag_@ROOT_left` match only
  themselves, as in game; see "Flag Names With a Scope" in `scripting-edge-cases.md`. A
  `[TOKEN]` a `meta_effect` fills in matches any word, and names holding one are not
  reported.
- `redundant-hidden-variable-effect` (WARNING): `hidden_effect` wraps only bare
  variable writes. Mixed effects, explicit tooltips and changes to dynamic modifier
  backing variables that would need a tooltip are exempt.
- `num-equipment-subtype` (WARNING): a `num_equipment@` read names a known model,
  including a generated clone, instead of an archetype. Unknown names and dynamic
  substitutions are not guessed from suffixes.
- `scoped-array-value` (WARNING): `var:source.array^i` as a value reads zero.
  Enter `var:source` first. Scope blocks, literal tags and built-in scopes are not
  stored-variable reads.
- `clamp-range-conflict` (WARNING): a `check_variable` against a value outside a literal
  `clamp_variable` range, or a sub-1 value against a variable clamped to a wide integer
  range. Variables written only by `set_temp_variable` are excluded.
- Flag timers (ERROR, category `variables`): `[?flag:days_left]` or `[?flag:days]` in
  English localisation, `.gui` files or effect text counts as a read of a country or
  state flag, ignoring case. The flag must be set as one of those. A timer on a global
  flag always shows 0.
- `redundant-focus-flag` (WARNING): a country flag set once, unconditionally, in a focus
  `completion_reward`, never cleared, and read only by short-form `has_country_flag`.
  `has_completed_focus` replaces it. Not reported: a second setter, a conditional or
  foreign-scope set, any `clr_country_flag` or `modify_country_flag`, a timed or valued
  form, a flag shown as a timer, a focus with `bypass`, joint rewards, and a set in a file that loads a focus
  tree or defines one that `load_focus_tree` loads. `keep_completed = yes` only keeps
  focuses the new tree also has, so the flag outlives a swapped-out focus.
- `available`-block checks (ERROR), each protecting a requirement line the player reads:
  - `untooltipped-available-check`: a bare `check_variable` in `available`,
    `cancel_trigger`, or `bypass` renders no line.
  - `unlocalised-available-flag`: `has_country_flag` and `has_global_flag` render from a
    loc key named after the flag. Also covers `cancel_trigger`, `bypass`, and flags
    inside called scripted triggers.
  - `unlocalised-negated-trigger-tooltip`: a tooltip under an odd number of `NOT` blocks
    looks up `not_tooltip`, or `KEY_NOT` when none is set. `= no` counts as a negation.
    Also covers `DIPLOMACY_*_ENABLE_TRIGGER` bodies, which the diplomacy tooltip renders.
  - `untooltipped-available-scripted-trigger`: a bare call to a scripted trigger whose
    body checks `has_global_flag`, or a `check_variable` with no inline `tooltip`,
    outside a wrapper renders nothing. Fix the trigger definition.
  - Exempt: `custom_trigger_tooltip`, `custom_override_tooltip`, and `hidden_trigger`
    wrappers at any depth, `check_variable`'s inline `tooltip`, `visible` blocks, names
    containing `@`, AI-only decisions, and `if` branches whose `limit` holds an
    unconditional `is_ai = yes`.
- `variable-tooltip-missing-loc` (ERROR): `tooltip = KEY` in a variable effect with no
  English entry. `dynamic-modifier-tooltip-missing` (ERROR): an add or subtract on a
  variable backing a dynamic modifier with no `tooltip`, in blocks the engine renders.
  `hidden_effect` suppresses both.

## Other tools

- `validate_standardization.py` is manual. It runs the standardizers in memory and
  reports rewrite drift as warnings at the first changed line, with file totals.
  Pass `--all --kind focus --no-color` for all focus files or `--kind decision` for
  decisions and categories. Failed standardizers, unstable rewrites, and unsafe
  focus or decision content changes are errors. The focus check allows documented
  normalizations inside focus blocks. The decision check compares script tokens
  and comments in order across the whole file. `--strict` fails on errors.
- `validate_unused_textures.py` is a manual-stage hook. CI cannot run it.
  A reference with a directory must match a file by full path. A bare filename, as
  entity `.gfx` files and meshes write, matches any file of that name under `gfx/`.
  Without a HOI4 install, missing references are warnings and include vanilla art.
- `unused-mesh`: a `.mesh` under `gfx/` that no `pdxmesh` `file =` in a mod or vanilla
  `.gfx` or `.asset` names, matched case-insensitively. Only used meshes mark their
  textures used. Without a HOI4 install, MD meshes that override a vanilla path read
  as unused.
- `validate_set_variables.py` and `validate_scripted_localisation.py` are CI-only and
  strict. Run them directly for a local check. `validate_set_variables.py` tracks
  `slots^i` and `total@ROOT` as `slots` and `total`, so any read of the name counts.
- `sprite_index.py` indexes mod `.gfx` plus a live install. It reads `vanilla_sprites.txt`
  only for sizes (`build_sprite_size_index`) and for `validate_ideas.py`. Event pictures
  use `include_vanilla=False`, since MD must not rely on vanilla event pictures.
