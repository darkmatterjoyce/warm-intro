"""Reads busy times from a person's private calendar link (Google, Outlook or iCloud).

The link opens their whole calendar, so it is used once and never stored, logged or shown to an AI.
Only the half-hour slots that are taken are kept: no titles, places or guests."""
import datetime as dt, re
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo
import httpx

LONDON = ZoneInfo("Europe/London")
HOSTS = r"calendar\.google\.com|outlook\.office365\.com|outlook\.office\.com|outlook\.live\.com|([a-z0-9-]+\.)*icloud\.com"
MAX_BYTES = 8_000_000


class CalendarError(Exception):
    pass


def checked(url):
    """Only real calendar sites, over https, on the normal port."""
    u = urlsplit(re.sub(r"^webcals?://", "https://", url.strip()))
    try:
        ok = u.scheme == "https" and re.fullmatch(HOSTS, (u.hostname or "").lower()) and u.port in (None, 443) and not u.username
    except ValueError:
        ok = False
    if not ok:
        raise CalendarError("Use a private calendar link from Google, Outlook or iCloud")
    return u.geturl()


def download(url):
    try:
        with httpx.Client(timeout=12, follow_redirects=False) as http:
            for _ in range(4):
                with http.stream("GET", checked(url)) as r:
                    if r.is_redirect:
                        url = urljoin(url, r.headers.get("location", ""))
                        continue
                    if r.status_code != 200:
                        break
                    data = b""
                    for chunk in r.iter_bytes():
                        data += chunk
                        if len(data) > MAX_BYTES:
                            raise CalendarError("That calendar is too big to read here")
                    return data
    except httpx.HTTPError:
        pass
    raise CalendarError("Couldn't open that calendar. Check that you copied the whole private link")


def aware(x):
    if not isinstance(x, dt.datetime):               # an all-day event
        x = dt.datetime.combine(x, dt.time())
    return x if x.tzinfo else x.replace(tzinfo=LONDON)


def busy_slots(url, slots, length=30, get=download):
    """Which of these slots clash with something in the calendar? Includes repeating events."""
    import icalendar, recurring_ical_events
    if not slots:
        return []
    data = get(url)
    begin = {s: dt.datetime.fromisoformat(s).replace(tzinfo=LONDON) for s in slots}
    try:
        events = recurring_ical_events.of(icalendar.Calendar.from_ical(data), skip_bad_series=True).between(
            min(begin.values()), max(begin.values()) + dt.timedelta(minutes=length))
        taken = []
        for e in events:
            if str(e.get("TRANSP", "")).upper() == "TRANSPARENT" or str(e.get("STATUS", "")).upper() == "CANCELLED":
                continue                             # marked as free, or called off
            taken.append((aware(e.start), aware(e.end)))
    except Exception:
        raise CalendarError("That link didn't contain a calendar. Look for the one ending in .ics") from None
    return [s for s, a in begin.items() if any(a < end and a + dt.timedelta(minutes=length) > start for start, end in taken)]
