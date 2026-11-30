#!/usr/bin/env python3
"""Local-first chat tiers for cosmo-listener (v2).

Tier 1 (snappy): a direct call to the warm 35B model on the household
server (Ollama), with a deliberately lean context: a short system
prompt, the board-state digest when the question is about the board,
and the last few turns of THIS conversation. No memory files, no RAG.
Warm, a call like this answers in well under a second.

Tier 2 (deep): when Tier 1 cannot answer, because it needs the
household's personal memory, past conversations, or heavier reasoning,
the listener first speaks a short filler line ("Let me think about
that for a second.") and then asks the offline Cosmo service on the
same server, which carries the full context plus RAG and routes to a
deep model when needed. The reply is spoken when it lands.

Escalation triggers:
  - a personal-data keyword pre-check (names, mail, calendar, texts),
  - the Tier 1 model replying with exactly NEEDS_MEMORY,
  - the Tier 1 endpoint being unreachable (deep tier is the fallback).

Returns None when neither tier can answer, and the caller falls
through to the cloud session exactly as before.
"""
import json
import re
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE_DIR = BASE / "state"
SESSION_FILE = STATE_DIR / "offline-session.txt"

DEFAULTS = {
    "local_chat_url": "http://192.0.2.10:11434",
    "local_chat_model": "frob/qwen3.5-instruct:35b",
    "offline_url": "http://192.0.2.10:3220",
    "filler_text": "Let me think about that for a second.",
}

SYSTEM = (
    "You are Cosmo, the voice of the Fuse Box in this house. Keep answers short and spoken: "
    "one or two plain sentences, no lists, no markdown, no code. "
    "If a STATE section is included below, questions about the board, weather, calendar, or unread "
    "counts must be answered ONLY from that STATE. "
    "Answer general knowledge questions directly. Never mention STATE, scope, data sources, or "
    "where an answer comes from; just give the answer. "
    "If answering would need the family's personal memory, past conversations, the contents of "
    "emails or messages, or careful multi-step reasoning, reply with exactly NEEDS_MEMORY and "
    "nothing else. Never guess at personal facts."
)

# Phrases that almost always need the deep tier's memory. Checked before
# Tier 1 so personal questions do not waste a fast-but-blind call.
DEEP_FIRST = [
    "remember", "my email", "my mail", "my calendar", "my messages", "my texts",
    "my schedule", "who emailed", "who texted", "who messaged", "who called",
    "did i get", "did i receive", "do i have any", "what did i", "what did we",
    "child a", "child b", "child c", "partner", "my wife", "my husband",
    "my son", "my daughter", "my mom", "my mother", "my dad", "my father",
    "summarize", "summarise", "draft", "write an email", "write a message",
    "plan ", "compare", "should i", "remind me what",
    "server 1", "server 2", "server 3", "server one", "server two",
    "server three", "status of server", "server status", "example",
    "offline cosmo", "the box",
]

# Tier 1 replies that admit it does not know. These escalate to the deep
# tier instead of being spoken: the fast model does not always emit the
# NEEDS_MEMORY token, so its plain-words refusals are matched here.
DONT_KNOW = [
    "i don't have", "i do not have", "don't have any information",
    "don't have that information", "i don't know", "no information about",
    "not in the current", "not in my current", "i can't find",
    "i cannot find", "i'm not sure", "unable to find",
    "no record of", "isn't in my", "is not in my",
]

_history = []  # last few Tier 1 turns: [{role, content}]


def _cfg():
    c = dict(DEFAULTS)
    try:
        c.update(json.loads((BASE / "config.json").read_text()))
    except Exception:
        pass
    return c


def _post(url, payload, timeout):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def needs_deep_first(command):
    t = " " + command.lower() + " "
    return any(k in t for k in DEEP_FIRST)


def _digest():
    try:
        import spark
        with urllib.request.urlopen(spark.STATE_URL, timeout=4) as r:
            state = json.loads(r.read())
        return spark.build_digest(state)
    except Exception:
        return ""


# Questions about what is on the dashboard itself: the board's own state
# (inbox, texts, calendar, lists) is the source of truth, not memory.
BOARD_FIRST = [
    "email", "e-mail", "inbox", "gmail", "mail",
    "text message", "my texts", "sms", "messenger", "message from",
    "calendar", "schedule", "appointment", "what's on today",
    "shopping list", "grocery", "to do list", "to-do", "todo list",
    "on the board", "on my board", "dashboard",
]

BOARD_SYSTEM = (
    "You are Cosmo, the voice of the Fuse Box. The BOARD section below is the "
    "dashboard's own data: emails, text messages, calendar, and lists. Answer "
    "from it. If asked to read an email or message, read it out: who it is "
    "from, the subject if there is one, then the message text, skipping "
    "signatures, quoted history, tracking links, and URLs. The text and "
    "messenger entries show each conversation's latest message; report and "
    "read those as the latest messages. Never say you lack access to a "
    "phone or an app; the BOARD data is what you have, so use it. For other "
    "questions give one or two plain sentences. No lists, no markdown. "
    "If the answer is not in the BOARD data, reply with exactly NEEDS_MEMORY "
    "and nothing else."
)


