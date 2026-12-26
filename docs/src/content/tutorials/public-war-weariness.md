---
title: Public War Weariness
description: How long and costly wars lower War Support, feed protests, and push countries toward peace
---

Public War Weariness lowers War Support in long or costly wars. Short wars with light losses cost nothing. Every country, player or AI, follows the same rules. Weariness clears when the country leaves all wars. Making peace with only one opponent does not reset it.

You can turn the system off with the **Disable Public War Weariness** game rule. See [Game Rules](/player-tutorials/game-rules/).

## How Weariness Builds

Weariness is a score from 0 to 100, recalculated on the first of each month.

- **War length:** 2 points per month after the first year of your longest current war.
- **Casualties:** 10 points per 1,000 casualties per million citizens, after the first 1,000. Only casualties since your last peace count. Citizens are counted when the war starts, so losing or taking territory does not change the rate. Countries with fewer than 1 million citizens count as having 1 million.
- **Defensive wars:** If you are not fighting any offensive war, the score is halved.
- **World tension:** At 60% world tension or higher, the score is halved again.
- **Government support:** Below 30% combined support for the ruling party and its coalition partners, existing Weariness rises by up to 15% before the cap. For example, 20% government support raises a score of 40 to 42. This applies regardless of government type or election rules. Missing government data leaves the score unchanged.

Each point costs 0.3% War Support, up to -30% at 100 Weariness. The **Public War Weariness** decision category shows your current score and penalty.

| War                                             | Weariness | War Support |
| ----------------------------------------------- | --------- | ----------- |
| Offensive, 2 years, light casualties            | 24        | -7%         |
| Offensive, 3 years, light casualties            | 48        | -14%        |
| Defensive, 3 years, light casualties            | 24        | -7%         |
| Offensive, 1 year, 5,000 casualties per million | 40        | -12%        |

## Protests

For players, when War Support is below 30% and Weariness is above 0, the war adds to Protest Strength each month. The amount is 30% minus War Support, times Weariness, times 0.1. At 100 Weariness and 0% War Support, that is +3 per month. See [Protests](/player-tutorials/protests/).

Above 25 Weariness and below 30% War Support, anti-war events can fire, at most once every 180 days:

- **Anti-War Rally:** let the march go on for Stability, or break it up and raise Protest Strength.
- **Families of the Fallen:** more likely after heavy casualties. Spend Political Power on a memorial for War Support.
- **Draft Evasion:** more likely after three years of war. Prosecute for a Stability cost, or let War Support slip.

## Decisions

Both decisions appear while Weariness is above 0. Each costs 50 Political Power, lasts 120 days, and has a 60-day cooldown. Only one can be active at a time.

- **War Support Campaign:** raises War Support at a Stability cost.
- **Promises of Peace:** raises Stability and cuts Protest Strength by 10, at a War Support cost.

## Peace Deals

A weary AI is easier to make peace with. Each point of its Weariness adds 1.2 to its acceptance of your [Conditional Peace Deal](/player-tutorials/conditional-peace-deals/), up to +120. A weary AI also offers peace more often. From about month 12, a balanced fight can prompt a ceasefire-only offer even at low Weariness. The one-year check reads war duration against the specific opponent and requires direct enemies, roughly comparable forces, and both sides below 40% surrender progress. The AI still scores the offer and can refuse. For enforced peace, short-war reluctance tapers at 12, 18, and 24 months; Weariness can remove those penalties sooner, but never makes the demand automatic. Government support is counted through the Weariness score, not as another general peace-deal bonus. If the deal specifically demands regime change, a ruling party below 40% support is separately less resistant to that term; a missing party record does not qualify.

## One-year AI peace checks

Compare month 11 with month 12 in a direct, balanced war. Keep Weariness and War Support from triggering the earlier path. Check that the AI can offer a ceasefire without concessions and the recipient's acceptance and tooltip agree. Repeat with a lopsided war, a pending deal, a recent refusal, and conditional peace offers disabled. For enforced peace, check the duration penalty at months 11, 12, 18, and 24 with little Weariness, then repeat with significant Weariness and with the rule disabled. Also check month 13, a new conflict between countries that are already in separate old wars, and an opponent that joins an old war late. These distinguish the engine's opponent-specific duration from general time at war.

## Government support checks

Hold war duration, casualties, and tension constant. Compare 20% government support against 30% and higher, then replace the ruling party or add a coalition partner and advance to the next monthly tick. A weak ruling party in a supported coalition should not raise Weariness, and low government support alone should not start it. Confirm the acceptance tooltip matches the AI for ordinary and regime-change offers, including a recipient with no initialized party data.

## Save and reload checks

This rework targets fresh campaigns, not saves from older builds. In a fresh campaign, saving and reloading on the same build should preserve the casualty baseline and current Weariness. Compare a no-reload control with a reload during war, after full peace followed by a new war before the next monthly tick, and during overlapping wars. Check the score, War Support penalty, and tooltip after each transition. Repeat with the rule disabled: Weariness stays off, but enforced peace still uses the original 12-, 18-, and 24-month reluctance taper.
