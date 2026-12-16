"""modal deploy modal_app.py                     put the game online
modal run modal_app.py::start                  set the agents talking and begin one round
modal run modal_app.py::start --rounds 4 --minutes 60     a new match every hour for 4 hours
modal run modal_app.py::start --speed 24       same, but hints that take 8 minutes take 20 seconds
modal run modal_app.py::test                   try the agents on made-up people
modal run modal_app.py::finish                 end the event, people keep their connections
modal run modal_app.py::reset                  delete all player data"""
import json, time
from itertools import combinations
import modal
import quest

app = modal.App("warm-intro")
store = modal.Dict.from_name("warm-intro", create_if_missing=True)
base = modal.Image.debian_slim(python_version="3.12").pip_install("anthropic", "httpx", "networkx", "fastapi", "segno", "tzdata", "icalendar", "recurring-ical-events")
image = base.add_local_python_source("quest", "game", "plan", "diary").add_local_dir("web", "/web")
claude = modal.Secret.from_name("anthropic-secret", required_keys=["ANTHROPIC_API_KEY"])


@app.function(image=image)
@modal.concurrent(max_inputs=50)
@modal.asgi_app()
def web():
    import game
    return game.make_app(store, "/web", on_orphans=lambda ids: rematch.spawn(ids),
                         on_plan=lambda k, context="": make_plan.spawn(k, context), on_book=lambda k: book.spawn(k), extract=lambda text: extract_intro.remote(text),
                         summarise=lambda text, mate: summarise_chat.remote(text, mate))


@app.function(image=image, secrets=[claude], max_containers=10, timeout=30, scaledown_window=600)
@modal.concurrent(max_inputs=10)
def extract_intro(text):
    """Stays warm for 10 minutes, so people checking in together are not kept waiting."""
    return quest.extract_intro(text)


@app.function(image=image, secrets=[claude], max_containers=10, timeout=30)
@modal.concurrent(max_inputs=10)
def summarise_chat(text, mate):
    return quest.summarise_chat(text, mate)


@app.function(image=image, secrets=[claude], max_containers=20, timeout=180, retries=1)
def compare_pair(a, b):
    return quest.compare_pair(a, b)


@app.function(image=image, secrets=[claude], max_containers=20, timeout=300, retries=1)
def agent_chat(a, b):
    """One container per conversation: two personal agents talk, then vote."""
    return quest.agent_chat(a, b)


@app.function(image=image, secrets=[claude], timeout=400, retries=1)
def build_hunt(match, people):
    return quest.build_hunt(match, people)


@app.function(image=image, secrets=[claude], max_containers=1, timeout=900)
def rematch(orphans):
    """One container, one job at a time, so two people leaving at once cannot clash."""
    import game

    def build(match, people):
        try:
            if not match.get("chat"):              # let these two agents talk before introducing them
                who = {p["id"]: p for p in people}
                match = quest.agent_chat(who[match["a"]], who[match["b"]])
            return quest.build_hunt(match, people, tries=1)   # they are waiting, so be quick
        except Exception as e:
            print("Claude failed, using plain cards:", e)
            return quest.fallback_hunt(match)

    game.rematch(store, orphans, build)


@app.function(image=image, secrets=[claude], max_containers=20, timeout=300)
def make_plan(k, context=""):
    """One container per pair: two agents find a time for a coffee chat."""
    import plan
    plan.make_plan(store, k, time.time(), context)


@app.function(image=image, max_containers=1, timeout=60)
def book(k):
    """One at a time, so nobody is ever double-booked."""
    import plan
    plan.book(store, k, time.time(), replan=lambda k: make_plan.spawn(k))


