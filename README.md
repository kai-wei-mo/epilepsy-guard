# epilepsy-guard

A Discord bot that protects photosensitive and epileptic members by checking every GIF posted in your server for rapid flickers, flashes and blinks. GIFs that flash too fast are removed before anyone has to see them; safe GIFs are reposted with a ✅.

🎈 This document does NOT contain any GIFs that could harm photosensitive or epileptic readers. The testing server and the attached YouTube videos are safe as well.

[![Bot Demo 1](thumbnail1.PNG)](https://www.youtube.com/watch?v=hEhpqDm9n-M "Epilepsy Guard Demo: Good GIF")
[![Bot Demo 2](thumbnail2.PNG)](https://www.youtube.com/watch?v=6SWhBpLhles "Epilepsy Guard Demo: Malicious GIF")

> **Please note:** the check is loosely based on the WCAG "three flashes" guideline. It is a safety net, not a certified photosensitivity test, and it can miss things.

## Contents

- [What it does](#what-it-does)
- [Where GIFs are checked from](#where-gifs-are-checked-from)
- [Commands](#commands)
- [Replying to a GIF post](#replying-to-a-gif-post)
- [PluralKit support](#pluralkit-support)
- [How the flash check works](#how-the-flash-check-works)
- [Setting up your own copy](#setting-up-your-own-copy)
- [Files the bot creates](#files-the-bot-creates)
- [Troubleshooting](#troubleshooting)
- [Server invitation](#server-invitation)

## What it does

When someone posts a message with a GIF (an upload or a link), the bot:

1. Downloads the GIF and checks it for flashing.
2. Deletes the original message.
3. Posts a reply in its place, showing who posted it and any text they wrote:

| Result | What members see |
|---|---|
| ✅ **GIF checked** | The GIF is reposted and safe to view. |
| ⛔ **Flashing GIF removed** | The GIF flashed too fast. It is not shown, and the poster is asked to choose another. |
| ⚠️ **GIF removed** | The GIF couldn't be downloaded or checked, so it was removed to be safe. |

Other links in the message are wrapped in `<>` so Discord doesn't preview them, because they haven't been checked.

Members with a **bypass rank** (see [`/guardbypass`](#guardbypass--ranks-that-skip-the-check)) are left alone: their messages aren't checked, deleted or reposted, but every GIF they post is written to the log so moderators can review it.

## Where GIFs are checked from

- GIF files uploaded to Discord.
- Links to these sites: **Tenor**, **GIPHY**, **Klipy**, **Imgur** (`.gif` and `.gifv`), **gifer**, and Discord's own `cdn.discordapp.com` / `media.discordapp.net`.

To keep the bot's computer safe, it only ever downloads from these sites, only over `https`, and never files over 25 MB. Links to other sites are left alone (and not previewed in the repost).

## Commands

Type `/` in Discord to see the commands. Answers come as coloured boxes: green for good news, red for problems, yellow for warnings, blue for information.

### `/guard`: for everyone

Only the person who uses these sees the answer.

| Command | What it does |
|---|---|
| `/guard help` | What the bot does, what its messages mean, and how to reply to GIF posts. |
| `/guard limits` | This server's flash limits in plain words, next to the WCAG guideline. |
| `/guard check gif:<file>` or `/guard check link:<link>` | Tests a GIF before you post it: ✅ safe, ⛔ would be removed, or ⚠️ couldn't be checked. Once every 10 seconds per person. Klipy links can't be tested this way. |
| `/guard replies on` / `off` | Turns notifications about replies to your GIF posts on or off, in every server. With them off, people can still reply, but you aren't pinged or messaged. |

### Moderator commands

`/guardset` and `/guardbypass` only appear in the `/` menu for members with the **Manage Server** permission. Server owners can change who sees them in **Server Settings → Integrations → Epilepsy Guard**. They also work as older dot commands (`.guardset` …), and changing anything always needs Manage Server. Settings are kept per server, and changes are announced publicly in the channel with who made them.

### `/guardset`: flash limits

| Slash command | Dot command | What it does |
|---|---|---|
| `/guardset view` | `.guardset` | Shows this server's flash limits. |
| `/guardset changes <3–10>` | `.guardset changes <3–10>` | How many brightness changes per second are allowed. |
| `/guardset cells <8–16>` | `.guardset cells <8–16>` | How many of the 64 grid cells must flash before a GIF is removed. |

**What the numbers mean**

- **changes**: a flash is a rise *and* a fall in brightness, so 6 changes = 3 flashes a second, the WCAG limit. **Lower is stricter.** Default **6**, allowed 3 to 10.
- **cells**: the bot splits each GIF into an 8×8 grid (64 cells). A GIF is removed when at least this many cells flash too fast. 16 cells is a quarter of the picture, the WCAG size. **Lower is stricter.** Default **16**, allowed 8 to 16.

Examples:

```
/guardset changes 4      → stricter: only 2 flashes a second allowed
/guardset cells 8        → stricter: flashing in an eighth of the picture is enough
.guardset changes 6      → back to the WCAG default
```

### `/guardbypass`: ranks that skip the check

| Slash command | Dot command | What it does |
|---|---|---|
| `/guardbypass list` | `.guardbypass` or `.guardbypass list` | Shows the ranks that skip the flash check. |
| `/guardbypass add <rank>` | `.guardbypass add <rank>` | Members with this rank are no longer checked. |
| `/guardbypass remove <rank>` | `.guardbypass remove <rank>` | Members with this rank are checked again. |

With dot commands, name the rank by mentioning it (`@Moderator`), by its exact name, or by its ID. Give bypass ranks sparingly: GIFs from those members reach everyone unchecked.

Every change to the limits and the bypass list is written to `settings_log.txt` with who made it and when.

## Replying to a GIF post

Because the bot deletes the original message, Discord's normal reply would only reach the bot. So every repost has a **↩️ Reply** button:

1. Click **Reply** under the repost.
2. A form opens with two boxes:
   - **Name to reply as**: filled in with your server name. PluralKit users get their fronting member's name instead (if their front is public), or an empty box. Never their account name.
   - **Your reply**: up to 1,500 characters.
3. The bot posts your reply under the GIF post and lets the poster know:
   - Normal posters are **@mentioned**.
   - PluralKit posters get a **private message** (DM) instead, so their account isn't shown. If their DMs are closed, you're told.

You can also use **Discord's own Reply** on the repost. The bot notices and notifies the poster in the same way.

The Reply button follows the same rules as typing in the channel:

- **Muted members** (timed out, or a rank that can't send messages there) can't use it.
- **Slowmode** applies: you can't reply through the button faster than the channel's slowmode allows. Staff with Manage Messages or Manage Channel skip it, as in Discord.

The bot can't see who has blocked whom on Discord, so a reply can still reach someone who has blocked the replier.

## PluralKit support

[PluralKit](https://pluralkit.me) lets one Discord account post as several members: it deletes the account's message and reposts it under the member's name. Epilepsy Guard is built so it **never shows the account behind a PluralKit member**.

- **Proxied GIFs are checked under the member's name.** When someone with a PluralKit system posts, the bot waits for PluralKit to repost the message and checks that copy instead, so the reply shows the member's name and avatar.
- **The bot learns who uses PluralKit.** Every time PluralKit reposts any message, the bot asks PluralKit's API which account sent it and adds that account to a saved list (`pluralkit_users.json`). Accounts on the list get extra protection, even when PluralKit's API is slow or down:
  - The bot waits up to **10 seconds** for PluralKit to repost (5 seconds for other accounts), checking every second.
  - If it ever has to handle their original message itself, the repost shows **no name or avatar at all**.
  - Their replies show the member name, or "Someone", never the account name.
- **Bypass ranks still work.** For a proxied message, the bot asks PluralKit which account sent it and checks that account's ranks.
- **Replies:** PluralKit posters are notified by DM, not @mentioned. To reply *as* a member, either use the Reply button and put the member's name in the name box, or use Discord's own Reply with your proxy tags.

A few things to know:

- Someone is only on the learned list after PluralKit has reposted at least one of their messages while the bot was running.
- If PluralKit's API is down when a proxied GIF arrives, the GIF is still checked, but bypass ranks can't be applied and the repost has no Reply button.
- The Reply button stores the poster's account ID inside the message. Discord doesn't show it, but developer tools can read it. That's no more than PluralKit's own ❓ reaction reveals.

## How the flash check works

Each GIF goes through two checks; failing either one removes it.

1. **Flash check** ([flash.py](flash.py)): the picture is split into an 8×8 grid. For each cell, the bot follows its brightness (WCAG relative luminance) frame by frame, using each frame's real display time. A swing of at least 10% counts as a change, unless both sides are very bright (as in WCAG). Short GIFs are played on a loop for at least 2 seconds, as they would be on screen. If enough cells (`cells`) change more often than allowed in any one second (`changes`), the GIF fails.
2. **Whole-picture check** ([main.py](main.py), [extract.py](extract.py)): compares each frame with the one before. The GIF fails if three frames in a row add up to too much change, or, for GIFs of only two or three frames, if any one jump is too big.

The fixed values are in [config.py](config.py):

| Setting | Default | Meaning |
|---|---|---|
| `brightness_change` | `0.1` | Brightness swing that counts as a change (10%). |
| `changes_per_second` | `6` | Default for `/guardset changes`. |
| `flashing_cells` | `16` | Default for `/guardset cells`. |
| `bounds` | `3–10`, `8–16` | What servers may set the two values above to. |
| `limit` | `35` | Whole-picture check: biggest allowed change between two frames. |
| `cumulative` | `90` | Whole-picture check: biggest allowed change over three frames. |

## Setting up your own copy

### 1. Create the bot on Discord

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications) and create an application, then open **Bot**.
2. Under **Privileged Gateway Intents**, turn on **Message Content Intent**. Without it, the bot can't see links or uploads.
3. Copy the bot's **token**. Keep it secret: anyone with it can control your bot.
4. Under **OAuth2 → URL Generator**, tick the scopes `bot` and `applications.commands`, and these permissions:
   - View Channels
   - Send Messages and Send Messages in Threads
   - Embed Links
   - Read Message History
   - **Manage Messages** (needed to remove GIFs)
5. Open the generated link to invite the bot to your server.

### 2. Install

You need **Python 3.9 or newer**.

```bash
git clone https://github.com/devinkwmo/epilepsy-guard.git
cd epilepsy-guard
python -m venv .venv
```

Activate the virtual environment:

```bash
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# macOS / Linux
source .venv/bin/activate
```

Install the dependencies ([requirements.txt](requirements.txt): discord.py 2.4+, Pillow 10+, requests):

```bash
python -m pip install -r requirements.txt
```

Create a file called `secret.py` next to `epilepsy_guard.py` containing your token:

```python
CLIENT_SECRET = 'your-bot-token-here'
```

`secret.py` is in `.gitignore`, so it won't be committed. Never share or commit it.

### 3. Run

```bash
python epilepsy_guard.py
```

You should see `Logged in as …` and then `Epilepsy Guard is online.` Slash commands are registered in each server when the bot starts, so they show up straight away.

**On Windows**, double-click [start_bot.bat](start_bot.bat). It runs the bot from the `.venv` folder and restarts it 30 seconds after any crash. Close the window to stop it.

**Run only one copy at a time.** Two copies would both check every GIF, and an older copy can remove GIFs the newer one would allow.

## Files the bot creates

These are created next to the code, hold your server's data, and are in `.gitignore`:

| File | What's in it |
|---|---|
| `server_settings.json` | Each server's flash limits and bypass ranks. |
| `settings_log.txt` | Every settings change (who, when, old → new value), and every GIF posted by a bypass rank. |
| `pluralkit_users.json` | Account IDs seen posting through PluralKit (see [PluralKit support](#pluralkit-support)). |
| `user_settings.json` | Members' own choices, such as reply notifications turned off with `/guard replies`. |

## Troubleshooting

| Problem | Likely cause and fix |
|---|---|
| The bot ignores GIFs | **Message Content Intent** is off in the Developer Portal, or the bot can't see the channel. |
| GIFs are checked but never removed | The bot is missing **Manage Messages** in that channel. |
| Slash commands don't appear | The bot was invited without the `applications.commands` scope. Re-invite it with the link from step 1. |
| A safe GIF was removed with "couldn't be checked" | The download failed (a network hiccup or an expired Discord link). The console shows a `Could not check …` line with the reason. Also check that only one copy of the bot is running. |
| Klipy links are always removed | Klipy blocks automated downloads, so the bot uses Discord's own preview of the link. If Discord gives no animated preview within a few seconds, the GIF can't be checked. |
| `404 Not Found (error code: 10062): Unknown interaction` | Discord requires a button to respond within 3 seconds. The bot allows PluralKit 1.5 seconds; if you still see this, the bot's connection to Discord is very slow. |
| PluralKit messages show the account name | PluralKit took longer than the wait (5 or 10 seconds). It's usually a slow moment for PluralKit; accounts on the learned list are much safer. |
