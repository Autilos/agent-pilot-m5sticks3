"""Alarms and reminders, English voice commands.

Returns the same command dict as alarms_pl.rozpoznaj(), so the schedule (alarms_pl.Harmonogram) is
shared. Understands, among others:
  wake me up at 7 / wake me up tomorrow at 6:30 / set an alarm for 7 am / alarm every day at 7
  alarm on weekdays at 6 / remind me in 10 minutes to call mum / remind me at 3 pm about the invoice
  remind me tomorrow to pay rent (no time = 9:00) / delete the alarm / delete all reminders
  what are my alarms / what reminders do I have
"""
import random
import re
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .alarms_pl import MAX_DNI, Polecenie, lokalny_ts, nastepne_wystapienie

_WORDS = {
    "zero": 0, "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "thirty": 30, "forty": 40, "forty-five": 45, "fifty": 50, "sixty": 60, "ninety": 90,
}
_NUM = r"(?:\d+|" + "|".join(sorted((re.escape(w) for w in _WORDS), key=len, reverse=True)) + r")"


def number(s):
    s = s.strip().lower()
    if s.isdigit():
        return int(s)
    return _WORDS.get(s)


_FILLER = r"(?:(?:hey|hi|ok|okay|please|so|and|um|listen)[\s,!.]+)*"
_P_LIST = re.compile(r"^(?:what|which|list|tell me|read)\b.*\b(?:alarms?|reminders?|plans?)\b"
                     r"|^(?:do i have)\b.*\b(?:alarms?|reminders?)\b")
_P_DELETE = re.compile(r"^(?:delete|remove|cancel|clear|turn off)\s+(.*)$")
_P_ALARM = re.compile(r"^(?:(?:set|make|create)\s+(?:me\s+)?(?:an?\s+)?alarm|alarm|wake\s+me(?:\s+up)?)\b")
_P_REMIND = re.compile(r"^(?:remind\s+me|(?:set|create|add)\s+(?:me\s+)?a\s+reminder|reminder)\b")
_P_REL = re.compile(
    rf"\bin\s+(?:(?P<half>half\s+an\s+hour)|(?P<quarter>a\s+quarter\s+of\s+an\s+hour)"
    rf"|(?P<nh>{_NUM})\s+hours?(?:\s+and\s+(?P<nhm>{_NUM})\s+minutes?)?"
    rf"|(?P<nm>{_NUM})\s+(?:minutes?|mins?)\b"
    rf"|(?P<ns>{_NUM})\s+seconds?)")
_P_AT = re.compile(r"\b(?:at|for)\s+(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>a\.?m\.?|p\.?m\.?)?(?!\s*(?:minutes?|hours?|seconds?))")
_P_NOON = re.compile(r"\bat\s+noon\b")
_P_MIDNIGHT = re.compile(r"\bat\s+midnight\b")
_P_TODAY = re.compile(r"\btoday\b")
_P_TOMORROW = re.compile(r"\btomorrow\b")
_DAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
_P_WEEKDAY = re.compile(r"\b(?:on\s+)?(?P<d>monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b")
_P_DAILY = re.compile(r"\b(?:every\s*day|daily|each\s+day)\b")
_P_WORKDAYS = re.compile(r"\b(?:on\s+)?(?:weekdays|workdays|every\s+weekday|monday\s+to\s+friday)\b")
_P_EVENING = re.compile(r"\b(?:in\s+the\s+(?:evening|afternoon)|tonight)\b")


