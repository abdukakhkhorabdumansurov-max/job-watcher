"""Filters and the 0 to 100 fit score. Plain rules, easy to tune."""
import re

COUNTRIES = {
    # Europe
    "UK": ["united kingdom", "uk", "london", "manchester", "edinburgh", "bristol", "england", "scotland", "cambridge", "glasgow", "leeds", "birmingham", "belfast", "cardiff", "oxford", "canary wharf", "wales"],
    "Netherlands": ["netherlands", "amsterdam", "rotterdam", "utrecht", "eindhoven", "the hague", "den haag"],
    "Germany": ["germany", "berlin", "munich", "münchen", "hamburg", "cologne", "köln", "frankfurt", "düsseldorf", "dusseldorf", "stuttgart", "leipzig", "deutschland"],
    "Spain": ["spain", "barcelona", "madrid", "valencia", "sant cugat", "malaga", "málaga", "seville", "sevilla", "bilbao", "españa"],
    "France": ["france", "paris", "lyon", "toulouse", "nantes", "lille", "bordeaux"],
    "Ireland": ["ireland", "dublin", "cork", "galway"],
    "Portugal": ["portugal", "lisbon", "lisboa", "porto", "braga"],
    "Switzerland": ["switzerland", "zurich", "zürich", "geneva", "genève", "basel", "lausanne", "bern", "zug"],
    "Austria": ["austria", "vienna", "wien", "graz", "linz"],
    "Belgium": ["belgium", "brussels", "bruxelles", "antwerp", "ghent", "gent"],
    "Luxembourg": ["luxembourg"],
    "Sweden": ["sweden", "stockholm", "gothenburg", "göteborg", "malmö", "malmo"],
    "Denmark": ["denmark", "copenhagen", "københavn", "aarhus", "billund"],
    "Norway": ["norway", "oslo", "bergen", "trondheim"],
    "Finland": ["finland", "helsinki", "espoo", "tampere"],
    "Iceland": ["iceland", "reykjavik"],
    "Poland": ["poland", "warsaw", "warszawa", "krakow", "kraków", "wroclaw", "wrocław", "gdansk", "gdańsk", "poznan", "poznań"],
    "Czechia": ["czechia", "czech republic", "prague", "praha", "brno"],
    "Slovakia": ["slovakia", "bratislava"],
    "Hungary": ["hungary", "budapest"],
    "Romania": ["romania", "bucharest", "cluj", "iasi", "iași"],
    "Bulgaria": ["bulgaria", "sofia"],
    "Greece": ["greece", "athens", "thessaloniki"],
    "Cyprus": ["cyprus", "limassol", "nicosia", "larnaca"],
    "Malta": ["malta"],
    "Italy": ["italy", "milan", "milano", "rome", "roma", "turin", "torino", "bologna"],
    "Slovenia": ["slovenia", "ljubljana"],
    "Croatia": ["croatia", "zagreb", "split"],
    "Serbia": ["serbia", "belgrade", "novi sad"],
    "Estonia": ["estonia", "tallinn", "tartu"],
    "Latvia": ["latvia", "riga"],
    "Lithuania": ["lithuania", "vilnius", "kaunas"],
    "Türkiye": ["turkey", "türkiye", "istanbul", "ankara"],
    "Georgia": ["tbilisi"],
    "Armenia": ["armenia", "yerevan"],
    "Ukraine": ["ukraine", "kyiv", "lviv"],
    # Gulf
    "UAE": ["united arab emirates", "uae", "dubai", "abu dhabi", "sharjah"],
    "Saudi Arabia": ["saudi arabia", "ksa", "riyadh", "jeddah", "dammam", "khobar", "neom"],
    "Qatar": ["qatar", "doha"],
    "Bahrain": ["bahrain", "manama"],
    "Kuwait": ["kuwait"],
    "Oman": ["oman", "muscat"],
    # Asia Pacific
    "Australia": ["australia", "sydney", "melbourne", "brisbane", "perth", "adelaide", "canberra"],
    "Singapore": ["singapore"],
    # Latin America
    "Brazil": ["brazil", "brasil", "são paulo", "sao paulo", "rio de janeiro", "belo horizonte", "curitiba", "florianópolis", "florianopolis", "campinas"],
    "Mexico": ["mexico", "méxico", "mexico city", "ciudad de méxico", "ciudad de mexico", "cdmx", "guadalajara", "monterrey"],
    "Colombia": ["colombia", "bogota", "bogotá", "medellin", "medellín"],
    "Argentina": ["argentina", "buenos aires", "córdoba", "cordoba"],
    "Chile": ["chile", "santiago"],
    "Uruguay": ["uruguay", "montevideo"],
    "Peru": ["peru", "perú", "lima"],
    "Costa Rica": ["costa rica", "san josé", "san jose, costa rica"],
    # North America
    "Canada": ["canada", "toronto", "vancouver", "montreal", "montréal", "ottawa", "calgary", "waterloo", "kitchener", "edmonton", "halifax", "mississauga", "winnipeg", "quebec", "québec"],
}
US = ["united states", "usa", "u.s.", "san francisco", "new york", "nyc", "seattle", "los angeles", "austin",
      "boston", "chicago", "denver", "remote - us", "remote us", "us remote", "remote (us", "us-remote"]
