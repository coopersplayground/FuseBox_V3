#!/home/cosmo/cosmo-listener/venv/bin/python
"""Cosmo speak path (v2).

Spoken output walks the engines in config engine_order:
  1. voicestudio - the cloned voice, VoiceStudio on the household server
     (LAN API, OmniVoice). The API key lives on the box only, at
     ~/.config/voicestudio/api_key; the profile id in config
     voicestudio_profile or ~/.config/voicestudio/profile.
  2. kokoro - Kokoro TTS on the household server (FastAPI).
  3. piper - Piper on the household server (Wyoming protocol).
  4. browser - the board page speaks with the browser's speechSynthesis.
  5. espeak - espeak-ng on the box itself, the last resort that always
     works with no network at all.

Usage:
  speak.py "text to speak"
  speak.py --file some.wav        play an existing wav
  speak.py --render out.wav "text"  synthesize only, no playback
Playback registers state/speaking.pid; writing state/stop.flag cuts it off.
"""
import asyncio
import io
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.request
import wave
from pathlib import Path

BASE = Path.home() / "cosmo-listener"
STATE = BASE / "state"
LOGS = BASE / "logs"
PIDFILE = STATE / "speaking.pid"
STOPFLAG = STATE / "stop.flag"
CONFIG = BASE / "config.json"

VS_KEY_FILE = Path.home() / ".config" / "voicestudio" / "api_key"
VS_PROFILE_FILE = Path.home() / ".config" / "voicestudio" / "profile"


def cfg():
    defaults = {
        "board_url": "http://127.0.0.1:3180",
        "lead_in_s": 0.9,
        "play_devices": ["plughw:CARD=Generic_1,DEV=9",
                         "plughw:CARD=Generic,DEV=0"],
        "engine_order": ["voicestudio", "kokoro", "piper", "browser", "espeak"],
        "voicestudio_url": "http://192.0.2.10:3900",
        "voicestudio_profile": "",
        "kokoro_url": "http://192.0.2.10:8880/v1/audio/speech",
        "kokoro_voice": "am_michael",
        "piper_host": "192.0.2.10",
        "piper_port": 10200,
    }
    if CONFIG.exists():
        try:
            defaults.update(json.loads(CONFIG.read_text()))
        except Exception:
            pass
    return defaults


def log(msg):
    LOGS.mkdir(parents=True, exist_ok=True)
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n"
    with (LOGS / "speak.log").open("a") as f:
        f.write(line)


def _write_speaking(text, engine):
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / "speaking.json").write_text(json.dumps(
        {"text": text, "engine": engine, "started": time.time()}))
    (STATE / "last-spoken.json").write_text(json.dumps(
        {"text": text, "engine": engine, "at": time.time()}))
    try:
        import uipost
        uipost.post("speaking", (text or "")[:150])
    except Exception:
        pass


def _clear_speaking():
    try:
        (STATE / "speaking.json").unlink()
    except Exception:
        pass
    try:
        import uipost
        uipost.post_baseline()
    except Exception:
        pass


# ---------------------------------------------------------------- engines
def synth_espeak(text, c=None):
    r = subprocess.run(["espeak-ng", "--stdout", "-v", "en-US", "-s", "165",
                        str(text)], capture_output=True, timeout=30)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError("espeak-ng failed")
    return r.stdout


def synth_voicestudio(text, c):
    """VoiceStudio on the household server: OmniVoice clone profile.
    POST /generate (multipart) with the box-local API key."""
    import uuid as _uuid
    profile = c.get("voicestudio_profile") or ""
    if not profile and VS_PROFILE_FILE.exists():
        profile = VS_PROFILE_FILE.read_text().strip()
    if not profile:
        raise RuntimeError("voicestudio_profile not configured")
    key = VS_KEY_FILE.read_text().strip()
    boundary = "----vs" + _uuid.uuid4().hex
    body = b""
    for name, value in (("text", text), ("profile_id", profile), ("language", "English")):
        body += (f"--{boundary}\r\nContent-Disposition: form-data; "
                 f"name=\"{name}\"\r\n\r\n{value}\r\n").encode()
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        str(c["voicestudio_url"]).rstrip("/") + "/generate", data=body,
        headers={"Authorization": "Bearer " + key,
                 "Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST")
    with urllib.request.urlopen(req, timeout=120) as resp:
        wav = resp.read()
    if len(wav) < 1000:
        raise RuntimeError("voicestudio returned tiny payload")
    return wav


