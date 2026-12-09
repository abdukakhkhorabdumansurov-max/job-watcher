"""Readers for each job source. Each returns a list of job dicts with the same keys."""
import datetime as dt
import html
import json
import re
import urllib.parse
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (job-watcher personal script)"}
TIMEOUT = 25


def fetch(url, raw=False):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        body = r.read()
    return body.decode("utf-8", "replace") if raw else json.loads(body)


def strip_html(s):
    s = html.unescape(s or "")
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"[ \t\r\f\v]+", " ", s).strip()


def job(source, jid, company, title, location, url, text="", pay=None, posted=""):
    return {
        "key": f"{source}:{jid}",
        "source": source,
        "company": (company or "").strip(),
        "title": strip_html(title or ""),
        "location": (location or "").strip(),
        "url": url,
        "text": text or "",
        "pay": pay,
        "posted": posted or "",
    }


def _from_ts(v, ms=False):
    """Unix time (seconds, or milliseconds) to an ISO date string."""
    try:
        v = float(v) / (1000 if ms else 1)
        return dt.datetime.fromtimestamp(v, dt.timezone.utc).isoformat()
    except (TypeError, ValueError):
        return ""


def posted_dt(s):
    """Parse whatever date a source gives. Returns an aware datetime or None."""
    if not s:
        return None
    if isinstance(s, (int, float)):
        return dt.datetime.fromtimestamp(s / (1000 if s > 1e11 else 1), dt.timezone.utc)
    s = str(s).strip().replace("Z", "+00:00")
    for f in (lambda x: dt.datetime.fromisoformat(x), lambda x: dt.datetime.strptime(x[:10], "%Y-%m-%d")):
        try:
            d = f(s)
            return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
        except ValueError:
            pass
    return None


