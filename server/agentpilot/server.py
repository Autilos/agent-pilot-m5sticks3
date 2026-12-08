"""HTTP server for the M5StickS3 remote. Standard library only.

GET  /health            no token, {"ok": true}
GET  /status            features, agent reply state, hook event, alarms (header X-Pilot-Token)
POST /voice             WAV / 16 kHz PCM -> transcription -> alarm command or the agent
POST /note              dictaphone recording -> transcription -> Markdown note (never sent to the agent)
GET  /audio?id=<id>     WAV of a finished reply / spoken clip
POST /action            {"a": "played"|"seen"|"refresh"|"alarm", "id": ..., "do": "ring"|"stop"|"snooze"|"delete"}
POST /event             Claude Code hook event, ONLY from this computer (loopback):
                        {"kind": "attention"|"done", "title": "...", "text": "..."}
"""
import hmac
import ipaddress
import json
import os
import random
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

from . import agents, alarms, notes, songs, speech, transcribe
from .jobs import Events, Jobs
from .text import pod_ekran

TAILSCALE_V4 = ipaddress.ip_network("100.64.0.0/10")
MAX_JSON = 4096
MSG = {
    "en": {"sent": "Sent to {a}", "nothing": "Heard nothing", "saved": "Saved", "off": "Off in config",
           "later": "Saving in background", "notfound": "No such item", "plan": "Plan"},
    "pl": {"sent": "Wyslano do {a}", "nothing": "Nic nie uslyszalem", "saved": "Zapisano",
           "off": "Wylaczone w konfiguracji", "later": "Zapisze w tle", "notfound": "Nie ma takiej pozycji",
           "plan": "Plan"},
}


def address_allowed(addr):
    try:
        ip = ipaddress.ip_address(addr.split("%")[0])
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    if ip.is_loopback or ip.is_link_local:
        return True
    if ip.version == 4 and ip in TAILSCALE_V4:
        return True
    return ip.is_private and not ip.is_unspecified


PROXY_HEADERS = ("X-Forwarded-For", "X-Real-IP", "Forwarded")


def is_loopback(addr):
    try:
        ip = ipaddress.ip_address(addr.split("%")[0])
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_loopback


