---
title: Scripted Effects Reference
description: Millennium Dawn scripted effects for buildings, economy, factions, influence, politics, and special systems
---

Check what an effect already shows before adding a tooltip. A change to a variable
alone does not explain a new budget item to players.

---

# Building Effects

> **Location**: `common/scripted_effects/00_scripted_effects.txt`

Use the scripted building effect when one exists. Check where it selects a state,
who pays and whether it honors `skip_payment` before adding another charge.

### State Scope (Predefined State)

```hoiscript
117 = { one_state_industrial_complex = yes }
```

### Random Scope (Picks a Valid State)

Call this from **country scope**. The effect already selects a controlled state.
For two civilian factories use `two_random_industrial_complex` rather than calling
this effect twice.

```hoiscript
one_random_industrial_complex = yes
```

### Building Table

| Building               | State Scope                        | Random Scope                        |
| ---------------------- | ---------------------------------- | ----------------------------------- |
| Civilian Factory       | `one_state_industrial_complex`     | `one_random_industrial_complex`     |
| Military Factory       | `one_state_arms_factory`           | `one_random_arms_factory`           |
| Dockyard               | `one_state_dockyard`               | `one_random_dockyard`               |
| Offices                | `one_state_office_construction`    | `one_office_construction`           |
| Infrastructure         | `one_state_infrastructure`         | `one_random_infrastructure`         |
| Air Base               | `one_state_air_base`               | `one_air_base`                      |
| Network Infrastructure | `one_state_network_infrastructure` | `one_random_network_infrastructure` |
| Anti-Air/SAM           | `one_state_anti_air`               | `one_anti_air`                      |
| Radar                  | `one_state_radar_station`          | `one_radar_station`                 |
| Nuclear Reactor        | `one_state_nuclear_reactor`        | `one_random_nuclear_reactor`        |
| Agriculture District   | `one_state_agriculture_district`   | `one_random_agriculture_district`   |
| Rail Terminal          | `one_state_rail_terminal`          | n/a                                 |
| Enrichment Facility    | n/a                                | `one_random_enrichment_facility`    |
| Land Facility          | n/a                                | `one_random_land_facility`          |
| Naval Facility         | n/a                                | `one_random_naval_facility`         |
| Air Facility           | n/a                                | `one_random_air_facility`           |
| Nuclear Facility       | n/a                                | `one_random_nuclear_facility`       |

The four research facilities are random-scope only: they pick a state that passes `can_construct_building` and build into a province, so there is no predefined-state variant.

### Building Costs

The civilian factory helpers include a slot in the $7.50 charge. Price standalone
slots at $0.50 each. For equipment grants use an expenditure preset, since there
is no per-unit price.

| Building                            | Cost    |
| ----------------------------------- | ------- |
| Civilian/Military Factory, Dockyard | $7.50   |
| Offices                             | $12.00  |
| Commercialized Agriculture          | $3.75   |
| Infrastructure                      | $3.50   |
| Air Base                            | $2.50   |
| SAM Site                            | $3.25   |
| Renewable Infrastructure            | $8.50   |
| Fuel Silo                           | $3.00   |
| Radar                               | $1.75   |
| Network Infrastructure              | $3.00   |
| Missile Site                        | $3.00   |
| Nuclear Reactor                     | $9.00   |
| Fossil Powerplant                   | $3.25   |
| Microchip Plant                     | $10.50  |
| Composite Plant                     | $8.50   |
| Synthetic Refinery                  | $6.00   |
| Reinforced Electrical Grid          | $6.50   |
| High Capacity Electrical Grid       | $6.50   |
| Research Facility                   | $15.00  |
| Enrichment Facility                 | $15.50  |
| Rail Terminal                       | $2.50   |
| Stronghold Network                  | $2.00   |
| Supply Node, per level              | $1.00   |
| Naval Supply Hub, per level         | $1.00   |
| Naval Headquarters, per level       | $1.00   |
| Naval Base, per level               | $0.05   |
| Bunker or Coastal Bunker, per level | $0.05   |
| Battery Park                        | $100.00 |

For buildings without helpers, use `add_building_construction` with
`instant_build = yes`. Include each level in the reward's charge. Battery parks
use `build_battery_park_effect`, which applies construction cost modifiers.

### One Charge per Reward

For several builds in the same reward, suppress the helpers' own charges first.
Group builds in one state scope and charge the total once. For example, an air
base ($2.50), radar ($1.75) and SAM site ($3.25) cost $7.50 together:

