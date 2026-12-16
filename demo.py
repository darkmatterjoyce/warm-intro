"""Preview the screens with no accounts or AI:  python demo.py          (a round in progress)
                                            python demo.py lobby    (check-in with the QR code)
Everything here is made up and pre-written. Do not present it as real agent output."""
import json, pathlib, re, sys, threading, time, game, plan, quest
from itertools import combinations
store = {}
for i, p in enumerate(json.loads((pathlib.Path(__file__).parent / "sample_people.json").read_text())):
    store[f"p:{i}"] = {**p, "id": str(i), "consent": True}
W = "One of you is dealing with Bluetooth dropouts, and the other has already fixed the same problem."
M = "Find the line in the reconnect code that makes the difference, then explain it in one sentence."
C = [["0", "My person builds playful ESP32 things, and lately they are fighting Bluetooth dropouts. What does yours make?"],
     ["1", "A rover driven by a game controller. It had the same dropouts until they fixed the reconnect code."],
     ["0", "That is exactly the problem. Would your person enjoy talking it through?"],
     ["1", "Yes. They also want help making a terminal demo friendlier, and yours clearly has a sense of humour."]]
store["h:0"] = dict(chat=C, target="1", why=W, mission=M, score=92, rarity="Legendary", passed=True,
    check="Did you build a rover that runs off a game controller?",
    opener="Hi! I heard you built a rover you drive with a game controller, which sounds so fun. I've been playing with ESP32s too. What made you want to build it?")
store["h:1"] = dict(chat=C, target="0", why=W, mission=M, score=92, rarity="Legendary", passed=True,
    check="Did you build the plant waterer that sends texts?",
    opener="Hi! Are you the one whose basil sends guilt-trip texts? I love that. I build silly ESP32 things too. What does it say when you forget it?")
store["game"] = {"state": "live", "round": 1, "started": time.time() + 5, "ends": time.time() + 3600, "speed": 16, "compared": 15, "total": 15}
store["scores"] = [dict(a=str(a), b=str(b), score=40 + a + b, reason="Sample reason: you could test each other's projects.",
                        evidence_a=[], evidence_b=[]) for a, b in combinations(range(6), 2)]
for a, b in (("2", "3"), ("4", "5")):
    for i, c in quest.fallback_hunt(dict(a=a, b=b, score=50, reason=""))["cards"].items():
        store["h:" + i] = c


def on_orphans(ids):   # the pause stands in for the agents writing new cards
    threading.Timer(3, game.rematch, (store, ids, lambda m, people: quest.fallback_hunt(m))).start()


def scripted(prompt, model=None):   # a pre-written stand-in for the two agents
    if "Your person can do this." in prompt:
        return {"say": "That works for my person. Let's book it.", "action": "accept"}
    diary = json.loads(prompt.split("free at: ")[1].split("\n")[0])
    formats = json.loads(prompt.split("happy with: ")[1].split(". Their note")[0])
    turn = prompt.count("You: ")
    times = [(d, t) for d in diary for t in diary[d]]
    day, time_ = times[(len(times) // 3 + turn * 7) % len(times)]
    first = "nothing" in prompt.split("Conversation:")[1].lower()
    return {"say": "How about this one? It leaves the rest of their day clear." if first
            else "My person can't do that one. Could this work instead?",
            "action": "propose", "day": day, "time": time_, "format": "online" if "online" in formats else formats[0]}


def simple_extract(text):   # a rule-based stand-in for the AI, so the preview works with no key
    time.sleep(1)
    find = lambda p: (re.findall(p + r"\s+([^.,;!]+?)(?=\s+(?:but|and I)\b|[.,;!]|$)", text, re.I) or [""])[0].strip()
    card = {"name": find(r"\b(?:my name is|I'm|I am|this is)").split(" ")[0][:30],
            "stuck_on": find(r"(?:stuck on|help with|looking for|struggling with)")[:200],
            "made": find(r"(?:good at|can help with|I build|I make|I've made)")[:200],
            "look": find(r"(?:wearing|I'm in|spot me by|look for)")[:100]}
    work = find(r"(?:I study|I'm studying|I work in|I work on)")
    card["about"] = f"Works on {work}" if work and "stud" not in text.lower() else f"Studying {work}" if work else ""
    vague = {"made": f"Nice! What's something you've made or fixed with {card['made']}?"} if len(card["made"].split()) == 1 else {}
    return {**card, "ask": quest.follow_ups(card, vague)}


def simple_summary(text, mate):   # a rule-based stand-in for the AI
    parts = [p.strip() for p in re.split(r"[.!?\n]+|,\s*(?=I\b)", text) if p.strip()]
    todo = [p for p in parts if re.search(r"\b(send|email|share|follow up|meet|call|introduce|show)\b", p, re.I)]
    rest = [p for p in parts if p not in todo[:1]]
    return {"summary": ". ".join(rest or parts) + ".", "next": todo[0] if todo else ""}


def on_plan(k, context=""):
    threading.Timer(3, plan.make_plan, (store, k, time.time(), context, scripted)).start()


def on_book(k):
    plan.book(store, k, time.time(), on_plan)


store["past"] = [["0", "1"], ["2", "3"], ["4", "5"]]


store["badge:0"] = {"about": "Builds plants that text you back", "links": {"linkedin": "https://www.linkedin.com/in/example-asha"}}
store["badge:1"] = {"about": "Robotics student, makes rovers", "links": {"linkedin": "https://www.linkedin.com/in/example-ben", "github": "https://github.com/example-ben", "website": "https://example.com/ben"}}


def next_round():
    people = [store.get("prof:" + p["id"]) or {"id": p["id"], "name": p["name"], "clues": {}}
              for k, p in list(store.items()) if k.startswith("p:")]
    pairs, extras = quest.choose_matches(store["scores"], store["past"])
    cards = {}
    for m in pairs + extras:
        for i, c in quest.fallback_hunt(m)["cards"].items():
            if i in cards:
                cards[i].setdefault("extras", []).append(c["target"])
            else:
                cards[i] = c
    game.new_round(store, people, cards, store["scores"], time.time(), 60, 16)


def build(web_dir="web"):
    app = game.make_app(store, web_dir, on_orphans=on_orphans, on_plan=on_plan, on_book=on_book,
                        extract=simple_extract, summarise=simple_summary)

    @app.get("/next")             # preview only: skip to the next hourly match
    def skip():
        next_round()
        return "New round. Look at the phones."

    @app.get("/finish")           # preview only: end the event
    def end():
        game.finish(store)
        return "Event over. Look at the phones."

    return app


if __name__ == "__main__":
    import uvicorn
    here = "http://localhost:8000"
    if "lobby" in sys.argv:
        store.clear()
        print(f"Open the board, then use its code to check in: {here}/board")
    else:
        print(f"Asha's phone: {here}/#0\nBen's phone:  {here}/#1\nBoard: {here}/board")
        print(f"New round: {here}/next\nEnd of event: {here}/finish")
    uvicorn.run(build(), port=8000, log_level="warning")
