"""Alarms and reminders, Polish voice commands (parser + spoken Polish phrases).

After transcription `rozpoznaj()` checks whether the text is an alarm command. If so, nothing goes
to the agent or to the notes folder: the server stores the plan in a JSON file and confirms by voice.
The schedule (Harmonogram) and weather (Pogoda) are language-neutral and shared with alarms_en.py.

Rozumie m.in.:
  obudź mnie jutro o 7 / budzik na 6:30 / budzik codziennie o 7 / budzik w dni robocze na 6
  przypomnij mi za 10 minut o spotkaniu / przypomnij mi o 15 zadzwonić do mamy
  przypomnij mi jutro o rachunkach (bez godziny = 9:00)
  usuń budzik / usuń przypomnienie o mamie / usuń wszystkie przypomnienia / usuń wszystko
  jakie mam przypomnienia / jakie mam budziki

Czas: strefa z konfiguracji (zoneinfo), więc zmiana czasu (DST) jest liczona po ścianie: budzik
codziennie o 7:00 dzwoni o 7:00 lokalnie także po przestawieniu zegarów. W pliku i w /status
czas zdarzenia to sekundy epoki (UTC); pilot liczy swój zegar z pola `ts` w /status.
"""
import json
import os
import random
import re
import secrets
import threading
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .text import pod_ekran

STREFA = "Europe/Warsaw"
SPOZNIENIE_S = 30 * 60   # zdarzenie starsze o tyle (pilot spał / był wyłączony) = przepadło
MAX_DNI = 400


# ---------- liczby i godziny słowami ----------
_JEDNOSCI = {
    "zero": 0, "jeden": 1, "jedna": 1, "jedną": 1, "jednej": 1, "dwa": 2, "dwie": 2, "dwóch": 2, "trzy": 3,
    "trzech": 3, "cztery": 4, "czterech": 4, "pięć": 5, "pięciu": 5, "sześć": 6, "sześciu": 6, "siedem": 7,
    "siedmiu": 7, "osiem": 8, "ośmiu": 8, "dziewięć": 9, "dziewięciu": 9,
}
_NASCIE = {
    "dziesięć": 10, "dziesięciu": 10, "jedenaście": 11, "dwanaście": 12, "trzynaście": 13, "czternaście": 14,
    "piętnaście": 15, "piętnastu": 15, "szesnaście": 16, "siedemnaście": 17, "osiemnaście": 18,
    "dziewiętnaście": 19,
}
_DZIESIATKI = {
    "dwadzieścia": 20, "dwudziestu": 20, "trzydzieści": 30, "trzydziestu": 30, "czterdzieści": 40,
    "czterdziestu": 40, "pięćdziesiąt": 50, "pięćdziesięciu": 50,
}


def _alt(slowa):
    return "|".join(sorted((re.escape(s) for s in slowa), key=len, reverse=True))


_NUM = (rf"(?:\d+|(?:{_alt(_DZIESIATKI)})(?:\s+(?:{_alt(k for k, v in _JEDNOSCI.items() if v)}))?"
        rf"|{_alt(_NASCIE)}|{_alt(_JEDNOSCI)})")


def liczba(s):
    """'25' / 'dwadzieścia pięć' / 'dziesięć' -> int; None, gdy to nie liczba."""
    s = " ".join((s or "").lower().split())
    if s.isdigit():
        return int(s)
    czesci = s.split(" ")
    if len(czesci) == 2 and czesci[0] in _DZIESIATKI and czesci[1] in _JEDNOSCI:
        return _DZIESIATKI[czesci[0]] + _JEDNOSCI[czesci[1]]
    for d in (_DZIESIATKI, _NASCIE, _JEDNOSCI):
        if s in d:
            return d[s]
    return None


# Godzina słowem: "o siódmej", "na siódmą", "siódma", "o dwudziestej pierwszej".
_RDZENIE = ["pierwsz", "drug", "trzeci", "czwart", "piąt", "szóst", "siódm", "ósm", "dziewiąt", "dziesiąt",
            "jedenast", "dwunast", "trzynast", "czternast", "piętnast", "szesnast", "siedemnast", "osiemnast",
            "dziewiętnast", "dwudziest"]
_GODZ_SLOWA = {}
for _i, _r in enumerate(_RDZENIE, start=1):
    for _k in ("ej", "ą", "a"):
        _GODZ_SLOWA[_r + _k] = _i
_GODZ_SLOWA["drugiej"] = 2
_GODZ_SLOWA.pop("drugej", None)
for _forma20, _formy in (("dwudziestej", ("pierwszej", "drugiej", "trzeciej")),
                         ("dwudziestą", ("pierwszą", "drugą", "trzecią")),
                         ("dwudziesta", ("pierwsza", "druga", "trzecia"))):
    for _j, _f in enumerate(_formy, start=1):
        _GODZ_SLOWA[f"{_forma20} {_f}"] = 20 + _j