```hoiscript
completion_reward = {
	log = "[GetDateText]: [Root.GetTag]: Focus TAG_northern_air_defense"
	set_temp_variable = { skip_payment = 1 }
	31 = {
		one_state_air_base = yes
		one_state_radar_station = yes
		one_state_anti_air = yes
	}
	newline = yes
	set_temp_variable = { treasury_change = -7.50 }
	modify_treasury_effect = yes
}
```

---

# Economic Effects

Treasury and debt effects live in `common/scripted_effects/00_budget_effects.txt`.
For a recurring payment, use the weekly calculation below instead of modifying
the treasury directly.

## Treasury Management

```hoiscript
# Modify treasury
set_temp_variable = { treasury_change = -10.00 }
modify_treasury_effect = yes

# Preset expenditures
small_expenditure = yes    # medium_expenditure, large_expenditure
```

## Debt Management

```hoiscript
# Modify debt
set_temp_variable = { debt_change = 0.1 }
modify_debt_effect = yes
```

## Country Income and Expenses

A budget stream needs both a calculation and a line in the economy view. Use the
same condition for both. The example below uses a removable hidden idea. If an
existing focus or idea already determines eligibility, use it instead.

1. In `common/scripted_effects/00_money_system.txt`, include `original_tag = TAG`
   in the `OR` in `set_money_stream_gate`. Unlisted countries skip the gated work.
2. Find the country's branch in `calculate_additional_income_rate` or
   `calculate_additional_expense_rate`. Check both gated income chains. Extend an
   existing branch with an inner `if`. Only add a new `else_if` after the gate
   if the country has no branch. A second match in the same chain never runs.

```hoiscript
else_if = {
	limit = { original_tag = TAG }
	if = {
		limit = { has_idea = TAG_stream_money }
		set_variable = { TAG_stream_income = { value = gdp_total multiply = 0.003 } }
		add_to_variable = { additional_income_rate = TAG_stream_income }
	}
}
```

For a flat amount, assign the number directly instead of scaling `gdp_total`.
For expenses, add a **positive** `TAG_stream_expense` to `additional_expenses_rate`
(plural). Do not also deduct it from treasury.

### Activation and Display

For a removable stream, define `TAG_stream_money` under `hidden_ideas` in the
country's ideas. Use `allowed_civil_war = { always = yes }` if the payment should
survive a civil war. In its `modifier`, set `custom_modifier_tooltip` to the
English line's key. Grant it with `add_ideas = TAG_stream_money` and stop it with
`remove_ideas = TAG_stream_money`.

Add the relevant line in `localisation/english/MD_money_l_english.yml`:

```text
 additional_income_TAG_stream_tt: "$$[?TAG_stream_income|+3] from §YDisplay Name§!\n"
 additional_expense_TAG_stream_tt: "$$[?TAG_stream_expense|-3] from §YDisplay Name§!\n"
```

In the country's `common/scripted_localisation/` file, select the key only while
active. A stored amount can stay positive after removal. For example:

```hoiscript
defined_text = {
	name = additional_income_TAG_stream
	text = {
		trigger = {
			original_tag = TAG
			has_idea = TAG_stream_money
			check_variable = { TAG_stream_income > 0 }
		}
		localization_key = additional_income_TAG_stream_tt
	}
}
```

Call `[additional_income_TAG_stream]` once from `ADDITIONAL_INCOME_REVENUES_TOOLTIP`
in the money file, directly or through an existing country summary. For expenses
use `[additional_expense_TAG_stream]` in `ADDITIONAL_EXPENSES_TOOLTIP`. Put expenses
subject to inflation before `[additional_expense_inflation]`.

Compare the Golden Visa and creditor debt hooks in `99_GRE_scripted_localisation.txt`.
Check the weekly total and its breakdown before activation, after activation and
after removal in a fresh campaign. Each payment should appear exactly once.

## Productivity

```hoiscript
# Adjust productivity (flat value)
set_temp_variable = { temp_productivity_change = 0.025 }
flat_productivity_change_effect = yes
```

## Budget Effects

```hoiscript
# Bureaucracy
set_temp_variable = { bureau_change = 1 }
modify_bureaucracy_effect = yes

# Social Spending
set_temp_variable = { social_change = 1 }
modify_social_spending_effect = yes

# Education
set_temp_variable = { education_change = 1 }
modify_education_spending_effect = yes

# Healthcare
set_temp_variable = { health_change = 1 }
modify_health_spending_effect = yes

# Policing
set_temp_variable = { police_change = 1 }
modify_police_spending_effect = yes

# Trade Law
increase_exports = yes / decrease_exports = yes

# Military Spending
increase_military_spending = yes / decrease_military_spending = yes
```

