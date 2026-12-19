"""Readers for each job source. Each returns a list of job dicts with the same keys."""
import datetime as dt
import html
import json
import re
import threading
import urllib.error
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


# ---------- Workday (most big banks) ----------
WD_SEARCHES = ("designer", "design system")


WD_GAP = 4  # seconds between Workday calls. Workday rate-limits per internet address across every company
_WD_LOCK = threading.Lock()  # Workday blocks bursts, so all Workday calls go one at a time


def _wd_post(url, body):
    req = urllib.request.Request(url, json.dumps(body).encode(),
                                 {**UA, "Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read())


def _wd_posted(text):
    """Workday says 'Posted Today', 'Posted Yesterday', 'Posted 3 Days Ago', 'Posted 30+ Days Ago'."""
    t = (text or "").lower()
    now = dt.datetime.now(dt.timezone.utc)
    if "today" in t:
        return now.isoformat()
    if "yesterday" in t:
        return (now - dt.timedelta(days=1)).isoformat()
    m = re.search(r"(\d+)\+?\s*days", t)
    return (now - dt.timedelta(days=int(m.group(1)))).isoformat() if m else ""


def workday_list(entry, company=""):
    """entry looks like 'barclays.wd3/External_Career_Site_Barclays'. Searches the board for design roles only,
    one request at a time, because Workday blocks fast bursts."""
    import time
    host, site = entry.split("/", 1)
    tenant = host.split(".")[0]
    base = f"https://{host}.myworkdayjobs.com"
    out, seen = [], set()
    for q in WD_SEARCHES:
        d = None
        for attempt in range(4):
            try:
                with _WD_LOCK:
                    try:
                        d = _wd_post(f"{base}/wday/cxs/{tenant}/{site}/jobs",
                                     {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": q})
                    finally:
                        time.sleep(WD_GAP)  # one shared limit for all Workday boards, so space every call
                break
            except urllib.error.HTTPError as e:
                if e.code != 429 or attempt == 3:
                    raise
                wait = e.headers.get("Retry-After") if e.headers else None
                time.sleep(int(wait) if wait and wait.isdigit() else 20 * (attempt + 1))
        for j in d.get("jobPostings", []):
            path = j.get("externalPath")
            if not path or path in seen:
                continue
            seen.add(path)
            out.append(job("workday", f"{tenant}-{path.rsplit('_', 1)[-1]}", company or slug_to_name(tenant), j.get("title"),
                           j.get("locationsText", ""), f"{base}/en-US/{site}{path}", posted=_wd_posted(j.get("postedOn"))))
            out[-1]["_detail"] = f"{base}/wday/cxs/{tenant}/{site}{path}"
    return out


def workday_detail(j):
    """One Workday page at a time, with a short pause and retries, because Workday blocks bursts."""
    import time
    with _WD_LOCK:
        for attempt in range(4):
            try:
                d = fetch(j["_detail"]).get("jobPostingInfo", {})
                break
            except urllib.error.HTTPError as e:
                if e.code != 429 or attempt == 3:
                    raise
                time.sleep(20 * (attempt + 1))
        time.sleep(WD_GAP)
    j["text"] = strip_html(d.get("jobDescription", ""))
    if d.get("startDate"):
        j["posted"] = d["startDate"]
    extra = d.get("additionalLocations") or []
    if d.get("location"):
        j["location"] = ", ".join([d["location"]] + list(extra))
    country = (d.get("country") or {}).get("descriptor")
    if country and country.lower() not in j["location"].lower():
        j["location"] += f", {country}"
    return j


# ---------- IBM (own careers search API) ----------
IBM_API = "https://www-api.ibm.com/search/api/v2"
IBM_SRC = ["title", "url", "dcdate", "body", "field_keyword_05", "field_keyword_08", "field_keyword_17", "field_keyword_19"]


def _ibm(query_block):
    body = {"appId": "careers", "scopes": ["careers2"], "query": query_block, "size": 100, "_source": IBM_SRC}
    req = urllib.request.Request(IBM_API, json.dumps(body).encode(), {**UA, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read()).get("hits", {}).get("hits", [])


def ibm_list():
    """Every IBM 'Design & UX' role, plus any role that mentions Carbon or design systems.
    careers.ibm.com blocks scripts, but this search API behind it is open."""
    hits = _ibm({"bool": {"filter": [{"term": {"field_keyword_08": "Design & UX"}}]}})
    hits += _ibm({"bool": {"must": [{"simple_query_string": {
        "query": '"Carbon Design System" | "design system" | "design systems" | Carbon',
        "fields": ["title^3", "body"]}}]}})
    out, seen = [], set()
    for h in hits:
        s = h.get("_source", {})
        url = s.get("url") or ""
        jid = url.rsplit("=", 1)[-1]
        if not jid or jid in seen:
            continue
        seen.add(jid)
        city, country, mode = s.get("field_keyword_19") or "", s.get("field_keyword_05") or "", s.get("field_keyword_17") or ""
        loc = ", ".join(x for x in (city if city.lower() != "multiple cities" else "", country) if x)
        if mode:
            loc += f" ({mode})"
        out.append(job("ibm", jid, "IBM", s.get("title"), loc, url, strip_html(s.get("body") or ""), posted=s.get("dcdate", "")))
    return out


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


# ---------- Booking.com (own careers site on iCIMS, with an open search API) ----------
def booking_list(queries=("",)):
    """All open Booking.com roles (about 100). Its keyword search is loose, so the title filters do the work."""
    out, seen = [], set()
    for q in queries:
        page = 1
        while page <= 20:
            params = {"limit": 100, "page": page, **({"keywords": q} if q else {})}
            d = fetch("https://jobs.booking.com/api/jobs?" + urllib.parse.urlencode(params))
            for x in d.get("jobs", []):
                j = x.get("data") or {}
                jid = j.get("req_id") or j.get("slug")
                if not jid or jid in seen:
                    continue
                seen.add(jid)
                out.append(job("booking", jid, "Booking.com", j.get("title"), j.get("full_location") or j.get("city") or "",
                               f"https://jobs.booking.com/booking/jobs/{jid}", strip_html(j.get("description") or ""),
                               posted=j.get("posted_date") or j.get("create_date") or ""))
            if page * 100 >= d.get("totalCount", 0):
                break
            page += 1
    return out


# ---------- Workable (public widget API) ----------
def workable_list(slug, company=""):
    d = json.loads(fetch(f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true", raw=True))
    out = []
    for j in d.get("jobs", []):
        loc = ", ".join(x for x in (j.get("city"), j.get("country")) if x)
        if j.get("telecommuting"):
            loc += " (Remote)"
        out.append(job("workable", j.get("shortcode") or j.get("url"), company or d.get("name") or slug_to_name(slug),
                       j.get("title"), loc, j.get("url") or j.get("shortlink"), strip_html(j.get("description") or ""),
                       posted=j.get("published_on") or j.get("created_at") or ""))
    return out


# ---------- Teamtailor (public RSS feed) ----------
def teamtailor_list(slug, company=""):
    raw = fetch(f"https://{slug}.teamtailor.com/jobs.rss", raw=True)
    out = []
    for it in re.findall(r"<item>(.*?)</item>", raw, re.S):
        f = lambda tag: html.unescape((re.search(rf"<{tag}>(.*?)</{tag}>", it, re.S) or [None, ""])[1].strip())
        link = f("link")
        locs = [", ".join(x for x in (c, k) if x) for c, k in re.findall(r"<tt:city>(.*?)</tt:city>.*?<tt:country>(.*?)</tt:country>", it, re.S)]
        loc = " / ".join(dict.fromkeys(l for l in locs if l))
        if f("remoteStatus") in ("hybrid", "fully"):
            loc += f" ({f('remoteStatus')})"
        posted = ""
        try:
            posted = dt.datetime.strptime(f("pubDate")[:25].strip(), "%a, %d %b %Y %H:%M:%S").strftime("%Y-%m-%d")
        except ValueError:
            pass
        out.append(job("teamtailor", link.rsplit("/", 1)[-1].split("-")[0], company or slug_to_name(slug), f("title"), loc,
                       link, strip_html(f("description")), posted=posted))
    return out


# ---------- SAP SuccessFactors career sites (public RSS search) ----------
def successfactors_list(host, company="", keywords=("designer", "UX", "HMI"), only=()):
    """host like jobs.teradyne.com. Titles read 'Role (Company, City) (City, Country)'.
    `only` keeps rows whose company part names one of these brands."""
    out, seen = [], set()
    for kw in keywords:
        raw = fetch(f"https://{host}/services/rss/job/?locale=en_US&keywords={urllib.parse.quote(kw)}", raw=True)
        for it in re.findall(r"<item>(.*?)</item>", raw, re.S):
            f = lambda tag: html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", (re.search(rf"<{tag}>(.*?)</{tag}>", it, re.S) or [None, ""])[1]).strip())
            title, link = f("title"), f("link")
            if not title or link in seen:
                continue
            seen.add(link)
            parts = re.findall(r"\(([^()]*)\)", title)
            brand = parts[0].split(",")[0].strip() if parts else company
            if only and not any(b.lower() in title.lower() for b in only):
                continue
            role = re.sub(r"\s*\([^()]*\)", "", title).strip()
            loc = parts[-1] if parts else ""
            posted = ""
            try:
                posted = dt.datetime.strptime(f("pubDate")[:16].strip(), "%a, %d %b %Y").strftime("%Y-%m-%d")
            except ValueError:
                pass
            out.append(job("successfactors", re.sub(r"\W+", "", link)[-24:], brand or company, role, loc, link,
                           strip_html(f("description")), posted=posted))
    return out


# ---------- Personio-hosted boards (public XML feed) ----------
def personio_list(slug, company=""):
    raw = fetch(f"https://{slug}.jobs.personio.de/xml", raw=True)
    out = []
    for pos in re.findall(r"<position>(.*?)</position>", raw, re.S):
        f = lambda tag: html.unescape((re.search(rf"<{tag}>(.*?)</{tag}>", pos, re.S) or [None, ""])[1].strip())
        jid = f("id")
        if not jid:
            continue
        text = strip_html(re.sub(r"<!\[CDATA\[|\]\]>", "", f("jobDescriptions")))
        out.append(job("personio", jid, company or slug_to_name(slug), f("name"), f("office"),
                       f"https://{slug}.jobs.personio.de/job/{jid}", text, posted=f("createdAt")))
    return out


NAMES = {"realtimeboardglobal": "Miro", "Perk": "Perk", "DeliveryHero": "Delivery Hero", "n8n": "n8n",
         "posthog": "PostHog", "elevenlabs": "ElevenLabs", "gitlab": "GitLab", "codepath": "CodePath",
         "hellofresh": "HelloFresh", "tldraw": "tldraw",
         "n26": "N26", "jetbrains": "JetBrains", "picnic": "Picnic"}


def slug_to_name(slug):
    return NAMES.get(slug, slug[:1].upper() + slug[1:])
