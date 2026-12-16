"""Warm Intro: the game server. `store` is any dict-like object (a modal.Dict when deployed)."""
from typing import Literal
import hashlib, hmac, io, pathlib, re, secrets, time
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import diary, plan

STAGES = [0, 180, 360, 480]   # seconds: what to look for, name clue, first name, meeting spot
POINTS = [100, 70, 50, 30]    # the sooner you meet, the more you score
BONUS = {"Common": 0, "Wildcard": 20, "Rare": 20, "Epic": 35, "Legendary": 50}
MISSION_POINTS = 50
MAX_GROUP = 4
CODE_SECONDS = 60             # the check-in code on the big screen changes every minute
TICKET_SECONDS = 1200         # after scanning, you have 20 minutes to fill in the form
SPOT = "the Christmas tree"


class Profiles(BaseModel):
    linkedin: str = Field("", max_length=200)
    x: str = Field("", max_length=200)
    instagram: str = Field("", max_length=200)
    github: str = Field("", max_length=200)
    website: str = Field("", max_length=200)


class Join(Profiles):
    ticket: str = Field(max_length=100)
    name: str = Field(min_length=1, max_length=30)
    stuck_on: str = Field(min_length=3, max_length=200)
    made: str = Field("", max_length=200)
    about: str = Field("", max_length=120)             # one badge line, written by AI from their intro
    look: str = Field(min_length=3, max_length=100)    # written by the player about themselves
    look2: str = Field("", max_length=100)
    consent: bool


class Intro(BaseModel):
    ticket: str = Field(max_length=100)
    text: str = Field(min_length=10, max_length=800)


class Badge(Profiles):
    about: str = Field("", max_length=120)


SITES = {"linkedin": ("linkedin.com", "https://www.linkedin.com/in/"), "x": ("x.com|twitter.com", "https://x.com/"),
         "instagram": ("instagram.com", "https://www.instagram.com/"), "github": ("github.com", "https://github.com/")}
NAMES = {"linkedin": "LinkedIn", "x": "X", "instagram": "Instagram", "github": "GitHub", "website": "website"}


def clean_links(p):
    """Turn usernames or pasted links into safe https links, checked against the real site."""
    out = {}
    for kind, label in NAMES.items():
        v = getattr(p, kind).strip()
        if not v:
            continue
        bad = HTTPException(400, f"Check your {label}: use a full link" + ("" if kind == "website" else " or just your username"))
        if kind != "website" and re.fullmatch(r"@?[\w.-]{1,100}", v) and not re.search(r"\.com$", v):
            out[kind] = SITES[kind][1] + v.lstrip("@")
            continue
        v = "https://" + re.sub(r"^https?://", "", v)
        if not re.fullmatch(r"https://([a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}(/[\w.~%@+=&?#/-]*)?", v):
            raise bad
        if kind != "website":
            host = v.split("/")[2].lower()
            if not re.fullmatch(r"([a-z]+\.)?(" + SITES[kind][0].replace(".", r"\.") + ")", host) or not v.split("/", 3)[3:]:
                raise bad
        out[kind] = v
    return out


class Note(BaseModel):
    text: str = Field("", max_length=1000)


class Want(BaseModel):
    days: list[str] = Field(min_length=1, max_length=5)
    parts: list[Literal["morning", "lunch", "afternoon", "evening"]] = Field(min_length=1, max_length=4)
    format: Literal["online", "in person", "either"] = "either"
    calendar: str = Field("", max_length=1000)        # a private link: used once, never stored
    notes: str = Field("", max_length=200)


def name_clue(name):
    first = name.split()[0]
    return f"Their name starts with {first[0].upper()} and has {len(first)} letters"


def ids_of(d, prefix):
    return [k[len(prefix):] for k in d if k.startswith(prefix)]


def handle(a, b):
    """A safe public id for a pair. Player ids are private, so they are never sent to anyone else."""
    return hashlib.sha256(plan.key(a, b).encode()).hexdigest()[:16]


