---
title: Conditional Peace Deals
description: How to negotiate peace treaties with state actions, country actions, and VP-based deal scoring
---

Conditional Peace Deals let you negotiate a custom peace treaty with an enemy country instead of fighting to total capitulation. You can demand or concede states, impose political conditions, and extract reparations, all scored through a Victory Point (VP) system that the AI uses to decide whether to accept.

**Allow Conditional Peace Deals** is on by default. To let the AI initiate deals, also enable **Allow AI Conditional Peace Offers**. This second rule is off by default. The AI can still respond to your offers either way.

[Public War Weariness](/player-tutorials/public-war-weariness/) makes a deal more attractive to the AI. A weary AI with low War Support can seek peace early. Even without Weariness, a balanced war can lead to a ceasefire offer after a year of fighting that opponent.

---

## Table of Contents

- [Opening the Builder](#opening-the-builder)
- [Demands vs Concessions](#demands-vs-concessions)
- [State Actions](#state-actions)
- [Country Actions](#country-actions)
- [Deal Cost and VP](#deal-cost-and-vp)
- [Sending the Deal](#sending-the-deal)
- [AI Acceptance](#ai-acceptance)
- [Ceasefire vs White Peace](#ceasefire-vs-white-peace)

---

## Opening the Builder

While at war, open the **Diplomacy** tab for the enemy country. The **Conditional Peace Deal** action appears in the diplomatic actions list. Clicking it opens the peace deal builder GUI.

The builder has two tabs:

- **Demands**: What you want from the enemy. Costs VP.
- **Concessions**: What you offer to the enemy. Gives VP (negative cost).

Switch between them with the tabs at the top of the window.

---

## Demands vs Concessions

**Demands** are terms you impose on the enemy. They cost VP. The more you demand, the less likely the AI is to accept. To make demands, you need [war contribution](#deal-cost-and-vp) against that enemy.

**Concessions** are terms you offer to the enemy. They give VP. You can only select states you own and control. A losing AI can also offer you its own non-capital states that you occupy.

The deal total (shown at the bottom) is the net VP cost. A positive number means you're demanding more than you're offering. A negative number means you're offering more than you're demanding. The AI weighs your war contribution against the net cost regardless of which tab is open.

---

## State Actions

State actions apply to individual states on the map. Select an action type from the row of buttons, then click states in the list to add them to the deal.

| Action              | Cost Multiplier                         | Effect                                       |
| ------------------- | --------------------------------------- | -------------------------------------------- |
| **Annex**           | 1.0× (0.5× for cores, 0.33× for claims) | Transfer the state to you                    |
| **Puppet**          | 0.5×                                    | Create a puppet regime in the state          |
| **Demilitarise**    | 0.25×                                   | Set the state as a demilitarized zone        |
| **Liberate**        | 0.33×                                   | Give the state to a country with cores on it |
| **Resource Rights** | 0.15×                                   | Take resource rights without annexing        |

States you already control cost 2× more (the enemy values territory they still hold less than territory you've already taken).

Click a state in the **Current Deal** list to remove it. The cost updates automatically.

---

## Country Actions

Country actions apply to the entire enemy country. Toggle them on/off with the buttons in the builder.

| Action                | Effect                                                                                                      |
| --------------------- | ----------------------------------------------------------------------------------------------------------- |
| **Ceasefire**         | Freeze current frontlines, 2-year truce. Clears all state actions (ceasefire means no territorial changes). |
| **War Reparations**   | 0.05% of payer's GDP per week for 1 year, capped at $15B/week.                                              |
| **Forced Neutrality** | Enemy leaves their faction, cannot join factions for 5 years.                                               |
| **Regime Change**     | Installs your ruling party's subideology onto the enemy. Causes 2 years of instability.                     |
| **Military Basing**   | Grants you military access.                                                                                 |
| **Full Puppet**       | Makes the entire enemy country your puppet. Supersedes any individual puppet-in-state entries.              |

Country actions have no VP cost. Their impact is handled through AI acceptance modifiers (see below).

---

## Deal Cost and VP

Each state in the deal has a VP cost based on its **strategic value** (visible in the state view) multiplied by the action's cost multiplier. The total is shown in the builder.

Your **war contribution** is tracked separately for each opponent:

- **Victory points**: Earn a positive score against that opponent. Captured states, capitulations, and nuclear strikes can award VP.
- **Time at war**: Fight that opponent for more than three months.

Either qualifies you to send demands. You can offer a ceasefire alone or make concessions without either. The send button shows a green check when the deal is sendable and a red X with tooltip breakdown when it isn't.

---

## Sending the Deal

You can have one offer awaiting a reply at a time, and you cannot change its terms while it is pending.

Click **Send** to deliver the deal. An AI recipient evaluates it immediately. An AI sender waits 180 days after sending any offer before it can send another.

- If the sender no longer owns a state it conceded, the whole offer lapses. An AI offer also lapses if the recipient loses control of a state offered for annexation or it becomes a capital. Any offer lapses if a demanded state now belongs to another country that is at peace with the sender. Both sides keep their VP and the war continues.
- If the offer is still valid and accepted, all terms execute, the war ends, and a truce is set (360 days normally, 720 days for ceasefires).
- If rejected, the recipient is less willing to accept another deal from you for 30 days. An AI sender waits 360 days before approaching the same opponent again.

The send button's tooltip shows a full breakdown of why the AI will accept or reject, including each factor's contribution to the acceptance score.

---

## AI Acceptance

The AI decides whether to accept based on a cumulative score starting at -100. The deal is accepted if the total is positive.

### Factors that increase acceptance (AI more likely to accept)

| Factor                            | Max Effect | Notes                                         |
| --------------------------------- | ---------- | --------------------------------------------- |
| High interest rate / debt default | Up to +25  | Economic pressure makes peace attractive      |
| Low war support                   | Up to +101 | +101 at 0%, +1 at 50%, -99 at 100%            |
| Relative military strength        | Up to +200 | Quartered if the sender is outside a faction  |
| Close to surrender                | Up to +100 | At 50% surrender, +50. At 100%, +100          |
| Desperation to end war            | Up to +50  | +25 above 50% surrender, +50 above 75%        |
| Sender's VP advantage             | Up to +150 | Difference between scores, capped at ±150     |
| Public War Weariness              | Up to +120 | 1.2 points per point of the AI's Weariness    |
| Concessions offered               | Up to +50  | 5 points per VP of concessions                |
| Non-power ranking                 | +15        | Minor nations more willing to accept          |
| Ceasefire (stalemate)             | +40        | Balanced at 12mo, or >18mo and <40% surrender |
| Civilian difficulty               | +15        | Recruit has no effect                         |

### Factors that decrease acceptance (AI less likely to accept)

| Factor                               | Max Effect | Notes                                     |
| ------------------------------------ | ---------- | ----------------------------------------- |
| Demands with low war contribution    | Up to -100 | Net demands are scored on either tab      |
| Recent refusal                       | -25        | Any diplomatic offer in the last 30 days  |
| Demand cost                          | Up to -500 | 5 points per net VP demanded              |
| High deal cost                       | Up to -250 | Extra penalties above 20/40/60/100 VP     |
| Full annexation demanded             | -200       | See state-count threshold below           |
| Super power ranking                  | -60        | Major powers rarely accept dictated terms |
| Great power ranking                  | -45        |                                           |
| Large power ranking                  | -30        |                                           |
| NATO/CSTO membership                 | -25        | Faction backing provides confidence       |
| Full puppet demanded                 | -200       | +100 if already a subject                 |
| Regime change demanded               | -80        | +30 if ruling party is weak (<40%)        |
| Forced neutrality demanded           | -60        | -20 base, -40 more if in a faction        |
| Military basing demanded             | -25        |                                           |
| Resource rights demanded (>3 states) | -40        | -15 for any, -25 more if >3 states        |
| Regular or higher difficulty         | -30        | -15 on Regular, -30 on Veteran and Elite  |

The full annexation penalty applies when you demand at least one state for annexation and the number demanded equals or exceeds the number of states the recipient controls.

---

## Ceasefire vs White Peace

A **ceasefire** is a special deal type: it freezes the current frontlines (each side keeps what it controls), sets a 2-year truce, and clears all state actions. Ceasefires bypass the normal war contribution requirement. You can offer a ceasefire even with no VP.

A normal deal without a ceasefire ends with a **white peace**: all territorial transfers and country actions execute, then the war ends with a 1-year truce (360 days).

If the sender is a faction leader, the white peace applies to the entire enemy faction. If the sender is not a faction leader, they sign a separate peace and leave their faction.
