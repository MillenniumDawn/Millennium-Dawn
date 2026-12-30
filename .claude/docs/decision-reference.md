# Decision Reference

Use `ai_will_do = { base = N }`, not a root-level `factor`, for AI weights. Wiki:
<https://hoi4.paradoxwikis.com/Decision_modding>. Scripted effects library:
`docs/src/content/resources/scripted-effects-reference.md`.

## Icon

A decision `icon = X` takes the bare sprite stem or the full `GFX_decision_` name. The
engine prepends `GFX_decision_` to a bare name. The bare form is the codebase
convention. Do not "fix" it by adding the prefix. Flag an icon only when neither
`GFX_decision_<name>` nor `GFX_<name>` exists in `interface/*.gfx`. Category icons and
most other contexts need the explicit `GFX_` name.

## Targeted decisions

A decision is targeted when it has `targets`, `target_array`, `target_trigger`, or
`target_root_trigger`. It clones itself per valid target. `ROOT` takes the decision and
`FROM` is the target.

| Block                 | Scope       | Frequency          |
| --------------------- | ----------- | ------------------ |
| `allowed`             | ROOT        | Once at game start |
| `target_root_trigger` | ROOT only   | Daily              |
| `target_trigger`      | ROOT + FROM | Daily, per target  |
| `visible`             | ROOT + FROM | Every tick         |
| `available`           | ROOT + FROM | Every tick         |

- Never start a targeted decision with `activate_decision`. It runs with no target, so
  `FROM` falls back to ROOT. Let its triggers open it and announce it with
  `unlock_decision_tooltip`, or use `activate_targeted_decision` with a `target`.
- Use `target_root_trigger` for daily ROOT-only filters. It does not enforce a
  cooldown across targets for the AI. When `complete_effect` sets a timed flag on
  ROOT, also check `NOT = { has_country_flag = ... }` in `available`. Use
  `hidden_trigger` there if the player does not need the reason. `days_re_enable`
  on one target does not block the other targets.
- Conditions that read `FROM` stay in `target_trigger` or `visible`. That includes
  dynamic flags such as `has_country_flag = flag_@FROM`.
- `hidden_trigger` and `always = yes` do nothing inside `target_root_trigger`.
- `target_trigger` only re-runs once a day. When `complete_effect` sets or clears a flag
  or idea on `FROM` that `target_trigger` reads, re-check it in `available`, inside
  `hidden_trigger` unless the player should see it. Otherwise the decision can be taken
  again on the same target until the next daily pass.
- Do not restate what the target list guarantees. With an explicit `targets = { ... }`,
  `NOT = { tag = ROOT }` is a dead condition evaluated per target per day.
- Do not repeat the category's `allowed` on each decision. Restrict the nation once on
  the category and put dynamic conditions in `available` or `visible`.
- Keep `has_game_rule` in `visible`, not in a decision or category's `allowed`, even
  through a scripted trigger. A player-only `allowed` can check a rule after a
  top-level `is_ai = no`, as the multiplayer categories do.

```
targets = { TAG TAG ... }        # Explicit list
target_array = array_name        # Array on ROOT, or global.array_name
targets_dynamic = yes            # Include civil war tags
target_non_existing = yes        # Include non-existing countries
state_target = yes               # Target states instead of countries
```

```
my_targeted_decision = {
 target_root_trigger = {
  has_completed_focus = my_focus
 }
 targets = { BHR QAT SAU OMA YEM IRQ SYR LEB ISR PAL }
 targets_dynamic = yes
 target_trigger = {
  FROM = { has_idea = my_idea }
 }
 icon = my_icon
 cost = 20
 war_with_target_on_complete = yes
 complete_effect = {
  create_wargoal = {
   target = FROM
   type = annex_everything
  }
 }
}
```

A state-targeted decision adds `state_target = yes`, a state array such as
`target_array = GER.core_states`, and `on_map_mode = map_and_decisions_view`.

`war_with_on_*` does not work with `FROM`. Use `war_with_target_on_complete`,
`war_with_target_on_remove`, or `war_with_target_on_timeout`.

## Standardizing decisions

