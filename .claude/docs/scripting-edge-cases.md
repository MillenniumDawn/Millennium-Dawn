# Scripting Edge Cases

Engine traps and state checks for script authors and reviewers. Read the sections
relevant to the effects and triggers you are changing.

## Identifiers and Trigger Semantics

- Verify effects, modifiers, sprites, and triggers against their definitions. Existing
  usage alone is not proof that a name is valid. Match exact case, including file paths
  and unit names, for Linux compatibility.
- `NOT = { A B }` is NOR: true only when every child is false. `NOT = { OR = { A B } }`
  says the same thing explicitly. Use `NOT = { AND = { A B } }` for not both. `NOR` is
  not a HOI4 trigger, and `NRY` is Norway's country tag, not a logical operator.
- `threat` uses a 0.0 to 1.0 scale. Write `threat > 0.40`, not `threat > 40`.
- `is_in_faction` accepts `yes` or `no`. Membership with a country uses
  `is_in_faction_with = TAG`. `add_to_faction = TAG` takes a country, not a faction name.
- `on_declare_war` runs inside `declare_war_on`, before the new war exists. A
  `has_war_with` check for that war can still fail in the hook. Run effects that
  need the war after `declare_war_on` returns.
- `puppet` and `annex_country` destroy the target's faction when it is the leader. Call
  `pass_faction_leadership = yes` in the target's scope first. See "Losing the leader"
  in `faction-rules.md`.
- MD trade agreements and mutual investment treaties are partner arrays on both
  countries: `is_in_array = { trade_agreement_partners = TAG }` and
  `investment_treaty_partners`. Add to both sides only when the partner is not there yet,
  and remove from both. Count agreements with `trade_agreement_partners^num`; there is
  no separate counter. `has_trade_agreement_with` is not a valid trigger.
- Write the `value`, `index` and `break` names of `for_each_loop`, `for_loop_effect`,
  `find_highest_in_array` and similar effects in lowercase. With an uppercase letter the
  value and index always read 0 and the break never stops the loop, with no error in the
  log. `any_of` and `all_of` accept either case.
- `for_each_scope_loop` gives each entry a fixed random seed. A plain roll or pick inside it,
  or in an effect it calls, gives the same result every time the loop runs: `random`,
  `random_list`, `randomize_temp_variable`, `random_neighbor_state`, `random_scope_in_array`.
  Loop with `for_each_loop` and enter `var:my_value = { }` instead. Its results change each
  time the effect runs. Entering the same scope twice in one run still repeats them.
- `random_list` with `seed = random` and `set_temp_variable_to_random` vary in every loop. A
  seeded list does not cover a plain roll or pick nested inside it.
- `on_startup` has no scope. A scripted effect called there directly errors with
  "provided: None" and does nothing. Wrap the call in `random_country = { }`.
- `clamp_variable` on an unset variable is a runtime error. Set the variable first, even
  to 0.
- A saved event target lasts for the whole effect chain. In a loop, the value from one
  pass is still set on the next. A fired event keeps its own copy, so name the subject in
  event text with `[my_target.GetName]`. A global variable shows whichever event wrote last.
- There is no `has_idea = democratic_*`. Check the ruling subideology through the
  matching scripted trigger: `western_conservatism_are_in_power`,
  `western_liberals_are_in_power`, `western_social_democrats_are_in_power`, or
  `western_autocrats_are_in_power`. Verify other parties in `common/scripted_triggers/`.
- Modifier names: use the engine reference or [MD Custom Modifiers](md-custom-modifiers.md).
  Sprites: resolve the `name` in `interface/*.gfx` and check its texture exists.

## HOI4 Syntax Only

HOI4 script is not EU4, CK3, or Victoria 3 script. Do not carry over constructs from
those games:

- Scripted effects and triggers take no parameters. `my_effect = { mission = X }` with
  `$mission$` inside is EU4/CK3 syntax. Call `my_effect = yes`, pass values through temp
  variables, or substitute names with `meta_effect`/`meta_trigger`
  ([Meta-Effect Patterns](meta-effect-patterns.md)). Otherwise write the blocks out.