def current(d, t):
    """Everyone t is matched with in this round: their match, plus anyone who joined them."""
    card, out = d.get("h:" + t), []
    if not card:
        return out
    for other, c, met in [(card["target"], card, "done:" + t in d)] + [
            (x, d["h:" + x], "done:" + x in d) for x in card.get("extras", []) if d.get("h:" + x, {}).get("target") == t]:
        if "p:" + other in d:
            out.append({"id": other, "name": d["p:" + other]["name"], "met": met,
                        **{k: c.get(k) for k in ("why", "rarity", "chat")}})
    return out


def save_matches(store, d):
    """Move this round's matches into everyone's connections."""
    n = (d.get("game") or {}).get("round", 0)
    for t in ids_of(d, "p:"):
        seen = d.get("met:" + t, [])
        fresh = [{**c, "round": n} for c in current(d, t) if c["id"] not in [m["id"] for m in seen]]
        if fresh:
            store["met:" + t] = seen + fresh
        for k in ("h:", "found:", "tell:", "done:", "mission:"):
            if k + t in d:
                store.pop(k + t)


def finish(store):
    """End the event. Connections stay, but everything only needed on the day is deleted."""
    d = dict(store.items())
    save_matches(store, d)
    for t in ids_of(d, "p:"):
        store["p:" + t] = {k: d["p:" + t].get(k, "") for k in ("id", "name", "consent")}
        if "prof:" + t in d:
            store.pop("prof:" + t)
    for k in ("scores", "past"):
        if k in d:
            store.pop(k)
    store["game"] = {"state": "ended", "round": (d.get("game") or {}).get("round", 0)}


def new_round(store, people, cards, results, now, minutes=60, speed=1):
    """Save this round's matches to everyone's connections, then show the new ones.
    Returns anyone whose new match left while the agents were working."""
    d = dict(store.items())
    n = (d.get("game") or {}).get("round", 0)
    save_matches(store, d)
    here = {p["id"] for p in people if "p:" + p["id"] in d}
    for p in people:
        if p["id"] in here:
            store["prof:" + p["id"]] = p
            if p["id"] in cards:
                store["h:" + p["id"]] = cards[p["id"]]
    store["scores"] = [r for r in results if r["a"] in here and r["b"] in here]
    past = {tuple(x) for x in d.get("past", [])} | {tuple(sorted((i, c["target"]))) for i, c in cards.items()}
    store["past"] = sorted(past)
    total = len(people) * (len(people) - 1) // 2
    store["game"] = {"state": "live", "round": n + 1, "started": now, "ends": now + minutes * 60 / speed,
                     "speed": speed, "compared": total, "total": total}
    return [i for i in here if i in cards and cards[i]["target"] not in here]


def group(d, t):
    """Everyone linked to t, directly or through someone else."""
    links = [(x, d["h:" + x]["target"]) for x in ids_of(d, "h:") if "p:" + x in d]
    links = [(x, y) for x, y in links if "p:" + y in d]
    seen, grew = {t}, True
    while grew:
        new = {z for x, y in links if x in seen or y in seen for z in (x, y)}
        grew = not new <= seen
        seen |= new
    return seen


