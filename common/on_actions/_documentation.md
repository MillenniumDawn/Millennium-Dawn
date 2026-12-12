# List of possible on-actions

Try to keep this reasonably up-to-date, please.

(updated 2024-11)

### General

- `on_startup`
- `on_daily`
- `on_daily_TAG`
- `on_weekly`
- `on_weekly_TAG`
- `on_monthly`
- `on_monthly_TAG`
- `on_nuke_drop`
- `on_pride_of_the_fleet_sunk`
- `on_naval_invasion`
- `on_paradrop`
- `on_units_paradropped_in_state` - once per paradrop, unlike `on_paradrop`

### Politics

- `on_coup_succeeded`
- `on_government_change`
- `on_ruling_party_change`
- `on_ruling_party_change_immediate` - [deprecated] Unsafe behavior, prefer using on_ruling_party_change instead
- `on_new_term_election`
- `on_before_peace_conference_start` - ROOT is winner, FROM is loser (called for all winners against all losers)
- `on_peaceconference_started` - ROOT is winner, FROM is loser (called for all winners against all losers)
- `on_peaceconference_ended` - ROOT is winner, FROM is loser (called for all winners against all losers)

### Diplomacy/War

- `on_send_volunteers`
- `on_recall_volunteers`
- `on_border_war_lost`
- `on_war_relation_added`
- `on_declare_war`
- `on_war`
- `on_peace`
- `on_capitulation`
- `on_capitulation_immediate`
- `on_uncapitulation`
- `on_annex`
- `on_civil_war_end_before_annexation`
- `on_civil_war_end`
- `on_puppet`
- `on_force_government`
- `on_liberate`
- `on_release_as_free`
- `on_release_as_puppet`

#### When to cache incoming guarantees

For two known countries, use the engine check: `CRO = { is_guaranteed_by = USA }`.
For a one-off event or focus that needs _any_ guarantor, use
`any_country = { has_guaranteed = CRO }`. Neither needs a monthly hook.

Opt in only when a recurring reader needs to know whether a specific country has any guarantor:

1. Add the **protected country's** `tag` to `uses_guarantor_cache` in `common/scripted_triggers/05_misc_mechanic_scripted_triggers.txt`. Startup seeds its list and `on_guarantee` adds new guarantors without duplicates.
2. Call `refresh_guarantor_cache = yes` once in that country's `on_monthly_TAG` effect, outside unrelated conditions. For example, Bosnia reads Croatia's guarantees, so the refresh belongs in `on_monthly_CRO`, not `on_monthly_BOS`. The effect works in any country scope and scans all countries once per call.
3. Read `CRO = { has_cached_guarantor = yes }` (or `no`). The trigger checks that each candidate still exists and still guarantees Croatia. Do not test the array length: revoked guarantees can remain until the refresh. A grant that misses the hook is visible after the next refresh; use a live check if the decision cannot wait.

When the last recurring reader goes away, remove both the tag and its monthly refresh.
Military access and volunteer music weights do not use this cache.

### Faction

- `on_create_faction`
- `on_faction_formed`
- `on_offer_join_faction`
- `on_join_faction`
- `on_assume_faction_leadership`
- `on_leave_faction`

### Autonomy

- `on_subject_annexed`
- `on_subject_free`
- `on_subject_autonomy_level_change`

### Governments In Exile

- `on_government_exiled`
- `on_host_changed_from_capitulation`
- `on_exile_government_reinstated`

### States

- `on_state_control_changed`

### Wargoals

- `on_justifying_wargoal_pulse`
- `on_wargoal_expire`

### Unit Leader

- `on_unit_leader_created`
- `on_army_leader_daily`
- `on_army_leader_won_combat`
- `on_army_leader_lost_combat`
- `on_navy_leader_won_combat`
- `on_navy_leader_lost_combat`
- `on_unit_leader_level_up`
- `on_army_leader_promoted`
- `on_deployed_leader_defeated`

### Aces

- `on_ace_promoted`
- `on_ace_killed`
- `on_ace_killed_on_accident`
- `on_non_ace_killed_other_ace`
- `on_ace_killed_by_ace`
- `on_ace_killed_other_ace`
- `on_aces_killed_each_other`

### La Resistance

- `on_operation_completed`
- `on_operative_detected_during_operation`
- `on_operative_on_mission_spotted`
- `on_operative_captured`
- `on_operative_created`
- `on_operative_death`
- `on_operative_recruited`
- `on_fully_decrypted_cipher`
- `on_activated_active_decryption_bonuses`

### MIO

- `on_mio_size_increased`
- `on_mio_design_team_assigned_to_tech`
- `on_mio_design_team_assigned_to_variant`
- `on_mio_industrial_manufacturer_assigned`
- `on_mio_tech_reseach_cancelled`
- `on_mio_tech_reseach_completed`
- `on_mio_industrial_manufacturer_unassigned`

### Still used by MD, omitted from the current vanilla list

- `on_guarantee`
- `on_military_access`
- `on_offer_military_access`
- `on_stage_coup`

### Market Contracts (MD)

- `on_contract_started`
- `on_contract_finished`
- `on_contract_cancelled`
