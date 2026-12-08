"""Tekst pod mały ekran: polskie znaki -> ASCII (wbudowane czcionki M5GFX nie mają ą/ę), skracanie."""
import unicodedata

_MAPA = str.maketrans({
    "ą": "a", "ć": "c", "ę": "e", "ł": "l", "ń": "n", "ó": "o", "ś": "s", "ź": "z", "ż": "z",
    "Ą": "A", "Ć": "C", "Ę": "E", "Ł": "L", "Ń": "N", "Ó": "O", "Ś": "S", "Ź": "Z", "Ż": "Z",
    "…": "...", "→": "->", "←": "<-", "—": "-", "–": "-", "„": '"', "”": '"', "“": '"',
    "‘": "'", "’": "'", "×": "x", "≥": ">=", "≤": "<=", " ": " ", "▲": "^", "▼": "v",
})


def na_ascii(tekst):
    if not tekst:
        return ""
    t = str(tekst).translate(_MAPA)
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if ord(c) < 128 and not unicodedata.combining(c))
    return t


def jedna_linia(tekst):
    return " ".join(str(tekst or "").split())


def skroc(tekst, maks):
    t = jedna_linia(tekst)
    if len(t) <= maks:
        return t
    cut = t[: maks - 3]
    spacja = cut.rfind(" ")
    if spacja > maks // 2:
        cut = cut[:spacja]
    return cut.rstrip(" ,.;:-") + "..."


def pod_ekran(tekst, maks, ascii_=True):
    t = skroc(tekst, maks if not ascii_ else maks * 2)
    if ascii_:
        t = na_ascii(t)
    return skroc(t, maks)