_GODZ_SLOWA.update({"zerowej": 0, "zerową": 0})
_HOUR = rf"(?:\d{{1,2}}|{_alt(_GODZ_SLOWA)})"


def godzina(s):
    s = " ".join((s or "").lower().split())
    if s.isdigit():
        h = int(s)
        return h if 0 <= h <= 24 else None
    return _GODZ_SLOWA.get(s)


# ---------- czas po polsku (do mowy) ----------
_GODZ_MIEJSCOWNIK = ["zero", "pierwszej", "drugiej", "trzeciej", "czwartej", "piątej", "szóstej", "siódmej",
                     "ósmej", "dziewiątej", "dziesiątej", "jedenastej", "dwunastej", "trzynastej", "czternastej",
                     "piętnastej", "szesnastej", "siedemnastej", "osiemnastej", "dziewiętnastej", "dwudziestej",
                     "dwudziestej pierwszej", "dwudziestej drugiej", "dwudziestej trzeciej"]
_DNI_BIERNIK = ["w poniedziałek", "we wtorek", "w środę", "w czwartek", "w piątek", "w sobotę", "w niedzielę"]
_MIESIACE = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września",
             "października", "listopada", "grudnia"]


def odmiana(n, jeden, kilka, wiele):
    n = abs(int(n))
    if n == 1:
        return jeden
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return kilka
    return wiele


def godzina_slownie(h, m):
    """(7, 0) -> 'o siódmej'; (6, 30) -> 'o szóstej 30'; (0, 0) -> 'o północy'."""
    if h == 0 and m == 0:
        return "o północy"
    s = "o " + _GODZ_MIEJSCOWNIK[h % 24]
    if m:
        s += f" zero {m}" if m < 10 else f" {m}"
    return s


def dzien_slownie(dzien, dzis):
    roznica = (dzien - dzis).days
    if roznica == 0:
        return "dziś"
    if roznica == 1:
        return "jutro"
    if roznica == 2:
        return "pojutrze"
    if 0 < roznica < 7:
        return _DNI_BIERNIK[dzien.weekday()]
    return f"{dzien.day} {_MIESIACE[dzien.month - 1]}"


def stopnie(t):
    n = int(round(t))
    if n == 0:
        return "zero stopni"
    return ("minus " if n < 0 else "") + f"{abs(n)} " + odmiana(n, "stopień", "stopnie", "stopni")


# ---------- harmonogram (powtarzanie, DST) ----------
POWTARZANIE = {"codziennie": set(range(7)), "robocze": {0, 1, 2, 3, 4}}


def lokalny_ts(dzien, h, m, strefa):
    """Data + godzina na ścianie w strefie -> sekundy epoki. Godzina, której nie ma (wiosną 2:30),
    wypada godzinę później (3:30 CEST), godzina podwójna (jesienią 2:30) - pierwsza z dwóch."""
    return int(datetime(dzien.year, dzien.month, dzien.day, h % 24, m, tzinfo=strefa).timestamp())


def nastepne_wystapienie(godz, powtarzaj, po_ts, strefa):
    """Najbliższe zdarzenie 'HH:MM' w dniach z `powtarzaj`, ściśle po `po_ts`."""
    h, m = (int(x) for x in godz.split(":"))
    dzis = datetime.fromtimestamp(po_ts, strefa).date()
    dni = POWTARZANIE.get(powtarzaj, set(range(7)))
    for d in range(0, 9):
        dzien = dzis + timedelta(days=d)
        if dzien.weekday() not in dni:
            continue
        ts = lokalny_ts(dzien, h, m, strefa)
        if ts > po_ts:
            return ts
    return None


# ---------- rozpoznawanie poleceń ----------
_WYPELNIACZE = r"(?:(?:hej|hejka|kotku|kocie|kot|kicia|proszę|dobra|no|to|ok|okej|słuchaj|i)[\s,!.]+)*"
_P_LISTA = re.compile(
    r"^(?:(?:a\s+)?(?:jakie|jaki|co)\s+(?:mam\s+)?(?:\w+\s+)?(?:budzik|przypomnie|plan)"
    r"|(?:lista|pokaż|powiedz|przeczytaj|wymień)\s+(?:mi\s+)?(?:moje\s+)?(?:\w+\s+)?(?:budzik|przypomnie)"
    r"|(?:czy\s+)?mam\s+(?:jakieś\s+|jakiś\s+)?(?:budzik|przypomnie)"
    r"|(?:na\s+kiedy|o\s+której|na\s+którą)\s+(?:mam\s+|jest\s+)?(?:\w+\s+)?budzik)")