def _time_of(t, teraz, strefa, typ):
    """Returns (ts, repeat, hh:mm, spans, error)."""
    spans = []
    now_l = datetime.fromtimestamp(teraz, strefa)
    m = _P_REL.search(t)
    if m:
        spans.append(m.span())
        if m.group("half"):
            sec = 1800
        elif m.group("quarter"):
            sec = 900
        elif m.group("nh"):
            sec = 3600 * (number(m.group("nh")) or 0) + 60 * (number(m.group("nhm") or "0") or 0)
        elif m.group("nm"):
            sec = 60 * (number(m.group("nm")) or 0)
        else:
            sec = number(m.group("ns")) or 0
        if sec <= 0:
            return None, None, None, spans, "I did not catch the time."
        return teraz + sec, None, None, spans, None
    h = mi = None
    for p, hh in ((_P_NOON, 12), (_P_MIDNIGHT, 0)):
        mm = p.search(t)
        if mm:
            h, mi = hh, 0
            spans.append(mm.span())
    if h is None:
        mm = _P_AT.search(t)
        if mm:
            spans.append(mm.span())
            h, mi = int(mm.group("h")), int(mm.group("m") or 0)
            ap = (mm.group("ap") or "").replace(".", "")
            if ap == "pm" and h < 12:
                h += 12
            elif ap == "am" and h == 12:
                h = 0
            elif not ap and _P_EVENING.search(t) and h < 12:
                h += 12
    if h is not None and (h > 23 or mi > 59):
        return None, None, None, spans, "That is not a valid time."
    repeat = None
    for p, r in ((_P_WORKDAYS, "robocze"), (_P_DAILY, "codziennie")):
        mm = p.search(t)
        if mm:
            repeat = r
            spans.append(mm.span())
            break
    if repeat:
        if h is None:
            return None, None, None, spans, "At what time?"
        godz = f"{h:02d}:{mi:02d}"
        return nastepne_wystapienie(godz, repeat, teraz, strefa), repeat, godz, spans, None
    day, explicit = now_l.date(), False
    for p, d in ((_P_TODAY, 0), (_P_TOMORROW, 1)):
        mm = p.search(t)
        if mm:
            day, explicit = now_l.date() + timedelta(days=d), True
            spans.append(mm.span())
    mm = _P_WEEKDAY.search(t)
    if mm:
        ahead = (_DAYS[mm.group("d")] - now_l.weekday()) % 7 or 7
        day, explicit = now_l.date() + timedelta(days=ahead), True
        spans.append(mm.span())
    if h is None:
        if explicit and typ == "przyp":
            h, mi = 9, 0
        else:
            return None, None, None, spans, "At what time?"
    ts = lokalny_ts(day, h, mi, strefa)
    if ts <= teraz:
        if explicit:
            return None, None, None, spans, "That time has already passed."
        ts = lokalny_ts(day + timedelta(days=1), h, mi, strefa)
    return ts, None, None, spans, None


def _content(text, spans, trigger_end):
    free = [True] * len(text)
    for a, b in spans:
        for i in range(a, b):
            free[i] = False
    t = "".join(c if free[i] and i >= trigger_end else " " for i, c in enumerate(text))
    t = " ".join(t.split()).strip(" .,;:!?-")
    t = re.sub(r"^(?:to|that|about)\s+", lambda m: "about " if m.group(0).startswith("about") else "", t)
    return t.strip()


def rozpoznaj(tekst, teraz=None, strefa=None):
    teraz = int(teraz if teraz is not None else time.time())
    strefa = strefa or ZoneInfo("UTC")
    t = " ".join(str(tekst or "").split()).strip(" .!?,;")
    t = re.sub(r"(\d{1,2})[.](\d{2})\b", r"\1:\2", t)
    low = t.lower()
    if not low or len(low) > 200:
        return None
    m = re.match(_FILLER, low)
    od = m.end() if m else 0
    t, low = t[od:], low[od:]
    if _P_LIST.search(low):
        co = "budzik" if "alarm" in low and "remind" not in low else (
            "przyp" if "remind" in low and "alarm" not in low else "wszystko")
        return Polecenie(typ="lista", co=co)
    m = _P_DELETE.match(low)
    if m and re.search(r"alarm|remind|everything|all\b|next", m.group(1)):
        rest = m.group(1)
        everything = bool(re.search(r"\ball\b|\bevery\w*|alarms\b|reminders\b", rest))
        co = "wszystko" if re.match(r"^(?:everything|all)\s*$", rest) else (
            "budzik" if "alarm" in rest else "przyp" if "remind" in rest else "wszystko")
        key = re.sub(r"^.*?(?:alarms?|reminders?)\s*", "", rest)
        key = re.sub(r"^(?:about|for|to)\s+", "", key).strip(" .,")
        return Polecenie(typ="usun", co=co, wszystkie=everything, klucz=key, najblizsze="next" in rest)
    typ = "budzik" if _P_ALARM.match(low) else "przyp" if _P_REMIND.match(low) else None
    if typ is None:
        return None
    trig = (_P_ALARM if typ == "budzik" else _P_REMIND).match(low)
    ts, repeat, godz, spans, err = _time_of(low, teraz, strefa, typ)
    if err:
        return Polecenie(typ="blad", co=typ, komunikat=err)
    if ts - teraz > MAX_DNI * 86400:
        return Polecenie(typ="blad", co=typ, komunikat="That is too far in the future.")
    content = _content(t, spans, trig.end()) if typ == "przyp" else ""
    return Polecenie(typ=typ, ts=int(ts), powtarzaj=repeat, godz=godz, tekst=content)