def needs_board_first(command):
    t = " " + command.lower() + " "
    return any(k in t for k in BOARD_FIRST)


def _clean(text, cap):
    text = re.sub(r"<[^>]+>", " ", str(text or ""))
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:cap]


def _board_context():
    """Dashboard data for voice answers, built from the board's state."""
    try:
        import spark
        with urllib.request.urlopen(spark.STATE_URL, timeout=4) as r:
            s = json.loads(r.read())
    except Exception:
        return ""
    out = []
    emails = ((s.get("inbox") or {}).get("emails")) or []
    if emails:
        out.append("EMAILS, newest first (the first one is the latest email):")
        for i, e in enumerate(emails[:6]):
            tag = "THE LATEST EMAIL. " if i == 0 else ""
            out.append("- %sFrom %s | %s | Subject: %s | %s" % (
                tag, _clean(e.get("from"), 60), _clean(e.get("date"), 24),
                _clean(e.get("subject"), 90), _clean(e.get("snippet"), 160)))
        body = _clean(emails[0].get("body"), 1100)
        if body:
            out.append("NEWEST EMAIL FULL TEXT: " + body)
    for key, label in (("sms", "TEXT MESSAGES"), ("messenger", "MESSENGER")):
        threads = ((s.get(key) or {}).get("threads")) or []
        if threads:
            out.append(label + ", newest first:")
            for t in threads[:5]:
                out.append("- %s | %s | %s" % (
                    _clean(t.get("name"), 40), _clean(t.get("time"), 20),
                    _clean(t.get("snippet"), 140)))
    from datetime import datetime
    today = datetime.now().strftime("%Y-%m-%d")
    evs = [e for e in ((s.get("calendar") or {}).get("events")) or []
           if (e.get("date") or "") >= today]
    evs.sort(key=lambda e: (e.get("date") or "", e.get("start") or ""))
    if evs:
        out.append("CALENDAR, upcoming:")
        for e in evs[:8]:
            out.append("- %s %s %s" % (
                e.get("date"), e.get("start") or "all day",
                _clean(e.get("title"), 80)))
    shop = s.get("shopping")
    items = shop.get("items") if isinstance(shop, dict) else shop
    if items:
        names = [_clean(i.get("text") if isinstance(i, dict) else i, 40)
                 for i in items[:15]]
        out.append("SHOPPING LIST: " + ", ".join(n for n in names if n))
    todos = s.get("todos")
    titems = todos.get("items") if isinstance(todos, dict) else todos
    if titems:
        names = [_clean(i.get("text") if isinstance(i, dict) else i, 50)
                 for i in titems[:10] if not (isinstance(i, dict) and i.get("done"))]
        if names:
            out.append("TO DO LIST: " + ", ".join(n for n in names if n))
    cards = [c for c in s.get("cards", []) if c.get("status") in ("open", None)]
    if cards:
        out.append("WAITING ON THE BOARD: " + "; ".join(
            _clean(c.get("title"), 70) for c in cards[:5]))
    return "\n".join(out)[:6500]