_P_USUN = re.compile(r"^(?:usuń|skasuj|kasuj|wyłącz|anuluj|odwołaj|wykasuj|wywal)\s+(?:mi\s+)?(.*)$")
_P_BUDZIK = re.compile(
    r"^(?:(?:ustaw|nastaw|nastawi|włącz|zrób)\s+(?:mi\s+)?budzik\w*|budzik\w*|obud[źz]\s+mnie|zbud[źz]\s+mnie"
    r"|pobudka|(?:chcę\s+)?wstać)\b")
_P_PRZYP = re.compile(
    r"^(?:(?:ustaw|zrób|dodaj)\s+(?:mi\s+)?przypomnieni\w*|przypomnij(?:\s+mi)?|przypomnieni\w*"
    r"|daj\s+mi\s+znać|daj\s+znać)\b")

_P_REL = re.compile(
    rf"\bza\s+(?:(?P<pol>pół\s+godziny)|(?P<poltorej>półtorej\s+godziny)|(?P<kwadrans>kwadrans)"
    rf"|(?P<polm>pół\s+minuty)|(?P<poltm>półtorej\s+minuty)"
    rf"|(?:(?P<ng>{_NUM})\s+)?(?:godzin\w*|godzink\w*)(?:\s+i\s+(?P<ngm>{_NUM})\s+min(?:ut\w*|\.|\b))?"
    rf"|(?:(?P<nm>{_NUM})\s+)?(?:minut\w*|minutk\w*|min\b\.?)"
    rf"|(?P<ns>{_NUM})\s+sekund\w*)")
_P_WPOL = re.compile(rf"\bwp[oó]ł\s+do\s+(?P<h>{_HOUR})\b")
_P_KWADRANS_PO = re.compile(rf"\bkwadrans\s+po\s+(?P<h>{_HOUR})\b")
_P_POLNOC = re.compile(r"\bo\s+p[oó]łnocy\b")
_P_POLUDNIE = re.compile(r"\bw\s+po[lł]udnie\b")
_P_GODZ = re.compile(
    rf"\b(?:o|na)\s+(?:godzin[ęiey]\s+|godz\.?\s+)?(?P<h>{_HOUR})(?::(?P<m>\d{{2}})|\s+(?P<mw>{_NUM})(?!\s*(?:min|sek|godz)))?\b")
_P_GODZ_GOLA = re.compile(rf"^\s*(?P<h>{_HOUR})(?::(?P<m>\d{{2}}))?\b")
_P_GODZ_PORA = re.compile(rf"\b(?P<h>\d{{1,2}})(?::(?P<m>\d{{2}}))?(?=\s+(?:rano|wieczorem|po\s+południu))")

_P_DZIS = re.compile(r"\b(?:dziś|dzisiaj|dzis)\b")
_P_JUTRO = re.compile(r"\bjutro\b")
_P_POJUTRZE = re.compile(r"\bpojutrze\b")
_DNI = {"poniedziałek": 0, "wtorek": 1, "środę": 2, "środa": 2, "czwartek": 3, "piątek": 4, "sobotę": 5,
        "sobota": 5, "niedzielę": 6, "niedziela": 6}
_P_DZIEN_TYG = re.compile(rf"\b(?:we?\s+)?(?P<d>{_alt(_DNI)})\b")
_P_CODZIENNIE = re.compile(r"\b(?:codziennie|co\s*dzień|co\s+dziennie|każdego\s+dnia|na\s+stałe|zawsze)\b")
_P_ROBOCZE = re.compile(
    r"\b(?:w\s+dni\s+(?:robocze|powszednie|pracujące)|od\s+poniedziałku\s+do\s+piątku|w\s+tygodniu)\b")
_P_RANO = re.compile(r"\b(?:rano|z\s+rana|rankiem)\b")
_P_WIECZOR = re.compile(r"\b(?:wieczor\w*|wieczór|po\s+południu|popołudniu|po\s+obiedzie)\b")


class Polecenie(dict):
    """typ: budzik | przyp | usun | lista | blad"""


def _normalizuj(tekst):
    """Tekst z transkrypcji -> (zwykły, małymi) o tej samej długości po zmianach."""
    t = " ".join(str(tekst or "").replace(" ", " ").split())
    t = re.sub(r"(\d{1,2})[.,:](\d{2})\b", r"\1:\2", t)          # 6.30 / 6,30 -> 6:30
    t = re.sub(r"\b(\d{1,2})-?(?:tej|ej|giej|ciej|mej|tą|ta)\b", r"\1", t)  # 15-tej -> 15
    t = re.sub(r"\b(\d{1,2})\s*(?:h|godz\.?)(?=\s|$)", r"\1", t)  # 7h -> 7
    t = t.strip(" .!?,;")
    return t, t.lower()


def _usun_przedrostek(maly):
    m = re.match(_WYPELNIACZE, maly)
    return m.end() if m else 0


