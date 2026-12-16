"""Track 02: after two people meet, their agents book a 30-minute coffee chat, online or in person.

The result is real: a working video link (or a public meeting point) and a calendar invite."""
import datetime as dt, json, secrets
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
from quest import ask

LONDON = ZoneInfo("Europe/London")
LENGTH = 30
PARTS = {"morning": (9, 12), "lunch": (12, 14), "afternoon": (14, 17), "evening": (17, 19)}
FORMATS = {"online": {"online"}, "in person": {"in person"}, "either": {"online", "in person"}}
MEETING_POINT = "South Kensington station entrance, then a nearby cafe"


def next_days(now, n=5):
    """The next working days, starting tomorrow."""
    day, out = dt.datetime.fromtimestamp(now, LONDON).date(), []
    while len(out) < n:
        day += dt.timedelta(days=1)
        if day.weekday() < 5:
            out.append(day.isoformat())
    return out


def nice(slot):
    d = dt.datetime.fromisoformat(slot)
    return f"{d:%A} {d.day} {d:%B}, {d:%H:%M}"


def free_slots(w, now):
    """Every half hour this person said they could do, as 2026-12-17T10:30."""
    days = set(next_days(now))
    taken = set(w.get("busy", []))       # from their own calendar, if they linked it
    every = [f"{day}T{h:02d}:{m:02d}" for day in sorted(set(w["days"]) & days)
             for part, (a, b) in PARTS.items() if part in w["parts"] for h in range(a, b) for m in (0, 30)]
    return [s for s in every if s not in taken]


def negotiate(ids, wants, now, busy=None, context="", ask=ask, turns=8):
    """Two agents find a time. Each sees only its own person's diary and notes.
    Returns {slot, format, log, fallback}, or {slot: None, why} if nothing can work."""
    busy = busy or {}
    free = {i: [s for s in free_slots(wants[i], now) if s not in busy.get(i, ())] for i in ids}
    ok = {i: FORMATS[wants[i]["format"]] for i in ids}
    shared, formats = sorted(set(free[ids[0]]) & set(free[ids[1]])), ok[ids[0]] & ok[ids[1]]
    if not formats:
        return {"slot": None, "why": "One of you asked for online and the other for in person."}
    if not shared:
        return {"slot": None, "why": "You don't have a free time in common yet."}
    log, offer, by = [], None, None
    for turn in range(turns):
        me = ids[turn % 2]
        diary = {}
        for s in free[me]:
            diary.setdefault(s[:10], []).append(s[11:])
        fits = offer and offer[0] in free[me] and offer[1] in ok[me]
        can_accept = bool(fits and by != me)
        if not offer:
            state = "Nothing has been suggested yet."
        else:
            state = f"Suggested: {nice(offer[0])}, {offer[1]}. " + (
                "Your person can do this." if can_accept else
                "That was your own idea and they have not agreed." if by == me else "Your person CANNOT do this.")
        chat = "\n".join(("You: " if who == me else "Other agent: ") + json.dumps(t) for who, t in log)
        note = ""
        for _ in range(2):
            out = ask(f"""You are one person's agent, booking a {LENGTH}-minute coffee chat with another person's agent.
They met at a professional networking event. This is not a date, so keep the wording collegial.
Your person is free at: {json.dumps(diary)}
They are happy with: {json.dumps(sorted(ok[me]))}. Their note: {json.dumps(wants[me]['notes'])}
{context}
Conversation:
{chat or '(you speak first)'}
{state} {note}
Accept if your person can do it, or propose another time. Say which days or times suit, so you find one quickly.
Do not share your person's note word for word.
JSON: {{"say": "under 30 words, friendly", "action": "accept" or "propose", "day": "YYYY-MM-DD", "time": "HH:MM", "format": "online" or "in person"}}""")
            if out.get("action") == "accept" and can_accept:
                log.append([me, str(out["say"])[:400]])
                return {"slot": offer[0], "format": offer[1], "log": log, "fallback": False}
            new = (f"{out.get('day')}T{out.get('time')}", out.get("format"))
            if out.get("action") == "propose" and new[0] in free[me] and new[1] in ok[me]:
                offer, by = new, me
                log.append([me, str(out["say"])[:400]])
                break
            note = "Your last answer was not valid. Only use times and formats from your person's list."
    return {"slot": shared[0], "format": "online" if "online" in formats else "in person", "log": log, "fallback": True}