REMOTE_OK = ["anywhere", "worldwide", "global", "emea", "europe", "uzbekistan", "central asia", "cet", "gmt+",
             "middle east", "mena", "gcc", "apac", "asia"]
VISA_YES = ["visa sponsorship", "sponsor visa", "sponsor your visa", "we sponsor", "sponsorship is available",
            "relocation package", "relocation support", "relocation assistance", "help with relocation",
            "relocate", "do sponsor visas", "can sponsor"]
VISA_NO = ["unable to sponsor", "not able to sponsor", "no visa sponsorship", "cannot sponsor", "can't sponsor",
           "can not sponsor", "will not sponsor", "do not sponsor", "don't sponsor", "does not sponsor",
           "not offer visa", "not provide visa", "must have the right to work", "existing right to work",
           "must be authorized to work", "must be eligible to work", "without sponsorship",
           "security clearance", "sc clearance", "dv clearance", "security vetting", "national security vetting"]
SKILLS = {"tokens": ["token"], "variables": ["figma variables", "variables"], "governance": ["governance", "contribution model"],
          "accessibility": ["wcag", "accessib"], "multi-brand": ["multi-brand", "multibrand", "theming", "themes", "white-label"],
          "documentation": ["documentation", "guidelines"], "Figma": ["figma"], "adoption": ["adoption"]}
AI = ["artificial intelligence", " ai ", "ai-", "agentic", "agent", "mcp", "claude", "llm", "code connect", "prompt"]
CODE_HEAVY = ["proficient in react", "experience with react", "strong react", "react experience", "ship production code",
              "write production code", "shipping front-end", "ship code", "typescript experience", "prototype in code"]
LANG_REQ = ["fluent german", "german (c1", "native german", "fluent dutch", "native dutch", "fluent spanish",
            "native spanish", "spanish required", "german required", "dutch required", "fluent swedish",
            "fluent italian", "fluent portuguese", "fluent french", "native french", "french required",
            "fluent polish", "fluent arabic", "arabic required", "native arabic", "fluent danish", "fluent norwegian",
            "fluent finnish", "fluent czech", "portuguese required", "fluent in spanish", "fluent in portuguese"]
FIXED_TERM = ["fixed-term", "fixed term", "12 month contract", "12-month contract", "12 month ftc", "6-month contract",
              "6 month contract", "6 months contract", "contract role", "hourly", "per hour", "/hr", "freelance", "ftc"]


def has(text, words):
    return [w for w in words if w in text]


def word_in(text, w):
    return re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", text) is not None


def title_match(title, cfg):
    t = title.lower()
    if any(word_in(t, w) for w in cfg["title_exclude"]):
        return None
    if any(w in t for w in cfg["title_design_systems"]):
        return "ds"
    if any(w in t for w in cfg["title_product_designer"]):
        return "pd"
    if t.strip() == "designer" or " designer" in t and "system" in t:
        return "pd"
    return None


def robotics_title_match(title, cfg):
    """Robotics segment: IC design titles only, no lead/manager/head, no industrial or mechanical design."""
    t = title.lower()
    bad = cfg["title_exclude"] + (cfg.get("robotics") or {}).get("title_exclude", [])
    if any(word_in(t, w) for w in bad):
        return None
    if any(w in t for w in cfg["title_design_systems"]):
        return "ds"
    if any(w in t for w in (cfg.get("robotics") or {}).get("titles", [])):
        return "pd"
    return None