def _ustal_czas(t, teraz, strefa, typ, od=0):
    """t = tekst małymi, od = koniec słów wyzwalacza. Zwraca (ts, powtarzaj, godz, spany, blad)."""
    spany = []
    teraz_lok = datetime.fromtimestamp(teraz, strefa)
    dzis = teraz_lok.date()

    def znajdz(wzor):
        m = wzor.search(t)
        if m:
            spany.append(m.span())
        return m

    powtarzaj = None
    if znajdz(_P_ROBOCZE):
        powtarzaj = "robocze"
    elif znajdz(_P_CODZIENNIE):
        powtarzaj = "codziennie"

    rel = znajdz(_P_REL)
    if rel:
        g = rel.groupdict()
        if g["pol"]:
            sek = 30 * 60
        elif g["poltorej"]:
            sek = 90 * 60
        elif g["kwadrans"]:
            sek = 15 * 60
        elif g["polm"]:
            sek = 30
        elif g["poltm"]:
            sek = 90
        elif g["ns"]:
            sek = liczba(g["ns"]) or 0
        elif g["nm"] is not None or ("min" in rel.group(0) and "godz" not in rel.group(0)):
            sek = 60 * (liczba(g["nm"]) if g["nm"] else 1)
        else:
            sek = 3600 * (liczba(g["ng"]) if g["ng"] else 1) + 60 * (liczba(g["ngm"]) if g["ngm"] else 0)
        if sek <= 0:
            return None, None, None, spany, "Za ile? Powiedz np. za 10 minut."
        return teraz + sek, None, None, spany, None

    # dzień
    dzien, dzien_jawny = dzis, False
    if znajdz(_P_POJUTRZE):
        dzien, dzien_jawny = dzis + timedelta(days=2), True
    elif znajdz(_P_JUTRO):
        dzien, dzien_jawny = dzis + timedelta(days=1), True
    elif znajdz(_P_DZIS):
        dzien_jawny = True
    tydz = None
    m = znajdz(_P_DZIEN_TYG)
    if m and not dzien_jawny:
        tydz = _DNI[m.group("d")]
    rano, wieczor = bool(znajdz(_P_RANO)), bool(znajdz(_P_WIECZOR))

    # godzina
    h = mi = None
    for wzor, jak in ((_P_WPOL, "wpol"), (_P_KWADRANS_PO, "kwadrans"), (_P_POLNOC, "polnoc"),
                      (_P_POLUDNIE, "poludnie"), (_P_GODZ, "godz"), (_P_GODZ_PORA, "godz")):
        m = wzor.search(t)
        if not m:
            continue
        if jak == "polnoc":
            h, mi = 0, 0
        elif jak == "poludnie":
            h, mi = 12, 0
        else:
            hh = godzina(m.group("h"))
            if hh is None:
                continue
            if jak == "wpol":
                h, mi = (hh - 1) % 24, 30
            elif jak == "kwadrans":
                h, mi = hh % 24, 15
            else:
                h = hh % 24
                mm = m.groupdict().get("m")
                mw = m.groupdict().get("mw")
                mi = int(mm) if mm else (liczba(mw) if mw else 0)
                if mi is None or mi > 59:
                    continue
        spany.append(m.span())
        break
    if h is None and typ == "budzik":
        # "budzik 7:30", "obudź mnie 6" - godzina zaraz po słowie budzika
        zakryty = list(t)
        for a, b in spany:
            zakryty[a:b] = " " * (b - a)
        m = _P_GODZ_GOLA.search("".join(zakryty)[od:])
        if m and godzina(m.group("h")) is not None:
            h, mi = godzina(m.group("h")) % 24, int(m.group("m") or 0)
    if h is None:
        if typ == "przyp" and (dzien_jawny or tydz is not None):
            h, mi = (19, 0) if wieczor else (9, 0)
        else:
            return None, None, None, spany, ("O której? Powiedz np. obudź mnie jutro o siódmej." if typ == "budzik"
                                             else "Nie złapałam godziny. Powiedz np. przypomnij mi o 15 zadzwonić.")
    if wieczor and h < 12:
        h += 12
    elif rano and h == 12:
        h = 0

    if powtarzaj:
        ts = nastepne_wystapienie(f"{h:02d}:{mi:02d}", powtarzaj, teraz, strefa)
        return ts, powtarzaj, f"{h:02d}:{mi:02d}", spany, None
    if tydz is not None:
        dni = (tydz - dzis.weekday()) % 7
        dzien = dzis + timedelta(days=dni)
        if dni == 0 and lokalny_ts(dzien, h, mi, strefa) <= teraz:
            dzien += timedelta(days=7)
        return lokalny_ts(dzien, h, mi, strefa), None, None, spany, None
    ts = lokalny_ts(dzien, h, mi, strefa)
    if not dzien_jawny and ts <= teraz:
        # "o 3" po południu przy przypomnieniu = 15:00 dziś, jeśli jeszcze nie minęła
        if typ == "przyp" and not rano and not wieczor and 1 <= h <= 11 and lokalny_ts(dzien, h + 12, mi, strefa) > teraz:
            ts = lokalny_ts(dzien, h + 12, mi, strefa)
        else:
            ts = lokalny_ts(dzien + timedelta(days=1), h, mi, strefa)
    if ts <= teraz:
        return None, None, None, spany, "Ta godzina już minęła."
    return ts, None, None, spany, None


