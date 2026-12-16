# Warm Intro

**Built at the Pre-Christmas Hack (Imperial, 16 December 2026) with Claude and Modal.**

- **General (Modal):** every agent conversation runs in its own Modal container
- **1soul Agent Integration:** two agents check their people's diaries and agree a coffee chat
- **Matchmaker Agent:** finds two people who should meet, says why, and writes a first message that only fits them

**Try it now:** download `test_drive.html` and open it in a browser. It uses made-up people and simple rules, not live AI.

**Status:** working prototype. It has been tested with stand-in AI replies, and not yet at a live event.

Networking gives you a room full of strangers. This gives you the one person you should talk to, and a reason.

People opt in with what they are stuck on, something they have made, and optionally their public GitHub.
Scanning the QR code on the event screen checks them in and gives them a personal agent.

1. Modal runs a quick scan of every pair in parallel.
2. Each person's agent holds real conversations with its most promising matches. Each conversation runs in
   its own Modal container. An agent only knows its own person, so it has to ask and share to learn more.
3. Both agents vote separately. The lower vote counts twice, so both sides have to be keen.
4. The whole room is paired up so that nobody is left out. You see
how to spot your person (in their own words), a name clue after 3 minutes, their first name after 6, and a
meeting spot after 8.

Each opening line must pass a stranger test: another agent sees only the line and a shuffled line-up, and
has to work out who says it to whom. If it cannot, the line is rejected and rewritten.

If someone leaves, their match is moved to their next-best match automatically, in groups of up to 4.

Meeting sooner and rarer connections score more (Common, Rare, Epic, Legendary, or Wildcard). Finishing the
15-minute mission earns 50 more, and a live leaderboard shows the top five.

## Rounds
At a long event, everyone gets a new match every hour. The last one is saved to their connections, and nobody is
given the same person twice. People can check in late and join the next round.

## Private notes
After meeting someone you can jot down what you talked about, and AI turns it into a short summary and next step. Only
the person who wrote it can see it. It stays with the connection and goes into the saved contact.

## Badges and after the event
Each person can make a small intro badge with one line and their profiles (LinkedIn, GitHub, X, Instagram, website). Only people they have met can see it. Anyone you
have met can be saved straight to your phone's contacts. `finish` ends the event: clues and answers are deleted, and
connections stay on the same page. Modal deletes unused entries after 7 days, so saving contacts is the permanent copy.

## Coffee chats (1soul Agent Integration)
Two people who have met can ask their agents to book a 30-minute coffee chat, online or in person. Each agent only sees
its own person's diary, so the two have to negotiate. Code checks every suggestion and stops double-booking. Nothing is
booked until both people say yes. They then get a working video link (Jitsi Meet) or a public meeting point, plus a
calendar invite. If someone can't make it, the agents find a new time and ask both people again.

**Linking a calendar (optional):** someone can paste their private Google, Outlook or iCloud calendar link. `diary.py`
reads it once, keeps only which half hours are taken, and throws the link away. Titles, places and guests are never
stored or shown to an AI. The calendar invite is added by each person. Nothing is written to their calendar automatically.

## Test drive
Open `test_drive.html` in any browser to try every feature with made-up people. It uses the real screens with a
pretend server and simple rules, not AI. Rebuild it after changing a screen with `python build_test_drive.py`.

## On your phone
It is a web app that installs to the home screen, with no app store needed. It needs a public https address, which
`modal deploy` gives you. Without a Claude key, `modal deploy phone_preview.py` puts the sample version online.

## Run
    pip install modal anthropic httpx networkx fastapi uvicorn segno icalendar recurring-ical-events
    python demo.py                              # preview the screens, pre-written sample text
    modal setup                                 # then add a secret named anthropic-secret (ANTHROPIC_API_KEY)
    modal run modal_app.py::test                # try the agents on made-up people
    modal deploy modal_app.py                   # prints the link people join with; add /board for the big screen
    modal run modal_app.py::start               # begin one round
    modal run modal_app.py::start --rounds 4 --minutes 60    # a new match every hour
    modal run modal_app.py::finish              # end the event, people keep their connections
    modal run modal_app.py::reset               # delete all player data

## Safety
Opt-in, one room, 8 minutes, leave any time. The check-in code changes every minute, which shows you can see the
screen in the room without any location tracking; people choose how they can be spotted, and the AI never describes anyone.
