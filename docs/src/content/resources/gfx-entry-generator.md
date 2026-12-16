---
title: GFX Entry Generator
description: How to use gfx_entry_generator.py for goals
---

<h1>How to use gfx_entry_generator.py for goals</h1>
<h2>For whoever is using this script:</h2>

1. Open powershell/cmd

2. Go into Millennium_Dawn/tools folder

3. Run command 'python3 gfx_entry_generator.py'

4. Give the complete path to the gfx entry. Which means you need to jump out of the tools folder and the Millennium_Dawn folder when giving the path.
   With this in mind, the path you give should look like this:'..\ ..\Millennium_Dawn\gfx\interface\goals '

5. You will be asked to enter the mod folder name. Typically you would want to enter: 'Millennium_Dawn\'

6. Enter '1' to generate MD_goals.gfx

7. Next, enter '0'. (We dont append 'GFX' in front of the goals icons)

8. New MD_goals.gfx and MD_goals_shine.gfx should now be generated

Vanilla's goals.gfx still loads, so use a vanilla icon by its vanilla sprite name, for example `icon = GFX_focus_generic_combined_arms`. Do not copy vanilla art into gfx/interface/goals.

<h2>Extra:</h2>

9. To view if the files changed run git command: git status

10. Check what changes are made with git command: git differ

11. Everything looks good? Now commit and push :)

<h2>QoA:</h2>

"What is Python?"<br>

Python is an interpreted, object-oriented, high-level programming language with dynamic semantics. To read more about python: <a href="https://www.python.org/doc/essays/blurb/">What is Python?</a> <br>

"python command dont work / I dont have python installed, how do I download it?"<br>

In order to install python you can access Windows Store and search for "Python 3.14", once it is installed you are good to go, enter Step 3) again. <br>

"I dont use windows, how can I get python?" <br>

Install Python through this site: <a href="https://www.python.org/downloads/">Python Website</a> <br>