_POCZATEK_TRESCI = re.compile(r"^(?:[,:;\-–]\s*)*(?:(?:mi|proszę|to|i)\s+|[,:;\-–]\s*)*")
_KONIEC_TRESCI = re.compile(r"(?:\s*[,:;\-–]|\s+(?:proszę|dzięki|dziękuję|i|a|o))*\s*$")


def _tresc(zwykly, spany):
    wolne = [True] * len(zwykly)
    for a, b in spany:
        for i in range(a, b):
            wolne[i] = False
    t = "".join(c if wolne[i] else " " for i, c in enumerate(zwykly))
    t = " ".join(t.split())
    for _ in range(3):
        t = _POCZATEK_TRESCI.sub("", t)
        t = _KONIEC_TRESCI.sub("", t)
    t = re.sub(r"^(ż|Ż)ebym\b", r"\1ebyś", t)
    t = re.sub(r"^(a|A)bym\b", r"\1byś", t)
    t = re.sub(r"^(ż|Ż)e mam\b", r"\1e masz", t)
    t = t.strip(" .,;:!?-")
    return t


def rozpoznaj(tekst, teraz=None, strefa=None):
    """Tekst z transkrypcji -> Polecenie albo None (zwykła wiadomość do bota / notatka)."""
    teraz = int(teraz if teraz is not None else time.time())
    strefa = strefa or ZoneInfo(STREFA)
    zwykly, maly = _normalizuj(tekst)
    if not maly or len(maly) > 200:
        return None
    od = _usun_przedrostek(maly)
    zwykly, maly = zwykly[od:], maly[od:]

    if _P_LISTA.search(maly):
        co = "budzik" if "budzik" in maly and "przypomn" not in maly else (
            "przyp" if "przypomn" in maly and "budzik" not in maly else "wszystko")
        return Polecenie(typ="lista", co=co)

    m = _P_USUN.match(maly)
    if m and re.search(r"budzik|przypomn|wszystk|najbliższ|drzemk", m.group(1)):
        reszta = m.group(1)
        wszystkie = bool(re.search(r"\bwszystk\w*|\bkażd\w*|budziki\b|przypomnienia\b", reszta))
        if re.match(r"^(?:wszystko|wszystkie)\s*$", reszta):
            co = "wszystko"
        elif "budzik" in reszta or "drzemk" in reszta:
            co = "budzik"
        elif "przypomn" in reszta:
            co = "przyp"
        else:
            co = "wszystko"
        klucz = re.sub(r"^.*?(?:budzik\w*|przypomnieni\w*|najbliższ\w*)\s*", "", reszta)
        klucz = re.sub(r"^(?:o|na|z|dla|do|od)\s+", "", klucz).strip(" .,")
        return Polecenie(typ="usun", co=co, wszystkie=wszystkie, klucz=klucz,
                         najblizsze="najbliższ" in reszta)

    typ = "budzik" if _P_BUDZIK.match(maly) else "przyp" if _P_PRZYP.match(maly) else None
    if typ is None:
        return None
    wyzwalacz = (_P_BUDZIK if typ == "budzik" else _P_PRZYP).match(maly)
    ts, powtarzaj, godz, spany, blad = _ustal_czas(maly, teraz, strefa, typ, wyzwalacz.end())
    if blad:
        return Polecenie(typ="blad", co=typ, komunikat=blad)
    if ts - teraz > MAX_DNI * 86400:
        return Polecenie(typ="blad", co=typ, komunikat="Za daleko w przyszłość.")
    tresc = _tresc(zwykly, [wyzwalacz.span()] + spany) if typ == "przyp" else ""
    return Polecenie(typ=typ, ts=int(ts), powtarzaj=powtarzaj, godz=godz, tekst=tresc)


# ---------- pogoda (Open-Meteo, bez klucza) ----------
_POGODA_OPIS = [
    ((0,), "słonecznie", "bezchmurnie"), ((1,), "pogodnie", "pogodnie"), ((2,), "trochę chmur", "trochę chmur"),
    ((3,), "szaro", "szaro"), ((45, 48), "mgła", "mgła"), ((51, 53, 55, 56, 57), "mży", "mży"),
    ((61, 63, 66), "pada deszcz", "pada deszcz"), ((65, 67), "leje", "leje"),
    ((71, 73, 77), "pada śnieg", "pada śnieg"), ((75,), "sypie śnieg", "sypie śnieg"),
    ((80, 81), "przelotnie pada", "przelotnie pada"), ((82,), "ulewa", "ulewa"),
    ((85, 86), "śnieżyca", "śnieżyca"), ((95, 96, 99), "burza", "burza"),
]


