# Job watcher

Checks about 45 job sources every 30 minutes. New design systems roles that fit your rules go to your Telegram with a fit score. Roles that score 75 or more come with a ready-to-apply pack: which CV to send, the salary number, a LinkedIn search for the hiring manager and a cover note draft.

It runs on GitHub, so it works even when your Mac is off.

## What it checks

- Company job boards on Greenhouse, Lever, Ashby and SmartRecruiters (the list is in `config.yaml`)
- Into Design Systems jobs, Himalayas and Remote OK
- Telegram channels fordesigner, remocate and uxwork

## What it drops

- Manager, head, director, intern, student, junior and engineer titles
- Banks, payments, BNPL, insurance, trading, crypto, gambling and dating
- US roles with no visa wording, and countries outside your list
- Product designer roles that never mention design systems (except at design tools companies)

## The fit score (0 to 100)

It starts at 40, then adds or takes away points:

- Design systems title: +20. Product designer title with design system work: +8
- Each skill you have that the post asks for (tokens, variables, governance, accessibility, multi-brand, docs, Figma, adoption): +3, up to +15
- AI, agents or MCP work: +8
- A target country: +5. With visa or relocation wording: +12 more
- Remote that allows you: +12
- Pay at or above your target: +5
- Lead or Principal title: -5. Front-end coding expected: -8. Local language needed: -10. Fixed term or contract: -10. Pay below your floor: -12. Asks for 10+ years: -5. Location unclear: -10

It is a fit score, not your chance of being hired. Nobody can honestly predict that.

## Setup (about 15 minutes)

### 1. Make your Telegram bot

1. In Telegram, open **@BotFather** and send `/newbot`.
2. Pick a name and a username ending in `bot`.
3. BotFather sends you a token. Keep it private.
4. Open your new bot and send it any message, for example "hi".

### 2. Save the token on your Mac

1. In this folder, create a file named `.env` with one line:
   `TELEGRAM_BOT_TOKEN=paste-your-token-here`
2. In Terminal, run:

```bash
cd "/Users/abdul/Downloads/Claude Foundation/job-search/job-watcher" && python3 get_chat_id.py
```

3. Add the number it prints as a second line in `.env`:
   `TELEGRAM_CHAT_ID=123456789`
4. Test it:

```bash
python3 send_test.py
```

A test message should arrive in Telegram. The `.env` file never goes to GitHub.

### 3. Put it on GitHub

Claude can create the private repo `job-watcher` and push this folder for you once you say OK. Then:

1. Open the repo on github.com, go to **Settings**, then **Secrets and variables**, then **Actions**.
2. Click **New repository secret** and add `TELEGRAM_BOT_TOKEN` with your token.
3. Add a second secret, `TELEGRAM_CHAT_ID`, with your chat number.
4. Go to the **Actions** tab, open **Job watcher**, and click **Run workflow**.

The first run sends a short intro and the best 15 roles open right now. After that you only get new ones.

## Add the found roles to tracker.xlsx

Run this any time, for example each morning:

```bash
cd "/Users/abdul/Downloads/Claude Foundation/job-search/job-watcher" && python3 sync_tracker.py
```

It adds new roles to the Applications sheet as "To apply" with the score in Notes. Roles already there are skipped. Close the tracker in Excel first. You can also just ask Claude to "sync the job tracker".

It can't run on its own in the background, because macOS blocks background jobs from reading the Downloads folder.

## Change things

All settings live in `config.yaml`. After a change, commit and push it, or ask Claude to.

- **Add a company.** Open its careers page and look at the job links:
  - `job-boards.greenhouse.io/NAME` or `boards.greenhouse.io/NAME`: add NAME under `greenhouse`
  - `jobs.lever.co/NAME`: add it under `lever`
  - `jobs.ashbyhq.com/NAME`: add it under `ashby`
  - `jobs.smartrecruiters.com/NAME`: add it under `smartrecruiters`
  - Anything else (Google, Apple, Booking and so on): ask Claude to write a reader for it
- **Add a Telegram channel.** Add its name under `telegram_channels`. It must be public.
- **Fewer or more alerts.** Change `alert_min_score` (now 50).
- **Pack threshold.** Change `pack_min_score` (now 75).
- **A "why this company" line for cover notes.** Add it under `company_notes`.
- **Exclude a company.** Add it under `exclude_companies`.

## Run every 10 minutes instead of 30

A private repo gets 2,000 free GitHub minutes a month. Every 30 minutes uses about 1,450, so 10 minutes doesn't fit. To run every 10 minutes:

1. Make the repo public (Settings, then General, then Change visibility). Public repos have no minute limit. Your Telegram token stays hidden in Secrets, but anyone could see your company list and filters.
2. In `.github/workflows/watch.yml`, change `*/30 * * * *` to `*/10 * * * *`.

GitHub often starts scheduled runs 5 to 20 minutes late, so the real gain is smaller than it looks.

## LinkedIn and Glassdoor

The watcher can't read LinkedIn or Glassdoor. Both forbid automated reading. Use their own alerts instead:

1. On LinkedIn, search "design system designer", set the location, and turn on **Set alert**.
2. In the LinkedIn app, go to Settings, then Notifications, then Job alerts, and choose **Push**, not email.
3. Do the same for "design systems" with the Remote filter.

Glassdoor roles mostly come from the same company job boards the watcher already reads.

## Applying

The watcher never applies for you. Open the posting, use the pack, edit the cover note so it sounds like you, and apply yourself. Some companies (Anthropic, Canonical) ask for no AI help in applications. For those the pack gives an outline instead of a draft.

## If something goes wrong

- **No messages at all.** Check the Actions tab. A red run shows the error. Check that both secrets are set with no extra spaces.
- **"Sources failed 3 runs in a row".** A company moved its job board or the site changed. Ask Claude to fix that source.
- **Too many weak alerts.** Raise `alert_min_score` to 60.
- **A good role was dropped.** Ask Claude to run `python3 watcher.py --dry-run` and check why.
- **Runs stopped.** GitHub pauses scheduled runs after 60 days with no repo activity. Open Actions and enable the workflow again. The watcher commits every run, so this rarely happens.

## Files

- `watcher.py`: the main script
- `sources.py`: one reader per job source
- `scoring.py`: the filters and the fit score
- `notify.py`: the Telegram message, the pack and the cover note
- `config.yaml`: your settings
- `sync_tracker.py`: adds found roles to tracker.xlsx
- `get_chat_id.py`, `send_test.py`: setup helpers
- `state/`: what was already seen (`seen.json`) and every match (`found_jobs.csv`)
