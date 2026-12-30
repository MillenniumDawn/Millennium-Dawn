---
title: New General Guidelines
description: Size an officer corps, assign commander skills and advisors, and recruit them in country history.
---

Count the starting forces before adding commanders. Follow the order of battle
(OOB) selected by the country's history for **one start date and DLC setup**.
Do not add alternate OOBs or later reinforcements to that count.

## New General Creation

Use these targets for each start date. For each condition that applies, add one.

- Generals: `ROUND(divisions / 15) + 1 + IsMajor + IsInFaction + IsNATO`.
- Field marshals: `ROUND(generals / 3)`.
- Admirals: `ROUND(ships / 15)`. A country without ships needs no admirals.

For example, a minor outside any faction with 30 divisions and no ships gets
three generals, one field marshal and no admirals. Pick historical commanders.
Do not make someone a general just because they were head of state or defense minister.

### Skill and Traits

Use these ranges as a starting point. A notable commander can justify an exception.

- 1 to 2: civil war factions
- 2 to 3: Africa
- 3 to 4: Middle East and Asia
- 4 to 5: Eastern Europe and South America
- 5 to 6: Western countries

Distribute `(level - 1) * 3 + 4` points across four skills, with at least one in
each. At level 1 that means four ones. At level 4 the total is 13. Check traits
against `common/unit_leader/` and ability requirements and effects in
`common/abilities/generic_leader_abilities.txt`.

### Character and Advisor

Add the character inside `characters` in `common/characters/TAG.txt`. Check for
an existing character before creating one. This general from `common/characters/ABK.txt`
also serves in high command:

```hoiscript
ABK_anatoly_zaitsev = {
	name = "Anatoly Zaitsev"
	portraits = {
		army = {
			small = "gfx/leaders/ABK/small/Anatoly_Zaitsev_small.dds"
			large = "gfx/leaders/ABK/Anatoly_Zaitsev.dds"
		}
	}
	corps_commander = {
		traits = { trait_mountaineer }
		skill = 4
		attack_skill = 4
		defense_skill = 5
		planning_skill = 2
		logistics_skill = 2
	}
	advisor = {
		slot = high_command
		idea_token = anatoly_zaitsev
		ledger = army
		traits = { army_entrenchment_1 }
		cost = 100
		ai_will_do = { factor = 1 }
	}
}
```

Use `field_marshal` for a field marshal with the same four land skills. An
admiral uses a different role, skills and trait pool. For example, from
`common/characters/UKR.txt`:

```hoiscript
navy_leader = {
	traits = { old_guard_navy superior_tactician }
	skill = 4
	attack_skill = 3
	defense_skill = 4
	maneuvering_skill = 2
	coordination_skill = 4
}
```

- Supply large (156x210) and small (38x51) portraits. Check the paths and case.
- Advisors may be commanders or separate characters. Include an `army_chief`
  and an `air_chief` even without aircraft. Players cannot generate air chiefs.
  A `navy_chief` is optional if there is no navy.
- Use a unique `idea_token` based on `firstname_lastname`, without titles or
  initials. For `high_command`, match `ledger` to the trait: `army`, `navy` or
  `air`. Check the advisor trait and tier (1 specialist, 2 expert, 3 genius).
- For a country restriction in `allowed`, use `original_tag = TAG`. Use `visible`
  to hide an advisor or `available` to show one who cannot yet be selected.

### Recruitment

Recruit the character once, even if they have several roles. For example,
`history/countries/ABK - Abkhazia.txt` includes this line in `2000.1.1`:

```hoiscript
recruit_character = ABK_anatoly_zaitsev
```

Recruit separate advisors too. If a later bookmark has a different roster, recruit
new people there and use `retire_character` for those who leave. Check each roster,
portrait and advisor restriction in a fresh campaign.

## Conversion Guide

To convert an existing roster rather than write it from scratch:

1. Start as the country in 2000. In the console run `imgui on`, then `imgui show characters`.
2. Open **Characters** and select **Write Current Nation Characters**.
3. Compare the exported characters and country history under `character_export/`
   in the HOI4 documents folder with the mod files. Merge only the military
   characters you need and their recruitment lines. Do not replace the whole file
   or copy the political leaders and generic alternatives.
4. Apply the counts, skills, advisor and recruitment checks above.