def opis_pogody(temp, kod, dzien=True):
    """(2.3, 3) -> '2 stopnie i szaro'."""
    opis = next(((d if dzien else n) for kody, d, n in _POGODA_OPIS if kod in kody), "")
    return stopnie(temp) + (f" i {opis}" if opis else "")


def dopisek_pogody(temp, kod, los):
    if kod in (61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99) or 51 <= kod <= 57:
        return "Weź parasol."
    if kod in (71, 73, 75, 77, 85, 86):
        return "Uważaj na drodze."
    if temp <= -5:
        return "Czapka obowiązkowa."
    if temp >= 25:
        return "Będzie upał."
    return los.choice(["", "", "Dasz radę.", "Kawa czeka."])


class Pogoda:
    URL = "https://api.open-meteo.com/v1/forecast"

    def __init__(self, lat=None, lon=None, strefa=STREFA, pobierz=None, zegar=time.time, cache_s=600):
        self.lat, self.lon, self.strefa = lat, lon, strefa
        self.pobierz = pobierz or self._pobierz
        self.zegar, self.cache_s = zegar, cache_s
        self._ostatnia, self._kiedy = None, 0.0

    def _pobierz(self):
        q = urllib.parse.urlencode({"latitude": self.lat, "longitude": self.lon, "timezone": self.strefa,
                                    "current": "temperature_2m,weather_code,is_day"})
        with urllib.request.urlopen(f"{self.URL}?{q}", timeout=5) as odp:
            return json.loads(odp.read().decode())

    def teraz(self):
        """{'temp', 'kod', 'dzien'} albo None (brak sieci albo brak lokalizacji w konfiguracji)."""
        if self.lat is None or self.lon is None:
            return None
        if self._ostatnia and self.zegar() - self._kiedy < self.cache_s:
            return self._ostatnia
        try:
            c = (self.pobierz() or {}).get("current") or {}
            wynik = {"temp": float(c["temperature_2m"]), "kod": int(c.get("weather_code", -1)),
                     "dzien": bool(c.get("is_day", 1))}
        except Exception:  # sieć, JSON, brak pola - budzik i tak dzwoni
            return None
        self._ostatnia, self._kiedy = wynik, self.zegar()
        return wynik


# ---------- teksty mowy ----------
def tekst_budzika(pogoda, drzemka=0, los=random):
    powitanie = "Koniec drzemki. Wstawaj!" if drzemka else los.choice(
        ["Wstawaj.", "Pobudka!", "Dzień dobry, czas wstawać.", "Wstajemy!"])
    if not pogoda:
        return f"{powitanie} Wyjrzyj przez okno."
    dop = dopisek_pogody(pogoda["temp"], pogoda["kod"], los)
    return f"{powitanie} Za oknem {opis_pogody(pogoda['temp'], pogoda['kod'], pogoda['dzien'])}. {dop}".strip()


def tekst_przypomnienia(tresc, drzemka=0, los=random):
    if not tresc:
        return los.choice(["Ding! Prosiłeś o przypomnienie. To właśnie ono.",
                           "Przypominam. O czym? Tego mi nie powiedziałeś."])
    if tresc.lower().startswith("o "):
        szablon = los.choice(["Przypominam {t}.", "Hej, melduję: przypominam {t}.",
                              "Puk puk. Przypominam {t}."])
    else:
        szablon = los.choice(["Przypominam: {t}.", "Hej, melduję: {t}.", "Puk puk. {T}.",
                              "Uwaga, ważna sprawa: {t}."])
    tekst = szablon.format(t=tresc, T=tresc[:1].upper() + tresc[1:])
    if drzemka:
        tekst = "Znowu ja. " + tekst
    ogon = los.choice(["", "", "Nie mów potem, że nie mówiłam.", "Ja tylko przypominam."])
    return (tekst + " " + ogon).strip()


def _kiedy_slownie(wpis, teraz, strefa, z_wzgledem=True):
    lok = datetime.fromtimestamp(wpis["ts"], strefa)
    if wpis.get("powtarzaj"):
        h, m = (int(x) for x in wpis["godz"].split(":"))
        kiedy = "codziennie" if wpis["powtarzaj"] == "codziennie" else "w dni robocze"
        return f"{kiedy} {godzina_slownie(h, m)}"
    roznica = wpis["ts"] - teraz
    if z_wzgledem and roznica < 120:
        return f"za {max(1, roznica)} " + odmiana(max(1, roznica), "sekundę", "sekundy", "sekund")
    if z_wzgledem and roznica < 90 * 60:
        n = int(round(roznica / 60))
        return "za minutę" if n == 1 else f"za {n} " + odmiana(n, "minutę", "minuty", "minut")
    dzis = datetime.fromtimestamp(teraz, strefa).date()
    return f"{dzien_slownie(lok.date(), dzis)} {godzina_slownie(lok.hour, lok.minute)}"


