---
title: Space Systems Guide
description: Guide to satellite systems, space programs, and orbital mechanics in Millennium Dawn
---

Millennium Dawn features a comprehensive space program and satellite system. Countries can develop space programs, research satellite technologies, build and launch satellites into orbit, and gain powerful military and civilian bonuses from orbital coverage. This guide covers every aspect of the system.

---

## Table of Contents

- [Getting Started: The Space Program](#getting-started-the-space-program)
- [Technology Tree](#technology-tree)
  - [GNSS (Navigation Satellites)](#gnss-navigation-satellites)
  - [COMSAT (Communications Satellites)](#comsat-communications-satellites)
  - [SPYSAT (Reconnaissance Satellites)](#spysat-reconnaissance-satellites)
  - [KILLSAT (Anti-Satellite Weapons)](#killsat-anti-satellite-weapons)
  - [OLV (Orbital Launch Vehicles)](#olv-orbital-launch-vehicles)
- [Building Satellites](#building-satellites)
  - [Production Costs and Duration](#production-costs-and-duration)
  - [Reusable Launch Vehicles](#reusable-launch-vehicles)
- [Launching Satellites](#launching-satellites)
  - [Satellite Limits](#satellite-limits)
  - [Firing KILLSATs](#firing-killsats)
- [Satellite Constellations and Coverage](#satellite-constellations-and-coverage)
  - [How Coverage Works](#how-coverage-works)
  - [Constellation Tiers](#constellation-tiers)
  - [SBAS (Augmentation from Other Satellites)](#sbas-augmentation-from-other-satellites)
  - [Degradation](#degradation)
- [Satellite Bonuses](#satellite-bonuses)
  - [GNSS Military Bonuses](#gnss-military-bonuses)
  - [GNSS Civilian Bonuses](#gnss-civilian-bonuses)
  - [COMSAT Military Bonuses](#comsat-military-bonuses)
  - [COMSAT Civilian Bonuses](#comsat-civilian-bonuses)
  - [SPYSAT Military Bonuses](#spysat-military-bonuses)
  - [SPYSAT Civilian Bonuses](#spysat-civilian-bonuses)
- [Spy Satellite Missions](#spy-satellite-missions)
- [Advanced Space Projects](#advanced-space-projects)
  - [Space-Based Weapons](#space-based-weapons)
  - [Space-Based Solar Farms](#space-based-solar-farms)
  - [Orbital Fire Support](#orbital-fire-support)
- [Strategic Tips](#strategic-tips)

---

## Getting Started: The Space Program

Before you can research any satellite technology, you must complete the **Space Program** special project. This is a major undertaking:

| Property    | Value                                                  |
| ----------- | ------------------------------------------------------ |
| Duration    | 180 months (15 years)                                  |
| Requirement | Must have ballistic missile technology                 |
| Unlocks     | GNSS, COMSAT, SPYSAT, and OLV technology lines         |
| Follow-up   | Unlocks the Space-Based Weapons project (for KILLSATs) |

The AI prioritizes space programs heavily for Superpowers and Great Powers, moderately for Large and Regional Powers, and rarely for Non-Powers.

Some countries can access the space program through national focuses (e.g., South Korea, Brazil, India, France, Israel, Poland) which may provide shortcuts or bonuses.

---

## Technology Tree

The space technology tree has five branches, each representing a different type of orbital system. All satellite technologies advance in generational tiers, with each generation available roughly every 10 years.

### GNSS (Navigation Satellites)

Global Navigation Satellite Systems provide precision positioning for both military targeting and civilian infrastructure.

A new GNSS generation becomes available every 10 years, from GNSS1 in 1965 through GNSS12 in 2075. Each generation unlocks the ability to build that tier of GNSS satellite. Higher tiers provide better maximum bonuses when deployed in sufficient numbers.

### COMSAT (Communications Satellites)

Communications satellites enhance command and control for military forces and provide political/intelligence bonuses for civilian use.

A new COMSAT generation becomes available every 10 years, from COMSAT1 in 1965 through COMSAT12 in 2075. COMSAT systems also account for ground-based receiver technology. Even with full satellite coverage, insufficient receivers reduce the effective bonus.

### SPYSAT (Reconnaissance Satellites)

Spy satellites provide intelligence gathering, weather prediction for air operations, and naval detection capabilities.

A new SPYSAT generation becomes available every 10 years, from SPYSAT1 in 1965 through SPYSAT12 in 2075. Spy satellites that are not assigned to the military or civilian constellation can be deployed on dedicated espionage missions.

### KILLSAT (Anti-Satellite Weapons)

Anti-satellite weapons allow you to target enemy satellites and, at higher tiers, unlock orbital fire support. This branch starts later and has stricter requirements.

A new KILLSAT generation becomes available every 10 years, from KILLSAT1 in 1985 through KILLSAT10 in 2075.

**Requirements**: KILLSAT technologies require both the Space Program **and** the Space-Based Weapons project to be completed. KILLSAT3 additionally unlocks the Space Artillery special project.

### OLV (Orbital Launch Vehicles)

Orbital Launch Vehicles are the rockets used to deliver satellites (and other payloads) into orbit. Higher tiers cost more but are necessary for deploying advanced satellite generations.

A new OLV generation becomes available every 10 years, from OLV1 in 1965 through OLV12 in 2075. From OLV6 to OLV8, each generation has a reusable modification that cuts rocket production cost and time.

---

## Building Satellites

Rockets and satellites are built in the **Space Equipment Production** tab. Each model has a base price per unit, in billions of dollars, and a base build time per unit, in days.

- A batch can hold up to 5,000 units.
- A batch is not paid up front. Its total price is charged weekly across the build time.
- **Production lines** split the build time between them but raise the price. The total is the unit price times the units plus the lines, so 10 units on 2 lines cost 12 units' price and take half the time.
- Production cost and speed modifiers, such as the reusable OLV modifications, apply on top of the base values.

### Production Costs and Duration

**OLV (Launch Vehicles)**

| Model | Price per Unit ($ billion) | Days per Unit | Payload Capacity (kg) | Base Reliability |
| ----- | -------------------------- | ------------- | --------------------- | ---------------- |
| OLV1  | 0.006                      | 240           | 2,000                 | 60%              |
| OLV2  | 0.008                      | 260           | 4,000                 | 65%              |
| OLV3  | 0.01                       | 280           | 6,000                 | 70%              |
| OLV4  | 0.014                      | 300           | 8,000                 | 75%              |
| OLV5  | 0.028                      | 320           | 12,000                | 80%              |
| OLV6  | 0.06                       | 340           | 16,000                | 85%              |
| OLV7  | 0.14                       | 360           | 20,000                | 90%              |
| OLV8  | 0.28                       | 380           | 24,000                | 95%              |
| OLV9  | 0.42                       | 400           | 28,000                | 96%              |
| OLV10 | 0.56                       | 420           | 32,000                | 97%              |
| OLV11 | 0.70                       | 440           | 36,000                | 98%              |
| OLV12 | 0.84                       | 460           | 40,000                | 99%              |

**GNSS Satellites**

| Model  | Price per Unit ($ billion) | Days per Unit | Launch Mass (kg) |
| ------ | -------------------------- | ------------- | ---------------- |
| GNSS1  | 0.02                       | 80            | 2,000            |
| GNSS2  | 0.05                       | 100           | 2,200            |
| GNSS3  | 0.1                        | 120           | 2,400            |
| GNSS4  | 0.2                        | 140           | 2,600            |
| GNSS5  | 0.3                        | 160           | 2,800            |
| GNSS6  | 0.4                        | 180           | 3,000            |
| GNSS7  | 0.5                        | 200           | 3,200            |
| GNSS8  | 0.6                        | 220           | 3,400            |
| GNSS9  | 0.7                        | 240           | 3,600            |
| GNSS10 | 0.8                        | 260           | 3,800            |
| GNSS11 | 0.9                        | 280           | 4,000            |
| GNSS12 | 1.0                        | 300           | 4,200            |

**COMSAT Satellites**

| Model    | Price per Unit ($ billion) | Days per Unit | Launch Mass (kg) |
| -------- | -------------------------- | ------------- | ---------------- |
| COMSAT1  | 0.1                        | 120           | 2,000            |
| COMSAT2  | 0.2                        | 140           | 3,000            |
| COMSAT3  | 0.3                        | 160           | 4,000            |
| COMSAT4  | 0.4                        | 180           | 4,500            |
| COMSAT5  | 0.5                        | 200           | 5,000            |
| COMSAT6  | 0.6                        | 220           | 5,500            |
| COMSAT7  | 0.7                        | 240           | 6,000            |
| COMSAT8  | 0.8                        | 260           | 6,500            |
| COMSAT9  | 0.9                        | 280           | 7,000            |
| COMSAT10 | 1.0                        | 300           | 7,500            |
| COMSAT11 | 1.1                        | 320           | 8,000            |
| COMSAT12 | 1.2                        | 340           | 8,500            |

**SPYSAT Satellites**

| Model    | Price per Unit ($ billion) | Days per Unit | Launch Mass (kg) |
| -------- | -------------------------- | ------------- | ---------------- |
| SPYSAT1  | 0.1                        | 100           | 2,000            |
| SPYSAT2  | 0.2                        | 120           | 4,000            |
| SPYSAT3  | 0.3                        | 140           | 6,000            |
| SPYSAT4  | 0.4                        | 160           | 8,000            |
| SPYSAT5  | 0.6                        | 180           | 12,000           |
| SPYSAT6  | 0.8                        | 200           | 16,000           |
| SPYSAT7  | 0.9                        | 220           | 20,000           |
| SPYSAT8  | 1.0                        | 240           | 24,000           |
| SPYSAT9  | 1.1                        | 260           | 28,000           |
| SPYSAT10 | 1.2                        | 280           | 32,000           |
| SPYSAT11 | 1.3                        | 300           | 36,000           |
| SPYSAT12 | 1.4                        | 320           | 40,000           |

Each SPYSAT generation needs the matching OLV generation or better to reach orbit.

**KILLSAT Weapons**

| Model     | Price per Unit ($ billion) | Days per Unit | Launch Mass (kg) | Accuracy |
| --------- | -------------------------- | ------------- | ---------------- | -------- |
| KILLSAT1  | 0.6                        | 120           | 4,000            | 40%      |
| KILLSAT2  | 0.8                        | 120           | 3,000            | 50%      |
| KILLSAT3  | 0.9                        | 140           | 2,500            | 60%      |
| KILLSAT4  | 1.0                        | 160           | 2,000            | 70%      |
| KILLSAT5  | 1.1                        | 180           | 1,500            | 80%      |
| KILLSAT6  | 1.2                        | 200           | 1,000            | 90%      |
| KILLSAT7  | 1.3                        | 220           | 1,000            | 92%      |
| KILLSAT8  | 1.4                        | 240           | 1,000            | 94%      |
| KILLSAT9  | 1.5                        | 260           | 1,000            | 96%      |
| KILLSAT10 | 1.6                        | 280           | 1,000            | 98%      |

### Reusable Launch Vehicles

From OLV6 to OLV8, each generation has a reusable modification. Their bonuses stack:

| Technology                      | Available | OLV Production Cost | OLV Production Speed |
| ------------------------------- | --------- | ------------------- | -------------------- |
| Partially Reusable Modification | 2020      | -8%                 | +3%                  |
| Fully Reusable Modification     | 2030      | -7%                 | +7%                  |
| Improved Reusable Modification  | 2040      | -11%                | +12%                 |

Reusable technology matters most in the late game, when rockets cost a large share of a space budget.

---

## Launching Satellites

Launches are set up in the **Space Center** tab. Pick a rocket model and a payload of satellites or special purpose payloads, then set the number of flights.

- The payload's total launch mass must fit the rocket's payload capacity.
- Each flight uses one rocket and one of each payload item from your stock, so you cannot fly more flights than you have rockets.
- Each flight rolls against the rocket's reliability, which launch reliability modifiers raise. A failed flight loses the rocket and its payload.
- Some content refunds part of each rocket's price for every launch.

### Satellite Limits

A country can have at most **3,000 satellites** in orbit, and at most **1,000** of any one family (GNSS, COMSAT, SPYSAT or KILLSAT).

- When a family is full, a new satellite replaces an older satellite of the same family, starting with the oldest generation.
- A spy satellite is only replaced if enough remain for your constellations and active spy missions.
- If no satellite can be replaced, the flight program stops before that flight uses its rocket or payload. Manual launches get a news event that explains why.

### Firing KILLSATs

To fire killer satellites, add enemy satellites to a target list in the orbit view, choose a KILLSAT model, and set a salvo size.

- You must be at war with the owner of every target.
- The salvo cannot be larger than the number of satellites of that model you have in orbit.
- Each shot hits with the model's accuracy. Shots keep firing at a target until it is destroyed, then move to the next one.
- Every KILLSAT in the salvo leaves orbit after firing, even if the targets ran out first.

---

## Satellite Constellations and Coverage

Satellites are not useful individually. They must be deployed in **constellations**: groups of satellites working together to provide coverage. Each satellite type (GNSS, COMSAT, SPYSAT) operates as both a **military** and **civilian** system, each tracked separately.

### How Coverage Works

Coverage is calculated as a ratio:

**Coverage = Active Satellites / Maximum Capacity**

Coverage ranges from 0% (no satellites) to 100% (constellation fully populated). Bonuses scale linearly with coverage. 50% coverage gives 50% of the maximum bonus.

### Constellation Tiers

Each system has 12 tiers, one per satellite technology generation. Higher tiers provide stronger maximum bonuses but require more satellites to maintain:

| Tier | Minimum Satellites | Maximum Capacity |
| ---- | ------------------ | ---------------- |
| 1    | 0                  | 25               |
| 2    | 5                  | 30               |
| 3    | 10                 | 35               |
| 4    | 15                 | 40               |
| 5    | 20                 | 45               |
| 6    | 25                 | 50               |
| 7    | 30                 | 55               |
| 8    | 35                 | 60               |
| 9    | 40                 | 65               |
| 10   | 45                 | 70               |
| 11   | 50                 | 75               |
| 12   | 55                 | 80               |

The **minimum** is the number of satellites required to sustain the current tier. If your constellation drops below this number, the system automatically downgrades.

### SBAS (Augmentation from Other Satellites)

For GNSS systems, satellites that are not assigned to the active constellation can act as augmentation. Each auxiliary satellite provides up to **+1% bonus** to fill the gap between current coverage and 100%. This means even if your constellation is not fully populated, surplus satellites from other generations can partially compensate.

### Degradation

If the number of satellites in your constellation falls below the minimum for the current tier (due to enemy action, decay, or reallocation), the system automatically **downgrades one tier**. When this happens:

- A news event notifies you of the degradation
- All bonuses recalculate based on the new, lower tier
- The system can degrade all the way to Tier 1 (which has no minimum requirement)

Maintaining your satellite count above the minimums is essential to preserving your space-based advantages.

---

## Satellite Bonuses

All satellite bonuses are applied through the `satellite_system` dynamic modifier. The actual bonus value is: **coverage percentage x maximum value for the current tier**. All three satellite systems (GNSS, COM, SPY) scale identically: Tier 1 caps at 5% for most modifiers, rising 5% per tier to 60% at Tier 12.

From Tier 2, each tier also sets a floor: a bonus never drops below 1% per tier, even at low coverage. Positioning gets half that floor, and Max Command Power gets 1 per tier.

### GNSS Military Bonuses

Navigation satellites improve precision targeting and movement for all military branches.

| Modifier                         | Tier 1 Max | Tier 4 Max | Tier 8 Max | Tier 12 Max |
| -------------------------------- | ---------- | ---------- | ---------- | ----------- |
| Army Speed                       | +5%        | +20%       | +40%       | +60%        |
| Air Close Air Support Efficiency | +5%        | +20%       | +40%       | +60%        |
| Air Naval Strike Efficiency      | +5%        | +20%       | +40%       | +60%        |
| Strategic Bomber Bombing Factor  | +5%        | +20%       | +40%       | +60%        |
| Positioning                      | +2.5%      | +10%       | +20%       | +30%        |
| Naval Hit Chance                 | +5%        | +20%       | +40%       | +60%        |

### GNSS Civilian Bonuses

Civilian GNSS improves construction efficiency and resource extraction through precision surveying and logistics.

| Modifier                            | Tier 1 Max | Tier 4 Max | Tier 8 Max | Tier 12 Max |
| ----------------------------------- | ---------- | ---------- | ---------- | ----------- |
| Building Construction Speed         | +5%        | +20%       | +40%       | +60%        |
| Infrastructure Construction Speed   | +5%        | +20%       | +40%       | +60%        |
| Local Resource Gain (all resources) | +5%        | +20%       | +40%       | +60%        |

### COMSAT Military Bonuses

Communications satellites enhance command structure, coordination, and air defense.

| Modifier                 | Tier 1 Max | Tier 4 Max | Tier 8 Max | Tier 12 Max |
| ------------------------ | ---------- | ---------- | ---------- | ----------- |
| Max Command Power        | +5         | +20        | +40        | +60         |
| Army Organization Factor | +5%        | +20%       | +40%       | +60%        |
| Planning Speed           | +5%        | +20%       | +40%       | +60%        |
| Air Escort Efficiency    | +5%        | +20%       | +40%       | +60%        |
| Air Intercept Efficiency | +5%        | +20%       | +40%       | +60%        |
| Naval Coordination       | +5%        | +20%       | +40%       | +60%        |

### COMSAT Civilian Bonuses

Civilian communications improve governance, intelligence operations, and diplomatic reach.

| Modifier               | Tier 1 Max | Tier 4 Max | Tier 8 Max | Tier 12 Max |
| ---------------------- | ---------- | ---------- | ---------- | ----------- |
| Political Power Factor | +5%        | +20%       | +40%       | +60%        |
| Decryption Factor      | +5%        | +20%       | +40%       | +60%        |
| Encryption Factor      | +5%        | +20%       | +40%       | +60%        |
| Intel Network Gain     | +5%        | +20%       | +40%       | +60%        |
| Operation Outcome      | +5%        | +20%       | +40%       | +60%        |

### SPYSAT Military Bonuses

Reconnaissance satellites provide battlefield intelligence, weather data, and naval tracking.

| Modifier                      | Tier 1 Max | Tier 4 Max | Tier 8 Max | Tier 12 Max |
| ----------------------------- | ---------- | ---------- | ---------- | ----------- |
| Max Planning Factor           | +5%        | +20%       | +40%       | +60%        |
| Recon Factor                  | +5%        | +20%       | +40%       | +60%        |
| Air Weather Penalty Reduction | -5%        | -20%       | -40%       | -60%        |
| Spotting Chance               | +5%        | +20%       | +40%       | +60%        |
| Convoy Raiding Efficiency     | +5%        | +20%       | +40%       | +60%        |
| Convoy Escort Efficiency      | +5%        | +20%       | +40%       | +60%        |

### SPYSAT Civilian Bonuses

Civilian reconnaissance provides research benefits and comprehensive intelligence coverage.

| Modifier                          | Tier 1 Max | Tier 4 Max | Tier 8 Max | Tier 12 Max |
| --------------------------------- | ---------- | ---------- | ---------- | ----------- |
| Research Speed                    | +5%        | +20%       | +40%       | +60%        |
| Civilian Intel Factor             | +5%        | +20%       | +40%       | +60%        |
| Army Intel Factor                 | +5%        | +20%       | +40%       | +60%        |
| Navy Intel Factor                 | +5%        | +20%       | +40%       | +60%        |
| Airforce Intel Factor             | +5%        | +20%       | +40%       | +60%        |
| Root Out Resistance Effectiveness | +5%        | +20%       | +40%       | +60%        |

---

## Spy Satellite Missions

Spy satellites that are not assigned to your military or civilian constellations can be deployed on dedicated espionage missions against other countries. The number of available mission slots is:

**Available Missions = Total SPY Satellites - Military Constellation - Civilian Constellation - Active Missions**

This means you must balance your spy satellite allocation between passive constellation bonuses and active intelligence-gathering missions.

---

## Advanced Space Projects

### Space-Based Weapons

The Space-Based Weapons project unlocks after completing the Space Program:

| Property    | Value                                            |
| ----------- | ------------------------------------------------ |
| Duration    | 180 months (15 years)                            |
| Requirement | Completed Space Program                          |
| Unlocks     | KILLSAT technology line (anti-satellite weapons) |

The AI prioritizes this for Superpowers and Great Powers that have already completed the space program.

### Space-Based Solar Farms

A civilian application of space technology that provides energy bonuses:

| Property    | Value                                 |
| ----------- | ------------------------------------- |
| Duration    | 180 months (15 years)                 |
| Requirement | Advanced Modern Renewables technology |
| Resources   | 3 tungsten + 2 chromium               |
| Reward      | Space-based solar farms national idea |

An improved version is also available:

| Property    | Value                                 |
| ----------- | ------------------------------------- |
| Duration    | 90 months (7.5 years)                 |
| Requirement | Improved Modern Renewables technology |
| Resources   | 4 tungsten + 2 chromium               |
| Reward      | Improved space-based solar farms idea |

### Orbital Fire Support

The most advanced space weapon system, unlocked at KILLSAT3:

| Property    | Value                                                         |
| ----------- | ------------------------------------------------------------- |
| Duration    | 180 months (15 years)                                         |
| Requirement | KILLSAT3 technology + advanced artillery technology           |
| Visibility  | Only available if futuristic special projects are enabled     |
| Reward      | Unlocks the Space Artillery support company and its equipment |

This provides a support company that can be attached to divisions for orbital precision strikes.

---

## Strategic Tips

1. **Prioritize the Space Program early**: The 15-year duration means you should start as soon as you have ballistic missile technology. Delaying costs you years of satellite coverage.

2. **GNSS first for most nations**: The military bonuses (army speed, CAS efficiency, naval hit chance) and civilian bonuses (construction speed, resource gain) are universally useful. GNSS satellites are also the cheapest to build.

3. **Match your tier to your budget**: You do not need to push to Tier 8 immediately. A Tier 4 constellation at full coverage (40 satellites, +20% bonuses) is often more practical than a Tier 8 at partial coverage.

4. **Watch your minimums**: If your constellation drops below the minimum satellite count for your current tier, the system downgrades automatically. Build replacement satellites before your older ones degrade.

5. **COMSAT receivers matter**: Unlike GNSS and SPYSAT, COMSAT effectiveness depends on ground-based receiver capacity. Even full satellite coverage gives reduced bonuses without sufficient receivers.

6. **Use surplus spy satellites for missions**: Any SPYSAT not needed for your military or civilian constellation can be assigned to espionage missions. This is effectively free intelligence gathering.

7. **Research reusable OLVs**: The cost savings from reusable launch vehicles are substantial at higher tiers. OLV7 and OLV8 are extremely expensive without reusability tech.

8. **KILLSAT is a luxury**: Unless you are a Superpower or Great Power expecting to fight another space-capable nation, the Space Weapons project and KILLSAT line are lower priority than filling your GNSS/COMSAT/SPYSAT constellations.

9. **Space-based solar farms**: If you have renewable energy infrastructure, the solar farm project provides a permanent energy bonus that helps with late-game electricity demands.

---

## Related Documentation

- [Economy Guide](/player-tutorials/economy-guide/) - For electricity and building systems
- [Mechanics Guide](/player-tutorials/mechanics-guide/) - For power ranking bonuses