# ---------- Greenhouse ----------
def greenhouse_list(slug):
    d = fetch(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
    out = []
    for j in d.get("jobs", []):
        out.append(job("greenhouse", f"{slug}-{j['id']}", d.get("name") or slug, j.get("title"),
                       (j.get("location") or {}).get("name", ""), j.get("absolute_url"),
                       posted=j.get("first_published") or j.get("updated_at", "")))
        out[-1]["_detail"] = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{j['id']}"
        out[-1]["company"] = slug_to_name(slug)
    return out


def greenhouse_detail(j):
    d = fetch(j["_detail"])
    j["text"] = strip_html(d.get("content", ""))
    return j


# ---------- Lever ----------
def lever_list(slug):
    try:
        d = fetch(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    except Exception:
        d = fetch(f"https://api.eu.lever.co/v0/postings/{slug}?mode=json")
    out = []
    for j in d:
        cats = j.get("categories") or {}
        loc = cats.get("location") or ", ".join(cats.get("allLocations") or [])
        text = (j.get("descriptionPlain") or "") + "\n" + "\n".join(
            strip_html(x.get("content", "")) for x in j.get("lists") or []) + "\n" + (j.get("additionalPlain") or "")
        wt = j.get("workplaceType") or ""
        out.append(job("lever", j["id"], slug_to_name(slug), j.get("text"), f"{loc} {wt}".strip(),
                       j.get("hostedUrl"), text, pay=_lever_pay(j), posted=_from_ts(j.get("createdAt"), ms=True)))
    return out


def _lever_pay(j):
    sr = j.get("salaryRange")
    if sr and sr.get("min"):
        return {"min": sr.get("min"), "max": sr.get("max"), "currency": sr.get("currency")}
    return None


# ---------- Ashby ----------
def ashby_list(slug):
    d = fetch(f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true")
    out = []
    for j in d.get("jobs", []):
        if j.get("isListed") is False:
            continue
        locs = [j.get("location") or ""] + [x.get("location", "") for x in j.get("secondaryLocations") or []]
        loc = ", ".join(x for x in locs if x)
        if j.get("isRemote"):
            loc += " (Remote)"
        wt = j.get("workplaceType") or ""
        pay = None
        comp = j.get("compensation") or {}
        summary = comp.get("compensationTierSummary") or comp.get("scrapeableCompensationSalarySummary")
        text = (j.get("descriptionPlain") or strip_html(j.get("descriptionHtml", "")))
        if summary:
            text = f"Compensation: {summary}\n" + text
        out.append(job("ashby", j.get("id"), slug_to_name(slug), j.get("title"), f"{loc} {wt}".strip(),
                       j.get("jobUrl"), text, pay=pay, posted=j.get("publishedAt", "")))
        out[-1]["employment"] = j.get("employmentType") or ""
    return out


# ---------- SmartRecruiters ----------
def smartrecruiters_list(slug):
    out, offset = [], 0
    while offset < 1000:
        d = fetch(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100&offset={offset}")
        for j in d.get("content", []):
            loc = j.get("location") or {}
            l = ", ".join(x for x in [loc.get("city"), loc.get("country")] if x)
            if loc.get("remote"):
                l += " (Remote)"
            out.append(job("smartrecruiters", j["id"], slug_to_name(slug), j.get("name"), l,
                           f"https://jobs.smartrecruiters.com/{slug}/{j['id']}", posted=j.get("releasedDate", "")))
            out[-1]["_detail"] = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{j['id']}"
        offset += 100
        if offset >= d.get("totalFound", 0):
            break
    return out


def smartrecruiters_detail(j):
    d = fetch(j["_detail"])
    secs = (d.get("jobAd") or {}).get("sections") or {}
    j["text"] = "\n".join(strip_html((secs.get(k) or {}).get("text", "")) for k in secs)
    return j


# ---------- Into Design Systems board ----------
def intods_list():
    h = fetch("https://jobs.intodesignsystems.com", raw=True)
    slugs = sorted(set(re.findall(r'href="/jobs/([a-z0-9-]+)"', h)))
    out = []
    for s in slugs:
        out.append(job("intods", s, "", s.replace("-", " "), "", f"https://jobs.intodesignsystems.com/jobs/{s}"))
        out[-1]["_detail"] = out[-1]["url"]
    return out


def intods_detail(j):
    h = fetch(j["_detail"], raw=True)
    title = re.search(r"<h1[^>]*>(.*?)</h1>", h, re.S)
    og = re.search(r'<meta property="og:title" content="([^"]+)"', h)
    j["title"] = strip_html(title.group(1)) if title else (html.unescape(og.group(1)) if og else j["title"])
    body = re.search(r"<main[^>]*>(.*?)</main>", h, re.S)
    j["text"] = strip_html(body.group(1) if body else h)[:20000]
    m = re.search(r"\bat ([A-Z][\w&.\- ]{1,40})", j["title"])
    if m:
        j["company"] = m.group(1).strip()
    elif og and " at " in og.group(1):
        j["company"] = html.unescape(og.group(1)).split(" at ")[-1].split("|")[0].strip()
    dp = re.search(r'"datePosted"\s*:\s*"([^"]+)"', h)
    if dp:
        j["posted"] = dp.group(1)
    loc = re.search(r"(?:Location|Locations)\s*:?\s*([^\n]{2,120})", j["text"])
    if loc:
        j["location"] = loc.group(1).strip()
    return j


# ---------- Himalayas ----------
def himalayas_list(queries=("design system", "product designer")):
    out = []
    for q in queries:
        for page in range(3):
            d = fetch(f"https://himalayas.app/jobs/api/search?q={urllib.parse.quote(q)}&offset={page * 20}")
            for j in d.get("jobs", []):
                restr = j.get("locationRestrictions") or []
                loc = ", ".join(restr) if restr else "Remote, anywhere"
                pay = None
                if j.get("minSalary") and j.get("currency"):
                    pay = {"min": j["minSalary"], "max": j.get("maxSalary") or j["minSalary"], "currency": j["currency"]}
                out.append(job("himalayas", j.get("guid"), j.get("companyName"), j.get("title"), loc + " (Remote)",
                               j.get("applicationLink") or j.get("guid"), strip_html(j.get("description", "")), pay=pay,
                               posted=_from_ts(j.get("pubDate"))))
            if len(d.get("jobs", [])) < 20:
                break
    return out


# ---------- Remote OK ----------
def remoteok_list():
    d = fetch("https://remoteok.com/api")
    out = []
    for j in d[1:]:
        pay = None
        if j.get("salary_min"):
            pay = {"min": j["salary_min"], "max": j.get("salary_max") or j["salary_min"], "currency": "USD"}
        out.append(job("remoteok", j.get("id"), j.get("company"), j.get("position"),
                       (j.get("location") or "Anywhere") + " (Remote)", j.get("url"),
                       strip_html(j.get("description", "")), pay=pay, posted=j.get("date", "")))
    return out


# ---------- Telegram public channels ----------
def telegram_list(channel):
    h = fetch(f"https://t.me/s/{channel}", raw=True)
    out = []
    for chunk in h.split('data-post="')[1:]:
        post = chunk.split('"', 1)[0]
        m = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', chunk, re.S)
        if not m:
            continue
        text = strip_html(m.group(1))
        first = text.split("\n")[0][:140]
        t = re.search(r'<time datetime="([^"]+)"', chunk)
        out.append(job("telegram", post, f"Telegram @{channel}", first, "", f"https://t.me/{post}", text,
                       posted=t.group(1) if t else ""))
    return out


NAMES = {"realtimeboardglobal": "Miro", "Perk": "Perk", "DeliveryHero": "Delivery Hero", "n8n": "n8n",
         "posthog": "PostHog", "elevenlabs": "ElevenLabs", "gitlab": "GitLab", "codepath": "CodePath",
         "hellofresh": "HelloFresh", "tldraw": "tldraw"}


def slug_to_name(slug):
    return NAMES.get(slug, slug[:1].upper() + slug[1:])