def rematch(store, orphans, build, now=time.time):
    """Someone left. Move each person they were matched with to their next-best match.
    build(match, people) writes the cards. Run one at a time so two rematches cannot clash."""
    for t in orphans:
        for _ in range(5):  # try again if the new match also leaves while we are writing
            d = dict(store.items())
            card = d.get("h:" + t)
            if "p:" + t not in d or not card or "done:" + t in d or "p:" + card["target"] in d:
                break
            others = [u for u in ids_of(d, "h:") if u != t and "p:" + u in d]
            if not others:
                store["h:" + t] = {**card, "alone": True}
                break
            found = {frozenset((r["a"], r["b"])): r for r in d.get("scores", [])}
            def match_with(u):
                return found.get(frozenset((t, u))) or {"a": t, "b": u, "score": 0, "reason": "",
                                                        "evidence_a": [], "evidence_b": []}
            mine = group(d, t)
            fits = [u for u in others if len(mine | group(d, u)) <= MAX_GROUP]
            # every group is full: borrow someone nobody else is looking for, and make a new pair
            borrow = not fits
            if borrow:
                wanted = {d["h:" + x]["target"] for x in others}
                fits = [u for u in others if u not in wanted]
            past = {frozenset(x) for x in d.get("past", [])}
            # first anyone already looking for t, then someone new, then people still hunting, then the best score
            u = max(fits, key=lambda u: (d["h:" + u]["target"] == t, frozenset((t, u)) not in past,
                                           "done:" + u not in d,
                                           match_with(u)["score"]))
            people = [d["prof:" + i] for i in ids_of(d, "p:") if "prof:" + i in d]
            cards = build(match_with(u), people)["cards"]
            if not store.get("p:" + t):
                break
            if not store.get("p:" + u):
                continue
            theirs = store.get("h:" + u)
            extras = [x for x in card.get("extras", []) if x != u]
            for k in ("found:", "tell:"):
                if store.get(k + t) is not None:
                    store.pop(k + t)
            if borrow:
                old = store.get("h:" + theirs["target"])
                if old:
                    store["h:" + theirs["target"]] = {**old, "extras": [x for x in old.get("extras", []) if x != u]}
                for k in ("found:", "tell:", "done:", "mission:"):
                    if store.get(k + u) is not None:
                        store.pop(k + u)
                store["h:" + u] = {**cards[u], "extras": [], "started": now(), "rematched": True}
            elif theirs["target"] != t:
                if store.get("p:" + theirs["target"]) or store.get("done:" + u):
                    store["h:" + u] = {**theirs, "extras": [*theirs.get("extras", []), t]}
                else:  # they lost their match too, so pair the two of them up
                    store["h:" + u] = {**cards[u], "extras": theirs.get("extras", []),
                                       "started": now(), "rematched": True}
            store["h:" + t] = {**cards[t], "extras": extras, "started": now(), "rematched": True}
            store["past"] = sorted({tuple(x) for x in store.get("past", [])} | {tuple(sorted((t, u)))})
            break