def excluded_industry(j, cfg):
    company = j["company"].lower()
    for c in cfg["exclude_companies"]:
        if company == c or word_in(company, c) and len(c) > 3:
            return f"excluded company ({c})"
    head = (j["title"] + " " + j["text"][:2500]).lower()
    for w in cfg["exclude_words"]:
        if word_in(head, w):
            return f"excluded industry ({w})"
    return None


def location_check(j):
    loc = j["location"].lower()
    text = j["text"].lower()
    both = loc + " " + text[:6000]
    visa_yes, visa_no = has(text, VISA_YES), has(text, VISA_NO)
    country = next((c for c, ws in COUNTRIES.items() if any(word_in(loc, w) for w in ws)), None)
    remote = "remote" in loc or "home based" in loc or "remote" in j["title"].lower()
    remote_ok = remote and (any(word_in(loc, w) for w in REMOTE_OK) or loc.strip() in ("remote", "(remote)", "remote (remote)"))
    us = any(w in loc for w in US) or bool(re.search(r"\b(ca|ny|wa|tx|ma)\b", loc) and "canada" not in loc)
    if "uzbekistan" in both:
        return "remote_ok", "Uzbekistan allowed", visa_yes, visa_no
    if country:
        if visa_no and not visa_yes:
            return None, f"{country}, says no visa sponsorship", visa_yes, visa_no
        pure_remote = remote and not any(w in loc for w in ("hybrid", "office", "on-site", "onsite"))
        if pure_remote and not visa_yes and not remote_ok:
            # "Remote, Brazil" means you must already live there. No office to move to, no visa.
            return None, f"remote only for people living in {country}", visa_yes, visa_no
        return "target", country, visa_yes, visa_no
    if remote_ok:
        return "remote_ok", "remote, region allows you", visa_yes, visa_no
    if us:
        if visa_yes and not visa_no:
            return "us_visa", "US, visa wording found", visa_yes, visa_no
        return None, "US without visa wording", visa_yes, visa_no
    if not loc.strip():
        return "unknown", "location unknown", visa_yes, visa_no
    return None, f"outside your countries ({j['location'][:40]})", visa_yes, visa_no


PAY_RE = re.compile(r"(A\$|AU\$|S\$|SGD|CHF|CA\$|C\$|[£€$])\s?(\d{2,3})[,.]?(\d{3})?\s?(k|K)?\s?(?:-|–|to)\s?(A\$|AU\$|S\$|SGD|CHF|CA\$|C\$|[£€$])?\s?(\d{2,3})[,.]?(\d{3})?\s?(k|K)?")
CUR = {"£": "GBP", "€": "EUR", "$": "USD", "CA$": "CAD", "C$": "CAD", "A$": "AUD", "AU$": "AUD", "S$": "SGD",
       "SGD": "SGD", "CHF": "CHF"}


def parse_pay(j):
    if j.get("pay") and j["pay"].get("min"):
        p = j["pay"]
        try:
            return {"min": float(p["min"]), "max": float(p.get("max") or p["min"]), "currency": (p.get("currency") or "USD").upper()}
        except (TypeError, ValueError):
            pass
    m = PAY_RE.search(j["text"][:20000])
    if not m:
        return None
    def val(a, b, k):
        v = float(a + (b or ""))
        if k or (not b and v < 1000):
            v *= 1000
        return v
    lo, hi = val(m.group(2), m.group(3), m.group(4)), val(m.group(6), m.group(7), m.group(8))
    if lo < 20000 or hi < lo:
        return None
    return {"min": lo, "max": hi, "currency": CUR.get(m.group(1), "USD")}


def pay_band(pay, kind, cfg):
    if not pay:
        return None
    cur = pay["currency"]
    if cur == "USD":
        cur = "USD_US" if kind == "us_visa" else "USD_REMOTE"
    return cfg["pay"].get(cur)


