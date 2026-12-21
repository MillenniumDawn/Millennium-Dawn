---
title: Bug Bot
description: What the Millennium Dawn Bug Bot is, what it does, and how to use it to report bugs.
permalink: /bug-bot/
last_updated: 2026-12-21
---

The Millennium Dawn Bug Bot connects our Discord bug-report forum to the [GitHub issue tracker](https://github.com/MillenniumDawn/Millennium-Dawn/issues). When you post a report on Discord, the bot files it as a GitHub issue so the team can track and fix it, then keeps the two in sync.

## What it does

- **Turns forum posts into GitHub issues.** Your report becomes a tracked issue with the right labels and type.
- **Checks reports are complete.** Before filing, it asks for your game and mod version and your mod checksum. Incomplete reports are held until you add the missing details.
- **Triages with AI.** An AI model, run on OpenAI's API, on Ollama's cloud, or self-hosted, suggests a title, severity, and likely cause to help maintainers prioritize.
- **Syncs the conversation.** Your follow-up replies are mirrored to the GitHub issue, and status changes flow back to the thread.
- **Flags duplicates** so the same bug is not filed twice.

## How to report a bug

1. Post in the bug-report forum on [Discord](https://discord.gg/millenniumdawn).
2. Include your **game + mod version** (e.g. HOI4 1.16.4, Millennium Dawn 1.13) and your **mod checksum** (shown on the launcher / main menu).
3. Describe the bug and attach screenshots or save files if you have them.

The bot replies in your thread with a link to the GitHub issue once it is filed.

## Useful commands

- `/register`: link your GitHub username to your Discord account.
- `/forget`: erase the data linked to your account from the bot's live database.
- `/privacy`: a short summary of what is collected and how it is used.
- `/whoami`: show your linked GitHub username.

## Link Discord and GitHub

Team members link their accounts so the bot can match them to GitHub issue assignments. You don't need a link to report a bug.

1. Run `/register set` in the Millennium Dawn Discord server. Leave both options blank. Copy the code from the bot's private reply and keep that message open.
2. Choose **Open GitHub**. Check which account is signed in, enter your code only at `github.com/login/device`, and authorize the app. Never share a code or enter one someone sent you.
3. Return to the same reply in Discord. If both accounts are yours, choose **Link accounts for Millennium Dawn**. Otherwise choose **Cancel**.
4. Run `/register show` to check the result. If the code expired, run `/register set` again for a new one.

## Privacy

The bot reads your report text and republishes it to a public GitHub issue. Your Discord username is not published. For the full details on what is collected, how it is shared, how long it is kept, and how to have it deleted, see the **[Bug Bot Privacy Policy](/bug-bot-privacy/)**.

## Terms of Service

By using the bot or posting in a tracked channel you agree to the **[Bug Bot Terms of Service](/bug-bot-terms/)**. The terms cover acceptable use, what we promise, the limits of liability, and how to ask for content removal.