# ---------- plans in the shared store ----------
def key(a, b):
    return "~".join(sorted((a, b)))


def busy_times(store, people, k):
    """Times each person already has another coffee chat agreed or suggested."""
    out = {i: set() for i in people}
    for name, p in dict(store.items()).items():
        if name.startswith("plan:") and name != "plan:" + k and p.get("slot") and p["status"] in ("proposed", "booked"):
            for i in set(p["people"]) & set(people):
                out[i].add(p["slot"])
    return out


def make_plan(store, k, now, context="", ask=ask):
    p = store.get("plan:" + k)
    if not p or p["status"] != "planning":
        return
    ids = p["people"]
    wants = {i: store.get(f"want:{k}:{i}") for i in ids}
    if not all(wants.values()):
        return
    busy = {i: s | set(p.get("blocked", [])) for i, s in busy_times(store, ids, k).items()}
    try:
        r = negotiate(ids, wants, now, busy, context, ask=ask)
    except Exception as e:
        print("The agents failed, choosing the first time that suits both:", e)
        r = negotiate(ids, wants, now, busy, turns=0)
    if not store.get("plan:" + k):      # someone left while the agents were talking
        return
    if not r["slot"]:
        store["plan:" + k] = {**p, "status": "impossible", "slot": None, "note": r["why"]}
    else:
        store["plan:" + k] = {**p, **r, "status": "proposed", "version": p["version"] + 1,
                              "note": p.get("note", "").replace("Your agents are finding a new time.", "Here is a new time.")}


def book(store, k, now, replan=lambda k: None):
    """Runs one at a time, and only books after both people have said yes."""
    p = store.get("plan:" + k)
    if not p or p["status"] != "proposed" or not all(store.get(f"ok:{k}:{i}") == p["version"] for i in p["people"]):
        return
    if any(p["slot"] in s for s in busy_times(store, p["people"], k).values()):
        store["plan:" + k] = {**p, "status": "planning", "slot": None, "note": "That time was just taken. Your agents are finding a new time."}
        return replan(k)
    uid = p.get("uid") or secrets.token_hex(8)
    store["plan:" + k] = {**p, "status": "booked", "note": "", "uid": uid,
                          "link": f"https://meet.jit.si/WarmIntro-{uid}" if p["format"] == "online" else ""}


def move(store, k, name):
    """Someone can't make it any more, so the agents find another time."""
    p = store.get("plan:" + k)
    if not p or p["status"] != "booked":
        return None
    old = nice(p["slot"])
    store["plan:" + k] = {**p, "status": "planning", "slot": None, "blocked": [*p.get("blocked", []), p["slot"]],
                          "note": f"{name} can't make {old}. Your agents are finding a new time."}
    return f"IMPORTANT: they had a chat booked for {old}, {p['format']}, but one person can no longer make it. Find a new time."


# ---------- calendar ----------
def times(p):
    start = dt.datetime.fromisoformat(p["slot"]).replace(tzinfo=LONDON).astimezone(dt.timezone.utc)
    return [f"{t:%Y%m%dT%H%M%SZ}" for t in (start, start + dt.timedelta(minutes=LENGTH))]


def where(p):
    return p["link"] if p["format"] == "online" else MEETING_POINT


def google_link(p, names):
    return "https://calendar.google.com/calendar/render?" + urlencode(
        {"action": "TEMPLATE", "text": "Coffee chat: " + " and ".join(names), "dates": "/".join(times(p)),
         "location": where(p), "details": "Booked by your Warm Intro agents."})


def calendar(p, names):
    """Adding it again after a change updates the same event."""
    esc = lambda s: " ".join(s.split()).replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;")
    a, b = times(p)
    return "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Warm Intro//EN", "METHOD:PUBLISH", "BEGIN:VEVENT",
                        f"UID:{p['uid']}@warm-intro", f"SEQUENCE:{p['version']}",
                        f"DTSTAMP:{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%SZ}", f"DTSTART:{a}", f"DTEND:{b}",
                        f"SUMMARY:{esc('Coffee chat: ' + ' and '.join(names))}", f"LOCATION:{esc(where(p))}",
                        "DESCRIPTION:Booked by your Warm Intro agents.", "END:VEVENT", "END:VCALENDAR", ""])