def score(j, cfg):
    """Returns (score, why_list, gaps_list, details) or (None, reason) when the job is dropped."""
    robotics = j.get("segment") == "Robotics"
    kind_t = robotics_title_match(j["title"], cfg) if robotics else title_match(j["title"], cfg)
    if not kind_t and j.get("source") == "ibm":
        # IBM titles are often plain ("Staff Designer"). Keep any IC design role that works on Carbon or a design system.
        tl = j["title"].lower()
        if "design" in tl and not any(word_in(tl, w) for w in cfg["title_exclude"] + ["lead", "leader", "manager", "director", "intern", "engineer", "architect", "construction"]) \
                and has(" " + j["text"].lower() + " ", ["carbon", "design system"]):
            kind_t = "ds"
    if not kind_t:
        return None, "title not a match"
    text = " " + j["text"].lower() + " "
    tool_co = j["company"].lower() in [c.lower() for c in cfg.get("tool_companies", [])]
    # Plain product designer roles are kept since 2026-12-15 (he asked). They get no title bonus.
    plain_pd = kind_t == "pd" and not tool_co and "design system" not in text and "design-system" not in text
    ex = excluded_industry(j, cfg)
    if ex:
        return None, ex
    kind_l, loc_note, visa_yes, visa_no = location_check(j)
    us_role = loc_note.startswith("US")
    if not kind_l:
        # A strong skills match is still worth a look when only the location is off.
        # Roles that say they cannot sponsor stay dropped.
        if loc_note.startswith("US without visa") or loc_note.startswith("outside your countries"):
            kind_l = "stretch"
        else:
            return None, loc_note

    s, why, gaps = 40, [], []
    if robotics:
        s += 5; why.append("Robotics")  # he asked for this segment (2026-12-19). Job Panel tags rows by this word
    if kind_t == "ds":
        s += 20; why.append("design systems role")
    elif plain_pd:
        why.append("product designer role, no design system mention")
    elif tool_co and "design system" not in text:
        s += 8; why.append("product role at a design or builder tools company")
    else:
        s += 8; why.append("product role with design system work")
    skills = [k for k, ws in SKILLS.items() if has(text, ws)]
    s += min(15, 3 * len(skills))
    if skills:
        why.append("asks for " + ", ".join(skills[:5]))
    ai = has(text, AI)
    if ai:
        s += 8; why.append("AI or agent work")
    if kind_l == "target":
        s += 5
        if visa_yes:
            s += 12; why.append(f"{loc_note}, mentions visa or relocation")
        else:
            gaps.append(f"{loc_note} but no visa wording, ask the recruiter")
    elif kind_l == "remote_ok":
        s += 12; why.append(loc_note)
    elif kind_l == "us_visa":
        s += 4; why.append(loc_note)
    elif kind_l == "stretch":
        gaps.insert(0, f"Location stretch: {loc_note}")
    else:
        s -= 10; gaps.append("location unclear")
    t = j["title"].lower()
    if word_in(t, "lead") or word_in(t, "principal"):
        s -= 5; gaps.append("Lead or Principal title, check it has no direct reports")
    code = has(text, CODE_HEAVY)
    if code or ("react" in text and "required" in text):
        s -= 8; gaps.append("expects front-end coding")
    if has(text, LANG_REQ):
        s -= 10; gaps.append("needs a local language")
    if any(word_in(text + " " + t, w) for w in FIXED_TERM) or "contract" in (j.get("employment") or "").lower():
        s -= 10; gaps.append("fixed-term or contract")
    pay = parse_pay(j)
    band = pay_band(pay, kind_l, cfg)
    if pay and band:
        if pay["max"] < band["floor"]:
            s -= 12; gaps.append("pay below your floor")
        elif pay["min"] >= band["target"] or pay["max"] >= band["target"] * 1.1:
            s += 5; why.append("pay at or above your target")
    years = [int(y) for y in re.findall(r"(\d{1,2})\+?\s*(?:\+\s*)?years", text) if int(y) < 25]
    if years and max(years) >= 10:
        s -= 5; gaps.append("asks for 10+ years")
    s = max(0, min(100, s))
    if kind_l == "stretch" and s < cfg.get("stretch_min_score", 80):
        return None, "location stretch below the score bar"
    return s, why, gaps, {"kind": kind_l, "pay": pay, "visa_yes": bool(visa_yes), "us": us_role}