def run_agents(people, progress=lambda **k: None, known=(), past=()):
    by_id = {p["id"]: p for p in people}
    names = {p["id"]: p["name"] for p in people}

    old = {frozenset((r["a"], r["b"])): r for r in known if r["a"] in by_id and r["b"] in by_id}
    pairs = [(a, b) for a, b in combinations(people, 2) if frozenset((a["id"], b["id"])) not in old]
    gone = {frozenset(x) for x in past}
    print(f"{len(people)} personal agents ready. Quick scan of {len(pairs)} pairs...")
    results, failed = [], 0
    for i, (pair, r) in enumerate(zip(pairs, compare_pair.starmap(pairs, return_exceptions=True))):
        if isinstance(r, Exception):
            print("  one pair failed:", r)
            r, failed = quest.no_match(*pair), failed + 1
        results.append(r)
        progress(compared=i + 1, total=len(pairs))
    if pairs and failed == len(pairs):
        raise SystemExit("Every comparison failed. Check the API key and the error above.")

    results = list(old.values()) + results
    fresh = [r for r in results if frozenset((r["a"], r["b"])) not in gone]
    talked = {(r["a"], r["b"]) for r in results if "chat" in r}
    talks = [t for t in quest.shortlist(fresh) if t not in talked]
    print(f"\n{len(talks)} agent-to-agent conversations, running in parallel on Modal...")
    chats = []
    for i, c in enumerate(agent_chat.starmap([(by_id[a], by_id[b]) for a, b in talks],
                                             order_outputs=False, return_exceptions=True)):
        progress(compared=len(pairs), total=len(pairs), chats=i + 1, chat_total=len(talks))
        if isinstance(c, Exception):
            print("  one conversation failed:", c)
            continue
        chats.append(c)
        a, b = c["a"], c["b"]
        print(f"\n  {names[a]}'s agent votes {c['votes'][a]}, {names[b]}'s agent votes {c['votes'][b]}")
        for who, text in c["chat"]:
            print(f"    {names[who]}'s agent: {text}")
    results = quest.merge_chats(results, chats)
    matches, extras = quest.choose_matches(results, past)
    todo = matches + extras
    cards, log = {}, []
    for m, h in zip(todo, build_hunt.starmap([(m, people) for m in todo], return_exceptions=True)):
        if isinstance(h, Exception):
            print(f"  hunt failed for {names[m['a']]} + {names[m['b']]}, using plain cards: {h}")
            h = quest.fallback_hunt(m)
        for pid, card in h["cards"].items():
            if pid in cards:                       # already paired, so the odd person joins them
                cards[pid].setdefault("extras", []).append(card["target"])
            else:
                cards[pid] = card
        log.append({"pair": [names[m["a"]], names[m["b"]]], **h})
        print(f"\n[{quest.rarity(m['score'])} {m['score']}] {names[m['a']]} + {names[m['b']]}"
              f"  ({len(h['rejected'])} drafts rejected)")
        for pid, c in h["cards"].items():
            print(f"  {names[pid]} checks: {c['check']}\n    says: {c['opener']}")
        print(f"  Why: {c['why']}\n  Mission: {c['mission']}\n  Stranger test: {'PASS' if c['passed'] else 'FAIL'}")
    json.dump(log, open("results.json", "w"), indent=2)
    return cards, results


@app.local_entrypoint()
def start(rounds: int = 1, minutes: float = 60, speed: float = 1.0):
    """Keep this running (and your laptop awake) until the last round has started."""
    import game
    for n in range(rounds):
        before = store.get("game") or {"state": "lobby"}
        if before["state"] == "live" and before.get("ends"):
            # work out the next matches just before this round ends, so nobody is left waiting
            lead = min(150, minutes * 60 / speed / 4)
            time.sleep(max(0, before["ends"] - lead - time.time()))
        d = dict(store.items())
        players = [v for k, v in d.items() if k.startswith("p:")]
        if len(players) < 2:
            raise SystemExit(f"Only {len(players)} checked in. You need at least 2.")
        first = before["state"] != "live"
        progress = (lambda **k: store.put("game", {**before, "state": "matching", **k})) if first else (lambda **k: None)
        progress(compared=0, total=0)
        try:
            people = [d.get("prof:" + p["id"]) if d.get("prof:" + p["id"]) and not p.get("edited") else quest.read_profile(p)
                      for p in players]
            for p in players:
                now_p = store.get("p:" + p["id"])
                if p.get("edited") and now_p == p:         # read it, so no need to read it again next round
                    store["p:" + p["id"]] = {**p, "edited": False}
            for p in people:
                if p["note"]:
                    print(f"  {p['name']}: {p['note']}")
            cards, results = run_agents(people, progress, d.get("scores", []), d.get("past", []))
        except BaseException:
            if first:
                store["game"] = before
            raise
        if not cards:
            print("Everyone has now been matched with everyone.")
            return
        if not first:
            time.sleep(max(0, before["ends"] - time.time()))
        orphans = game.new_round(store, people, cards, results, time.time(), minutes, speed)
        if orphans:
            rematch.remote(orphans)
        print(f"\nRound {store['game']['round']} is live!")


@app.local_entrypoint()
def test():
    people = [quest.read_profile({**p, "id": str(i), "consent": True})
              for i, p in enumerate(json.load(open("sample_people.json")))]
    run_agents(people)


@app.local_entrypoint()
def finish():
    import game
    game.finish(store)
    print("Event over. People can still open the same page to see their connections.")


@app.local_entrypoint()
def reset():
    store.clear()
    print("All player data deleted.")
