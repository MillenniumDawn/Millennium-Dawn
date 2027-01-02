---
title: Public War Weariness
description: How long and costly wars lower War Support, feed protests, and push countries toward peace
---

Public War Weariness lowers War Support in long or costly wars. Short wars with light losses cost nothing. Every country, player or AI, follows the same rules. Weariness clears when the country leaves all wars. Making peace with only one opponent does not reset it.

You can turn the system off with the **Disable Public War Weariness** game rule. See [Game Rules](/player-tutorials/game-rules/).

## How Weariness Builds

Weariness is a score from 0 to 100, recalculated on the first of each month.

- **War length:** 2 points per month after the first year of your longest current war.
- **Casualties:** 10 points per 1,000 casualties per million citizens, after the first 1,000. Only casualties since your last peace count. The game uses your population when you enter the war, with a minimum of 1 million. If the economy has no population figure yet, casualties start counting at the first monthly update with a usable figure. Later territorial changes do not change that baseline.
- **Defensive wars:** If you are not fighting any offensive war, the score is halved.
- **World tension:** At 60% world tension or higher, the score is halved again.
- **Government support:** Below 30% combined support for the ruling party and its coalition partners, existing Weariness rises by up to 15% before the cap. For example, 20% government support raises a score of 40 to 42. This applies regardless of government type or election rules. Missing government data leaves the score unchanged.

Each point costs 0.3% War Support, up to -30% at 100 Weariness. The **Public War Weariness** decision category shows your current score and penalty. These examples assume world tension below 60% and government support of at least 30%.

| War                                             | Weariness | War Support |
| ----------------------------------------------- | --------- | ----------- |
| Offensive, 2 years, light casualties            | 24        | -7.2%       |
| Offensive, 3 years, light casualties            | 48        | -14.4%      |
| Defensive, 3 years, light casualties            | 24        | -7.2%       |
| Offensive, 1 year, 5,000 casualties per million | 40        | -12%        |

## Protests

For players, when War Support is below 30% and Weariness is above 0, the war adds to Protest Strength each month. The amount is 30% minus War Support, times Weariness, times 0.1. At 100 Weariness and 0% War Support, that is +3 per month. See [Protests](/player-tutorials/protests/).

Above 25 Weariness and below 30% War Support, anti-war events can fire, at most once every 180 days:

- **Anti-War Rally:** let the march go on for Stability, or break it up and raise Protest Strength.
- **Families of the Fallen:** more likely after heavy casualties. Spend Political Power on a memorial for War Support.
- **Draft Evasion:** more likely after three years of war. Prosecute for a Stability cost, or let War Support slip.

Breaking up the rally or offering the families only condolences costs the ruling party and its outlook up to 1 percentage point of support. This happens once per choice, not every month. The loss can push government support below 30% and increase next month's Weariness.

## Decisions

Both decisions appear while Weariness is above 0. Each costs 50 Political Power, lasts 120 days, and has a 60-day cooldown. Only one can be active at a time.

- **War Support Campaign:** raises War Support at a Stability cost.
- **Promises of Peace:** raises Stability and cuts Protest Strength by 10, at a War Support cost.

## Peace Deals

Each point of an AI opponent's Weariness adds 1.2 to its acceptance of your [Conditional Peace Deal](/player-tutorials/conditional-peace-deals/), up to +120. You can make offers even when the AI cannot initiate them.

Turn on **Allow AI Conditional Peace Offers** before starting the campaign if you want the AI to propose deals. This rule is off by default. A weary enemy with less than 30% War Support can seek peace early. After a year of fighting each other, evenly matched opponents can propose a ceasefire even without Weariness if both are below 40% surrender progress. Neither side has to accept.

Reluctance to accept enforced peace falls at 12, 18, and 24 months. Weariness can reduce it sooner. Turning off Weariness keeps the time limits but removes the early relief.
