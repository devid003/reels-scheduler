"""Rule-based 'AI' warm-up brain: insights + hook/title ideas from real numbers.

No external AI key, no fake engagement. Everything here is pure functions over
the analytics snapshot + competitor research the server fetched, so Dave only
has to check the result.
"""
import datetime as dt
import hashlib
import re
from collections import Counter

STOP = set("the a an and or of to in on with for is are was were this that it its "
           "numberblocks numberblock klasky csupo effects effect sponsored by "
           "video videos shorts short watch new part".split())
CAUSES = ["paint spilled", "balloon popped", "toy broke", "lost a shoe",
          "ice cream melted", "rain soaked them", "a bee chased them",
          "the cake fell", "mud splashed", "a loud horn scared them",
          "their tower fell", "the kite flew away"]
TRANSFORMS = ["Giant Tears", "Puffed-Up Cheeks", "Huge Tongues", "Dizzy Stars",
              "Big Hair", "Rainbow Tears", "Wobbly Bodies", "Squeaky Voices"]


def next_run(now: dt.datetime, hhmm: str, last_run_date: str = "") -> dt.datetime:
    """Next scheduled run (aware, same tz as now). If today's time passed and
    it already ran today, tomorrow; if it hasn't run, it's due now (catch-up)."""
    try:
        h, m = (int(x) for x in str(hhmm).split(":"))
    except (ValueError, AttributeError):
        h, m = 10, 0
    today_at = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if now < today_at:
        return today_at
    if last_run_date == now.date().isoformat():
        return today_at + dt.timedelta(days=1)
    return now  # missed while asleep/down: catch up as soon as server wakes


def due(now: dt.datetime, hhmm: str, last_run_date: str = "", enabled: bool = True) -> bool:
    if not enabled or last_run_date == now.date().isoformat():
        return False
    try:
        h, m = (int(x) for x in str(hhmm).split(":"))
    except (ValueError, AttributeError):
        h, m = 10, 0
    return now >= now.replace(hour=h, minute=m, second=0, microsecond=0)


def _words(titles):
    out = []
    for t in titles:
        out += [w for w in re.findall(r"[a-z]{3,}", str(t).lower()) if w not in STOP]
    return Counter(out)


def hooks(niche: str, competitors: list, day: str, count: int = 5) -> list:
    """Cause + transformation titles, seeded by the day so they rotate daily."""
    seed = int(hashlib.sha256((day + niche).encode()).hexdigest()[:8], 16)
    causes = CAUSES[seed % len(CAUSES):] + CAUSES[:seed % len(CAUSES)]
    trans = TRANSFORMS[seed % len(TRANSFORMS):] + TRANSFORMS[:seed % len(TRANSFORMS)]
    top_words = [w for w, _ in _words([c.get("title", "") for c in competitors]).most_common(3)]
    out = []
    for i in range(count):
        cause, tr = causes[i % len(causes)], trans[i % len(trans)]
        extra = f" {top_words[i % len(top_words)].title()}" if top_words and i == 0 else ""
        out.append(f"Numberblocks 1 to 5 Crying Because {cause.title()}! "
                   f"{tr}{extra} | Klasky Csupo Effects")
    return out


def insights(snapshot: dict, competitors: list, pending: dict) -> list:
    """Plain-language findings from the fetched numbers. Never invents data."""
    out = []
    yt = snapshot.get("youtube") or []
    fb = snapshot.get("facebook") or []
    for ch in yt:
        if ch.get("error"):
            out.append(f"YouTube {ch.get('name') or 'channel'}: {ch['error']}")
            continue
        bits = []
        if ch.get("subs") is not None:
            bits.append(f"{ch['subs']:,} subs")
        a = ch.get("analytics") or {}
        if a.get("views") is not None:
            bits.append(f"{int(a['views']):,} views/28d")
        if a.get("subs_gained") is not None:
            bits.append(f"+{int(a['subs_gained'])} subs/28d")
        if a.get("revenue") is not None:
            bits.append(f"${float(a['revenue']):.2f} earnings/28d")
        elif a.get("note"):
            bits.append("earnings not available yet (not monetized or no monetary permission)")
        if bits:
            out.append(f"YouTube {ch.get('name')}: " + ", ".join(bits) + ".")
        vids = [v for v in ch.get("videos") or [] if v.get("views") is not None]
        if vids:
            best = max(vids, key=lambda v: v["views"])
            out.append(f"Best recent on {ch.get('name')}: “{best.get('title', '')[:70]}” "
                       f"({best['views']:,} views) — make a new cause in that same style, not a copy.")
    for p in fb:
        if p.get("health") and p["health"] not in ("ok", "unknown", ""):
            out.append(f"Facebook {p.get('name')}: health is {p['health']} — check Page status before posting.")
        elif p.get("views") not in (None, "–", ""):
            out.append(f"Facebook {p.get('name')}: {p['views']} views/28d, "
                       f"health {p.get('health') or 'unknown'}.")
    if competitors:
        top = max(competitors, key=lambda c: c.get("views") or 0)
        out.append(f"Top competitor today: “{str(top.get('title', ''))[:70]}” "
                   f"({(top.get('views') or 0):,} views, {top.get('channel', '')}). "
                   "Study its hook cause + thumbnail words, then do your own version.")
        words = [w for w, n in _words([c.get("title", "") for c in competitors]).most_common(4) if n > 1]
        if words:
            out.append("Repeated competitor title words: " + ", ".join(words) +
                       " — clear cause words are winning; keep titles cause-specific, not generic crying.")
    else:
        out.append("Competitor research returned nothing this run (no YouTube token/API key, "
                   "quota, or no results) — research links below still work for a manual check.")
    total = (pending or {}).get("total")
    if total:
        out.append(f"Queue: {total} pending upload(s) "
                   f"(FB {(pending or {}).get('fb') or 0} + YT {(pending or {}).get('yt') or 0}) — "
                   "Premiere/queue is covered; just check the times.")
    else:
        out.append("Queue: nothing pending. Send today's video + thumbnail before 3:00 PM "
                   "so the Premiere can be scheduled.")
    if not yt and not fb:
        out.append("No FB Page or YouTube channel connected yet — connect them and the next "
                   "auto run will pull real analytics.")
    return out[:10]