def potwierdzenie(wpis, teraz, strefa, los=random):
    kiedy = _kiedy_slownie(wpis, teraz, strefa)
    if wpis["typ"] == "budzik":
        return f"Budzik {kiedy}. " + los.choice(["Śpij dobrze.", "Będę punktualnie.", "Pilnuję.", ""])
    t = wpis.get("tekst") or ""
    if not t:
        return f"Dobrze, przypomnę {kiedy}."
    return f"Dobrze, przypomnę {kiedy} {t}." if t.lower().startswith("o ") else f"Dobrze, przypomnę {kiedy}: {t}."


def lista_slownie(wpisy, teraz, strefa, co="wszystko"):
    if co != "wszystko":
        wpisy = [w for w in wpisy if w["typ"] == co]
    if not wpisy:
        return {"budzik": "Nie masz żadnego budzika.", "przyp": "Nie masz żadnych przypomnień."}.get(
            co, "Nic nie mam w planie.")
    czesci = []
    for w in wpisy[:4]:
        kiedy = _kiedy_slownie(w, teraz, strefa)
        if w["typ"] == "budzik":
            czesci.append(f"budzik {kiedy}")
        else:
            t = w.get("tekst") or ""
            czesci.append(f"przypomnienie {kiedy}" + (f", {t}" if t else ""))
    n = len(wpisy)
    wstep = "Masz jedną rzecz: " if n == 1 else f"Masz {n} " + odmiana(n, "rzecz", "rzeczy", "rzeczy") + ": "
    tekst = wstep + "; ".join(czesci) + "."
    if n > 4:
        tekst += f" I jeszcze {n - 4}."
    return tekst[0].upper() + tekst[1:]


