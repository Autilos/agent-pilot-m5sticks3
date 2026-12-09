# Agent Pilot

[![tests](https://github.com/Autilos/agent-pilot-m5sticks3/actions/workflows/tests.yml/badge.svg)](https://github.com/Autilos/agent-pilot-m5sticks3/actions/workflows/tests.yml)

Kieszonkowy pilot głosowy dla agentów AI do programowania. Przytrzymujesz przycisk na **M5StickS3**,
mówisz, co chcesz, a polecenie dostaje **Claude Code** (albo **Codex**, bot w **Orce** lub samo **API
Claude**). Odpowiedź wraca głosem z małego głośnika i tekstem na ekranie. Pilot **pika, gdy Claude Code
czeka na Twoją zgodę albo skończył zadanie**, zapisuje **notatki głosowe** w folderze lub w vaulcie
Obsidiana i działa jak **budzik z przypomnieniami** ustawianymi głosem.

[English version: README.md](README.md) · [Instalator w przeglądarce](https://autilos.github.io/agent-pilot-m5sticks3/) · [Pobierz firmware (Release v0.1.0)](https://github.com/Autilos/agent-pilot-m5sticks3/releases/tag/v0.1.0)

<p>
  <img src="docs/pilot.jpg" alt="Prawdziwy M5StickS3 z Agent Pilotem: kot na ekranie i budzik" width="300">
  <img src="docs/characters.png" alt="Kot i pies: spoczynek, słucha, myśli, mówi" width="480">
</p>

**Skąd ten projekt.** Pilota zbudował Wojciech Nowak (Marketing Krok po Kroku), żeby wydawać polecenia
agentom AI głosem, bez siadania do klawiatury. Jak powstał i do czego służy na co dzień, opisuje artykuł:
[Asystent AI głosowy w kieszeni: pilot M5StickS3 za 109 zł](https://marketingkrokpokroku.pl/asystent-ai-glosowy-pilot-m5sticks3/).

```
M5StickS3  --domowe Wi-Fi-->  Twój komputer: server/ (Python)  -->  claude -p / codex exec / orca / API
 B trzymaj: mów               faster-whisper (zamiana mowy na tekst, lokalnie)
 A trzymaj: notatka           głos systemowy albo ElevenLabs (odpowiedź głosem)
 pika przy zdarzeniach  <--   hooki Claude Code (Notification / Stop) na tym samym komputerze
```

## 1. Co kupić i co jest potrzebne

**Potrzebne:**

- **M5StickS3** (ESP32-S3, ekran 1,14", mikrofon, głośnik, akumulator), w Polsce ok. 109 zł:
  https://docs.m5stack.com/en/core/sticks3
- **Kabel USB-C z transmisją danych** (kabel tylko do ładowania nie pokaże urządzenia komputerowi).
- Komputer z macOS albo Linuksem, włączony, gdy używasz pilota, w tej samej sieci Wi-Fi **2,4 GHz**
  (albo mały VPS z Linuksem, sekcja 8).
- Python 3.10+ i agent, w którym jesteś już zalogowany: Claude Code (`claude`), Codex (`codex`), bot w Orce
  albo klucz API Claude.
- Chrome albo Edge na komputerze, jeśli chcesz wgrać firmware z przeglądarki.

**Opcjonalne:** klucz ElevenLabs (ładniejszy głos; bez niego mówi głos systemowy), vault Obsidiana (na
notatki), PlatformIO (tylko gdy chcesz sam budować firmware), `pyserial` (konfiguracja pilota przez USB z
terminala zamiast z przeglądarki), `git` (kod można też pobrać jako ZIP).

## 2. Instalacja krok po kroku

Komendy wpisujesz w Terminalu (macOS: Programy → Narzędzia → Terminal). Najdłużej trwa krok 2 (pobieranie
modelu rozpoznawania mowy).

**Krok 1. Pobierz kod**

```sh
git clone https://github.com/Autilos/agent-pilot-m5sticks3.git agent-pilot && cd agent-pilot/server
```

Bez gita: na stronie repozytorium **Code → Download ZIP**, rozpakuj i wejdź do folderu `server`.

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
- sieć: dom (pilot i komputer w tej samej sieci Wi-Fi) albo VPS (sekcja 8);
- nazwa i hasło Wi-Fi oraz adres tego komputera (tryb domowy) albo adres HTTPS (tryb VPS);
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

- *Bez instalowania narzędzi programisty:* otwórz **https://autilos.github.io/agent-pilot-m5sticks3/** w
  Chrome albo Edge na komputerze, podłącz StickS3 kablem USB-C z danymi, kliknij **Connect**, wybierz port
  pilota, a potem **Install Agent Pilot**. Wgrywa się gotowy, ogólny firmware 0.1.0 (bez nazwy Wi-Fi, hasła i tokenu; te dane
  dodasz w kroku 5). Safari i Firefox nie obsługują Web Serial. Ten sam plik jest w
  [Release v0.1.0](https://github.com/Autilos/agent-pilot-m5sticks3/releases/tag/v0.1.0).
- *Z PlatformIO:* `cd firmware && pio run -t upload` (wtedy firmware ma od razu Twoje Wi-Fi i token z
  `secrets.h`, a krok 5 możesz pominąć).

**Krok 5. Przekaż pilotowi Wi-Fi i token** (zapisują się w pamięci urządzenia)

```sh
~/.venvs/agent-pilot/bin/python -m agentpilot device         # przez USB, potrzebny pyserial
~/.venvs/agent-pilot/bin/python -m agentpilot device --print  # albo wklej tę linię w instalatorze w przeglądarce
```

W przeglądarce: wklej linię `CFG {...}` w polu w kroku 2 na stronie instalatora i kliknij **Send to the
device**. Pilot zapisze dane, uruchomi się ponownie i połączy z Wi-Fi.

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
- W trybie domowym pilot rozmawia przez zwykłe HTTP w Twojej sieci Wi-Fi. Używaj zaufanej sieci. W trybie VPS
  przez HTTPS ze sprawdzaniem certyfikatu (sekcja 8).
- Klucze nigdy nie leżą w `config.json`; są w `secrets.env` (chmod 600) albo w środowisku.
- Nowy token: kreator jeszcze raz, potem `python -m agentpilot device`.
- Plik `.bin` zbudowany z `secrets.h` zawiera hasło Wi-Fi i token: nie udostępniaj go.

**Sprawdzanie pilota bez naciskania przycisków** (port USB, 115200, np. `pio device monitor`):
`STATE` (Wi-Fi, błąd serwera, czekająca odpowiedź, zdarzenie z hooka, budziki), `POLL` (zapytaj serwer teraz),
`PLAY` (odtwórz czekającą odpowiedź), `SONG` (Jingle Bells), `BEEP`, `INFO`, `CFG?`. W logu są linie `[reply]`,
`[event]`, `[alarm]`, `[audio]` i `[song]`; log nigdy nie wypisuje tokenu ani hasła Wi-Fi.

## 7. Ograniczenia (wersja 0.1)

- Tryb domowy: pilot i komputer w tej samej sieci Wi-Fi 2,4 GHz (ESP32 nie dołączy do Tailscale ani
  do sieci 5 GHz).
- Bez głębokiego uśpienia: z włączonym Wi-Fi akumulator 250 mAh wystarcza na kilka godzin; najlepiej na
  ładowarce albo w stacji.
- Jeden agent naraz; polecenia idą po kolei.
- Wbudowane czcionki nie mają polskich znaków: ekran pokazuje ASCII („zolw” zamiast „żółw”); głos je ma.
- Polecenia budzika rozumie po polsku i po angielsku.
- Sprawdzone: testy serwera, kompilacja firmware i test na prawdziwym M5StickS3 (08.12.2026, tryb domowy,
  serwer na macOS): polecenie do Claude Code z odpowiedzią głosem po ok. 9 s, piknięcia z hooków Claude Code,
  przypomnienie, notatka głosowa, kolęda, kot i pies, głos systemowy i ElevenLabs. Serwer na Linuksie
  (Ubuntu 24.04) sprawdzony w trybie VPS z prawdziwym `claude -p` (sekcja 8), ale HTTPS w firmware nie był
  jeszcze uruchomiony na urządzeniu. Adaptery Codex/Orca/API sprawdzone tylko na atrapach.

## 8. Tryb VPS (bez komputera w domu)

Serwer **i** agent działają na małym VPS-ie z Linuksem. Pilot działa wtedy w każdej sieci Wi-Fi 2,4 GHz,
także w hotspocie telefonu, a żaden komputer w domu nie musi być włączony. Pilot łączy się z VPS-em przez
**HTTPS** i sprawdza certyfikat względem korzeni Let's Encrypt (ISRG Root X1/X2) wbudowanych w firmware;
certyfikat z innego urzędu zostanie odrzucony.

```
M5StickS3 --dowolne Wi-Fi--> internet --HTTPS--> VPS: nginx albo Caddy (Let's Encrypt) --> 127.0.0.1:8788 server/
                                                     faster-whisper, Piper/espeak-ng/ElevenLabs, claude -p
```

Potrzebujesz: VPS z Linuksem (sprawdzone na Ubuntu 24.04, 4 vCPU) z około **1 GB wolnej pamięci RAM**, Python
3.10+, otwarte porty 80 i 443 i nazwę serwera. Bez domeny? `sslip.io` daje ją za darmo: dla IP `1.2.3.4`
wpisz `pilot-1-2-3-4.sslip.io`.

**Krok 1. Kod i zamiana mowy na tekst** (jako zwykły użytkownik, nie root)

```sh
git clone https://github.com/Autilos/agent-pilot-m5sticks3.git ~/agent-pilot
python3 -m venv ~/agent-pilot/venv
~/agent-pilot/venv/bin/pip install -r ~/agent-pilot/server/requirements-voice.txt
```

**Krok 2. Głos na Linuksie** (nie ma `say`). Wybierz jedno:

- *Piper* (naturalny, offline, ~60 MB na głos): `~/agent-pilot/venv/bin/pip install piper-tts`, potem pobierz
  głos (`.onnx` **i** `.onnx.json`) z https://huggingface.co/rhasspy/piper-voices, np.
  `pl/pl_PL/gosia/medium/`, i wpisz ścieżkę do `.onnx` w `voice.piper_model`.
- *espeak-ng* (robotyczny, mały): `sudo apt install espeak-ng`. Używany, gdy `voice.piper_model` jest pusty.
- *ElevenLabs*: wybierz w kreatorze. Gdy nie ma żadnego głosu systemowego, a ElevenLabs zawiedzie, odpowiedź
  pokaże się tylko jako tekst.

**Krok 3. Agent na VPS-ie.** Zainstaluj Claude Code dla tego użytkownika i zaloguj się raz (`claude`). Na
serwerze bez przeglądarki możesz zamiast tego zrobić długi token na swoim komputerze (`claude setup-token`),
zapisać go na VPS-ie w `~/.config/agent-pilot/claude-token` (chmod 600) i ustawić `agent.claude_bin` na
`server/deploy/claude-with-token.sh`. Sprawdź: `echo "powiedz ok" | claude -p`. Żeby odpowiadał na pytania w
rodzaju „jaka jutro pogoda”, pozwól na narzędzia sieciowe tylko do odczytu:
`"claude_args": ["--allowedTools", "WebSearch,WebFetch"]`.

**Krok 4. Kreator:** `~/agent-pilot/venv/bin/python -m agentpilot setup --lang pl`, wybierz **VPS** i wpisz
adres HTTPS (np. `https://pilot-1-2-3-4.sslip.io`). Serwer słucha wtedy tylko na `127.0.0.1`; kreator nie pyta
o adres komputera w sieci domowej.

**Krok 5. Start razem z serwerem:** `server/autostart/agent-pilot-vps.service` (usługa systemowa systemd z
`User=` i `MemoryMax=2G`; komendy są w komentarzu pliku). Sprawdź: `curl http://127.0.0.1:8788/health`.

**Krok 6. HTTPS przed serwerem.** Wybierz jedno:

- *nginx + certbot:* `server/deploy/nginx-agent-pilot.conf` (skopiuj do `sites-available`, włącz, `nginx -t`,
  przeładuj), potem `sudo certbot --nginx -d pilot-1-2-3-4.sslip.io`. certbot dopisuje certyfikat tylko do
  tego pliku i sam go odnawia. Zostaw `proxy_read_timeout 120s` i `client_max_body_size 8m`.
- *Caddy:* `server/deploy/Caddyfile`. Caddy sam pobiera i odnawia certyfikat.

Sprawdź ze swojego komputera: `curl https://pilot-1-2-3-4.sslip.io/health` wypisuje `{"ok":true}`, a `/status`
bez tokenu odpowiada 401.

**Krok 7. Adres do pilota.** Na VPS-ie: `python -m agentpilot device --print` wypisuje linię
(`CFG {"ssid":..,"pass":..,"url":"https://..","token":..}`); wklej ją w instalatorze w przeglądarce albo wyślij
przez USB ze swojego komputera. Wpisz sieć Wi-Fi, w której pilot będzie pracował (dom albo hotspot telefonu).

**Zmierzone** (08.12.2026, zapytania wysłane z komputera dokładnie tak jak wysyła je pilot, przez HTTPS do VPS-a
4 vCPU / 8 GB, faster-whisper `small` int8, Piper):

| Krok | Czas |
|---|---|
| wysłanie + transkrypcja polecenia 1,5-3 s | 1,7-2,9 s |
| budzik, przypomnienie, lista budzików (bez agenta) | 2,7-3,1 s do pobrania mówionego potwierdzenia |
| notatka głosowa zapisana | 2,1 s |
| Claude Code, krótkie pytanie („ile jest sześć razy siedem”) | 5,8 s od wysłania, razem 8,2 s |
| Claude Code z wyszukiwaniem („jaka jutro pogoda w Krakowie”) | 42 s od wysłania, razem 45 s |
| pamięć serwera | ~500-670 MB po wczytaniu modelu, szczyt ~930 MB |

Sam pilot dokłada do każdego zapytania uzgadnianie TLS (~1-4 s na ESP32).

**Bezpieczeństwo w trybie VPS.** Serwer słucha tylko na `127.0.0.1`, więc jedyna droga to serwer proxy; każde
zapytanie wymaga tokenu. Zdarzenia z hooków (`/event`) przychodzące przez proxy (`X-Forwarded-For` /
`X-Real-IP`) są odrzucane. Publiczne nazwy typu `*.sslip.io` boty skanują w ciągu kilku minut; dostają 404/401,
ale trzymaj token w tajemnicy (kreator robi 43 znaki).

**Ograniczenia.** Z ustawionym `url` pilot zawsze idzie przez VPS (bez automatycznego przełączania dom/VPS).
Tryb VPS sprawdzono od początku do końca z komputera; ścieżka HTTPS w firmware się kompiluje i przechodzi testy
logiki, ale nie uruchamiano jej jeszcze na urządzeniu.

## 9. Najczęstsze problemy

**Komputer nie widzi pilota** (instalator nie pokazuje portu, `agentpilot device` nie znajduje urządzenia).
Najczęściej to kabel tylko do ładowania: weź kabel USB-C z transmisją danych (taki, który pokazuje telefon w
komputerze). Potem spróbuj innego portu USB, bez przejściówki. Jeśli dalej nic, wprowadź StickS3 w tryb
pobierania (opis w dokumentacji M5Stack dla StickS3) i spróbuj jeszcze raz. W przeglądarce działa tylko
Chrome albo Edge.

**Pilot pokazuje „Brak Wi-Fi”.** ESP32 łączy się tylko z siecią **2,4 GHz**. Jeśli router ma jedną nazwę dla
2,4 i 5 GHz, włącz osobną sieć 2,4 GHz albo tryb zgodności. Sprawdź też wielkość liter w nazwie i haśle sieci,
a potem wyślij dane jeszcze raz (krok 5).

**Hotspot z iPhone'a.** Ustawienia → Osobisty hotspot → włącz **Maksymalizuj zgodność**. Bez tego iPhone
może nadawać tylko w 5 GHz i pilot go nie zobaczy. Przy pierwszym łączeniu zostaw na iPhonie otwarty ekran
z ustawieniami hotspotu. W trybie domowym komputer z serwerem też musi być w tym hotspocie; bez komputera
obok potrzebny jest tryb VPS (sekcja 8).

**Pilot pokazuje „Brak serwera”.** Sprawdź, czy serwer działa (`curl http://localhost:8788/health`), czy
komputer i pilot są w tej samej sieci, i czy adres komputera z kreatora się nie zmienił (router mógł dać nowy
adres IP; wtedy kreator i krok 5 jeszcze raz). Na macOS przy pierwszym starcie trzeba kliknąć **Zezwól**,
gdy system pyta, czy Python może przyjmować połączenia. Jeśli kliknąłeś „Nie zezwalaj”: Ustawienia systemowe
→ Sieć → Zapora → Opcje i zezwól na połączenia dla Pythona.

**`OMP: Error #15` przy starcie albo transkrypcji.** W jednym Pythonie są dwie kopie biblioteki OpenMP (np.
przez Anacondę albo inne pakiety). Użyj osobnego środowiska z kroku 2 (`~/.venvs/agent-pilot`) i uruchamiaj
serwer jego Pythonem, a nie systemowym.

**Pilot przestał się łączyć po zmianie tokenu** (na ekranie „Bad token”). Kreator za każdym razem robi nowy
token. Wyślij go do pilota jeszcze raz (`python -m agentpilot device` albo linia z `device --print` w
instalatorze) i zrestartuj serwer.

**Claude Code odpowiada, że nie może czegoś zrobić.** W trybie bez okna nie może zapytać o zgodę, więc
narzędzia wymagające zgody są odrzucane. Pozwól na konkretne narzędzia w `agent.claude_args` (sekcja 4).

**Coś innego.** Podłącz pilota przez USB, otwórz monitor portu (115200) i wpisz `STATE` (sekcja 6). Błąd
możesz zgłosić w zakładce Issues tego repozytorium (bez tokenu i haseł w treści).

## 10. Dla programistów

```sh
cd server && python3 -m pytest -q          # serwer, adaptery, kreator, hook
cd firmware && pio run                     # tylko kompilacja (bez wgrywania)
cd firmware && pio test -e native          # logika firmware i rysowanie postaci na komputerze
firmware/tools/characters_png.sh           # kot i pies do docs/characters/
```

## Licencja

MIT, zob. [LICENSE](LICENSE). Instalator w przeglądarce ładuje ESP Web Tools (Apache-2.0) z unpkg.