Use the [decision layout guide](../../docs/src/content/resources/code-stylization-guide.md#decisions) and the [standardization review workflow](../../tools/standardization/README.md#integration-with-development-workflow) for decision and category edits. Review the formatter's log, effect block, and AI weight changes before applying a formatting-only diff.

## Effect block logging

`complete_effect`, `remove_effect`, `timeout_effect`, and `cancel_effect` each log their
own line as the first statement, using the decision's own id:

```
 log = "[GetDateText]: [Root.GetTag]: Decision DECISION_ID"
```

- A copied id from a neighboring decision is the common mistake.
  `tools/linting/fix_log_ids.py` rewrites those.
- A log nested in an `if` or `hidden_effect` records which branch ran. It does not
  replace the block's own log.
- A block whose only content is a log is dead. Delete the block.
- One log per block at its own level. A second log belongs inside the branch it describes.

## AI-only decisions

A decision is AI-only when a human can never see it:

- an unconditional `is_ai = yes` at brace depth zero of its own `visible`, `available`,
  or `allowed`, or
- membership in a category gated the same way.

`is_ai = yes` nested in `OR`, `AND`, `if`, or a tag scope is conditional, and the
decision is not AI-only.

A category's `is_ai = yes` goes in its `allowed`. The game logs no error for it there.

For a player-only category put `is_ai = no` in `visible`. In `allowed` it checks
only who played the country at game start. A player switching countries later
will miss the category. Keep the startup gate when it protects a game-rule read
or must prevent missions from activating for the AI. Hidden missions still tick.

An AI-only decision or category takes no localisation and no tooltip wrappers. Nothing
renders them, and a key would still have to be translated. Write the trigger bare:

```
  available = {
   nationalist_monarchists_are_in_power = no
   check_variable = { party_pop_array^23 < 0.35 }
  }
```

Exceptions: `custom_cost_text` may share a scripted-loc key with player-facing
decisions, and a category named by `unlock_decision_category_tooltip` renders its name.

## Announcing unlocks

A category gated on state that flips during play appears part-way through a game. The
effect that opens it should say so:

```
 completion_reward = {
  set_country_flag = ALG_drone_program_open
  unlock_decision_category_tooltip = ALG_drone_program_category
 }
```

- `unlock_decision_category_tooltip` takes a bare category token that must exist. A
  stale name logs `Invalid Decision Category`.
- `unlock_decision_tooltip = <decision>` announces one decision. The block form
  `{ decision = X show_effect_tooltip = yes }` also previews its effects.
- A block that announces one unlock should announce every sibling gated on the flag it
  just set.
- The gate must sit at brace depth zero of `visible` to count. Inside a `NOT` the
  meaning inverts.
- Categories with no `visible`, or gated only on tag or date, have nothing to announce.
  AI-only categories are exempt.
- A category the unlock opens needs a decision the player can take soon after. A
  targeted decision whose `target_trigger` rarely matches, such as one that needs a
  civil war, leaves the category empty most games. Widen the target or add a decision.
- The category `_desc` says what the decisions do and what they cost. Mood text alone
  does not explain the system.

## Randomised effects

A repeatable decision that rolls `random_list` or `random` needs
`fixed_random_seed = no` at decision top level. The engine seeds the roll from the save
state, so without it every repeat returns the same branch. `fire_only_once = yes`
decisions are exempt. Write `fixed_random_seed = yes` when the repeat should be
deterministic.

## Cost-aware AI weights

A decision that charges the treasury, raises debt, or moves a tax rate needs an
`ai_will_do` that checks whether the country can pay. Zero it under the bankruptcy
mission and halve it on a high deficit:

```
 ai_will_do = {
  base = 10
  modifier = { add = 5 has_war = yes }
  modifier = { factor = 0.5 ai_has_high_deficit = yes }
  modifier = { factor = 0 has_active_mission = bankruptcy_incoming_collapse }
 }
```

- Modifiers run in order on a running total. Put every lowering `factor` after the adds,
  or a later `add` brings the weight back.
- The bankruptcy line is enough. Do not add a second `treasury < N` modifier beside it.
- Leave the weight off when skipping the decision costs the AI more than the charge.
- Political power needs no weight. `cost` and `ai_hint_pp_cost` tell the AI the price.
  A bankruptcy check on it is still fine, a deficit check is not.
- Do not lower the weight on bankruptcy or a high deficit for a decision that costs its
  own country no money. A war, a spending law raise, an idea or money modifier that
  raises a cost, an idea the money system bills through `additional_expenses_rate`, and
  a bill an event it fires sends back count as money. A charge to the target or another
  tag does not.

The Spanish decisions in `common/decisions/Spain.txt` are the reference.

A flat `base` makes the AI take the same decision every campaign. Weigh `ai_will_do`
by the variable the decision changes, war, opinion, alliance, and the selected path,
as in "Situation weights" in `event-reference.md`. Do not `factor = 0` the decision
on a proxy that ignores that variable. If a block zeroes the weight, another legal
pick must remain.

## Prices

- A plain political power price goes in `cost = N`, not in an effect.
- A custom cost that covers several resources (treasury and PP, command power and
  PP) stays a `custom_cost_trigger` with its combined `custom_cost_text` and an
  `ai_hint_pp_cost` for the PP part.
- The engine charges nothing for a `custom_cost_trigger`. Charge every resource it
  checks in `complete_effect`, which runs when the decision is taken. Call a scripted
  payment effect there if needed. A charge in `remove_effect`, `timeout_effect`, or
  `cancel_effect` is not an entry cost: the country may no longer have the resources
  when that effect runs. A tooltip preview does not charge anything.
- A treasury gate must be at least the charge it guards. `treasury > 1.75` in front of a
  charge of 2 lets a country take the decision and end in debt.
- A trigger cannot read a temp variable that only the decision's effects set. It runs
  before them, so it always reads 0. Use a persistent variable, or a scripted trigger
  that sets the temp variable first.
- `cost` and a non-PP custom cost can sit together; vanilla does this
  (`AUS_arm_border_guards_decision`).

## Timers

- `days_remove = N` keeps a decision active for N days. Use it only when something
  reads the timer: a `remove_effect`, `war_with_on_remove`, or `war_with_target_on_remove`
  at expiry, a `modifier` or `targeted_modifier` while active, or a `has_decision` check.
- For a cooldown before a repeatable decision comes back, use `days_re_enable`.
- A `fire_only_once = yes` mission that times out does not re-arm in the same
  session, even if its `activation` stays true. Leave it off a repeating mission.
  The timeout probe in [#7336](https://github.com/MillenniumDawn/Millennium-Dawn/pull/7336)
  did not cover reloading a save.

## Formables

Every decision in `formable_nation_decisions.txt` carries the AI commitment gate, and a
new formable must wire gates, commits, a unique id, and its size. See
[formable-reference.md](formable-reference.md).

## Example: basic decision

```
URA_world_opr = {
 allowed = { original_tag = URA }
 icon = GFX_decision_sovfed_button

 cost = 50

 visible = {
  country_exists = OPR
 }

 complete_effect = {
  log = "[GetDateText]: [Root.GetTag]: Decision URA_world_opr"
  OPR = { country_event = { id = subject_rus.121 days = 1 } }
 }

 ai_will_do = { base = 10 }
}
```

## Example: mission with timeout

Missions use `activation` instead of player selection:

```
ISR_pal_rooting_terrorists = {
 available = { always = no }
 activation = {
  has_country_flag = ISR_start_operation
 }
 days_mission_timeout = 60
 is_good = no
 icon = GFX_decision_category_taliban_insurgency

 visible = {
  has_country_flag = ISR_start_operation
 }
 cancel_if_not_visible = yes

 timeout_effect = {
  log = "[GetDateText]: [Root.GetTag]: Decision ISR_pal_rooting_terrorists"
  custom_effect_tooltip = ISR_operation_result_outcome_tt
  hidden_effect = {
   clr_country_flag = ISR_start_operation
   if = {
    limit = { check_variable = { ISR_operation_success > 7 } }
    ISR = { country_event = israel.91 }
   }
   else = {
    ISR = { country_event = israel.92 }
   }
  }
 }
}
```

## Common scripted effects

```
# Spending laws, each with a decrease_ twin
increase_centralization = yes
increase_social_spending = yes
increase_education_budget = yes
increase_healthcare_budget = yes
increase_policing_budget = yes
increase_exports = yes
increase_military_spending = yes

# Party popularity. Defaults to the ruling party when party_index (0-23) is unset
set_temp_variable = { party_popularity_increase = 0.10 }
change_relative_party_popularity = yes

# Ban or unban a party
set_temp_variable = { party_index = 1 }
ban_party_scripted_call = yes

# Domestic influence
set_temp_variable = { percent_change = 10 }
change_domestic_influence_percentage = yes

# Foreign influence. tag_index defaults to ROOT.id
set_temp_variable = { percent_change = 5 }
set_temp_variable = { influence_target = GER }
change_influence_percentage = yes
```