# ---------- trwały plan ----------
class Harmonogram:
    """Lista budzików i przypomnień w pliku JSON (zapis atomowy, chmod 600)."""

    def __init__(self, sciezka, strefa=STREFA, zegar=time.time):
        self.sciezka = os.path.expanduser(sciezka)
        self.strefa = ZoneInfo(strefa) if isinstance(strefa, str) else strefa
        self.zegar = zegar
        self._lock = threading.RLock()

    def _wczytaj(self):
        try:
            with open(self.sciezka, encoding="utf-8") as f:
                dane = json.load(f)
            return [w for w in dane.get("wpisy", []) if isinstance(w, dict) and "ts" in w and "id" in w]
        except FileNotFoundError:
            return []
        except (OSError, ValueError):
            return []

    def _zapisz(self, wpisy):
        os.makedirs(os.path.dirname(self.sciezka) or ".", exist_ok=True)
        tmp = self.sciezka + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"wpisy": sorted(wpisy, key=lambda w: w["ts"])}, f, ensure_ascii=False, indent=1)
            f.write("\n")
        os.replace(tmp, self.sciezka)

    def _posprzataj(self, wpisy, teraz):
        """Przeterminowane (starsze niż SPOZNIENIE_S): jednorazowe znikają, powtarzane idą dalej."""
        zmiana, wynik = False, []
        for w in wpisy:
            if w["ts"] < teraz - SPOZNIENIE_S:
                zmiana = True
                if w.get("powtarzaj"):
                    w = dict(w, ts=nastepne_wystapienie(w["godz"], w["powtarzaj"], teraz, self.strefa), drzemka=0)
                else:
                    continue
            wynik.append(w)
        return wynik, zmiana

    def wpisy(self):
        with self._lock:
            teraz = int(self.zegar())
            wpisy, zmiana = self._posprzataj(self._wczytaj(), teraz)
            if zmiana:
                self._zapisz(wpisy)
            return sorted(wpisy, key=lambda w: w["ts"])

    def dodaj(self, pol):
        wpis = {"id": secrets.token_hex(3), "typ": pol["typ"], "ts": int(pol["ts"]),
                "tekst": pol.get("tekst") or "", "powtarzaj": pol.get("powtarzaj"), "godz": pol.get("godz"),
                "drzemka": 0, "utworzono": int(self.zegar())}
        with self._lock:
            wpisy = self.wpisy()
            wpisy.append(wpis)
            self._zapisz(wpisy)
        return wpis

    def znajdz(self, id_):
        return next((w for w in self.wpisy() if w["id"] == id_), None)

    def usun(self, pol):
        """Polecenie usun -> lista usuniętych wpisów."""
        with self._lock:
            wpisy = self.wpisy()
            co = pol.get("co", "wszystko")
            pasuja = [w for w in wpisy if co == "wszystko" or w["typ"] == co]
            klucz = (pol.get("klucz") or "").lower()
            if klucz and co == "przyp":
                slowa = [s[:4] for s in re.findall(r"\w+", klucz) if len(s) >= 4]
                pasuja = [w for w in pasuja
                          if any(t.lower().startswith(s) for s in slowa for t in re.findall(r"\w+", w.get("tekst") or ""))]
            elif not pol.get("wszystkie") and co != "wszystko":
                pasuja = pasuja[:1]  # "usuń budzik" = najbliższy
            elif pol.get("najblizsze"):
                pasuja = pasuja[:1]
            ids = {w["id"] for w in pasuja}
            if ids:
                self._zapisz([w for w in wpisy if w["id"] not in ids])
            return pasuja

    def usun_id(self, id_):
        with self._lock:
            wpisy = self.wpisy()
            zostaja = [w for w in wpisy if w["id"] != id_]
            if len(zostaja) == len(wpisy):
                return False
            self._zapisz(zostaja)
            return True

    def stop(self, id_):
        """Wyłączony przyciskiem: jednorazowy znika, powtarzany przechodzi na następny raz."""
        with self._lock:
            wpisy = self.wpisy()
            w = next((x for x in wpisy if x["id"] == id_), None)
            if w is None:
                return None
            teraz = int(self.zegar())
            if w.get("powtarzaj"):
                w["ts"] = nastepne_wystapienie(w["godz"], w["powtarzaj"], teraz + 60, self.strefa)
                w["drzemka"] = 0
            else:
                wpisy.remove(w)
            self._zapisz(wpisy)
            return w

    def drzemka(self, id_, minut):
        with self._lock:
            wpisy = self.wpisy()
            w = next((x for x in wpisy if x["id"] == id_), None)
            if w is None:
                return None
            w["ts"] = int(self.zegar()) + int(minut) * 60
            w["drzemka"] = int(w.get("drzemka") or 0) + 1
            self._zapisz(wpisy)
            return w

    def do_statusu(self, ascii_=True, ile=5):
        """Pole `bz` w /status: najbliższe zdarzenia (pilot dzwoni sam, także po głębokim śnie)."""
        wynik = []
        for w in self.wpisy()[:ile]:
            x = {"id": w["id"], "r": "b" if w["typ"] == "budzik" else "p", "k": int(w["ts"]),
                 "o": pod_ekran(w.get("tekst") or "", 40, ascii_)}
            if w.get("powtarzaj"):
                x["p"] = "c" if w["powtarzaj"] == "codziennie" else "r"
            if w.get("drzemka"):
                x["d"] = int(w["drzemka"])
            wynik.append(x)
        return wynik

    def przesuniecie(self, teraz=None):
        """Sekundy od UTC w strefie (CET 3600, CEST 7200) - pilot pokazuje godziny lokalnie."""
        teraz = self.zegar() if teraz is None else teraz
        return int(datetime.fromtimestamp(teraz, self.strefa).utcoffset().total_seconds())


_DNI_KROTKO = ["pn", "wt", "sr", "cz", "pt", "sb", "nd"]


def etykieta(wpis, teraz, strefa):
    """Krótko na ekran: 'jutro 07:00', 'codz. 07:00', 'pt 10:00', '24.12 18:00'."""
    lok = datetime.fromtimestamp(wpis["ts"], strefa)
    godz = lok.strftime("%H:%M")
    if not wpis.get("powtarzaj") and 0 <= wpis["ts"] - teraz < 120 and lok.second:
        godz = lok.strftime("%H:%M:%S")  # "za 30 sekund" to nie pełna minuta: 19:45:19, nie 19:45
    if wpis.get("powtarzaj"):
        return ("codz. " if wpis["powtarzaj"] == "codziennie" else "rob. ") + godz
    roznica = (lok.date() - datetime.fromtimestamp(teraz, strefa).date()).days
    if roznica == 0:
        return "dzis " + godz
    if roznica == 1:
        return "jutro " + godz
    if 1 < roznica < 7:
        return _DNI_KROTKO[lok.weekday()] + " " + godz
    return lok.strftime("%d.%m ") + godz


def usuniecie_slownie(usuniete, teraz, strefa, co="wszystko"):
    n = len(usuniete)
    if n == 0:
        return {"budzik": "Nie masz żadnego budzika do usunięcia.",
                "przyp": "Nie znalazłam takiego przypomnienia."}.get(co, "Nie było czego usuwać.")
    if n == 1:
        w = usuniete[0]
        nazwa = "budzik" if w["typ"] == "budzik" else "przypomnienie"
        return f"Usunęłam {nazwa} {_kiedy_slownie(w, teraz, strefa, z_wzgledem=False)}."
    return f"Usunęłam {n} " + odmiana(n, "rzecz", "rzeczy", "rzeczy") + "."