- Saved scopes use `save_event_target_as` and `event_target:`, not `save_scope_as` and
  `scope:`.
- Tooltips use `custom_effect_tooltip` and `custom_trigger_tooltip`, not `custom_tooltip`.
- Variables use `set_variable`, `add_to_variable`, and `check_variable`, not
  `change_variable`, `export_to_variable`, or `which =`.

## Relief Must Reduce the Actual Penalty

Read the backing entry in `common/dynamic_modifiers/` before changing a penalty
variable. Cost-shaped keys get worse as the variable rises, so relief subtracts.
Bonus-shaped keys get worse as it falls, so relief adds. Do not copy one sign across
a mixed block of cost and bonus modifiers.

## Stockpile Counts

`num_equipment@<subtype>` reads zero. Use the archetype ID, such as the chassis or
airframe, not the individual model. For example, `num_equipment@medium_tank_chassis`
counts the whole family, not just `medium_tank_chassis_0`. Registering the subtype
as a synchronized token does not change what the engine counts.

## Transfer Equipment Without Duplicating the Stockpile Writes

Use `send_equipment = { type = infantry_weapons_type amount = 2000 target = UKR }`
for a country-to-country transfer. It transfers what the sender holds and preserves
the producer. Subtracting and adding stockpiles separately duplicates the amount and
can overdraw the donor. Keep `add_equipment_to_stockpile` for purchases or deliveries
that deliberately change equipment type or variant.

## change_influence_percentage

| Temp variable      | Required | Default   |
| ------------------ | -------- | --------- |
| `percent_change`   | yes      |           |
| `tag_index`        | no       | `ROOT.id` |
| `influence_target` | no       | `THIS.id` |

- Do not write the defaults. `set_temp_variable = { tag_index = ROOT.id }` is a no-op.
- A setter with no following `change_influence_percentage = yes` does nothing.
- The call must sit in the same scope as the temp-var writes. Setters inside
  `random_other_country` with the call outside the block run the effect on stale values:

```
random_other_country = {
    limit = { ... }
    set_temp_variable = { percent_change = 3 }
    set_temp_variable = { tag_index = THIS.id }
    set_temp_variable = { influence_target = PREV.id }
    change_influence_percentage = yes
}
```

- A typo in the temp-var name sets a variable nothing reads, and the effect uses the
  default target.

## Array Index Semantics

Keep the two kinds of index apart. A slot variable (`project`, `slot`, `idx`) holds an
array position from 0. A type variable (`type`, `kind`, `category`) holds a lookup key
from 1. Neither may hold the other's. Document an array-index parameter in the effect's
comment and verify every caller passes the right kind. Steps:
`refactor-checklist.md`.

## damage_building / remove_building Need a Matching Presence Guard

Against a state that lacks the building, the engine logs an error and does nothing. At
raid and `random_list` scale the log spam costs performance. The guard must name the
same building as the effect:

```
# Wrong: guarded on an idea
if = {
    limit = { has_idea = SOV_foreign_cars_idea1 }
    652 = { remove_building = { type = industrial_complex level = 2 } }
}

# Correct: the building's own count trigger, in state scope
if = {
    limit = { fuel_silo > 0 }
    damage_building = { type = fuel_silo damage = 1 }
}
```

Also accepted: `non_damaged_building_level = { building = X level > 0 }` when damage
matters, a `random_list` bucket zeroed by `modifier = { factor = 0  X < 1 }`, and an
`any_core_state = { X > N }` pre-selection before a `random_core_state` pick.

## remove_dynamic_modifier Needs a Matching Presence Guard

Removing a dynamic modifier the scope does not carry logs an error and does nothing.
The guard must name the same modifier. A flag, idea, or variable proxy proves nothing:

```
if = { limit = { has_dynamic_modifier = { modifier = CHI_HKG_sinicization_modifier } } remove_dynamic_modifier = { modifier = CHI_HKG_sinicization_modifier } }
```