---

# Internal Faction Effects

> **Location**: `common/scripted_effects/00_internal_faction_effects.txt`

```hoiscript
# Change faction opinion (does nothing if the country lacks the faction)
set_temp_variable = { temp_opinion = 5 }
change_labour_unions_opinion = yes
```

One `change_<faction>_opinion` effect exists per faction idea, such as `change_the_military_opinion` or `change_small_medium_business_owners_opinion`. Wahhabi Ulema is the exception: use `change_the_wahabi_ulema_opinion`. Autocratic governments get positive changes doubled, but `temp_opinion` itself is left alone, so one value can feed several `change_*` calls in a row. The result respects the faction's `if_<faction>_minimum_opinion` and `if_<faction>_maximum_opinion` modifiers. For a lasting floor, cap, or monthly drift, put `if_<faction>_minimum_opinion`, `if_<faction>_maximum_opinion`, or `if_<faction>_monthly_opinion` on an idea instead of changing opinion in a loop.

---

# Influence Effects

> **Location**: `common/scripted_effects/00_influence_scripted_effects.txt`

```hoiscript
# Domestic influence
set_temp_variable = { percent_change = 10 }
change_domestic_influence_percentage = yes

# General influence (requires target)
set_temp_variable = { percent_change = 5 }
set_temp_variable = { tag_index = ROOT }
set_temp_variable = { influence_target = GER }
change_influence_percentage = yes

# Current influencer index
set_temp_variable = { percent_change = 5 }
set_temp_variable = { influencer_index = 0 }
change_current_influencer_index_percentage = yes
```

---

# Political Effects

> **Location**: `common/scripted_effects/00_scripted_effects.txt`

## Party Popularity

```hoiscript
# Add relative popularity to the ruling party (default)
set_temp_variable = { party_popularity_increase = 0.10 }
add_relative_party_popularity = yes

# Or target a specific party by index (0-23)
set_temp_variable = { party_index = 2 }
set_temp_variable = { party_popularity_increase = 0.10 }
add_relative_party_popularity = yes
```

## Ruling Party Changes

```hoiscript
# Set ruling party
set_temp_variable = { rul_party_temp = 20 }
change_ruling_party_effect = yes
set_politics = {
    ruling_party = nationalist
    elections_allowed = no
}
```

## Coalition Management

```hoiscript
# Add to coalition
set_temp_variable = { add_col_one = 5 }
add_coalition_members_effect = yes

# Remove from coalition
set_temp_variable = { remove_col_one = 5 }
remove_coalition_members_effect = yes
```

## Party Bans

```hoiscript
# Ban party
set_temp_variable = { party_index = 1 }
ban_party_scripted_call = yes

# Allow party
set_temp_variable = { party_index = 1 }
unban_party_scripted_call = yes
```

---

# Special System Effects

> **Location**: Various files in `common/scripted_effects/`

## EU Effects

```hoiscript
# Single country
set_temp_variable = { eu_influence_change = 5 }
modify_eu_influence_effect = yes

# All EU members
every_country = {
    limit = { has_country_flag = EU_member }
    add_stability = 0.05
}
```

## Energy Effects

```hoiscript
# Build one enrichment facility in a random valid state (cost: 15.50)
one_random_enrichment_facility = yes

# Build battery parks (cost: 100.00 each, lowered by construction cost modifiers)
set_temp_variable = { temp_change = 2 }
build_battery_park_effect = yes
```

## Cartel Effects

```hoiscript
# Modify cartel variables
set_temp_variable = { cartel_strength_change = 0.1 }
modify_cartel_strength = yes
```

---

# How-To Guides

## Adding Subideology Parties

The politics view reads scripted text, not country strings directly. A name with
no matching hook will not appear. A name change alone does not require changing
starting popularity.

### Step 1: Choose a Slot