def synth_kokoro(text, c):
    body = json.dumps({
        "model": "tts-1",
        "input": text,
        "voice": c["kokoro_voice"],
        "response_format": "wav",
    }).encode()
    req = urllib.request.Request(c["kokoro_url"], data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = resp.read()
    if len(data) < 1000:
        raise RuntimeError("kokoro returned tiny payload")
    return data


async def _piper(text, c):
    from wyoming.audio import AudioStart, AudioStop
    from wyoming.client import AsyncTcpClient
    from wyoming.tts import Synthesize

    client = AsyncTcpClient(c["piper_host"], c["piper_port"])
    await client.connect()
    try:
        await client.write_event(Synthesize(text=text).event())
        rate, width, channels = 22050, 2, 1
        pcm = bytearray()
        while True:
            event = await client.read_event()
            if event is None:
                break
            if AudioStart.is_type(event.type):
                a = AudioStart.from_event(event)
                rate, width, channels = a.rate, a.width, a.channels
            elif event.type == "audio-chunk":
                from wyoming.audio import AudioChunk
                pcm += AudioChunk.from_event(event).audio
            elif AudioStop.is_type(event.type):
                break
        if not pcm:
            raise RuntimeError("piper returned no audio")
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(channels)
            w.setsampwidth(width)
            w.setframerate(rate)
            w.writeframes(bytes(pcm))
        return buf.getvalue()
    finally:
        await client.disconnect()


def synth_piper(text, c):
    return asyncio.run(_piper(text, c))


WAV_ENGINES = {
    "voicestudio": synth_voicestudio,
    "kokoro": synth_kokoro,
    "piper": synth_piper,
    "espeak": synth_espeak,
}


def _board_post(path, payload, timeout=5):
    c = cfg()
    base = str(c.get("board_url", "http://127.0.0.1:3180")).rstrip("/")
    req = urllib.request.Request(base + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status


def say(text):
    """Speak text with the first engine in engine_order that works.
    Returns the engine name that spoke."""
    c = cfg()
    order = c.get("engine_order") or ["voicestudio", "kokoro", "piper", "browser", "espeak"]
    errors = []
    for eng in order:
        if eng == "browser":
            try:
                if _board_post("/api/tts-say", {"text": text}) == 200:
                    return "browser"
                errors.append("browser: board refused")
            except Exception as e:
                errors.append(f"browser: {e}")
            continue
        fn = WAV_ENGINES.get(eng)
        if fn is None:
            continue
        try:
            wav = fn(text, c)
        except Exception as e:
            errors.append(f"{eng}: {e}")
            continue
        out = STATE / "last-speak.wav"
        STATE.mkdir(parents=True, exist_ok=True)
        out.write_bytes(wav)
        r = play_wav(out)
        if r == "failed":
            errors.append(f"{eng}: playback failed")
            continue
        return eng
    raise RuntimeError("all speech engines failed: " + "; ".join(errors))


def render(text):
    """Synthesize to wav bytes with the first working wav engine.
    Returns (engine, wav_bytes)."""
    c = cfg()
    order = c.get("engine_order") or ["voicestudio", "kokoro", "piper", "espeak"]
    for eng in order:
        fn = WAV_ENGINES.get(eng)
        if fn is None:
            continue
        try:
            return eng, fn(text, c)
        except Exception:
            continue
    raise RuntimeError("no wav engine could render")


def alsa_candidates():
    """Playback devices in preference order: a USB *speaker* if one appears
    (never the capture mic's own headphone/monitor jack), then the config
    list (HDMI monitor first by default)."""
    c = cfg()
    mic_card = ""
    m = re.search(r"CARD=([^,]+)", c.get("mic_device", ""))
    if m:
        mic_card = m.group(1).strip()
    devs = []
    try:
        out = subprocess.run(["aplay", "-l"], capture_output=True,
                             text=True, timeout=5).stdout
        for line in out.splitlines():
            m = re.match(r"card \d+: (\S+) \[.*\], device (\d+):", line)
            if m and "USB Audio" in line and m.group(1) != mic_card:
                devs.append(f"plughw:CARD={m.group(1)},DEV={m.group(2)}")
    except Exception:
        pass
    devs += c.get("play_devices", ["plughw:CARD=Generic_1,DEV=9",
                                   "plughw:CARD=Generic,DEV=0"])
    seen, ordered = set(), []
    for d in devs:
        if d not in seen:
            seen.add(d)
            ordered.append(d)
    return ordered


def wav_seconds(path):
    try:
        with wave.open(str(path), "rb") as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:
        return 10.0


def _pad_lead_in(path):
    """Prepend lead-in silence so the HDMI sink's wake-up latency eats
    silence instead of the first syllable. Returns a padded copy path,
    or the original path on any failure."""
    try:
        seconds = float(cfg().get("lead_in_s", 0.9))
        if seconds <= 0:
            return path
        with wave.open(str(path), "rb") as w:
            params = w.getparams()
            frames = w.readframes(w.getnframes())
        silence = (b"\x00" * int(params.framerate * seconds)
                   * params.sampwidth * params.nchannels)
        out = STATE / "play-current.wav"
        with wave.open(str(out), "wb") as w:
            w.setparams(params)
            w.writeframes(silence + frames)
        return out
    except Exception:
        return path


def play_wav(path):
    """Play via ALSA with pidfile/stop-flag supervision and a hard watchdog
    (a hung player must never wedge the speak path)."""
    STATE.mkdir(parents=True, exist_ok=True)
    path = _pad_lead_in(path)
    if STOPFLAG.exists():
        STOPFLAG.unlink()
    deadline = time.time() + wav_seconds(path) + 10
    for dev in alsa_candidates():
        player = subprocess.Popen(["aplay", "-D", dev, str(path)],
                                  stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        PIDFILE.write_text(str(player.pid))
        result = None
        try:
            while player.poll() is None:
                if STOPFLAG.exists():
                    player.terminate()
                    result = "stopped"
                    break
                if time.time() > deadline:
                    player.kill()
                    result = "timeout"
                    break
                time.sleep(0.1)
            if result is None:
                result = "played" if player.returncode == 0 else "failed"
        finally:
            if PIDFILE.exists():
                PIDFILE.unlink()
            if STOPFLAG.exists():
                STOPFLAG.unlink()
        log(f"play dev={dev} result={result}")
        if result in ("played", "stopped"):
            return result
    return "failed"


def stop_current():
    try:
        _board_post("/api/tts-stop", {})
    except Exception:
        pass
    if PIDFILE.exists():
        try:
            pid = int(PIDFILE.read_text().strip())
            os.kill(pid, signal.SIGTERM)
            return True
        except Exception:
            return False
    return False


def main():
    args = sys.argv[1:]
    if not args:
        print("usage: speak.py [--voice N] [--file wav | --render out.wav] text",
              file=sys.stderr)
        return 2
    if args[0] == "--voice":
        args = args[2:]  # voice choice is the cloned profile now; accepted and ignored
    if args[0] == "--stop":
        print("stopped" if stop_current() else "not speaking")
        return 0
    if args[0] == "--file":
        p = Path(args[1])
        label, engine = p.name, "file"
        try:
            manifest = json.loads((BASE / "acks" / "manifest.json").read_text())
            if p.name in manifest:
                label, engine = manifest[p.name], "ack"
        except Exception:
            pass
        if not p.exists():
            _write_speaking(label, "browser")
            try:
                eng = say(label)
                r = "played"
            except Exception:
                eng, r = "?", "failed"
            finally:
                _clear_speaking()
            log(f"file-missing {args[1]} -> spoke label via {eng}")
            print(r)
            return 0 if r != "failed" else 1
        _write_speaking(label, engine)
        try:
            r = play_wav(p)
        finally:
            _clear_speaking()
        log(f"file {args[1]} -> {r}")
        print(r)
        return 0 if r != "failed" else 1
    render_to = None
    if args[0] == "--render":
        render_to = Path(args[1])
        args = args[2:]
    text = " ".join(args).strip()
    if not text:
        print("no text", file=sys.stderr)
        return 2
    # Supersede anything currently speaking
    if PIDFILE.exists():
        stop_current()
        time.sleep(0.3)
    if render_to:
        engine, wav = render(text)
        render_to.write_bytes(wav)
        log(f"render engine={engine} chars={len(text)} text={text!r}")
        print(f"rendered:{engine}")
        return 0
    _write_speaking(text, "pending")
    try:
        engine = say(text)
        r = "played"
    except Exception as e:
        engine, r = "none", "failed"
        log(f"speak failed: {e}")
    finally:
        _clear_speaking()
    log(f"speak engine={engine} result={r} chars={len(text)} text={text!r}")
    print(f"{r}:{engine}")
    return 0 if r != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
