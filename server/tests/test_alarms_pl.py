"""Polish alarm commands (ported from the original project): parsing, schedule, DST, phrases, weather."""
import json
import os
import random
import tempfile
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from agentpilot import alarms_pl as b

W = ZoneInfo("Europe/Warsaw")


def ts(r, m, d, h, mi=0, s=0):
    return int(datetime(r, m, d, h, mi, s, tzinfo=W).timestamp())


def lok(t):
    return datetime.fromtimestamp(t, W).strftime("%Y-%m-%d %H:%M")


TERAZ = ts(2026, 12, 6, 21, 10)  # niedziela wieczór


class Zegar:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def roz(tekst, teraz=TERAZ):
    return b.rozpoznaj(tekst, teraz, W)


class TestParsowanie(unittest.TestCase):
    def kiedy(self, tekst, teraz=TERAZ):
        p = roz(tekst, teraz)
        self.assertIsNotNone(p, tekst)
        self.assertIn(p["typ"], ("budzik", "przyp"), (tekst, p))
        return lok(p["ts"])

    def test_budzik_jutro_o_7(self):
        self.assertEqual(self.kiedy("Obudź mnie jutro o 7."), "2026-12-07 07:00")
        self.assertEqual(roz("Obudź mnie jutro o 7.")["typ"], "budzik")

    def test_budzik_formy_godziny(self):
        for tekst in ("Budzik na 6:30", "Budzik na 6.30.", "budzik na szóstą trzydzieści", "Budzik 6:30",
                      "Kotku, obudź mnie o wpół do siódmej", "Ustaw budzik na 6,30"):
            self.assertEqual(self.kiedy(tekst), "2026-12-07 06:30", tekst)

    def test_budzik_slownie_i_przyrostek(self):
        self.assertEqual(self.kiedy("Obudź mnie jutro o siódmej."), "2026-12-07 07:00")
        self.assertEqual(self.kiedy("Obudź mnie o 15-tej"), "2026-12-07 15:00")
        self.assertEqual(self.kiedy("Obudź mnie o dwudziestej pierwszej trzydzieści"), "2026-12-06 21:30")
        self.assertEqual(self.kiedy("Obudź mnie kwadrans po siódmej"), "2026-12-07 07:15")

    def test_budzik_dzis_jesli_jeszcze_nie_minela(self):
        rano = ts(2026, 12, 7, 5, 0)
        self.assertEqual(self.kiedy("budzik na 7", rano), "2026-12-07 07:00")

    def test_budzik_dzien_tygodnia(self):
        self.assertEqual(self.kiedy("Obudź mnie w poniedziałek o 6:15"), "2026-12-07 06:15")
        self.assertEqual(self.kiedy("Budzik w środę na 5"), "2026-12-09 05:00")
        # niedziela, a jest już 21:10: "w niedzielę o 8" = za tydzień
        self.assertEqual(self.kiedy("Budzik w niedzielę o 8"), "2026-12-13 08:00")

    def test_budzik_codziennie_i_robocze(self):
        p = roz("Budzik codziennie o 7")
        self.assertEqual((p["powtarzaj"], p["godz"], lok(p["ts"])), ("codziennie", "07:00", "2026-12-07 07:00"))
        piatek = ts(2026, 12, 11, 8, 0)
        p = roz("Budzik w dni robocze na 6", piatek)
        self.assertEqual((p["powtarzaj"], lok(p["ts"])), ("robocze", "2026-12-14 06:00"))  # pomija weekend

    def test_budzik_bez_godziny(self):
        p = roz("Obudź mnie jutro rano")
        self.assertEqual((p["typ"], p["co"]), ("blad", "budzik"))
        self.assertIn("O której", p["komunikat"])

    def test_przypomnienie_za_minuty(self):
        p = roz("Przypomnij mi za 10 minut o spotkaniu.")
        self.assertEqual((p["typ"], p["ts"] - TERAZ, p["tekst"]), ("przyp", 600, "o spotkaniu"))
        self.assertEqual(roz("Przypomnij mi za dziesięć minut o herbacie")["ts"] - TERAZ, 600)
        self.assertEqual(roz("przypomnij mi za minutę")["ts"] - TERAZ, 60)
        self.assertEqual(roz("Przypomnij mi za pół godziny wyjąć pranie")["ts"] - TERAZ, 1800)
        self.assertEqual(roz("Przypomnij mi za kwadrans")["ts"] - TERAZ, 900)
        self.assertEqual(roz("Przypomnij mi za godzinę i 15 minut")["ts"] - TERAZ, 4500)
        self.assertEqual(roz("Przypomnij mi za 2 godziny")["ts"] - TERAZ, 7200)
        self.assertEqual(roz("przypomnij mi za 30 sekund test")["ts"] - TERAZ, 30)
        self.assertEqual(roz("Przypomnij mi za półtorej minuty o teście snu.")["ts"] - TERAZ, 90)
        self.assertEqual(roz("Przypomnij mi za pół minuty")["ts"] - TERAZ, 30)
        self.assertEqual(roz("Przypomnij mi za półtorej godziny")["ts"] - TERAZ, 5400)
        self.assertEqual(roz("Przypomnij mi za pół godziny wyjąć pranie")["tekst"], "wyjąć pranie")

    def test_przypomnienie_o_godzinie_z_trescia(self):
        p = roz("Przypomnij mi o 15 zadzwonić do Tomka.")
        self.assertEqual((lok(p["ts"]), p["tekst"]), ("2026-12-07 15:00", "zadzwonić do Tomka"))
        p = roz("Przypomnij mi, o 15.00, zadzwonić do Tomka")
        self.assertEqual((lok(p["ts"]), p["tekst"]), ("2026-12-07 15:00", "zadzwonić do Tomka"))
        p = roz("Przypomnij mi żebym zadzwonił do Tomka o 18")
        self.assertEqual(p["tekst"], "żebyś zadzwonił do Tomka")
        p = roz("Przypomnij mi o 8 wieczorem o serialu")
        self.assertEqual((lok(p["ts"]), p["tekst"]), ("2026-12-07 20:00", "o serialu"))

    def test_przypomnienie_o_3_po_poludniu(self):
        poludnie = ts(2026, 12, 7, 13, 0)
        self.assertEqual(self.kiedy("Przypomnij mi o 3 zadzwonić do mamy", poludnie), "2026-12-07 15:00")
        self.assertEqual(self.kiedy("Przypomnij mi o 3 rano o pociągu", poludnie), "2026-12-08 03:00")

    def test_przypomnienie_jutro_bez_godziny(self):
        p = roz("Przypomnij mi jutro o rachunkach")
        self.assertEqual((lok(p["ts"]), p["tekst"]), ("2026-12-07 09:00", "o rachunkach"))
        p = roz("Przypomnij mi w piątek o 10 o fakturach")
        self.assertEqual((lok(p["ts"]), p["tekst"]), ("2026-12-11 10:00", "o fakturach"))

    def test_przypomnienie_bez_czasu(self):
        self.assertEqual(roz("przypomnij mi o spotkaniu")["typ"], "blad")

    def test_usun_i_lista(self):
        self.assertEqual(roz("Usuń budzik.")["typ"], "usun")
        self.assertEqual(roz("Usuń budzik.")["co"], "budzik")
        p = roz("Usuń przypomnienie o Tomku")
        self.assertEqual((p["co"], p["klucz"]), ("przyp", "tomku"))
        p = roz("Usuń wszystkie przypomnienia")
        self.assertEqual((p["co"], p["wszystkie"]), ("przyp", True))
        self.assertEqual(roz("Usuń wszystko")["co"], "wszystko")
        self.assertEqual(roz("Jakie mam przypomnienia?"), {"typ": "lista", "co": "przyp"})
        self.assertEqual(roz("Jakie mam budziki")["co"], "budzik")
        self.assertEqual(roz("Hej, jakie mam plany?")["co"], "wszystko")
        self.assertEqual(roz("Na kiedy mam budzik?")["typ"], "lista")

    def test_zwykle_wiadomosci_nie_sa_poleceniem(self):
        for tekst in ("Sprawdź proszę stan zamówień Allegro", "Zrób notatkę o budziku", "",
                      "Kup mleko o 7", "Pamiętaj o spotkaniu z Tomkiem", "Wyślij raport do szefa"):
            self.assertIsNone(roz(tekst), tekst)