For a cross-scope removal, put the trigger inside the state the effect runs in:
`limit = { 215 = { has_dynamic_modifier = { modifier = X } } }`. A decision `available`
or an event `trigger` is not a guard.

## EU Game-Rule Guard on europeanism_change Calls

`europeanism_change`, `EU_europeanism_change`, and `EU_potential_europeanism_change`
carry the `GAME_RULE_eu_disabled` guard themselves. Call them with no wrapper:

```
set_temp_variable = { modify_europeanism = ... }
europeanism_change = yes
```

## Guard Gates on Optional or Elected Office Holders

A gate on an office holder needs a satisfiable branch for the vacant case, including
before the first election or after a timed idea expires. Otherwise the path locks while
nobody holds the office.

```
available = {
 OR = {
  AND = {
   any_of_scopes = { array = global.EU_potential  is_leader_of_EU_foreign_policy = yes }
   # requirement on the holder
  }
  AND = {
   NOT = { any_of_scopes = { array = global.EU_potential  is_leader_of_EU_foreign_policy = yes } }
   # broad fallback
  }
 }
}
```

Mirror the vacant case in the tooltip. Guard a `var:`-stored country with
`check_variable = { var:holder > 0 }` before scoping in, since an unset holder reads 0.

## Flag Names With a Scope

The engine swaps a scope keyword that ends a flag name for that country's tag.
`flag_@ROOT` set by France is stored as `flag_FRA`, and `flag_@PREV` reads it. Checked in
game for `@ROOT`, `@THIS`, `@FROM`, and `@PREV` on country flags, and for global and state
flags. Other forms do not work this way:

- `flag_@FRA` stays as written, so it never matches `flag_@ROOT`. Name the country
  directly: `has_country_flag = flag_FRA`.
- `flag_@ROOT_left` stays as written for every country. Put the scope last:
  `flag_left_@ROOT`.
- Without an underscore the tag joins the name: `flag@ROOT` is `flagFRA`.
- Flag names ignore case.

## Effect Scope Interpolation

Whether `target =` accepts `event_target:` is per effect.

| Effect                         | `target =` accepts `event_target:`? |
| ------------------------------ | ----------------------------------- |
| `add_to_war`                   | yes                                 |
| `add_opinion_modifier`         | yes                                 |
| `reverse_add_opinion_modifier` | yes                                 |
| `send_equipment`               | yes                                 |
| `add_relation_modifier`        | no, tag literal only                |

For `add_relation_modifier`, enter the scope:
`event_target:X = { add_relation_modifier = { target = ROOT modifier = foo } }`. When the
executor and the target must differ, open a scope block on the side whose `target =`
would need a non-tag token.

## FROM in Events Fired From On Actions and `random_scope_in_array`

A `country_event` fired from an on_action block or a `random_scope_in_array` has no
explicit `FROM`. Inside the event, `FROM` falls back to the country that fired it, not
the counterpart you meant. Effects using `FROM` there apply to the wrong country.

Two fixes:

1. Fire a `hidden = yes` routing event on the right scope and save global event targets
   first. Its `immediate` picks the recipient and fires the visible event. Reference:
   `department_of_state.1000` and `department_of_state.232` in
   `events/United States.txt`.
2. In the option, use `event_target:X = { ... }` blocks instead of `target = FROM`.

```
event_target:mnna_defender = {
    add_opinion_modifier = { target = ROOT modifier = usa_fp_major_alliance_support }
    add_relation_modifier = { target = ROOT modifier = generic_increased_military_support }
    hidden_effect = {
        event_target:mnna_aggressor = {
            ROOT = {
                add_to_war = {
                    targeted_alliance = PREV.PREV   # defender
                    enemy = PREV                    # aggressor
                }
            }
        }
    }
}
```

When auditing such an event, confirm every `FROM` means the firing scope, and that
`add_to_war` resolves executor, `targeted_alliance`, and `enemy` to three countries.
