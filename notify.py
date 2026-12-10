"""Telegram messages, the ready-to-apply pack and the cover note draft."""
import datetime as dt
import html
import json
import re
import os
import urllib.parse
import urllib.request

SALARY_ANSWER = {
    "UK": "80000 GBP", "Netherlands": "85000 EUR", "Germany": "80000 EUR", "Ireland": "95000 EUR",
    "France": "70000 EUR", "Spain": "65000 EUR", "Portugal": "55000 EUR", "Canada": "125000 CAD",
    "Switzerland": "125000 CHF", "Austria": "72000 EUR", "Belgium": "70000 EUR", "Luxembourg": "80000 EUR",
    "Sweden": "780000 SEK", "Denmark": "720000 DKK", "Norway": "850000 NOK", "Finland": "70000 EUR",
    "Poland": "330000 PLN", "Estonia": "65000 EUR", "Czechia": "60000 EUR", "Italy": "60000 EUR",
    "UAE": "420000 AED", "Saudi Arabia": "450000 SAR", "Qatar": "420000 QAR",
    "Australia": "160000 AUD", "Singapore": "140000 SGD",
}
SKILL_LINES = {
    "tokens": "I designed the token architecture, and cut about 320 colours down to 80 in one shared palette.",
    "variables": "The whole system runs on Figma variables, with light and dark themes and text scaling.",
    "governance": "I set up governance and contribution, and 99% of components stay attached across teams.",
    "accessibility": "Every component has a contrast check, and I work to WCAG 2.2.",
    "multi-brand": "It is multi-brand, serving Uzum Market, Uzum Loyalty and Uzum Fincom from one source.",
    "documentation": "I write and maintain the docs, and built a plugin that fills our docs template automatically.",
    "adoption": "Adoption is the number I watch most: 99% of components stay attached (Figma Library Analytics).",
}
AI_LINE = ("I also build the tools around the system with Claude Code, MCP and Figma plugins, including an "
           "assistant that rebuilds app screens from screenshots with the design system.")


def esc(s):
    return html.escape(str(s or ""), quote=False)


def cover_note(j, why, cfg, skills):
    note_key = j["company"].lower()
    company_line = cfg.get("company_notes", {}).get(note_key, "")
    lines = [
        "I'm a senior design systems designer with 7+ years in design. At Uzum, Uzbekistan's largest "
        "marketplace, I designed its multi-brand design system for iOS, Android and web as the only "
        "designer on the team, working with four DS developers. Today it has 43 components and 47 core "
        "screens, and three product teams use it."
    ]
    for k in skills:
        if k in SKILL_LINES and len(lines) < 4:
            lines.append(SKILL_LINES[k])
    if any("AI" in w for w in why):
        lines.append(AI_LINE)
    if company_line:
        lines.append(company_line)
    lines.append("Portfolio: https://abdulmansur.design")
    return " ".join(lines[:-1]) + "\n\n" + lines[-1]


def no_ai(j, cfg):
    t = j["text"].lower()
    if j["company"].lower() in cfg.get("no_ai_companies", []):
        return True
    return ("use of ai" in t and ("disqualif" in t or "not permitted" in t or "prohibit" in t)) or \
        "without the use of ai" in t or "do not use ai" in t or "without ai assistance" in t


def age_label(j):
    """'🔥 Posted 2 h ago' style line, so you know which roles to rush."""
    import sources
    d = sources.posted_dt(j.get("posted"))
    if not d:
        return "🕓 Post date not shown on the source"
    hours = (dt.datetime.now(dt.timezone.utc) - d).total_seconds() / 3600
    if hours < 1:
        ago = "under 1 h ago"
    elif hours < 48:
        ago = f"{int(hours)} h ago"
    else:
        ago = f"{int(hours // 24)} days ago"
    day = d.astimezone(dt.timezone(dt.timedelta(hours=5))).strftime("%-d %b")
    if hours < 24:
        return f"🔥 <b>NEW, posted {ago}</b> ({day}). Apply today."
    if hours < 72:
        return f"🟡 Posted {ago} ({day}). Still early."
    return f"⏳ Posted {ago} ({day}). Not fresh, many people may have applied."


