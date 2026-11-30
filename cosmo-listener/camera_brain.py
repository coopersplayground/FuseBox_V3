#!/usr/bin/env python3
"""Camera sense answers for cosmo-listener (v3).

Cameras are a first-class sense in V3. The board server already polls
Frigate on Server 2 and turns person and face-recognition events into
board cards (source "frigate", kind "person"). This module answers
"who" questions straight from that live local state, with no model
call in the path: who is in the shop, who pulled into the driveway,
who was seen last, is anyone outside.

Returns a short spoken answer string, or None when the command is not
a camera-person question or the board state cannot be read (the caller
then falls through to the cloud brain, as usual).
"""
import json
import re
import time
import urllib.request

STATE_URL = "http://127.0.0.1:3180/api/state"

# A command is a camera-person question when it asks who / anyone and
# names a place the cameras watch, or asks who was seen / recognized
# in general. Plain "show me the shop cam" is NOT here: the phrase
# router already puts the feed on screen for those.
PLACE_WORDS = {
    "shop": "Shop Cam",
    "lab": "Shop Cam",
    "workshop": "Shop Cam",
    "driveway": "Driveway Cam",
    "outside": None,
    "door": None,
}
WHO_STARTS = ("who", "is anyone", "is anybody", "was anyone", "was anybody",
              "anyone", "anybody", "did anyone", "did anybody",
              "has anyone", "has anybody", "when was", "when did")


def _is_camera_question(command):
    t = " " + re.sub(r"[^a-z0-9 ]", " ", command.lower()) + " "
    if "camera" in t or " cam " in t:
        if any(t.strip().startswith(w) for w in WHO_STARTS) or " who " in t:
            return True, None
    if any(t.strip().startswith(w) for w in WHO_STARTS):
        for word, cam in PLACE_WORDS.items():
            if " " + word + " " in t or t.strip().endswith(word):
                return True, cam
        if " seen " in t or " recognized " in t or " recognised " in t:
            return True, None
        if " here " in t or t.strip().endswith("here"):
            return True, None
    if "pulled in" in t or "pulled into" in t:
        return True, "Driveway Cam"
    return False, None


def _person_cards(state):
    out = []
    for c in state.get("cards", []) or []:
        if c.get("source") == "frigate" or c.get("kind") == "person":
            out.append(c)
    out.sort(key=lambda c: c.get("time") or 0, reverse=True)
    return out


def _who_and_where(card):
    title = str(card.get("title") or "")
    body = str(card.get("body") or "")
    name = ""
    cam = ""
    m = re.match(r"(.+?)\s+-\s+(.+)$", title)
    if m:
        name, cam = m.group(1).strip(), m.group(2).strip()
    if not name and body:
        m = re.search(r"recognized ([A-Za-z ]+?) at", body)
        if m:
            name = m.group(1).strip()
    return name, cam


def _ago(ts_ms):
    if not ts_ms:
        return ""
    secs = max(0, int(time.time() - ts_ms / 1000))
    if secs < 90:
        return "just now"
    mins = secs // 60
    if mins < 60:
        return "%d minutes ago" % mins
    hrs = mins // 60
    if hrs < 24:
        return "%d hour%s ago" % (hrs, "s" if hrs != 1 else "")
    return "%d days ago" % (hrs // 24)


def try_answer(command):
    """Short spoken answer about who the cameras have seen, or None."""
    is_q, want_cam = _is_camera_question(command)
    if not is_q:
        return None
    try:
        with urllib.request.urlopen(STATE_URL, timeout=4) as r:
            state = json.loads(r.read())
    except Exception:
        return None
    cards = _person_cards(state)
    if want_cam:
        cards = [c for c in cards
                 if want_cam.lower() in str(c.get("title") or "").lower()
                 or want_cam.lower() in str(c.get("body") or "").lower()] or cards
    if not cards:
        where = (" at the " + want_cam.replace(" Cam", "").lower()) if want_cam else ""
        return "No one has been recognized by the cameras%s recently." % where
    name, cam = _who_and_where(cards[0])
    when = _ago(cards[0].get("time"))
    if name and name.lower().startswith("unknown") and cam:
        ans = "Someone was seen at the %s %s, not recognized yet." % (cam, when)
    elif name and cam:
        ans = "%s was seen at the %s %s." % (name, cam, when)
    elif name:
        ans = "%s was the last person the cameras recognized, %s." % (name, when)
    else:
        ans = "The last camera event was: %s, %s." % (
            str(cards[0].get("title") or "a person"), when)
    # Add the previous distinct sighting when there is one, briefly.
    seen = {name}
    for c in cards[1:]:
        n2, cam2 = _who_and_where(c)
        if n2 and n2 not in seen and not n2.lower().startswith("unknown"):
            ans += " Before that, %s at the %s %s." % (n2, cam2, _ago(c.get("time")))
            break
    return ans


if __name__ == "__main__":
    import sys
    print(json.dumps(try_answer(" ".join(sys.argv[1:]))))