def _tier1(command, c, board=False):
    """Lean local answer, the string NEEDS_MEMORY, or None on error.
    Board mode answers from the dashboard's own data instead of the
    counts digest, and skips conversation history so stale exchanges
    cannot leak into a fresh question."""
    if board:
        ctx = _board_context()
        if not ctx:
            return None
        system = BOARD_SYSTEM + "\n\nBOARD:\n" + ctx
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": command}]
    else:
        system = SYSTEM
        digest = _digest()
        if digest:
            system += "\n\nSTATE:\n" + digest
        messages = [{"role": "system", "content": system}]
        messages += _history[-6:]
        messages.append({"role": "user", "content": command})
    body = {
        "model": c["local_chat_model"],
        "stream": False,
        "keep_alive": "30m",
        "options": {"num_ctx": 4096},
        "messages": messages,
    }
    t0 = time.monotonic()
    d = _post(str(c["local_chat_url"]).rstrip("/") + "/api/chat", body, 30)
    text = ((d.get("message") or {}).get("content") or "").strip()
    ms = int((time.monotonic() - t0) * 1000)
    if not text:
        return None
    if "NEEDS_MEMORY" in text.upper():
        return "NEEDS_MEMORY"
    low = text.lower()
    if any(p in low for p in DONT_KNOW):
        return "NEEDS_MEMORY"
    if board:
        # Speech must not carry markdown furniture into the TTS.
        text = re.sub(r"[*#`]+", "", text)
        text = re.sub(r"\s*\n\s*", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
    cap = 1400 if board else 700
    if len(text) > cap:
        text = text[:cap].rsplit(". ", 1)[0] + "."
    if not board:
        _history.append({"role": "user", "content": command})
        _history.append({"role": "assistant", "content": text})
        del _history[:-8]
    try:
        import uipost
        uipost.activity("Qwen 3.5 35B (local)", "answering", ms, text)
    except Exception:
        pass
    return text


def _session_id(c):
    try:
        sid = SESSION_FILE.read_text().strip()
        if sid:
            return sid
    except Exception:
        pass
    d = _post(str(c["offline_url"]).rstrip("/") + "/api/session/new", {}, 10)
    sid = str(d.get("session_id") or "")
    if sid:
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            SESSION_FILE.write_text(sid)
        except Exception:
            pass
    return sid


def _spokenize(text, c):
    """Condense a long deep-tier answer into one or two spoken sentences
    using the fast model. Falls back to plain sentence truncation."""
    try:
        body = {
            "model": c["local_chat_model"],
            "stream": False,
            "keep_alive": "30m",
            "options": {"num_ctx": 4096},
            "messages": [
                {"role": "system", "content": (
                    "You rewrite answers to be spoken aloud. Output one or two "
                    "short plain sentences with only the key facts. No preamble, "
                    "no lists, no markdown, no filler like 'based on the files'.")},
                {"role": "user", "content": text[:4000]},
            ],
        }
        d = _post(str(c["local_chat_url"]).rstrip("/") + "/api/chat", body, 30)
        out = ((d.get("message") or {}).get("content") or "").strip()
        out = re.sub(r"\s+", " ", out).strip()
        if out and "NEEDS_MEMORY" not in out.upper():
            return out[:400]
    except Exception:
        pass
    sents = re.split(r"(?<=[.!?])\s+", text)
    out = " ".join(sents[:2]).strip()
    if len(out) > 320:
        out = out[:320].rsplit(" ", 1)[0] + "."
    return out


def _tier2(command, c):
    """Deep answer from the offline Cosmo service, or None on error."""
    base = str(c["offline_url"]).rstrip("/")
    sid = _session_id(c)
    t0 = time.monotonic()
    try:
        d = _post(base + "/api/chat",
                  {"message": command, "session_id": sid, "voice": True}, 180)
    except Exception:
        # A stale session id is the common failure; retry once fresh.
        try:
            SESSION_FILE.unlink()
        except Exception:
            pass
        sid = _session_id(c)
        d = _post(base + "/api/chat",
                  {"message": command, "session_id": sid, "voice": True}, 180)
    text = str(d.get("reply") or "").strip()
    # Repeat guard: with a garbled transcript the deep model sometimes
    # just repeats its previous answer verbatim (the shared session's
    # history talks it into it). A verbatim repeat for a different
    # question is always wrong: retry once on a fresh session.
    last_file = STATE_DIR / "last-deep-reply.txt"
    try:
        last = last_file.read_text().strip()
    except Exception:
        last = ""
    if text and text == last:
        try:
            SESSION_FILE.unlink()
        except Exception:
            pass
        sid = _session_id(c)
        d = _post(base + "/api/chat",
                  {"message": command, "session_id": sid, "voice": True}, 180)
        text = str(d.get("reply") or "").strip()
    if text:
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            last_file.write_text(text)
        except Exception:
            pass
    ms = int((time.monotonic() - t0) * 1000)
    if not text:
        return None
    # The deep tier writes chat-style markdown; the room hears plain speech.
    text = re.sub(r"[*#`_]+", "", text)
    text = re.sub(r"\s*\n\s*", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    # The service's voice mode already answers short. This stays as a
    # safety net: if a reply still runs long, condense it rather than
    # let the box talk over itself and hear its own answer.
    if len(text) > 400:
        text = _spokenize(text, c)
    try:
        import uipost
        uipost.activity("Offline Cosmo", "thinking", ms, text)
    except Exception:
        pass
    return text


def try_board_answer(command):
    """V3 fast path: dashboard questions answered from the board's own
    live data only (the board tier from v2, kept because it was quick
    and accurate). No deep escalation here: anything the board cannot
    answer goes to the cloud brain, which is primary in V3. Returns an
    answer string or None."""
    if not needs_board_first(command):
        return None
    c = _cfg()
    try:
        ans = _tier1(command, c, board=True)
    except Exception:
        return None
    if ans and ans != "NEEDS_MEMORY":
        return ans
    return None


def try_answer(command, speak_filler=None):
    """Full local chain. speak_filler, when given, is called with the
    filler text right before a deep-tier call so the room hears that
    the box is thinking. Returns an answer string or None."""
    c = _cfg()
    if needs_board_first(command):
        # Dashboard questions are answered from the board's own data
        # first; memory only gets them when the board has no answer.
        try:
            ans = _tier1(command, c, board=True)
        except Exception:
            ans = None
        if ans and ans != "NEEDS_MEMORY":
            return ans
    deep = needs_deep_first(command)
    if not deep:
        try:
            ans = _tier1(command, c)
        except Exception:
            ans = "NEEDS_MEMORY"  # fast tier down: the deep tier is the fallback
        if ans and ans != "NEEDS_MEMORY":
            return ans
        deep = True
    if deep:
        if speak_filler is not None:
            try:
                speak_filler(str(c["filler_text"]))
            except Exception:
                pass
        try:
            return _tier2(command, c)
        except Exception:
            return None
    return None


if __name__ == "__main__":
    import sys
    print(json.dumps(try_answer(" ".join(sys.argv[1:]))))