class TestDST(unittest.TestCase):
    def test_codziennie_7_przez_zmiane_na_letni(self):
        # 29.03.2026 o 2:00 zegary +1 h. Budzik codziennie 7:00 dzwoni o 7:00 lokalnie oba dni.
        sobota = ts(2026, 3, 28, 7, 30)
        pierwszy = b.nastepne_wystapienie("07:00", "codziennie", sobota, W)
        drugi = b.nastepne_wystapienie("07:00", "codziennie", pierwszy, W)
        self.assertEqual((lok(pierwszy), lok(drugi)), ("2026-03-29 07:00", "2026-03-30 07:00"))
        self.assertEqual(drugi - pierwszy, 24 * 3600)
        # między sobotą 7:00 (CET) a niedzielą 7:00 (CEST) mijają tylko 23 h
        self.assertEqual(pierwszy - ts(2026, 3, 28, 7, 0), 23 * 3600)

    def test_codziennie_przez_zmiane_na_zimowy(self):
        sobota = ts(2026, 10, 24, 8, 0)
        pierwszy = b.nastepne_wystapienie("07:00", "codziennie", sobota, W)
        self.assertEqual(lok(pierwszy), "2026-10-25 07:00")
        self.assertEqual(pierwszy - ts(2026, 10, 24, 7, 0), 25 * 3600)

    def test_godzina_ktorej_nie_ma(self):
        # 29.03 2:30 nie istnieje - budzik wypada o 3:30 CEST (1:30 UTC), nie przepada
        t = b.lokalny_ts(datetime(2026, 3, 29).date(), 2, 30, W)
        self.assertEqual(datetime.utcfromtimestamp(t).strftime("%H:%M"), "01:30")
        p = roz("Obudź mnie jutro o 2:30", ts(2026, 3, 28, 22, 0))
        self.assertEqual(lok(p["ts"]), "2026-03-29 03:30")

    def test_za_10_minut_przez_zmiane(self):
        # względny czas to zawsze prawdziwe sekundy, niezależnie od zegara na ścianie
        p = roz("Przypomnij mi za 10 minut", ts(2026, 3, 29, 1, 55))
        self.assertEqual(lok(p["ts"]), "2026-03-29 03:05")

    def test_przesuniecie_strefy(self):
        h = b.Harmonogram(os.path.join(tempfile.mkdtemp(), "b.json"), W, Zegar(TERAZ))
        self.assertEqual(h.przesuniecie(ts(2026, 12, 6, 12)), 3600)
        self.assertEqual(h.przesuniecie(ts(2026, 7, 6, 12)), 7200)


