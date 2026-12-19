"""Checks job sources, keeps new matching roles, sends them to Telegram and saves them.

Run:  python3 watcher.py            (normal run)
      python3 watcher.py --dry-run  (prints, sends nothing, saves nothing)
"""
import concurrent.futures as cf
import csv
import datetime as dt
import json
import os
import sys
import time

import yaml

import notify
import scoring
import sources

HERE = os.path.dirname(os.path.abspath(__file__))
DRY = "--dry-run" in sys.argv
# Workday (big banks) blocks GitHub's servers, so GitHub skips it and the Job Panel on the Mac
# runs "--only-workday" with its own state folder (outside git).
ONLY_WORKDAY = "--only-workday" in sys.argv
SKIP_WORKDAY = os.environ.get("GITHUB_ACTIONS") == "true" or "--skip-workday" in sys.argv
STATE = (sys.argv[sys.argv.index("--state-dir") + 1] if "--state-dir" in sys.argv
         else os.path.join(HERE, "state"))
SEEN = os.path.join(STATE, "seen.json")
HEALTH = os.path.join(STATE, "health.json")
FOUND = os.path.join(STATE, "found_jobs.csv")
DAILY = os.path.join(STATE, "daily.json")
TZ = dt.timezone(dt.timedelta(hours=5))  # Tashkent
FIELDS = ["found_at", "key", "source", "company", "title", "location", "url", "score", "why", "gaps", "pay", "posted"]


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def load_env():
    p = os.path.join(HERE, ".env")
    if os.path.exists(p):
        for line in open(p):
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def tasks(cfg):
    if ONLY_WORKDAY:
        return workday_tasks(cfg)
    t = [] if SKIP_WORKDAY else workday_tasks(cfg)
    for s in cfg.get("greenhouse", []):
        t.append((f"greenhouse/{s}", lambda s=s: sources.greenhouse_list(s)))
    for s in cfg.get("lever", []):
        t.append((f"lever/{s}", lambda s=s: sources.lever_list(s)))
    for s in cfg.get("ashby", []):
        t.append((f"ashby/{s}", lambda s=s: sources.ashby_list(s)))
    for s in cfg.get("smartrecruiters", []):
        t.append((f"smartrecruiters/{s}", lambda s=s: sources.smartrecruiters_list(s)))
    for s in cfg.get("telegram_channels", []):
        t.append((f"telegram/{s}", lambda s=s: sources.telegram_list(s)))
    for w in cfg.get("personio", []):
        slug, _, name = w.partition("=")
        t.append((f"personio/{slug.strip()}", lambda s=slug.strip(), n=name.strip(): sources.personio_list(s, n)))
    t += robotics_tasks(cfg)
    b = cfg.get("boards", {})
    if b.get("booking"):
        t.append(("booking", sources.booking_list))
    if b.get("ibm"):
        t.append(("ibm", sources.ibm_list))
    if b.get("intodesignsystems"):
        t.append(("intodesignsystems", sources.intods_list))
    if b.get("himalayas"):
        t.append(("himalayas", sources.himalayas_list))
    if b.get("remoteok"):
        t.append(("remoteok", sources.remoteok_list))
    return t


def workday_tasks(cfg):
    t = []
    for w in cfg.get("workday", []):
        entry, _, name = str(w).partition("=")
        t.append((f"workday/{entry.strip()}", lambda e=entry.strip(), n=name.strip(): sources.workday_list(e, n)))
    for w in (cfg.get("robotics") or {}).get("workday", []):
        entry, _, name = str(w).partition("=")
        fn = lambda e=entry.strip(), n=name.strip(): sources.workday_list(e, n)
        t.append((f"robotics/workday/{entry.strip()}", lambda fn=fn: tag_segment(fn(), "Robotics")))
    return t


def tag_segment(jobs, segment):
    for j in jobs:
        j["segment"] = segment
    return jobs


def name_jobs(jobs, name):
    if name:
        for j in jobs:
            j["company"] = name
    return jobs


def robotics_tasks(cfg):
    """Robotics companies (added 2026-12-19). Their jobs carry segment=Robotics and use their own title rule."""
    r = cfg.get("robotics") or {}
    readers = {
        "greenhouse": lambda s, n: sources.greenhouse_list(s),
        "lever": lambda s, n: sources.lever_list(s),
        "ashby": lambda s, n: sources.ashby_list(s),
        "workable": sources.workable_list,
        "teamtailor": sources.teamtailor_list,
        "personio": sources.personio_list,
        "successfactors": lambda s, n: sources.successfactors_list(s, n, only=[b.strip() for b in n.split("|")]),
    }
    t = []
    for kind, read in readers.items():
        for w in r.get(kind, []):
            slug, _, name = str(w).partition("=")
            slug, name = slug.strip(), name.strip()
            fn = lambda read=read, s=slug, n=name, k=kind: name_jobs(read(s, n), n if k != "successfactors" else "")
            t.append((f"robotics/{kind}/{slug}", lambda fn=fn: tag_segment(fn(), "Robotics")))
    return t