def quiet_digest(items, known_sources):
    """One short message for roles that were already open, not new."""
    added = sorted({m[1]["company"] for m in items if m[1].get("_src") not in known_sources})
    head = ["🗂 <b>Already open, not new</b>"]
    if added:
        head.append("Newly watched: " + esc(", ".join(added)) + ". These roles were open before the watcher saw them.")
    else:
        head.append("A job site passed these on late. They were posted a while ago.")
    lines = []
    for sc, j, *_ in items[:15]:
        import sources
        d = sources.posted_dt(j.get("posted"))
        when = f"posted {d:%-d %b}" if d else "date not shown"
        lines.append(f'• <a href="{esc(j["url"])}">{esc(j["title"][:70])}</a>, {esc(j["company"])} · {sc}/100 · {when}')
    if len(items) > 15:
        lines.append(f"…and {len(items) - 15} more in Job Panel.")
    return "\n".join(head + [""] + lines)


def message(j, sc, why, gaps, det, cfg, skills):
    pay = det.get("pay")
    pay_s = f"{int(pay['min']):,}–{int(pay['max']):,} {pay['currency']}" if pay else "not shown"
    parts = [
        f"<b>{esc(j['title'])}</b>",
        f"{esc(j['company'])} · {esc(j['location'][:80] or 'location not stated')}",
        f"Fit score: <b>{sc}/100</b> · Pay: {esc(pay_s)}",
        age_label(j),
    ]
    if det.get("kind") == "stretch":
        parts += ["⚠️ <b>Location stretch.</b> Strong skills match, but the location or visa does not fit. "
                  "Apply only if you want to try, and answer the visa questions honestly."]
    parts += [
        "",
        "✅ " + esc(" · ".join(why)),
    ]
    if gaps:
        parts.append("⚠️ " + esc(" · ".join(gaps)))
    parts.append(f'\n<a href="{esc(j["url"])}">Open the posting</a>')
    if sc >= cfg["pack_min_score"]:
        where = (j["location"] + " " + why_text(why)).lower()
        country = next((c for c in SALARY_ANSWER if re.search(r"(?<![a-z])" + re.escape(c.lower()) + r"(?![a-z])", where)), None)
        salary = SALARY_ANSWER.get(country) or ("165000 USD" if det.get("kind") == "us_visa" or det.get("us") else "72000 USD")
        cv = "Letter PDF (cv folder)" if det.get("kind") == "us_visa" or det.get("us") or country == "Canada" else "A4 PDF (Downloads/Abdul Mansur)"
        li = "https://www.linkedin.com/search/results/people/?keywords=" + urllib.parse.quote(f"{j['company']} design systems")
        parts += [
            "",
            "<b>Ready-to-apply pack</b>",
            f"• CV: {esc(cv)}. Use the ATS PDF in plain forms.",
            f"• Salary field: {esc(salary)}",
            f'• Find the hiring manager: <a href="{li}">LinkedIn search</a>, then send script A (or B to a designer)',
        ]
        if no_ai(j, cfg):
            parts += ["• Cover note: this company asks for no AI help. Write it yourself: 1) how you use their product or field, "
                      "2) the one project of yours closest to the role, 3) why this team, 4) what you bring from day one."]
        else:
            parts += ["• Cover note draft, edit before pasting:", f"<i>{esc(cover_note(j, why, cfg, skills))}</i>"]
    return "\n".join(parts)


def why_text(why):
    return " ".join(why)


def send(text):
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("---- (Telegram not set up, message printed instead) ----\n" + text + "\n")
        return False
    data = urllib.parse.urlencode({"chat_id": chat, "text": text[:4000], "parse_mode": "HTML",
                                   "disable_web_page_preview": "true"}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r).get("ok", False)