class TestHarmonogram(unittest.TestCase):
    def setUp(self):
        self.plik = os.path.join(tempfile.mkdtemp(), "budziki.json")
        self.z = Zegar(TERAZ)
        self.h = b.Harmonogram(self.plik, "Europe/Warsaw", self.z)

    def dodaj(self, tekst):
        return self.h.dodaj(roz(tekst, self.z.t))

    def test_zapis_trwaly_i_kolejnosc(self):
        self.dodaj("Obudź mnie jutro o 7")
        self.dodaj("Przypomnij mi za 10 minut o spotkaniu")
        self.assertEqual(oct(os.stat(self.plik).st_mode & 0o777), "0o600")
        nowy = b.Harmonogram(self.plik, "Europe/Warsaw", self.z)
        self.assertEqual([w["typ"] for w in nowy.wpisy()], ["przyp", "budzik"])
        st = nowy.do_statusu()
        self.assertEqual([x["r"] for x in st], ["p", "b"])
        self.assertEqual(st[0]["o"], "o spotkaniu")
        self.assertEqual(st[0]["k"], TERAZ + 600)

    def test_uszkodzony_plik_nie_wywraca(self):
        with open(self.plik, "w") as f:
            f.write("{nie json")
        self.assertEqual(self.h.wpisy(), [])

    def test_stop_jednorazowy_i_powtarzany(self):
        w1 = self.dodaj("Obudź mnie jutro o 7")
        w2 = self.dodaj("Budzik codziennie o 6:30")
        self.z.t = w2["ts"] + 20
        self.assertIsNotNone(self.h.stop(w2["id"]))
        w2b = self.h.znajdz(w2["id"])
        self.assertEqual(lok(w2b["ts"]), "2026-12-08 06:30")
        self.z.t = w1["ts"] + 5
        self.h.stop(w1["id"])
        self.assertIsNone(self.h.znajdz(w1["id"]))
        self.assertIsNone(self.h.stop("nieznany"))

    def test_drzemka(self):
        w = self.dodaj("Obudź mnie jutro o 7")
        self.z.t = w["ts"] + 3
        d = self.h.drzemka(w["id"], 9)
        self.assertEqual((d["ts"], d["drzemka"]), (w["ts"] + 3 + 540, 1))
        self.assertEqual(self.h.do_statusu()[0]["d"], 1)

    def test_przeterminowane(self):
        w1 = self.dodaj("Przypomnij mi za 10 minut o herbacie")
        w2 = self.dodaj("Budzik codziennie o 7")
        self.z.t = TERAZ + 600 + b.SPOZNIENIE_S - 1
        self.assertIsNotNone(self.h.znajdz(w1["id"]))  # w oknie spóźnienia: pilot jeszcze zadzwoni
        self.z.t = ts(2026, 12, 7, 8, 0)
        self.assertIsNone(self.h.znajdz(w1["id"]))
        self.assertEqual(lok(self.h.znajdz(w2["id"])["ts"]), "2026-12-08 07:00")

    def test_usuwanie(self):
        self.dodaj("Obudź mnie jutro o 7")
        self.dodaj("Budzik codziennie o 6")
        self.dodaj("Przypomnij mi o 15 zadzwonić do Tomka")
        self.dodaj("Przypomnij mi jutro o rachunkach")
        usun = self.h.usun(roz("Usuń przypomnienie o Tomku"))
        self.assertEqual([w["tekst"] for w in usun], ["zadzwonić do Tomka"])
        usun = self.h.usun(roz("Usuń budzik"))  # najbliższy
        self.assertEqual(len(usun), 1)
        self.assertEqual(lok(usun[0]["ts"]), "2026-12-07 06:00")
        self.assertEqual(len(self.h.usun(roz("Usuń wszystko"))), 2)
        self.assertEqual(self.h.wpisy(), [])
        self.assertEqual(self.h.usun(roz("Usuń budzik")), [])