def make_app(store, web_dir="web", now=time.time, on_orphans=lambda ids: None,
             on_plan=lambda k, context="": None, on_book=lambda k: None, extract=None, summarise=None):
    app = FastAPI()
    web = pathlib.Path(web_dir)
    app.mount("/static", StaticFiles(directory=web / "static"), name="static")

    def player(t):
        p = store.get("p:" + t)
        if not p:
            raise HTTPException(404, "Not in this game")
        return p

    def stage(game, t):
        elapsed = (now() - store.get("h:" + t).get("started", game["started"])) * game.get("speed", 1)
        s = sum(elapsed >= x for x in STAGES) - 1
        if store.get("tell:" + t):
            s = max(s, 2)
        return max(0, s), elapsed

    @app.get("/")
    def phone():
        return FileResponse(web / "phone.html")

    @app.get("/app.webmanifest")
    def manifest(t: str = ""):
        """Makes the page installable. The start address carries the person's own private id, because an
        iPhone keeps a home screen app's storage separate from Safari's."""
        start = "/#" + t if re.fullmatch(r"[\w-]{1,40}", t) else "/"
        return JSONResponse({"name": "Warm Intro", "short_name": "Warm Intro", "id": "/", "start_url": start, "scope": "/",
                             "display": "standalone", "background_color": "#0c2f9e", "theme_color": "#0c2f9e",
                             "icons": [{"src": f"/static/icon-{n}.png", "sizes": f"{n}x{n}", "type": "image/png",
                                        "purpose": use} for n in (192, 512) for use in ("any", "maskable")]},
                            media_type="application/manifest+json", headers={"Cache-Control": "no-store"})

    @app.get("/board")
    def board():
        return FileResponse(web / "board.html")

    # ---- check-in: the code proves you can see the screen in the room, with no location tracking ----
    def sign(text):
        if not store.get("secret"):
            store["secret"] = secrets.token_hex(32)
        return hmac.new(store.get("secret").encode(), text.encode(), hashlib.sha256).hexdigest()

    def code_for(window):
        return "".join("ABCDEFGHJKLMNPQRSTUVWXYZ"[int(x, 16) + (i % 8)] for i, x in enumerate(sign(f"code{window}")[:6]))

    @app.get("/api/code")
    def code():
        return {"code": code_for(int(now() // CODE_SECONDS))}

    @app.get("/qr.svg")
    def qr(request: Request, origin: str):
        if not re.fullmatch(r"https?://[\w.:-]+", origin) or origin.split("//")[1] != request.headers.get("host"):
            raise HTTPException(400, "Wrong address")
        import segno
        out = io.BytesIO()
        segno.make(f"{origin}/?c={code()['code']}", error="m").save(out, kind="svg", scale=8, border=2, dark="#15233a", light="#fff")
        return Response(out.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})

    @app.post("/api/checkin/{c}")
    def checkin(c: str):
        w = int(now() // CODE_SECONDS)
        if not any(hmac.compare_digest(c.strip().upper().encode(), code_for(w - i).encode()) for i in range(3)):
            raise HTTPException(403, "That code has expired. Scan the screen again.")
        until = str(int(now()) + TICKET_SECONDS)
        return {"ticket": until + "." + sign("ticket" + until)}

    def valid(ticket):
        until, _, mark = ticket.partition(".")
        return until.isdigit() and int(until) > now() and hmac.compare_digest(mark.encode(), sign("ticket" + until).encode())

    @app.post("/api/intro")
    def intro(i: Intro):
        """Fills in the card from a short introduction. The text itself is not stored."""
        if not valid(i.ticket):
            raise HTTPException(403, "Scan the code on the event screen to check in")
        tries = "tries:" + hashlib.sha256(i.ticket.encode()).hexdigest()[:16]
        store[tries] = store.get(tries, 0) + 1
        if store.get(tries) > 6 or not extract:
            raise HTTPException(503, "Please fill in the card yourself")
        try:
            return extract(i.text)
        except Exception as e:
            print("Reading the intro failed:", type(e).__name__)
            raise HTTPException(503, "Please fill in the card yourself")

    @app.post("/api/join")
    def join(j: Join):
        if not valid(j.ticket):
            raise HTTPException(403, "Scan the code on the event screen to check in")
        if not j.consent:
            raise HTTPException(400, "Tick the box to take part")
        if (store.get("game") or {}).get("state") == "ended":
            raise HTTPException(409, "This event has finished")
        links = clean_links(j)
        t = secrets.token_urlsafe(12)
        store["p:" + t] = {"id": t, "bio": j.about.strip(), **{k: v.strip() if isinstance(v, str) else v for k, v in j.model_dump().items()
                                        if k not in ("ticket", "about", "linkedin", "x", "instagram", "website")}}
        store["badge:" + t] = {"about": j.about.strip(), "links": links}
        return {"token": t}

    # ---- planning: only for two people who are each other's match and have met ----
    def mates(t, d=None):
        """Everyone t has met, this round or earlier."""
        d = d or dict(store.items())
        return {handle(t, c["id"]): c for c in [*d.get("met:" + t, []), *current(d, t)]
                if c["met"] and "p:" + c["id"] in d}

    def pair_of(t, mid):
        c = mates(t).get(mid)
        return plan.key(t, c["id"]) if c else None

    def plan_view(t, other):
        k = plan.key(t, other)
        if not store.get(f"want:{k}:{t}"):
            return {"status": "ask", "days": [[d, plan.nice(d + "T00:00").split(",")[0]] for d in plan.next_days(now())]}
        p = store.get("plan:" + k) or {"status": "waiting"}
        out = {"status": p["status"], "note": p.get("note", ""), "calendar": "busy" in store.get(f"want:{k}:{t}")}
        if p["status"] in ("proposed", "booked"):
            out.update(when=plan.nice(p["slot"]), format=p["format"], version=p["version"], fallback=p["fallback"],
                       said_yes=store.get(f"ok:{k}:{t}") == p["version"], log=[[who == t, text] for who, text in p["log"]])
        if p["status"] == "booked":
            out.update(link=p["link"], place=plan.where(p), google=plan.google_link(p, names_of(k)))
        return out

    def names_of(k):
        return [(store.get("p:" + i) or {"name": "Someone"})["name"] for i in k.split("~")]

    @app.post("/api/plan/{t}/{mid}")
    def want(t: str, mid: str, w: Want):
        player(t)
        k = pair_of(t, mid)
        if not k:
            raise HTTPException(409, "Meet your match first")
        answers = w.model_dump(exclude={"calendar"})
        slots = plan.free_slots(answers, now())
        if not slots:
            raise HTTPException(400, "Pick at least one day and time")
        if w.calendar.strip():
            try:
                answers["busy"] = diary.busy_slots(w.calendar, slots, plan.LENGTH)
            except diary.CalendarError as e:
                raise HTTPException(400, str(e))
            if len(answers["busy"]) == len(slots):
                raise HTTPException(400, "Your calendar is full at those times. Try more days or times")
        if (store.get("plan:" + k) or {}).get("status") in ("planning", "proposed", "booked"):
            raise HTTPException(409, "Your agents are already on it")
        store[f"want:{k}:{t}"] = answers
        people = k.split("~")
        if all(store.get(f"want:{k}:{i}") for i in people):
            store["plan:" + k] = {"people": people, "status": "planning", "version": 0}
            on_plan(k)
        return {"ok": True}

    @app.post("/api/yes/{t}/{mid}/{version}")
    def yes(t: str, mid: str, version: int):
        player(t)
        k = pair_of(t, mid)
        p = k and store.get("plan:" + k)
        if not p or p["status"] != "proposed" or p["version"] != version:
            raise HTTPException(409, "The plan has changed. Check it again.")
        store[f"ok:{k}:{t}"] = version
        if all(store.get(f"ok:{k}:{i}") == version for i in p["people"]):
            on_book(k)
        return {"ok": True}

    @app.post("/api/redo/{t}/{mid}")
    def redo(t: str, mid: str):
        """Change my answers. Cancels a plan that is not booked yet."""
        player(t)
        k = pair_of(t, mid)
        p = k and store.get("plan:" + k)
        if p and p["status"] in ("planning", "booked"):
            raise HTTPException(409, "That chat is already being arranged")
        if p:
            store.pop("plan:" + k)
        if k and store.get(f"want:{k}:{t}"):
            store.pop(f"want:{k}:{t}")
        return {"ok": True}

    @app.post("/api/move/{t}/{mid}")
    def move(t: str, mid: str):
        """I can't make it any more."""
        me = player(t)
        k = pair_of(t, mid)
        context = k and plan.move(store, k, me["name"])
        if not context:
            raise HTTPException(409, "There is nothing booked to move")
        on_plan(k, context)
        return {"ok": True}

    @app.get("/api/calendar/{t}/{mid}.ics")
    def ics(t: str, mid: str):
        player(t)
        k = pair_of(t, mid)
        p = k and store.get("plan:" + k)
        if not p or p["status"] != "booked":
            raise HTTPException(404, "Nothing booked yet")
        return Response(plan.calendar(p, names_of(k)), media_type="text/calendar",
                        headers={"Content-Disposition": 'attachment; filename="coffee-chat.ics"'})

    # ---- private notes: only the person who wrote them can see them ----
    @app.post("/api/note/{t}/{mid}")
    def note(t: str, mid: str, n: Note):
        player(t)
        c = mates(t).get(mid)
        if not c:
            raise HTTPException(409, "Meet your match first")
        k, text = f"note:{t}:{c['id']}", n.text.strip()
        if not text:
            if store.get(k):
                store.pop(k)
            return {"ok": True}
        used = store.get("notes:" + t, 0) + 1
        store["notes:" + t] = used
        try:
            if used > 40 or not summarise:
                raise RuntimeError("no summary available")
            result = summarise(text, c["name"])
        except Exception as e:
            print("Summary failed, keeping their own words:", type(e).__name__)
            result = {"summary": text, "next": ""}
        if store.get("p:" + t) and store.get("p:" + c["id"]):      # neither has left meanwhile
            store[k] = result
        return {"ok": True}

    # ---- badges: only people you have met can see yours ----
    @app.post("/api/badge/{t}")
    def badge(t: str, b: Badge):
        player(t)
        links = clean_links(b)
        store["badge:" + t] = {"about": b.about.strip(), "links": links}
        if (store.get("game") or {}).get("state") != "ended":     # their agent reads these before its next chats
            store["p:" + t] = {**player(t), "bio": b.about.strip(), "github": links.get("github", ""), "edited": True}
        return {"ok": True}

    @app.get("/api/contact/{t}/{mid}.vcf")
    def contact(t: str, mid: str):
        player(t)
        c = mates(t).get(mid)
        if not c:
            raise HTTPException(404, "You can save people once you have both tapped We've met")
        b = store.get("badge:" + c["id"]) or {"about": "", "links": {}}
        esc = lambda s: re.sub(r"([\\,;])", r"\\\1", " ".join(s.split()))
        day = time.strftime("%d %B %Y", time.gmtime(now()))
        lines = ["BEGIN:VCARD", "VERSION:3.0", f"N:;{esc(c['name'])};;;", f"FN:{esc(c['name'])}"]
        lines += [f"TITLE:{esc(b['about'])}"] if b["about"] else []
        for i, (kind, link) in enumerate(b["links"].items(), 1):
            lines += [f"item{i}.URL:{link}", f"item{i}.X-ABLabel:{NAMES[kind]}"]
        mine = store.get(f"note:{t}:{c['id']}")
        extra = f" {mine['summary']} {mine['next']}" if mine else ""
        lines += [f"NOTE:{esc('Met through Warm Intro, saved ' + day + '. ' + (c['why'] or '') + extra)}", "END:VCARD", ""]
        return Response("\r\n".join(lines), media_type="text/vcard",
                        headers={"Content-Disposition": 'attachment; filename="contact.vcf"'})

    @app.get("/api/me/{t}")
    def me(t: str):
        p = player(t)
        game = store.get("game") or {"state": "lobby"}
        card = store.get("h:" + t)
        d = dict(store.items())
        now_with = current(d, t)
        earlier = [c for c in d.get("met:" + t, []) if "p:" + c["id"] in d] + [c for c in now_with[1:] if c["met"]]
        extra = {"my_badge": d.get("badge:" + t, {"about": "", "links": {}}), "round": game.get("round", 0), "total": d.get("pts:" + t, 0),
                 "round_left": max(0, game["ends"] - now()) if game.get("ends") else None,
                 "connections": [{"mid": handle(t, c["id"]), "name": c["name"], "why": c["why"], "rarity": c["rarity"],
                                  "met": c["met"], "chat": [[who == t, x] for who, x in c["chat"] or []],
                                  "badge": d.get("badge:" + c["id"], {"about": "", "links": {}}) if c["met"] else None,
                                  "note": d.get(f"note:{t}:{c['id']}") if c["met"] else None,
                                  "plan": plan_view(t, c["id"]) if c["met"] else None} for c in reversed(earlier)]}
        if game["state"] != "live" or not card:
            return {"state": {"lobby": "lobby", "live": "next", "ended": "ended"}.get(game["state"], "matching"), "name": p["name"], **extra}
        mate = store.get("p:" + card["target"])
        mine, done = store.get("found:" + t), store.get("done:" + t)
        joining = [x["name"] for x in (store.get("p:" + i) for i in card.get("extras", [])) if x]
        if done:
            return {"state": "found", "mid": handle(t, card["target"]),
                    "note": d.get(f"note:{t}:{card['target']}"),
                    "badge": d.get("badge:" + card["target"], {"about": "", "links": {}}) if mate else None,
                    "plan": plan_view(t, card["target"]) if mate else None, **extra, "name": p["name"], "mate": done["name"], "points": done["points"],
                    "mission_done": bool(store.get("mission:" + t)),
                    "chat": [[who == t, text] for who, text in card.get("chat", [])],
                    "joining": joining, **{k: card[k] for k in ("why", "mission", "rarity")}}
        if not mate:
            return {"state": "alone" if card.get("alone") else "rematching", "name": p["name"], **extra}
        s, elapsed = stage(game, t)
        out = {"state": "hunt", "name": p["name"], **extra, "stage": s, "look": mate.get("look", ""), "check": card["check"],
               "opener": card["opener"], "waiting": bool(mine), "rarity": card["rarity"],
               "points": POINTS[s] + BONUS.get(card["rarity"], 0), "joining": joining, "rematched": bool(card.get("rematched"))}
        if s >= 1: out["look2"], out["name_clue"] = mate.get("look2", ""), name_clue(mate["name"])
        if s >= 2: out["mate"] = mate["name"]
        if s >= 3: out["spot"] = SPOT
        nxt = [x for x in STAGES if x > elapsed]
        out["next_in"] = (nxt[0] - elapsed) / game.get("speed", 1) if nxt else None
        return out

    @app.post("/api/found/{t}")
    def found(t: str):
        player(t)
        game, card = store.get("game"), store.get("h:" + t)
        if not card or game["state"] != "live":
            raise HTTPException(409, "No hunt running")
        if not store.get("found:" + t):
            mate = store.get("p:" + card["target"])
            if not mate:
                raise HTTPException(409, "They have left")
            store["found:" + t] = {"name": mate["name"],
                                   "points": POINTS[stage(game, t)[0]] + BONUS.get(card["rarity"], 0)}
            d = dict(store.items())
            for x in ids_of(d, "h:"):  # a match counts once both sides have tapped Found
                target = d["h:" + x]["target"]
                if t in (x, target) and "found:" + x in d and "found:" + target in d and "done:" + x not in d:
                    store["done:" + x] = d["found:" + x]
                    store["pts:" + x] = d.get("pts:" + x, 0) + d["found:" + x]["points"]
        return {"ok": True}

    @app.post("/api/mission/{t}")
    def mission(t: str):
        player(t)
        if not store.get("done:" + t):
            raise HTTPException(409, "Meet your match first")
        if not store.get("mission:" + t):
            store["mission:" + t] = True
            store["pts:" + t] = store.get("pts:" + t, 0) + MISSION_POINTS
        return {"ok": True}

    @app.post("/api/tell/{t}")
    def tell(t: str):
        player(t)
        store["tell:" + t] = True
        return {"ok": True}

    @app.post("/api/quit/{t}")
    def quit(t: str):
        player(t)
        for k in ("p:", "h:", "prof:", "tell:", "found:", "done:", "pts:", "mission:", "met:", "badge:", "notes:"):
            if store.get(k + t) is not None:
                store.pop(k + t)
        for k in list(dict(store.items())):
            kind, _, rest = k.partition(":")
            if kind == "met":
                store[k] = [c for c in store.get(k) if c["id"] != t]
            if kind == "note" and t in rest.split(":"):
                store.pop(k)
            if kind in ("plan", "want", "ok") and t in rest.split(":")[0].split("~"):
                store.pop(k)
        if store.get("past"):
            store["past"] = [x for x in store["past"] if t not in x]
        if store.get("scores"):
            store["scores"] = [r for r in store["scores"] if t not in (r["a"], r["b"])]
        d = dict(store.items())
        orphans = [x for x in ids_of(d, "h:") if d["h:" + x]["target"] == t and "done:" + x not in d]
        if orphans:
            on_orphans(orphans)
        return {"ok": True}

    @app.get("/api/board")
    def board_data():
        """Public screen: never shows who is hunting whom until both have tapped Found."""
        d = dict(store.items())
        game = d.get("game") or {"state": "lobby"}
        ids = sorted(k[2:] for k in d if k.startswith("p:"))
        n = {t: i for i, t in enumerate(ids)}
        links = []
        for t in ids:
            for c in [*d.get("met:" + t, []), *current(d, t)]:
                if c["met"] and c["id"] in n:
                    link = sorted([n[t], n[c["id"]]])
                    if link not in [x["pair"] for x in links]:
                        links.append({"pair": link, "why": c["why"], "rarity": c["rarity"], "round": c.get("round", 999)})
        links.sort(key=lambda x: x["round"])
        return {"state": game["state"], "round": game.get("round", 0),
                "round_left": max(0, int(game["ends"] - now())) if game.get("ends") else None, "people": [d["p:" + t]["name"] for t in ids],
                "compared": game.get("compared", 0), "total": game.get("total", 0),
                "chats": game.get("chats", 0), "chat_total": game.get("chat_total", 0), "links": links,
                "top": sorted(([d["p:" + t]["name"], d["pts:" + t]] for t in ids if d.get("pts:" + t)),
                              key=lambda x: -x[1])[:5]}

    return app