class App:
    def __init__(self, conf, agent=None, transcriber=None, voice=None, log=None, clock=time.time, rnd=None,
                 weather=None, background=True):
        self.conf = conf
        self.lang = conf.get("language", "en")
        self.msg = MSG.get(self.lang, MSG["en"])
        self.log = log or (lambda m: print(time.strftime("%H:%M:%S"), m, file=sys.stderr, flush=True))
        self.clock = clock
        self.agent = agent or agents.make(conf)
        self.transcriber = transcriber or transcribe.Transcriber(conf)
        self.speech = voice or speech.Speech(conf, self.log)
        self.jobs = Jobs(conf, self.agent, self.speech, self.log, clock=clock, background=background)
        self.events = Events(clock=clock)
        self.zone = ZoneInfo(alarms.zone_name(conf))
        a = conf["alarms"]
        self.schedule = alarms.Schedule(a["file"], self.zone, zegar=clock)
        self.weather = weather or alarms.Weather(a.get("lat"), a.get("lon"), str(self.zone))
        self.phr = alarms.lang_module(self.lang)
        self.rnd = rnd or random.Random()

    # ---------- /status ----------
    def features(self):
        return {"a": bool(self.conf["features"]["alarms"]), "c": self.conf["features"]["character"],
                "n": self.conf["notes"]["mode"] != "off", "v": self.speech.enabled,
                "s": bool(self.conf["features"].get("carol"))}

    def status(self):
        out = {"ok": True, "agent": self.agent.name, "lang": self.lang, "f": self.features(),
               "r": self.jobs.status(), "ev": self.events.status()}
        out.update(self._alarm_fields())
        return 200, out

    def _alarm_fields(self):
        if not self.conf["features"]["alarms"]:
            return {"ts": int(self.clock())}
        try:
            bz = self.schedule.do_statusu(True)
        except OSError as e:
            self.log(f"alarms: reading the file failed: {type(e).__name__}")
            bz = []
        return {"bz": bz, "ts": int(self.clock()), "tz": self.schedule.przesuniecie()}

    # ---------- alarms ----------
    def _parse_alarm(self, text):
        if not self.conf["features"]["alarms"]:
            return None
        try:
            return alarms.parse(text, self.clock(), self.zone, self.lang)
        except Exception as e:  # the parser must never block a normal message
            self.log(f"alarms: parser failed: {type(e).__name__}")
            return None

    def _clip(self, label, text):
        job = self.jobs.clip(label, text)
        d = {"id": job.id, "bt": len(job.wav), "s": round(job.seconds, 1), "t": pod_ekran(text, 300)}
        return d

    def _alarm_command(self, cmd, heard):
        now, typ = int(self.clock()), cmd["typ"]
        if typ in ("budzik", "przyp"):
            entry = self.schedule.dodaj(cmd)
            say = self.phr.potwierdzenie(entry, now, self.zone, self.rnd)
            info = self.phr.etykieta(entry, now, self.zone)
        elif typ == "usun":
            gone = self.schedule.usun(cmd)
            say, info = self.phr.usuniecie_slownie(gone, now, self.zone, cmd.get("co", "wszystko")), f"-{len(gone)}"
        elif typ == "lista":
            say, info = self.phr.lista_slownie(self.schedule.wpisy(), now, self.zone, cmd.get("co", "wszystko")), \
                self.msg["plan"]
        else:
            say, info = cmd.get("komunikat") or "?", "?"
        self.log(f"alarms: command {typ}")
        out = {"ok": True, "said": pod_ekran(heard, 200), "info": pod_ekran(info, 40), "wait": False,
               "speak": self._clip("Alarm", say)}
        out.update(self._alarm_fields())
        return 200, out

    def alarm_action(self, data):
        id_, do = data.get("id"), data.get("do")
        if not isinstance(id_, str) or not id_.isalnum() or len(id_) > 16:
            return 400, {"ok": False, "err": "bad id"}
        if do == "ring":
            w = self.schedule.znajdz(id_)
            if w is None:
                return 404, dict({"ok": False, "err": self.msg["notfound"]}, **self._alarm_fields())
            if w["typ"] == "budzik":
                text = self.phr.tekst_budzika(self.weather.teraz(), w.get("drzemka") or 0, self.rnd)
            else:
                text = self.phr.tekst_przypomnienia(w.get("tekst") or "", w.get("drzemka") or 0, self.rnd)
            return 200, {"ok": True, "t": pod_ekran(text, 300), "speak": self._clip("Alarm", text)}
        if do == "stop":
            w = self.schedule.stop(id_)
        elif do == "snooze":
            w0 = self.schedule.znajdz(id_)
            key = "snooze_alarm_min" if (w0 or {}).get("typ") == "budzik" else "snooze_reminder_min"
            w = self.schedule.drzemka(id_, int(self.conf["alarms"].get(key, 9))) if w0 else None
        elif do == "delete":
            w = self.schedule.usun_id(id_) or None
        else:
            return 400, {"ok": False, "err": "unknown alarm action"}
        if not w:
            return 404, dict({"ok": False, "err": self.msg["notfound"]}, **self._alarm_fields())
        return 200, dict({"ok": True}, **self._alarm_fields())

    # ---------- /action ----------
    def action(self, data):
        a = data.get("a")
        if a == "refresh":
            return self.status()
        if a == "played":
            ok = isinstance(data.get("id"), str) and self.jobs.mark_played(data["id"])
            return (200, {"ok": True}) if ok else (404, {"ok": False, "err": self.msg["notfound"]})
        if a == "seen":
            ok = isinstance(data.get("id"), str) and self.events.seen(data["id"])
            return (200, {"ok": True}) if ok else (404, {"ok": False, "err": self.msg["notfound"]})
        if a == "alarm":
            if not self.conf["features"]["alarms"]:
                return 403, {"ok": False, "err": self.msg["off"]}
            return self.alarm_action(data)
        return 400, {"ok": False, "err": "unknown action"}

    # ---------- /event (Claude Code hooks) ----------
    def event(self, data):
        try:
            ev = self.events.add(str(data.get("kind") or ""), str(data.get("title") or ""),
                                 str(data.get("text") or ""))
        except ValueError as e:
            return 400, {"ok": False, "err": str(e)}
        self.log(f"hook: {ev['k']} event")
        return 200, {"ok": True, "id": ev["id"]}

    # ---------- /voice ----------
    def voice(self, data, ctype, preview=False):
        try:
            wav, sec = transcribe.normalize_recording(data, ctype, self.conf["transcription"].get("max_seconds", 15))
            text, engine = self.transcriber.transcribe(wav)
        except transcribe.AudioError as e:
            return 400, {"ok": False, "err": pod_ekran(str(e), 80)}
        except Exception as e:  # transcription engines can raise anything
            self.log(f"transcription failed: {type(e).__name__}")
            return 500, {"ok": False, "err": "Transcription failed"}
        if len(text) < 2:
            return 422, {"ok": False, "err": self.msg["nothing"]}
        song = songs.match(text) if self.conf["features"].get("carol") else None
        cmd = None if song else self._parse_alarm(text)
        if preview:
            return 200, {"ok": True, "said": pod_ekran(text, 200), "alarm": (cmd or {}).get("typ"), "song": song}
        if song:
            self.log(f"song: {song}")
            return 200, {"ok": True, "said": pod_ekran(text, 200), "info": "Jingle Bells", "wait": False,
                         "song": song}
        if cmd is not None:
            return self._alarm_command(cmd, text)
        job = self.jobs.ask(agents.build_prompt(text, sec, engine, self.lang))
        self.log(f"voice -> {self.agent.name} ({sec:.1f} s, {engine})")
        return 200, {"ok": True, "said": pod_ekran(text, 200), "info": pod_ekran(
            self.msg["sent"].format(a=self.agent.name), 40), "wait": True, "id": job.id}

    # ---------- /note ----------
    def note(self, data, ctype):
        if self.conf["notes"]["mode"] == "off":
            return 403, {"ok": False, "err": self.msg["off"]}
        try:
            wav, sec = transcribe.normalize_recording(data, ctype, self.conf["notes"].get("max_seconds", 125),
                                                      transcribe.MAX_BYTES_NOTE)
        except transcribe.AudioError as e:
            return 400, {"ok": False, "err": pod_ekran(str(e), 80)}
        when, box, done = time.localtime(), {}, threading.Event()

        def work():
            try:
                box["r"] = self._note_save(wav, sec, when)
            finally:
                done.set()

        threading.Thread(target=work, daemon=True, name="note").start()
        if done.wait(45):
            return box["r"]
        return 202, {"ok": True, "info": self.msg["later"]}

    def _note_save(self, wav, sec, when):
        try:
            text, engine = self.transcriber.transcribe(wav)
        except Exception as e:
            self.log(f"note: transcription failed: {type(e).__name__} - keeping the recording")
            try:
                path = notes.save_failed(self.conf, wav, sec, when)
            except (OSError, notes.NoteError):
                return 500, {"ok": False, "err": "Transcription and save failed"}
            return 500, {"ok": False, "err": "Transcription failed, recording kept", "file": os.path.basename(path)}
        if len(text) < 2:
            return 422, {"ok": False, "err": self.msg["nothing"]}
        cmd = self._parse_alarm(text)
        if cmd is not None:
            return self._alarm_command(cmd, text)
        try:
            path = notes.save(self.conf, text, sec, engine, when)
        except (OSError, notes.NoteError) as e:
            self.log(f"note: save failed: {type(e).__name__}")
            return 500, {"ok": False, "err": "Could not save the note"}
        self.log(f"note saved ({sec:.0f} s, {len(text)} chars)")
        return 200, {"ok": True, "info": self.msg["saved"], "file": os.path.basename(path), "said": pod_ekran(text, 120)}


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        server_version = "agentpilot/1"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # no headers (token) in logs
            app.log(f"{self.client_address[0]} {self.command} {urlparse(self.path).path} -> "
                    f"{args[1] if len(args) > 1 else ''}")

        def _send(self, code, data):
            body = json.dumps(data, ensure_ascii=True, separators=(",", ":")).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _gate(self, token=True, loopback=False):
            addr = self.client_address[0]
            # Behind a reverse proxy (VPS mode) every request comes from 127.0.0.1; a proxied request
            # carries X-Forwarded-For / X-Real-IP, so it is NOT this computer (no hook events from outside).
            proxied = any(self.headers.get(h) for h in PROXY_HEADERS)
            if not address_allowed(addr) or (loopback and (proxied or not is_loopback(addr))):
                # The request body is not read: close the connection, or keep-alive would parse it as a request.
                self.close_connection = True
                self._send(403, {"ok": False, "err": "Not allowed from this address"})
                return False
            if token and not hmac.compare_digest(self.headers.get("X-Pilot-Token", "").encode(),
                                                 app.conf["token"].encode()):
                self.close_connection = True
                self._send(401, {"ok": False, "err": "Bad token"})
                return False
            return True

        def _body(self, limit):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n <= 0 or n > limit:
                self._send(413 if n > limit else 411, {"ok": False, "err": "Bad size"})
                return None
            return self.rfile.read(n)

        def _json_body(self):
            raw = self._body(MAX_JSON)
            if raw is None:
                return None
            try:
                data = json.loads(raw.decode("utf-8"))
                if isinstance(data, dict):
                    return data
            except (ValueError, UnicodeDecodeError):
                pass
            self._send(400, {"ok": False, "err": "Bad JSON"})
            return None

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/health":
                if self._gate(token=False):
                    self._send(200, {"ok": True})
            elif url.path == "/status":
                if self._gate():
                    self._send(*app.status())
            elif url.path == "/audio":
                if self._gate():
                    id_ = (parse_qs(url.query).get("id") or [""])[0]
                    wav = app.jobs.audio(id_) if id_.isalnum() and len(id_) <= 16 else None
                    if wav is None:
                        self._send(404, {"ok": False, "err": "No such audio"})
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/wav")
                    self.send_header("Content-Length", str(len(wav)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(wav)
            else:
                self._send(404, {"ok": False, "err": "Not found"})

        def do_POST(self):
            url = urlparse(self.path)
            ctype = self.headers.get("Content-Type", "")
            if url.path == "/event":
                if self._gate(loopback=True):
                    data = self._json_body()
                    if data is not None:
                        self._send(*app.event(data))
            elif url.path == "/action":
                if self._gate():
                    data = self._json_body()
                    if data is not None:
                        self._send(*app.action(data))
            elif url.path == "/voice":
                if self._gate():
                    body = self._body(transcribe.MAX_BYTES)
                    if body is not None:
                        preview = (parse_qs(url.query).get("preview") or ["0"])[0] == "1"
                        self._send(*app.voice(body, ctype, preview))
            elif url.path == "/note":
                if self._gate():
                    body = self._body(transcribe.MAX_BYTES_NOTE)
                    if body is not None:
                        self._send(*app.note(body, ctype))
            else:
                self._send(404, {"ok": False, "err": "Not found"})

    return Handler


def run(app):
    host, port = app.conf.get("host", "0.0.0.0"), int(app.conf.get("port", 8788))
    srv = ThreadingHTTPServer((host, port), make_handler(app))
    srv.daemon_threads = True
    threading.Thread(target=app.transcriber.warm_up, daemon=True).start()
    if app.conf["network"]["mode"] == "vps":
        where = f"VPS mode, reverse proxy -> {app.conf['network']['vps_url']}"
        if host not in ("127.0.0.1", "::1", "localhost"):
            app.log("warning: VPS mode should listen on 127.0.0.1 only (set \"host\": \"127.0.0.1\")")
    else:
        where = "LAN/localhost only"
    app.log(f"agent-pilot listening on {host}:{port} ({where}, token required), agent: {app.agent.name}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