class TestMowa(unittest.TestCase):
    def test_odmiana_i_stopnie(self):
        self.assertEqual(b.stopnie(2.3), "2 stopnie")
        self.assertEqual(b.stopnie(1), "1 stopień")
        self.assertEqual(b.stopnie(-0.4), "zero stopni")
        self.assertEqual(b.stopnie(-3), "minus 3 stopnie")
        self.assertEqual(b.stopnie(12), "12 stopni")
        self.assertEqual(b.stopnie(22), "22 stopnie")
        self.assertEqual(b.opis_pogody(2.1, 3), "2 stopnie i szaro")
        self.assertEqual(b.opis_pogody(-5, 71), "minus 5 stopni i pada śnieg")

    def test_godzina_slownie(self):
        self.assertEqual(b.godzina_slownie(7, 0), "o siódmej")
        self.assertEqual(b.godzina_slownie(6, 30), "o szóstej 30")
        self.assertEqual(b.godzina_slownie(21, 5), "o dwudziestej pierwszej zero 5")
        self.assertEqual(b.godzina_slownie(0, 0), "o północy")

    def test_budzik_mowi_pogode(self):
        los = random.Random(1)
        t = b.tekst_budzika({"temp": 2.2, "kod": 3, "dzien": True}, los=los)
        self.assertIn("Za oknem 2 stopnie i szaro.", t)
        self.assertIn("Wyjrzyj przez okno", b.tekst_budzika(None, los=los))
        self.assertTrue(b.tekst_budzika({"temp": 5, "kod": 61, "dzien": True}, drzemka=1, los=los)
                        .startswith("Koniec drzemki."))

    def test_przypomnienie_z_humorem(self):
        los = random.Random(2)
        self.assertIn("o spotkaniu", b.tekst_przypomnienia("o spotkaniu", los=los))
        self.assertIn("zadzwonić do tomka", b.tekst_przypomnienia("zadzwonić do Tomka", los=los).lower())

    def test_potwierdzenia(self):
        los = random.Random(3)
        w = dict(roz("Obudź mnie jutro o 7"), id="x")
        self.assertTrue(b.potwierdzenie(w, TERAZ, W, los).startswith("Budzik jutro o siódmej."))
        w = dict(roz("Przypomnij mi za 10 minut o spotkaniu"), id="y")
        self.assertEqual(b.potwierdzenie(w, TERAZ, W, los), "Dobrze, przypomnę za 10 minut o spotkaniu.")
        w = dict(roz("Przypomnij mi o 15 zadzwonić do Tomka"), id="z")
        self.assertEqual(b.potwierdzenie(w, TERAZ, W, los), "Dobrze, przypomnę jutro o piętnastej: zadzwonić do Tomka.")
        w = dict(roz("Budzik codziennie o 6:30"), id="c")
        self.assertTrue(b.potwierdzenie(w, TERAZ, W, los).startswith("Budzik codziennie o szóstej 30."))
        self.assertEqual(b.etykieta(w, TERAZ, W), "codz. 06:30")

    def test_budzik_za_30_sekund(self):
        """07.12: 'Budzik za 30 sekund' o 19:44:49 - ts dokładnie +30 s, etykieta z sekundami."""
        teraz = ts(2026, 12, 7, 19, 44, 49)
        w = dict(b.rozpoznaj("Budzik za 30 sekund", teraz, W), id="8f6445")
        self.assertEqual((w["typ"], w["ts"] - teraz), ("budzik", 30))
        self.assertEqual(b.etykieta(w, teraz, W), "dzis 19:45:19")
        self.assertTrue(b.potwierdzenie(w, teraz, W, random.Random(1)).startswith("Budzik za 30 sekund"))
        # dalsze i pełne minuty jak dotąd
        self.assertEqual(b.etykieta(dict(w, ts=teraz + 600), teraz, W), "dzis 19:54")
        self.assertEqual(b.etykieta(dict(w, ts=ts(2026, 12, 7, 19, 45)), teraz, W), "dzis 19:45")

    def test_lista(self):
        self.assertIn("Nic nie mam", b.lista_slownie([], TERAZ, W))
        wpisy = [dict(roz("Obudź mnie jutro o 7"), id="a"), dict(roz("Przypomnij mi o 15 zadzwonić do Tomka"), id="b")]
        t = b.lista_slownie(wpisy, TERAZ, W)
        self.assertTrue(t.startswith("Masz 2 rzeczy: budzik jutro o siódmej"), t)
        self.assertIn("zadzwonić do Tomka", t)
        self.assertEqual(b.lista_slownie(wpisy, TERAZ, W, "przyp").count("przypomnienie"), 1)


class TestPogoda(unittest.TestCase):
    def test_open_meteo_i_cache(self):
        wywolania = []

        def pobierz():
            wywolania.append(1)
            return {"current": {"temperature_2m": -0.8, "weather_code": 3, "is_day": 0}}

        z = Zegar(1000)
        p = b.Pogoda(52.0, 21.0, pobierz=pobierz, zegar=z)
        self.assertEqual(p.teraz(), {"temp": -0.8, "kod": 3, "dzien": False})
        p.teraz()
        self.assertEqual(len(wywolania), 1)
        z.t += 601
        p.teraz()
        self.assertEqual(len(wywolania), 2)

    def test_brak_sieci(self):
        def pada():
            raise OSError("brak sieci")
        self.assertIsNone(b.Pogoda(pobierz=pada).teraz())


def wav_atrapa(tekst):
    return b"RIFF" + b"\0" * 40 + b"\1\0" * 1000, 1.5


