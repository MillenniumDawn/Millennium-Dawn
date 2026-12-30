---
title: Code Stylization Guide
description: Millennium Dawn's Code Stylization Guide
---

Write code another contributor can understand without reconstructing your intent.
Keep the change local, reuse existing behavior, and add only what the task needs.

## Keep It Simple

- Prefer plain names and direct control flow over clever or compressed code.
- Add a helper only when it removes meaningful duplication or clarifies a required boundary.
  Do not turn a few clear lines into a one-use wrapper.
- Query existing game state instead of maintaining flags that mirror it. Keep flags
  for historical transitions or state the engine cannot otherwise answer.
- Store the result of a choice in one variable, not one flag for each outcome.
- Keep each system in one file per folder, with section comments. Do not add a file for
  each feature.
- Keep behavior-preserving cleanup separate from gameplay changes.
- Remove unused code and commented-out blocks. Add a comment only for a non-obvious
  reason, in one short line. Do not narrate the code. The doc header on a scripted
  effect or trigger that takes inputs is the exception, see
  [Scripted Effects](#scripted-effects).

### Names and Encoding

Country-specific variables and flags use `TAG_`; global state uses `GLOBAL_`; shared
systems use their domain prefix. Use `snake_case` after the prefix and keep system
acronyms uppercase. Match identifier case exactly.

Script `.txt` files use UTF-8 without BOM. English localisation `.yml` files use
UTF-8 with BOM. Python tools must preserve LF when writing; see
[Maintaining Tools](https://github.com/MillenniumDawn/Millennium-Dawn/blob/main/tools/README.md#maintaining-tools).

> **Quick Tools**
>
> From the repository root, run `python3 tools/standardization/standardize.py <command> <file>`. Pass `--output` to preview without overwriting the input.
>
> - `focus` formats national focus trees.
> - `event` formats events.
> - `decision` formats decisions and decision categories.
> - `idea` formats ideas.
> - `mio` formats military industrial organizations.
> - `technology` formats technologies.
> - `history` formats history and can reorder startup statements inside dated blocks.
> - `indent` fixes tabs and spacing in AI equipment, characters, scripted effects, and scripted triggers.
> - `localisation` reorganizes English localisation. Use `--mod-root` to override root detection.

---

# Quick Reference

| Feature          | Key Rules                                                      |
| ---------------- | -------------------------------------------------------------- |
| Focus Trees      | Use `relative_position_id`, include logging, `ai_will_do` last |
| Decisions        | Include logging, use `fire_only_once` sparingly                |
| Events           | Use `is_triggered_only = yes`, log only if effects exist       |
| Ideas            | Keep picker gates on slotted ideas, use `allowed_civil_war`    |
| Technologies     | Gates, effects, unlocks, research, tree, `ai_will_do` last     |
| Scripted Effects | Doc header with `# Parameters:` on effects that take inputs    |
| Formatting       | Tabs (not spaces), 1 line between elements                     |

---

# Performance Tips

These guidelines help keep the mod running smoothly:

- **Division vs Multiplication**: Use multiplication instead of division when possible (e.g., `* 0.01` instead of `/ 100`)
- **Logging**: Only log when there are meaningful effects. Logging causes I/O overhead
- **Log subjects and targets**: Use `GetTag` for countries, not `GetName` or a hard-coded name. Run reports key on tags. This applies to commented-out logs too. States, characters, and operations use `GetName`. In a decision, use `[FROM.GetName]` if `state_target = yes` and `[FROM.GetTag]` for a country target.
- **MTTH Events**: Avoid open-fire MTTH events (those without `is_triggered_only`). They continuously evaluate and hurt performance
- **On Actions**: Use tag-specific variants (`on_daily_TAG`) instead of global triggers
- **Dynamic Modifiers**: Use sparingly. Avoid `force_update_dynamic_modifier` as it causes lag
- **Arrays**: Replace `every_country`/`random_country` with specific array triggers
- **Tooltip Duplication**: Never duplicate logic in `effect_tooltip` + `for_each_scope_loop`. Use `tooltip = TT_ALL_*` inside the loop instead, this eliminates double-evaluation and prevents drift between tooltip text and actual execution.
- **Cleanup**: Remove unused code and commented-out blocks

---

## Numbered File Names

These directories use numbered file names, and CI checks them:

| Directory                      | Suffix                       |
| ------------------------------ | ---------------------------- |
| `common/scripted_localisation` | `_scripted_localisation.txt` |
| `common/opinion_modifiers`     | `_opinion_modifiers.txt`     |
| `common/dynamic_modifiers`     | `_dynamic_modifiers.txt`     |
| `common/ideas`                 | `_ideas.txt`                 |

Use `NN_<system><suffix>` for shared systems, where `NN` is `00` through `98`. Use `99_<TAG><suffix>` for country files. Country files can add a topic after the tag, and the tag must match one in `common/country_tags/`.

Files load in name order. Most shared idea files use `00_`. Defense companies and military spirits use `01_` so they keep loading after the `00_` files that open the same categories.

# Focus Trees

> **Reference**: [HOI4 Wiki - National Focus Modding](https://hoi4.paradoxwikis.com/National_focus_modding)

## File Naming

| Prefix   | Usage                                  |
| -------- | -------------------------------------- |
| `00_`    | System requirements only               |
| `01-04_` | Shared/joint trees (EU, African Union) |
| `05_`    | Country-specific trees                 |

The number forces load order (shared trees load before country-specific).

## Tree Layout

Focus trees are laid out **horizontally**: every branch gets its own `x` lane, placed side by side. Examples are China and France

- Leave a clear gap between lanes so branch boundaries read at a glance
- Position focuses inside a lane with `relative_position_id` off the branch root, so the whole branch
  can be shifted sideways by moving one focus
- Place `continuous_focus_position = { x = ... y = ... }` clear of the branch lanes

## Focus Shortcuts

Shortcuts render as jump buttons above the tree and are the main navigation aid for players who
cannot fit the whole tree on screen. Every tree gets roughly one shortcut per branch lane. Keep it around 4 - 6

They are declared at `focus_tree` level, not inside a `focus`, directly after
`continuous_focus_position`:

```hoiscript
# Focus Shortcuts
shortcut = {
    name = political_shortcut_title
    target = FRA_state_of_french_politics
    scroll_wheel_factor = 0.80
}
```

- `name` is a localisation key, `target` is the branch root focus `id`
- `scroll_wheel_factor = 0.80` is the Millennium Dawn standard, keep it identical on every shortcut

### Standard Shortcut Tooltips

Reuse these shared keys for the four common branch types instead of writing tag-prefixed ones. They
live in `localisation/english/MD_misc_l_english.yml` and are already translated in every language:

| Key                        | Tooltip             |
| -------------------------- | ------------------- |
| `political_shortcut_title` | Political           |
| `economy_shortcut_title`   | Economy             |
| `military_shortcut_title`  | Military            |
| `diplomacy_shortcut_title` | Foreign Interaction |

Write a custom `TAG_name_shortcut` key only when a branch genuinely is not one of those four, for
example `AFG_civil_war_shortcut`. Custom keys go in that country's `MD_focus_TAG_l_english.yml`.

`common/national_focus/05_france.txt` is the reference tree using the standard keys end to end.

## Required Order Within a Focus

```
1. id (first line)
2. icon (second line)
3. x, y coordinates
4. relative_position_id
5. cost
6. allow_branch
7. prerequisite / mutually_exclusive
8. search_filters
9. available / bypass / cancel
10. completion_reward / select_effect / bypass_effect
11. ai_will_do (LAST)
```

## Best Practices

- Use `relative_position_id` for tree positioning
- Lay branches out in horizontal lanes and give every branch a `shortcut`, reusing the standard
  shortcut tooltip keys where they fit
- Add logging: `log = "[GetDateText]: [Root.GetTag]: Focus TAG_focus_name"`
- Omit default values: `cancel_if_invalid = yes`, `continue_if_invalid = no`
- Include `ai_will_do` with game options checks
- Add `search_filters` for all focuses
- Remove unused/commented code
- Limit permanent effects to 5, use timed ideas for more

## Example Focus

```hoiscript
focus = {
    id = SER_free_market_capitalism
    icon = blr_market_economy

    x = 5
    y = 3
    relative_position_id = SER_free_elections

    cost = 5

    prerequisite = { focus = SER_western_approach }

    search_filters = { FOCUS_FILTER_POLITICAL }

    available = { western_liberals_are_in_power = yes }

    completion_reward = {
        log = "[GetDateText]: [Root.GetTag]: Focus SER_free_market_capitalism"
        add_ideas = SER_free_market_idea
    }

    ai_will_do = { base = 1 }
}
```

Write only the properties the focus uses. An empty commented-out slot marker
(`# bypass = { }`) is dead code, and `standardize.py focus` deletes it.

---

# Decisions

## Best Practices

- Use `fire_only_once` only when necessary
- Log each `complete_effect`, `remove_effect`, `timeout_effect`, and `cancel_effect` that runs an effect
- Structure with clear `visible` and `available` conditions
- Include `ai_will_do`

## Naming

- Start decision and category IDs with a country tag or a shared system directive. Keep ordinary words lowercase. Use the established spelling of registered country tags and known abbreviations for parties, organizations, and common terms, as in `MERCOSUR_invite_CHL` or `GER_expand_TV_network`.
- Start each effect block's log with `Decision <id>` (`Mission <id>` in a mission),
  naming the decision the block sits in.
- Do not rename existing ids to fit these rules.

## Decision and Category Layout

- In `common/decisions/categories/`, define each category at the top level with its properties one tab in.
- In `common/decisions/`, open a matching category at the top level. Put any category-level properties and each decision one tab in. Decision properties start at two tabs.
- Keep existing category, decision, and property order. Group consecutive one-line decision properties, including compact one-line blocks. Leave one blank line between groups and multiline blocks. Category-level block properties and decisions each form a separate group. Keep comments with the properties they describe.
- Make the decision ID log the first statement in an effect block. The formatter adds missing logs, drops empty or log-only effect blocks, and can convert root `factor` to `base` in multiline `ai_will_do`. Review those edits separately from formatting. For a formatting-only pass, follow the [review workflow](https://github.com/MillenniumDawn/Millennium-Dawn/blob/main/tools/standardization/README.md#integration-with-development-workflow).

## Example Decision

```hoiscript
URA_world_opr = {
    allowed = { original_tag = URA }
    icon = GFX_decision_sovfed_button
    cost = 50
    days_remove = 400

    visible = {
        country_exists = OPR
        OPR = {
            OR = {
                has_autonomy_state = autonomy_republic_rf
                has_autonomy_state = autonomy_kray_rf
            }
        }
    }

    complete_effect = {
        log = "[GetDateText]: [Root.GetTag]: Decision URA_world_opr"
        OPR = { country_event = { id = subject_rus.121 days = 1 } }
    }

    ai_will_do = { base = 10 }
}
```

---

# Events

## Best Practices

- Use `is_triggered_only = yes` for triggered events
- Log only if there are actual effects in the block
- Use `major = yes` sparingly (for news events)
- Trigger date-based events via `common/scripted_effects/00_yearly_effects.txt`

## Example Event

```hoiscript
country_event = {
    id = france_md.504
    title = france_md.504.t
    desc = france_md.504.d
    picture = GFX_france_mcdonalds_bombing
    is_triggered_only = yes

    option = {
        name = france_md.504.a
        log = "[GetDateText]: [This.GetTag]: france_md.504.a executed"
        set_temp_variable = { party_popularity_increase = -0.01 }
        add_relative_party_popularity = yes

        ai_chance = {
            base = 1
        }
    }

    option = {
        name = france_md.504.b
        ai_chance = {
            base = 0
        }
    }
}
```

---

# Ideas

## Best Practices

- Include `allowed_civil_war = { always = yes }` for civil war tags
- **Remove** the whole `allowed` block from an idea in a category with no slot (`country`, `hidden_ideas`). Nothing picks from those categories, so `add_idea` is the only way in and it never consults `allowed`. The gate does nothing no matter what is inside it
- **Keep** `allowed = { always = no }` on slotted ideas that must not appear in the picker (religion and other laws). `add_idea` still applies them. Missing `allowed` means everyone sees the idea in the list
- **Remove** `cancel = { always = no }` - checked hourly, never true; redundant default
- **Remove** empty `on_add = { log = "" }` unless you're actually doing something
- Log in `on_add` only when making changes

## Example Idea

```hoiscript
BRA_idea_higher_minimum_wage_1 = {
    name = BRA_idea_higher_minimum_wage
    picture = gold
    allowed_civil_war = { always = yes }
    modifier = {
        political_power_factor = 0.1
        stability_factor = 0.05
        consumer_goods_factor = 0.075
        population_tax_income_multiplier_modifier = 0.05
    }
}
```

## Removable Spirit Footer

Every starting national spirit the player can fix ends its description with a footer that says how. So does every visible idea with a `cancel` block, because the game never shows `cancel` in the idea tooltip. Good examples are Armenia, Transnistria, and Iran.

```yaml
TAG_spirit_desc: "Last flavour sentence.\n§W--------------§!\nThis national spirit will be §RRemoved§! if we complete the §H$TAG_focus_id$§! focus."
```

- Use the fixed wording: `will be §RRemoved§!`, `will §GImprove§!`, `will §RWorsen§!`, or `will never be §RRemoved§!`
- Name the source as `the §H$focus_id$§! focus`, `the §H$decision_id$§! decision`, or a `§H<threshold>§!` for a variable or `cancel` threshold. An event fired by a focus names the focus
- List up to three sources. With more, name the branch by its root focus
- A spirit removed by a changing value gets two blocks: what drives it, then the removal condition. See `PER_us_sanctions_desc`
- Tiered spirits get the footer on every tier
- Skip the footer on spirits nothing ever changes: permanent spirits, positive flavour spirits, hidden ideas, and dynamic modifiers that only give bonuses

---

# Technologies

## Required Order Within a Technology

Groups are separated by one blank line. Skip any group the technology does not use.

```
1. Gates: is_special_project_tech, doctrine, allow, allow_branch, dependencies, XOR
2. Effects: stat modifiers and category_* / sub-unit blocks in source order,
   then modifier, custom_modifier_tooltip, show_effect_as_desc
3. Unlocks: enable_equipments, enable_equipment_modules, enable_subunits,
   enable_building, enable_tactic, sub_technologies, show_equipment_icon
4. on_research_complete_limit, on_research_complete
5. Research: research_cost, start_year
6. XP: xp_research_type, xp_boost_cost, xp_unlock_cost, xp_research_bonus,
   special_project_specialization
7. Layout: force_use_small_tech_layout, path, folder (each on one line)
8. categories
9. ai_research_weights, ai_will_do (LAST)
```

## Best Practices

- Any key outside the lists above is treated as an effect and stays in source order
- Write a single-token list on one line: `enable_equipments = { infantry_weapons_2 }`
- Write path and folder on one line: `path = { research_cost_coeff = 1 leads_to_tech = X }`
- Keep `ai_will_do` on `factor`; technologies do not use `base`
- Leave one blank line between technologies; `@` constants and section comments stay where they are
- `standardize.py technology` applies this layout

## Example Technology

```hoiscript
night_vision_1 = {
    land_night_attack = 0.05
    army_personnel_cost_multiplier_modifier = 0.02

    research_cost = 2
    start_year = 1965

    xp_research_type = army
    xp_boost_cost = 50
    xp_research_bonus = 1.00

    path = { research_cost_coeff = 1 leads_to_tech = night_vision_2 }
    folder = { name = infantry_folder position = { x = @row3 y = @1965 } }

    categories = {
        CAT_inf
        CAT_nvg
        CAT_Military
    }

    ai_will_do = { factor = 1 }
}
```

---

# Scripted Effects

Scripted effects take no arguments, so a caller passes values through variables and
cannot see what an effect needs by calling it. An effect that needs values from its
caller gets a doc header directly above it, the same idea as a Javadoc comment. The
header is the contract callers must meet.

## Doc Header

```hoiscript
# Effect: get_pol_distance
# Purpose: Reads the political distance between two party slots
# Output: pol_distance_current
# Parameters:
# - pol_dist_target_index: party slot 0-23
# - pol_dist_source_index: party slot 0-23
get_pol_distance = {
    ...
}
```

Write the lines in this order:

| Line              | When   | Content                                         |
| ----------------- | ------ | ----------------------------------------------- |
| `# Effect: name`  | Always | The exact effect name                           |
| `# Purpose: text` | Always | One line on what the effect does, not how       |
| `# Output: text`  | If any | Values it leaves for the caller to read         |
| `# Parameters:`   | Always | Every value it reads from the caller, see below |

Scripted triggers use the same header with `# Trigger: name`.

Do not add this header to an effect that takes no inputs. A plain helper needs no
documentation pass.

## Parameters Block

The validators read this block and check every call against it. Write one line per input.
The marker after the name says what kind of input it is:

| Line                                | Input                                        |
| ----------------------------------- | -------------------------------------------- |
| `# - name: text`                    | Temp variable the caller must set first      |
| `# - name (optional): text`         | Temp variable the caller may leave unset     |
| `# - name (set by an_effect): text` | Temp variable an earlier effect leaves       |
| `# - name (variable): text`         | Real variable, written above the effect call |

## Best Practices

- Use `# Parameters:` only. Do not write `# Inputs:`, `# Expects:`, `# Requires:`, or
  `# Reads:`. Only this header is checked.
- Keep the block as the last comment above the effect, with no blank line inside it.
  Put `# Output:` and `# Writes:` lines above it.
- Do not list scopes or event targets. Describe those in `# Purpose:`.
- Scripted triggers use the same block. Nothing checks trigger calls against it yet.
- Write a `(variable)` input before the call. `startup_politics` totals the party
  setup when it runs, so it goes below the last `party_pop_array`, `ruling_party`, and
  `gov_coalition_array` line:

```hoiscript
set_variable = { party_pop_array^4 = 0.479 }
set_variable = { ruling_party = 4 }
add_to_array = { gov_coalition_array = 7 }
startup_politics = yes
```

---

# Code Formatting

## Indentation

- Use **tabs**, not spaces
- Increase indent on `{`, decrease on `}`
- Keep consistent throughout

## Brackets

- Place opening braces on the same line as the keyword
- Put closing braces on their own line at the outer indent, except for simple one-line blocks
- Avoid excessive whitespace
- Keep simple checks on one line when appropriate

```hoiscript
# Good
available = { has_country_flag = some_flag }

# Avoid
available = {
    has_country_flag = some_flag
}
```

---

# Subideology Localization

Follow [Adding Subideology Parties](/dev-resources/scripted-effects-reference/#adding-subideology-parties)
for the English key format, icon fallback, politics view hooks and slot table.

---

# Military-Industrial Organizations (MIO)

## Company Structure

```hoiscript
CHI_norinco_manufacturer = {
    allowed = { original_tag = CHI }
    icon = GFX_idea_Norinco_CHI

    task_capacity = 18

    equipment_type = {
        infantry_weapons_type
        artillery_equipment
        mio_cat_all_armor
    }

    research_categories = {
        CAT_infrastructure
        CAT_armor
        CAT_artillery
    }

    initial_trait = {
        name = CHI_norinco_company_trait
        equipment_bonus = {
            reliability = 0.03
            build_cost_ic = -0.03
        }
    }
}
```

## Trait Guidelines

- Keep trait x positions at or below 9. Negative x is allowed; y is not capped
- Use relative positioning within the grid

---

# Related Resources

- [Code Resources](/dev-resources/code-resource/) - Modifiers and effects
- [Dynamic Modifiers](/dev-resources/dynamic-modifiers/) - Dynamic modifier tooltip usage
- [Claude Code Skills](/dev-resources/claude-code-skills/) - AI-assisted development tools
- [Game Rules](/player-tutorials/game-rules/) - Game rule reference