# ---------- spoken phrases ----------
def _clock(h, m):
    suffix = "a.m." if h < 12 else "p.m."
    h12 = h % 12 or 12
    return f"{h12} {suffix}" if m == 0 else f"{h12}:{m:02d} {suffix}"


def _when(w, teraz, strefa, relative=True):
    loc = datetime.fromtimestamp(w["ts"], strefa)
    if w.get("powtarzaj"):
        h, m = (int(x) for x in w["godz"].split(":"))
        return ("every day at " if w["powtarzaj"] == "codziennie" else "on weekdays at ") + _clock(h, m)
    diff = w["ts"] - teraz
    if relative and diff < 120:
        n = max(1, diff)
        return f"in {n} second" + ("s" if n != 1 else "")
    if relative and diff < 90 * 60:
        n = int(round(diff / 60))
        return f"in {n} minute" + ("s" if n != 1 else "")
    days = (loc.date() - datetime.fromtimestamp(teraz, strefa).date()).days
    day = "today" if days == 0 else "tomorrow" if days == 1 else loc.strftime("on %A") if days < 7 else loc.strftime("on %d %B")
    return f"{day} at {_clock(loc.hour, loc.minute)}"


def potwierdzenie(w, teraz, strefa, los=random):
    when = _when(w, teraz, strefa)
    if w["typ"] == "budzik":
        return f"Alarm set {when}. " + los.choice(["Sleep well.", "I will be on time.", ""])
    t = w.get("tekst") or ""
    return f"OK, I will remind you {when}" + (f": {t}." if t else ".")


def lista_slownie(wpisy, teraz, strefa, co="wszystko"):
    if co != "wszystko":
        wpisy = [w for w in wpisy if w["typ"] == co]
    if not wpisy:
        return {"budzik": "You have no alarms.", "przyp": "You have no reminders."}.get(co, "Nothing planned.")
    parts = []
    for w in wpisy[:4]:
        when = _when(w, teraz, strefa)
        if w["typ"] == "budzik":
            parts.append(f"an alarm {when}")
        else:
            parts.append(f"a reminder {when}" + (f", {w['tekst']}" if w.get("tekst") else ""))
    n = len(wpisy)
    text = ("You have one thing: " if n == 1 else f"You have {n} things: ") + "; ".join(parts) + "."
    if n > 4:
        text += f" And {n - 4} more."
    return text


def usuniecie_slownie(usuniete, teraz, strefa, co="wszystko"):
    n = len(usuniete)
    if n == 0:
        return {"budzik": "There is no alarm to delete.", "przyp": "I could not find that reminder."}.get(
            co, "There was nothing to delete.")
    if n == 1:
        w = usuniete[0]
        return f"Deleted the {'alarm' if w['typ'] == 'budzik' else 'reminder'} {_when(w, teraz, strefa, False)}."
    return f"Deleted {n} items."


def tekst_budzika(weather, drzemka=0, los=random):
    hello = "Snooze is over. Get up!" if drzemka else los.choice(["Wake up.", "Good morning, time to get up."])
    if not weather:
        return hello
    temp = int(round(weather["temp"]))
    return f"{hello} It is {temp} degrees outside."


def tekst_przypomnienia(tresc, drzemka=0, los=random):
    base = f"Reminder: {tresc}." if tresc else "Ding! You asked me to remind you. This is it."
    return ("Me again. " if drzemka else "") + base


def etykieta(w, teraz, strefa):
    loc = datetime.fromtimestamp(w["ts"], strefa)
    hm = loc.strftime("%H:%M")
    if w.get("powtarzaj"):
        return ("daily " if w["powtarzaj"] == "codziennie" else "wkdays ") + hm
    days = (loc.date() - datetime.fromtimestamp(teraz, strefa).date()).days
    if days == 0:
        return "today " + hm
    if days == 1:
        return "tmrw " + hm
    if 1 < days < 7:
        return loc.strftime("%a ") + hm
    return loc.strftime("%d.%m ") + hm
