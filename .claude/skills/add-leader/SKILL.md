---
name: add-leader
description: 'Scaffold generals, field marshals, and admirals for a country using the MD count formulas and region skill ranges, writing character and recruit_character entries. Use when asked to add leaders, generals, or admirals for a TAG, e.g. "/add-leader NIG".'
---

**Syntax:** `/add-leader [TAG]`

Read `docs/src/content/resources/new-general-guidelines.md` first. Count formulas,
skill ranges, and portrait sizes are in `.claude/docs/content-guidelines.md`.

## 1. Gather country data

- Trace the starting OOB from history. Count divisions and ships for one bookmark
  and DLC setup at a time. Do not sum alternate OOBs or later reinforcements.
- `history/countries/TAG*.txt`: major power, faction member, or NATO member.
- `common/characters/TAG.txt`: existing generals, to avoid duplicates.

## 2. Counts and skills

- Apply the formulas. At least one general. No ships means no admirals.
- Counts are per bookmark. With both 2000 and 2017 bookmarks, recruit extras in 2017
  when more are needed and use `retire_character` when fewer.
- Take the skill level from the region range. A historically notable commander may
  exceed it.
- Divide the skill points among the four stats for that role, at least one each.
  At level 1 every stat is 1.

## 3. Character file

Add entries inside `characters` in `common/characters/TAG.txt`. Use `corps_commander`
for a general or `field_marshal` for a field marshal:

```
characters = {

	TAG_general_firstname_lastname = {
		name = "Firstname Lastname"
		portraits = {
			army = {
				large = "GFX_portrait_TAG_firstname_lastname_large"
				small = "GFX_portrait_TAG_firstname_lastname_small"
			}
		}
		corps_commander = {
			traits = { trait_name }
			skill = X
			attack_skill = N
			defense_skill = N
			planning_skill = N
			logistics_skill = N
		}
		advisor = {                 # optional, for high command and branch chiefs
			slot = army_chief       # or high_command, navy_chief, air_chief
			idea_token = TAG_general_firstname_lastname
			ledger = army           # only for the high_command slot
			allowed = { original_tag = TAG }
			traits = { army_chief_defensive_1 }
			cost = 100
			ai_will_do = { factor = 1 }
		}
	}

}
```

For an admiral, use this role instead of the land role. Verify the naval traits
and omit the example army advisor:

```
navy_leader = {
	traits = { naval_trait_name }
	skill = X
	attack_skill = N
	defense_skill = N
	maneuvering_skill = N
	coordination_skill = N
}
```

- The `allowed` block uses `original_tag`, never `tag`.
- The token suffix is `firstname_lastname`, with no initials or titles.
- Portraits go in `gfx/leaders/TAG/`. List any that do not exist yet in the report.
- Define an air chief even with no air force. Players cannot generate one mid-game.

## 4. Recruit entries

In `history/countries/TAG*.txt`, under the right bookmark:

```
recruit_character = TAG_general_firstname_lastname
retire_character = TAG_general_firstname_lastname   # 2017, when the count drops
```

## 5. Report

General, field marshal, and admiral counts with the formula breakdown, each character's
skill and traits, the files changed, and the portraits still needed.