Match the party to the [slot table](#subideology-slots). Use the exact spelling
from `common/ideologies/00_ideologies.txt`, including `neutral_Social` and
`oligarchism`. Keep the numeric index for history. Leave a slot generic if the
country has no real counterpart. If an organization represents a slot, explain
its role, for example an employers' association under `oligarchism`.

### Step 2: Add Localisation

In `localisation/english/MD_politics_view_parties_l_english.yml`, group keys by
country in alphabetical order, then by slot index. Keep the UTF-8 BOM and one
leading space. For example, with the description shortened:

```text
 MOR.conservatism: "£MOR_NRI (RNI) - National Rally of Independents"
 MOR.conservatism_icon: "£MOR_NRI"
 MOR.conservatism_desc: "(Classic Liberalism) - National Rally of Independents (French: Rassemblement National des Indépendants, RNI)\n\nDescription."
```

Start with the real-world ideology, not the script token. Label native names by
language and put the abbreviation last. Use literal `\n\n` between paragraphs.
Describe the party in the present tense as it exists at that point, not what it
will become. Follow the `ENG` and `HOL` entries for style:
90 to 120 words including the header, with two short paragraphs on policies,
support and influence. Avoid founding histories, pre-2000 dates, exact days,
election results and predictions. A later variant may mention the year of a rename.

### Step 3: Register the Icon

If there is **no country sprite**, use the generic symbol in the name and omit
both the country `_icon` key and its hook. Look up `generic.<slot>_icon` in
`localisation/english/0_political_system_l_english.yml` rather than guessing.
For example, `communist_state` uses `£generic_Communist_State_small`.

For a custom icon, verify or register the sprite in `interface/MD_parties_icons.gfx`
in tag order:

```hoiscript
spriteType = {
	name = "GFX_TAG_icon_name"
	texturefile = "gfx/texticons/parties_icons/country_name_lowercase/TAG_icon_name.dds"
	legacy_lazy_load = no
}
```

The `name` value must match the icon referenced in localisation (without the `£` prefix, prefixed with `GFX_`).

Place the DDS at the specified path. Match case exactly.

### Step 4: Connect the Politics View

In `common/scripted_localisation/00_MD_politicsview_scripted_localisation.txt`,
add the country to `<slot>_L` and `<slot>_L_desc`. Add it to `<slot>_L_icon` only
for a custom icon. Insert in tag order before the generic fallback. For example,
inside `conservatism_L`:

```hoiscript
text = { trigger = { original_tag = MOR } localization_key = MOR.conservatism }
```

Use `original_tag` so civil war countries keep their parties. For a verified
rename, merger, split, ban or dissolution, put the variant **before** `_desc`
or `_icon`. Match the flag first, then its inverse, in every affected hook:

```hoiscript
text = { trigger = { original_tag = BOT has_country_flag = BOT_business_botswana_formed } localization_key = BOT.oligarchism_2015 }
text = { trigger = { original_tag = BOT NOT = { has_country_flag = BOT_business_botswana_formed } } localization_key = BOT.oligarchism }
```

The matching descriptions are `BOT.oligarchism_2015_desc` and `BOT.oligarchism_desc`.
Both use the generic icon. When only one variant has a custom icon, gate its hook
and let the other fall through to the generic icon.

Follow `Botswana_events.8` in `events/Botswana.txt`: a triggered, once-only event
checks `original_tag`, has no picture, sets the flag in its single option and runs
`update_party_name = yes`. Schedule it in the appropriate `trigger_year_YYYY_events`
in `common/scripted_effects/00_yearly_effects.txt`. Do not put a date in the hook.
Check names, descriptions and icons in the politics view at startup and after the event.

### Step 5: Set Starting Popularity

In `history/countries/TAG - Country.txt`, set the party's starting popularity using its slot index. A comment with the party abbreviation is required:

```hoiscript
set_variable = { party_pop_array^N = 0.15 } # Party Abbreviation
```

Use the table index for `N`. Leave unused slots unset. Startup rescales each
outlook's parties to its `set_popularities` share in `add_up_party_totals`. Check
the result in game rather than treating the input as a guaranteed percentage.

If the party holds government or is a coalition partner at game start, also add:

```hoiscript
set_variable = { ruling_party = N }          # if this party governs alone or leads the coalition
add_to_array = { gov_coalition_array = N }   # if this party is a junior coalition partner
```

Do not put the ruling party in `gov_coalition_array` too. Check whether the
country initializes `party_pop_elect_array` from current support before adding
separate election results.

### Step 6: Add Leaders (Optional)

If the country rotates leaders, trace its existing selection effect under
`common/scripted_effects/`. When moving a party, update that leader branch and
check focus and event conditions that test `ruling_party` or `*_are_in_power`.

### Subideology Slots

| Index | Slot                         | Ideology Group            |
| ----- | ---------------------------- | ------------------------- |
| 0     | `Western_Autocracy`          | Pro-Western (democratic)  |
| 1     | `conservatism`               | Pro-Western (democratic)  |
| 2     | `liberalism`                 | Pro-Western (democratic)  |
| 3     | `socialism`                  | Pro-Western (democratic)  |
| 4     | `communist_state`            | Emerging (communism)      |
| 5     | `anarchist_communism`        | Emerging (communism)      |
| 6     | `reactionary`                | Emerging (communism)      |
| 7     | `Autocracy`                  | Emerging (communism)      |
| 8     | `moderate_shiite`            | Emerging (communism)      |
| 9     | `hardline_shiite`            | Emerging (communism)      |
| 10    | `Kingdom`                    | Salafist (fascism)        |
| 11    | `Caliphate`                  | Salafist (fascism)        |
| 12    | `Neutral_Muslim_Brotherhood` | Non-Aligned (neutrality)  |
| 13    | `Neutral_Autocracy`          | Non-Aligned (neutrality)  |
| 14    | `Neutral_conservatism`       | Non-Aligned (neutrality)  |
| 15    | `oligarchism`                | Non-Aligned (neutrality)  |
| 16    | `Neutral_Libertarian`        | Non-Aligned (neutrality)  |
| 17    | `Neutral_green`              | Non-Aligned (neutrality)  |
| 18    | `neutral_Social`             | Non-Aligned (neutrality)  |
| 19    | `Neutral_Communism`          | Non-Aligned (neutrality)  |
| 20    | `Nat_Populism`               | Nationalist (nationalist) |
| 21    | `Nat_Fascism`                | Nationalist (nationalist) |
| 22    | `Nat_Autocracy`              | Nationalist (nationalist) |
| 23    | `Monarchist`                 | Nationalist (nationalist) |

## Historical Events (ETD System)

Trigger date-based events via `common/scripted_effects/00_yearly_effects.txt`:

```hoiscript
# First year events
MD_event_on_startup_events = {
    CAM = { country_event = { id = Cameroon.1 days = 50 random_days = 50 } }
}

# Specific year events
trigger_year_2067_events = {
    USA = { country_event = { id = collapse_event.1 days = 30 random_days = 336 } }
}
```

When the intended recipient may no longer own the target state, use the owner-guard pattern (check expected owner, fall back to `random_country = { limit = { owns_state = X } }`).

## Variable Basics

```hoiscript
# Set variable
set_variable = { my_var = 5 }

# Add to variable
add_to_variable = { my_var = 2 }

# Set bounds
clamp_variable = { var = my_var min = 0 max = 100 }
```

## Energy Configuration

Set these state-scoped variables in the state history file.

### Hydroelectric/Geothermal

```hoiscript
set_variable = { hydroelectric_energy_production_var = 5.636 }
set_variable = { hydroelectric_energy_storage_var = 300 }
add_dynamic_modifier = { modifier = hydroelectric_infrastructure_in_state }
```

### Renewable Capacity (from Global Wind Atlas)

```hoiscript
# Capacity factor = (Atlas value) - 0.25
set_variable = { state_renewable_capacity_factor_modifier_var = 0.55 }
```

## Unique Terrain Photos

Adds custom terrain photos to specific provinces.

### Step 1: Create Image

- Size: **413x70px**
- Format: DDS
- Location: `gfx/interface/terrain/`

### Step 2: Register in GFX File

File: `interface/MD_terrain_cities.gfx`

```hoiscript
spriteType = {
    name = "GFX_terrain_brussels"
    textureFile = "gfx/interface/terrain/your_image.dds"
}
```

### Step 3: Create GUI Icon

File: `interface/countrystateview.gui`

```hoiscript
iconType = {
    name = "terrain_brussels_icon"
    spriteType = "GFX_terrain_brussels"
    alwaystransparent = yes
}
```

### Step 4: Create Empty Modifier

File: `common/modifiers/01_province_modifiers.txt`

```hoiscript
terrain_brussels = { }
```

### Step 5: Add to Startup Effects

File: `common/scripted_effects/00_startup_effects.txt`

```hoiscript
# State ID 50, province ID 516
50 = {
    add_province_modifier = {
        static_modifiers = { terrain_brussels }
        province = { id = 516 }
    }
}
```

> **Tip**: Use `Tdebug` console command in-game to find state and province IDs.

---

# Related Resources

- [Code Resource](/dev-resources/code-resource/) -- modifier reference.
- [Code Stylization Guide](/dev-resources/code-stylization-guide/) -- formatting and code structure.
- [Dynamic Modifiers](/dev-resources/dynamic-modifiers/) -- dynamic modifier tooltip usage.