def needs_detail(j, cfg):
    """Fetch the full posting only for titles that could match, to keep runs fast."""
    if j["source"] == "intods":
        return True
    if j.get("segment") == "Robotics":
        return scoring.robotics_title_match(j["title"], cfg) is not None
    return scoring.title_match(j["title"], cfg) is not None


def detail(j):
    if j["source"] == "greenhouse":
        return sources.greenhouse_detail(j)
    if j["source"] == "smartrecruiters":
        return sources.smartrecruiters_detail(j)
    if j["source"] == "intods":
        return sources.intods_detail(j)
    if j["source"] == "workday":
        return sources.workday_detail(j)
    return j


def main():
    load_env()
    cfg = yaml.safe_load(open(os.path.join(HERE, "config.yaml")))
    os.makedirs(STATE, exist_ok=True)
    seen = load(SEEN, {})
    health = load(HEALTH, {})
    first_run = not seen
    known_sources = set(health)  # every source that has run before
    now = dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M")

    jobs, errors = [], []
    with cf.ThreadPoolExecutor(12) as ex:
        futs = {ex.submit(fn): name for name, fn in tasks(cfg)}
        for f in cf.as_completed(futs):
            name = futs[f]
            try:
                got = f.result()
                for j in got:
                    j["_src"] = name
                jobs += got
                health[name] = 0
                print(f"{name}: {len(got)} jobs")
            except Exception as e:
                if getattr(e, "code", None) == 429:
                    # "Too many requests" is a busy board, not a broken one. Skip it this run, no failure counted.
                    print(f"{name}: rate limited, skipped this run")
                    continue
                errors.append(name)
                health[name] = health.get(name, 0) + 1
                print(f"{name}: ERROR {str(e)[:120]}")

    uniq = {}
    for j in jobs:  # the same posting can come back twice from one board
        if j.get("segment") and j["key"] in uniq:
            uniq[j["key"]]["segment"] = j["segment"]
        uniq.setdefault(j["key"], j)
    jobs = list(uniq.values())
    new = [j for j in jobs if j["key"] not in seen]
    todo = [j for j in new if needs_detail(j, cfg)]
    print(f"\n{len(jobs)} jobs in total, {len(new)} new, {len(todo)} need a closer look")

    def safe_detail(j):
        try:
            return detail(j)
        except Exception as e:
            j["_err"] = str(e)[:80]
            return j

    with cf.ThreadPoolExecutor(12) as ex:
        todo = list(ex.map(safe_detail, todo))

    matches, dropped = [], {}
    for j in new:
        if j.get("_err"):
            continue  # try again next run
        res = scoring.score(j, cfg)
        seen[j["key"]] = now[:10]
        if res[0] is None:
            dropped[res[1].split(" (")[0]] = dropped.get(res[1].split(" (")[0], 0) + 1
            continue
        sc, why, gaps, det = res
        skills = [k for k, ws in scoring.SKILLS.items() if scoring.has(" " + j["text"].lower() + " ", ws)]
        matches.append((sc, j, why, gaps, det, skills))

    matches.sort(key=lambda m: -m[0])
    best, kept = {}, []
    for m in matches:  # the same role found on two boards: keep the higher score only
        sig = (m[1]["company"].lower()[:6], " ".join(m[1]["title"].lower().split())[:60])
        loc = m[1]["location"].lower()
        locs = best.setdefault(sig, [])
        if any(not l or not loc or l == loc for l in locs):
            continue
        locs.append(loc)
        kept.append(m)
    matches = kept
    print(f"{len(matches)} matches. Dropped: {dropped}\n")

    to_send = [m for m in matches if m[0] >= cfg["alert_min_score"]]
    # A role only gets a full alert when it is really new. Roles that were already open when a
    # company was added, or that a job site relayed weeks late, go into one short list instead.
    old_days = cfg.get("old_days", 14)
    quiet = []
    if not first_run or ONLY_WORKDAY:
        fresh = []
        for m in to_send:
            j = m[1]
            age = age_days(j)
            newly_watched = j.get("_src") not in known_sources
            if (newly_watched and (age is None or age > 3)) or (age is not None and age > old_days):
                quiet.append(m)
            else:
                fresh.append(m)
        to_send = fresh
    if first_run and not ONLY_WORKDAY:
        to_send = to_send[: cfg.get("first_run_digest", 15)]
        intro = (f"👋 Job watcher is on. It found {len(matches)} matching roles open right now. "
                 f"Here are the best {len(to_send)}. From now on you only get new ones.")
        if not DRY:
            notify.send(intro)
        else:
            print(intro)

    rows = []
    for sc, j, why, gaps, det, skills in matches:
        pay = det.get("pay")
        rows.append({"found_at": now, "key": j["key"], "source": j["source"], "company": j["company"],
                     "title": j["title"], "location": j["location"][:120], "url": j["url"], "score": sc,
                     "why": " · ".join(why), "gaps": " · ".join(gaps),
                     "pay": f"{int(pay['min'])}-{int(pay['max'])} {pay['currency']}" if pay else "",
                     "posted": posted_str(j)})
    sent = 0
    for m in to_send:
        sc, j, why, gaps, det, skills = m
        text = notify.message(j, sc, why, gaps, det, cfg, skills)
        if DRY:
            print(text + "\n" + "-" * 40)
        else:
            try:
                if notify.send(text):
                    sent += 1
                time.sleep(1.1)
            except Exception as e:
                print("Telegram error", e)

    if quiet:
        text = notify.quiet_digest(quiet, known_sources)
        if DRY:
            print(text + "\n" + "-" * 40)
        else:
            try:
                notify.send(text)
            except Exception as e:
                print("Telegram error", e)

    # At most one combined warning a day, listing every source that has failed 3+ runs in a row.
    broken = sorted(n for n, c in health.items() if isinstance(c, int) and c >= 3)
    alerts_file = os.path.join(STATE, "alerts.json")
    today = dt.datetime.now(TZ).date().isoformat()
    if broken and not DRY and load(alerts_file, {}).get("last") != today:
        notify.send("⚠️ Job watcher: these sources failed 3 runs in a row: " + ", ".join(broken) +
                    ". They may have changed. Ask Claude to look at them.")
        json.dump({"last": today, "sources": broken}, open(alerts_file, "w"), indent=1)

    if not ONLY_WORKDAY:
        daily_summary(cfg, len(new), len(matches), sent, errors)

    if DRY:
        print("Dry run: nothing saved.")
        return
    cutoff = (dt.date.today() - dt.timedelta(days=150)).isoformat()
    seen = {k: v for k, v in seen.items() if v >= cutoff}
    json.dump(seen, open(SEEN, "w"), indent=0, sort_keys=True)
    json.dump(health, open(HEALTH, "w"), indent=1, sort_keys=True)
    upgrade_csv()
    exists = os.path.exists(FOUND)
    with open(FOUND, "a", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        if not exists:
            w.writeheader()
        w.writerows(rows)


def age_days(j):
    d = sources.posted_dt(j.get("posted"))
    if not d:
        return None
    return (dt.datetime.now(dt.timezone.utc) - d).total_seconds() / 86400


def posted_str(j):
    d = sources.posted_dt(j.get("posted"))
    return d.astimezone(TZ).strftime("%Y-%m-%d %H:%M") if d else ""


def upgrade_csv():
    """Older files have no 'posted' column. Add it once so every row lines up."""
    if not os.path.exists(FOUND):
        return
    with open(FOUND, newline="") as f:
        r = csv.DictReader(f)
        if "posted" in (r.fieldnames or []):
            return
        old = list(r)
    with open(FOUND, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        for row in old:
            row["posted"] = ""
            w.writerow(row)


def daily_summary(cfg, new_count, match_count, sent, errors):
    """Counts today's runs and, once a day after the summary hour, sends a short check-in,
    so a quiet day is clearly quiet and not broken."""
    local = dt.datetime.now(TZ)
    day = local.date().isoformat()
    daily = load(DAILY, {})
    d = daily.setdefault(day, {"runs": 0, "new": 0, "matched": 0, "sent": 0, "failed": [], "summary": False})
    d["runs"] += 1
    d["new"] += new_count
    d["matched"] += match_count
    d["sent"] += sent
    d["failed"] = sorted(set(d["failed"]) | set(errors))
    if local.hour >= cfg.get("daily_summary_hour", 21) and not d["summary"]:
        lines = [f"🟢 Daily check-in · {local:%a} {local.day} {local:%b}",
                 f"Checked {'once' if d['runs'] == 1 else str(d['runs']) + ' times'} today. {d['new']} new postings, {d['matched']} matched your roles."]
        if d["matched"]:
            lines.append("They were sent to you above. Open Job Panel to apply.")
        else:
            lines.append("Nothing to apply to today. Design systems roles are rare, so quiet days are normal.")
        if d["failed"]:
            lines.append("⚠️ Sources that failed at least once: " + ", ".join(d["failed"]))
        text = "\n".join(lines)
        if DRY:
            print(text)
        else:
            try:
                d["summary"] = bool(notify.send(text))
            except Exception as e:
                print("Telegram error", e)
    if DRY:
        return
    cutoff = (local.date() - dt.timedelta(days=30)).isoformat()
    json.dump({k: v for k, v in daily.items() if k >= cutoff}, open(DAILY, "w"), indent=1, sort_keys=True)


if __name__ == "__main__":
    main()
