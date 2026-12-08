# Agent Pilot

Kieszonkowy pilot głosowy dla agentów AI do programowania. Przytrzymujesz przycisk na **M5StickS3**,
mówisz, co chcesz, a polecenie dostaje **Claude Code** (albo **Codex**, bot w **Orce** lub samo **API
Claude**). Odpowiedź wraca głosem z małego głośnika i tekstem na ekranie. Pilot **pika, gdy Claude Code
czeka na Twoją zgodę albo skończył zadanie**, zapisuje **notatki głosowe** w folderze lub w vaulcie
Obsidiana i działa jak **budzik z przypomnieniami** ustawianymi głosem.

[English version: README.md](README.md)

![Kot i pies: spoczynek, słucha, myśli, mówi](docs/characters.png)

```
M5StickS3  --domowe Wi-Fi-->  Twój komputer: server/ (Python)  -->  claude -p / codex exec / orca / API
 B trzymaj: mów               faster-whisper (zamiana mowy na tekst, lokalnie)
 A trzymaj: notatka           głos systemowy albo ElevenLabs (odpowiedź głosem)
 pika przy zdarzeniach  <--   hooki Claude Code (Notification / Stop) na tym samym komputerze
```

## 1. Co kupić

- **M5StickS3** (ESP32-S3, ekran 1,14", mikrofon, głośnik, akumulator): https://docs.m5stack.com/en/core/sticks3
- **Kabel USB-C z transmisją danych** (kabel tylko do ładowania nie pokaże urządzenia komputerowi).
- Komputer, który jest włączony, gdy używasz pilota (macOS albo Linux), w tej samej sieci Wi-Fi **2,4 GHz**.

## 2. Instalacja krok po kroku

Potrzebujesz Pythona 3.10+ i, zależnie od wybranego agenta, działającego `claude` (Claude Code) albo
`codex`, w którym jesteś już zalogowany.

**Krok 1. Pobierz kod**

```sh
git clone <to repozytorium> agent-pilot && cd agent-pilot/server
```

**Krok 2. Rozpoznawanie mowy w osobnym środowisku** (~1 GB z modelem `small`; pobiera się raz, potem działa
bez internetu). Użyj osobnego venv: w niektórych systemowych Pythonach faster-whisper pada z błędem
`OMP: Error #15` (dwie kopie OpenMP).

```sh
python3 -m venv ~/.venvs/agent-pilot
~/.venvs/agent-pilot/bin/pip install -r requirements-voice.txt
~/.venvs/agent-pilot/bin/pip install pyserial          # opcjonalnie: konfiguracja pilota przez USB z terminala
```

**Krok 3. Uruchom kreator** (po polsku albo po angielsku). Pyta:

- z jakim agentem łączyć: Claude Code, Codex, bot w Orce albo samo API Claude;
- budzik i przypomnienia: tak/nie (i opcjonalnie pogoda w budziku);
- postać na ekranie: kot / pies / brak;
- świąteczna zabawa: „zagraj kolędę” gra Jingle Bells, a postać tańczy (tak/nie);
- głos: systemowy / ElevenLabs z Twoim kluczem / wyłączony;
- dokąd notatki: folder / vault Obsidiana / wyłączone;
- sieć: tylko dom (tryb VPS widać jako „wkrótce”);
- nazwa i hasło Wi-Fi oraz adres tego komputera;
- czy dopisać hook Claude Code (tylko po Twoim „tak”).

```sh
~/.venvs/agent-pilot/bin/python -m agentpilot setup --lang pl
```

Kreator tworzy losowy token i zapisuje poza gitem, z prawami tylko dla Ciebie (chmod 600):
`~/.config/agent-pilot/config.json`, `~/.config/agent-pilot/secrets.env` (tylko gdy wpisałeś klucz API),
`~/.config/agent-pilot/device.json` i `firmware/include/secrets.h` (ignorowany przez git, do budowania
w PlatformIO). Bez pytań: `setup --answers odpowiedzi.json` z tymi samymi kluczami (przykład w
`server/tests/test_wizard.py`).

**Krok 4. Wgraj firmware**

- *Bez instalowania narzędzi:* otwórz instalator w przeglądarce (`web-installer/`, przez https albo
  localhost, zob. `web-installer/README.md`) w Chrome lub Edge, podłącz StickS3 i kliknij **Install**.
- *Z PlatformIO:* `cd firmware && pio run -t upload`.

**Krok 5. Przekaż pilotowi Wi-Fi i token** (zapisują się w pamięci urządzenia)

```sh
~/.venvs/agent-pilot/bin/python -m agentpilot device         # przez USB, potrzebny pyserial
~/.venvs/agent-pilot/bin/python -m agentpilot device --print  # albo wklej tę linię w instalatorze w przeglądarce
```

Jeśli budowałeś w PlatformIO po uruchomieniu kreatora, `secrets.h` ma już te wartości.

**Krok 6. Uruchom serwer**

```sh
~/.venvs/agent-pilot/bin/python -m agentpilot start
```

macOS zapyta, czy Python może przyjmować połączenia: kliknij **Zezwól**. Sprawdzenie z komputera:
`curl http://localhost:8788/health` ma zwrócić `{"ok":true}`. Test agenta bez pilota:
`python -m agentpilot ask "co jest w tym folderze?"`. Start przy logowaniu: `server/autostart/`
(generator LaunchAgent dla macOS, usługa systemd dla Linuksa).

**Krok 7 (opcjonalnie). Pikanie, gdy Claude Code na Ciebie czeka**

Jeśli w kreatorze odpowiedziałeś „tak”, to już jest. W przeciwnym razie: `python -m agentpilot hook-install`
(dopisuje hooki `Notification` i `Stop` do `~/.claude/settings.json`, nie rusza reszty ustawień i najpierw
zapisuje kopię `settings.json.agent-pilot.bak`). Usunięcie: `python -m agentpilot hook-remove`.
Pilot pokazuje „Claude czeka na Ciebie” (2 piknięcia) albo „Claude skonczyl” (1 piknięcie) z nazwą folderu
projektu.

## 3. Obsługa

| Przycisk | Krótko | Przytrzymany |
|---|---|---|
| **B** (boczny) | odśwież; na stronie budzika: usuń (drugi raz = potwierdź) | **mów do agenta**, puść = wyślij (maks. 12 s) |
| **A** (z przodu) | odtwórz czekającą odpowiedź / zamknij zdarzenie z hooka / następna strona (główna, potem budziki) | **notatka głosowa** (maks. 2 min), nigdy nie idzie do agenta |
| gdy dzwoni budzik | A = wyłącz, B = drzemka (budzik 9 min, przypomnienie 10 min) | |

- Po poleceniu postać „myśli”; gdy odpowiedź jest gotowa, pilot gra trzy rosnące tony i czyta pierwsze
  1–2 zdania (jeśli polecenie poszło w ciągu ostatnich 5 minut, czyta od razu).
- Budzik głosem: „obudź mnie o 7”, „budzik codziennie o 6:30”, „budzik w dni robocze na 6”,
  „przypomnij mi za 10 minut zadzwonić do mamy”, „przypomnij mi jutro o 15 o fakturze”, „jakie mam
  przypomnienia”, „usuń wszystkie przypomnienia”. Takie polecenia nie idą do agenta.
- Jeśli włączone: „zagraj kolędę” / „play Jingle Bells” gra Jingle Bells (domena publiczna), a kot albo pies
  kiwa się w rytm i śpiewa. Rozpoznawane na serwerze, nie idzie do agenta. A albo B przerywa.
- Ekran przyciemnia się po 15 s i gaśnie po 45 s; każdy przycisk go budzi.
- Zmiana postaci, głosu, notatek albo budzika: popraw `~/.config/agent-pilot/config.json` (albo uruchom
  kreator jeszcze raz) i zrestartuj serwer. Bez ponownego wgrywania: pilot czyta funkcje z serwera.

## 4. Agenci

| Agent | Co uruchamia serwer | Uwagi |
|---|---|---|
| Claude Code | `claude -p --output-format json` w `agent.workdir`, treść przez stdin | Jedna rozmowa (`--resume`). W trybie bez okna Claude nie może zapytać o zgodę, więc narzędzia wymagające zgody są odrzucane. Konkretne narzędzia zezwolisz w `agent.claude_args`, np. `["--allowedTools", "Read,Grep"]`. `--dangerously-skip-permissions` jest zablokowane. |
| Codex | `codex exec --sandbox read-only -C <folder> -o <plik> -` | `agent.codex_sandbox`: `read-only` (domyślnie) albo `workspace-write`; pełny dostęp zablokowany. |
| Orca | `orca orchestration send --to bot:<nazwa>`, odpowiedź z czatu bota | Ustaw `agent.orca_bot`. |
| API Claude | Messages API, model `claude-opus-5-5`, bez narzędzi | `pip install anthropic`; klucz z `secrets.env`, `ANTHROPIC_API_KEY` albo `ant auth login`. Awaryjny model przy odmowie włączony. |

Każde polecenie ma dopisek dla agenta: to wiadomość głosowa, transkrypcja może mieć błędy, a na jej
podstawie agentowi **nie wolno wysyłać maili, płacić, publikować, wdrażać, scalać ani zmieniać reklam**.

## 5. Prywatność: co wychodzi z komputera

| Dane | Dokąd |
|---|---|
| Nagranie głosu | Przez Wi-Fi z pilota **tylko do Twojego komputera**. Transkrypcja lokalna (faster-whisper). Nie jest zapisywane (notatki: tylko tekst, a WAV tylko gdy transkrypcja padła). |
| Tekst polecenia | Do wybranego agenta. Claude Code / Codex / API wysyłają go do Anthropic albo OpenAI w ramach zwykłego działania, na Twoim koncie. |
| Tekst odpowiedzi | Czytany głosem systemowym lokalnie albo wysyłany do **ElevenLabs**, jeśli go wybrałeś (Twój klucz). |
| Pogoda w budziku | Tylko gdy podałeś lokalizację: zapytanie do Open-Meteo z tymi współrzędnymi. |
| Zdarzenia z hooków | Z Claude Code na Twoim komputerze tylko na `127.0.0.1`. Treść komunikatu na ekranie można wyłączyć (`hook.show_text: false`). |
| Logi | Tylko czasy i rozmiary; bez nagrań, transkrypcji, odpowiedzi, tokenu i kluczy. |

Nic nie trafia do autorów projektu. Brak telemetrii.

## 6. Bezpieczeństwo

- Serwer przyjmuje tylko localhost, adresy prywatne z sieci lokalnej (i Tailscale 100.64/10) i wymaga
  tokenu (`X-Pilot-Token`, porównanie w stałym czasie). `/event` (hooki) tylko z tego komputera.
- W trybie domowym pilot rozmawia przez zwykłe HTTP w Twojej sieci Wi-Fi. Używaj zaufanej sieci.
- Klucze nigdy nie leżą w `config.json`; są w `secrets.env` (chmod 600) albo w środowisku.
- Nowy token: kreator jeszcze raz, potem `python -m agentpilot device`.
- Plik `.bin` zbudowany z `secrets.h` zawiera hasło Wi-Fi i token: nie udostępniaj go.

**Sprawdzanie pilota bez naciskania przycisków** (port USB, 115200, np. `pio device monitor`):
`STATE` (Wi-Fi, błąd serwera, czekająca odpowiedź, zdarzenie z hooka, budziki), `POLL` (zapytaj serwer teraz),
`PLAY` (odtwórz czekającą odpowiedź), `SONG` (Jingle Bells), `BEEP`, `INFO`, `CFG?`. W logu są linie `[reply]`,
`[event]`, `[alarm]`, `[audio]` i `[song]`; log nigdy nie wypisuje tokenu ani hasła Wi-Fi.

## 7. Ograniczenia (wersja 0.1)

- Tylko sieć domowa: pilot i komputer w tej samej sieci Wi-Fi 2,4 GHz (ESP32 nie dołączy do Tailscale ani
  do sieci 5 GHz).
- Bez głębokiego uśpienia: z włączonym Wi-Fi akumulator 250 mAh wystarcza na kilka godzin; najlepiej na
  ładowarce albo w stacji.
- Jeden agent naraz; polecenia idą po kolei.
- Wbudowane czcionki nie mają polskich znaków: ekran pokazuje ASCII („zolw” zamiast „żółw”); głos je ma.
- Polecenia budzika rozumie po polsku i po angielsku.
- Sprawdzone: testy serwera, kompilacja firmware i przebieg z prawdziwym `claude -p` na macOS. Nowego
  firmware nie uruchamiano jeszcze na urządzeniu; Linux i adaptery Codex/Orca/API tylko na atrapach.

## 8. W planach: tryb VPS

Poza domem pilot mógłby łączyć się przez hotspot telefonu z małym VPS-em, na którym działa ten serwer
**i** Claude Code, więc żaden komputer w domu nie musiałby być włączony. W konfiguracji są już miejsca
`network.mode` i `network.vps_url`; kreator pokazuje tę opcję jako „wkrótce”. Plan: HTTPS ze sprawdzaniem
certyfikatu na pilocie, serwer i agent na VPS-ie, automatyczne przełączanie dom → VPS.

## 9. Dla programistów

```sh
cd server && python3 -m pytest -q          # serwer, adaptery, kreator, hook
cd firmware && pio run                     # tylko kompilacja (bez wgrywania)
cd firmware && pio test -e native          # logika firmware i rysowanie postaci na komputerze
firmware/tools/characters_png.sh           # kot i pies do docs/characters/
```

## Licencja

MIT, zob. [LICENSE](LICENSE). Instalator w przeglądarce ładuje ESP Web Tools (Apache-2.0) z unpkg.
