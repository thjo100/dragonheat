# Värmepumpen: den fullständiga guiden

Skärmbilder och en kort översikt finns på [första sidan](../README.md).

En liten app som läser av din Nibe S735 över det lokala nätverket, visar allt på en webbsida
som fungerar som app i mobilen, sparar historik och skickar push-larm till mobilen när något är fel.

**Det appen gör**

- Visar direkt om kompressorn går, med frekvens, effekt och prioritet (värme/varmvatten).
- Hur länge kompressorn varit igång eller avstängd, förra stoppets längd, starter och drifttid idag,
  och en gissning på varför den står still: larm, avfrostning, blockerad, väntar på omstart eller inget behov.
- Temperaturer: ute, fram- och returledning, varmvatten, frånluft, avluft med mera.
- El per dygn, uppdelat på värme, varmvatten och elpatron, och kostnad om du fyller i ditt elpris.
- COP per timme, dygn och period, för värme och varmvatten var för sig. Se *El och COP* nedan.
- Drifttider, kompressorstarter, avfrostningar, luftflöde, köldmedietemperaturer.
- Export av alla dygn till CSV (öppnas i Excel).
- Grafer för 6 timmar upp till en månad.
- Ändra värmekurva, förskjutning, min/max framledning, varmvattenbehov, ventilation, driftläge
  och max eltillsats. Återställ larm.
- Fliken **Alla register** innehåller alla cirka 1 200 register som S735 har. Du kan läsa vilket som
  helst och ändra alla skrivbara (med kontroll av tillåtet intervall).
- Händelselogg över larm och ändringar.

## Larm, och hur en löst säkring upptäcks

Appen mäter inte strömmen på faserna, eftersom det kräver Nibes strömkännare. Den ser i stället följderna
av en löst säkring. Flera larm täcker varandra:

| Larm | Vad det fångar |
|---|---|
| **Värmepumpen svarar inte** | Pumpen har slutat svara 3 gånger i rad (cirka 1,5 min). Händer om fasen som matar styrningen försvinner, eller vid strömavbrott. |
| **Kompressorn står still trots värmebehov** | Gradminuterna är under −400 och kompressorn har inte gått på 30 minuter. Fångar fallet där pumpen lever men kompressorn inte kan starta. |
| **Kompressorn startar inte** | Pumpen begär start men kompressorn har inte kommit igång på 20 minuter. Varning. |
| **För lite luft genom pumpen** | Luftflöde under 90 m³/h i 30 minuter, Nibes gräns för S735-7. |
| **Kall frånluft** | Under 15 °C i en timme. Vid 10 °C stoppar pumpen kompressorn. |
| **Värmen räcker inte till** | Gradminuter under −1000 i tre timmar fast kompressorn går. |
| **Pumpen visar larm** | Pumpens eget larmnummer, inverterlarm eller klass 1-larm. Nummer 221 visas vid varje avfrostning och larmar bara om det blir kvar. |
| **Låg framledning / retur** | Framledning under 18 °C eller retur under 15 °C när det är kallare än +5 ute. |
| **Lågt varmvatten** | Varmvatten topp under 35 °C. |
| **Frysrisk i garaget** | Luften vid porten har varit under 5 °C i 30 minuter. Kräver Shelly-modulen, se *Garaget*. |
| **Kallt i garaget** | Samma givare, under 10 °C i 30 minuter. |
| **Elpatronen går inte att släppa på** | Regeln som stoppar elpatronen vill tillåta den, men pumpen har sagt nej tre gånger i rad. |
| **Garagets givare svarar inte** | En givare har varit tyst i 15 minuter, till exempel vid strömavbrott i garaget. |
| **Dags att titta på luftfiltret** | Information. Luftflödet, räknat per procent fläktfart, har de senaste tre dygnen varit minst 15 % lägre än det bästa dygnet. |
| **Eltillsatsen går** | Syns under Händelser. Notis bara med `notify_add_heat = true`, eftersom det är normalt vid kyla. |
| **Gårdagen** | Information, en gång per dygn: elpatronen gick mycket i milt väder, låg COP, många starter eller många avfrostningar. |

Fliken **Förklaringar** i appen visar alla notiser, när de kommer och vad du ska göra. Där står också vad varje
värde betyder, vad som är normalt och hur du ökar eller minskar det.

Du får ett meddelande när larmet börjar och ett när det är över. Ett larm som pågår påminner var 2:a timme. Garagets larm
har en egen påminnelsetid.

**Det här upptäcks inte:** om säkringen löser på en fas som bara matar elpatronen fortsätter pumpen att svara
och kompressorn att gå. Då märks det först när det blir så kallt att elpatronen behövs, som låg framledning
eller gradminuter som fortsätter sjunka. Vilken fas som matar vad i din installation ser du i kopplingsschemat.

**Viktigt:** om strömmen går i hela huset, eller om datorn som kör appen slocknar, kan appen inte
skicka något. Därför finns en "dead man's switch" (se *Heartbeat* nedan). Den larmar när appen
**slutar** höra av sig, så den täcker även de fallen. Slå på den.

Alla gränser går att ändra i `config.toml`. Garagets går också att ändra i appen, under **Styrning**.

## El och COP

| Värde | Varifrån | Hur säkert |
|---|---|---|
| El till värme, varmvatten och elpatron | Pumpens energilogg, register 32292–32302 | Pumpens egen beräkning, inte en elmätare |
| Avgiven värme | Energiloggen, register 32284–32286 | Pumpens egen beräkning |
| COP per timme, dygn och period | Avgiven värme delat med el, ur energiloggen | Så bra som loggen är |
| El under pågående timme | Aktuell effekt (32306), summerad av appen | Uppskattning, byts mot loggen när timmen är slut |
| COP sedan start | Pumpens egna totaler, register 33822 och 33824 | Pumpens egen beräkning, elpatronen inräknad |
| COP just nu | Flöde × temperaturlyft delat med kompressorns effekt | Uppskattning. Kräver att pumpen redovisar flödet (BF1) |

Loggen gäller "senaste timmen". Appen läser den en gång i timmen, tio minuter över, så att inget räknas dubbelt.
Är appen avstängd en timme saknas den timmen, och appen gissar inte.

Pumpen räknar in elpatronens värme i den producerade värmen, men inte elpatronens el i den förbrukade.
Appen drar därför av elpatronens värme, så att COP gäller själva värmepumpen. *COP med elpatron* visar helheten.

## Garaget (två Shelly Pill)

Den ena modulen sitter vid porten med en givare i luften och ger fryslarm. Den andra sitter vid shunten med
två givare på golvvärmens framledning och retur, efter shunten, och visar bara om värmen når fram.
Appen läser dem direkt över wifi, skilt från pumpen, så fryslarmet fungerar även när pumpen är död.
Värdena skickas aldrig till pumpen.

1. Anslut modulerna till wifi med Shellys app och ge dem fasta IP-adresser i routern.
2. Ställ in modulernas kringutrustning på *OneWire (DS18B20)* och lägg till givarna.
3. Fyll i `air_host` och `floor_host` under `[garage]` i `config.toml` och starta om appen.
4. Håll i en av rörgivarna en stund och se vilket värde som stiger. Är framledning och retur ombytta,
   sätt `supply_id` och `return_id`. Givarnas nummer syns som `temperature:<nummer>` på
   `http://<modulens-ip>/rpc/Shelly.GetComponents?include=["status"]`.
5. Prova larmet: öppna **Styrning → Garagets larm** i appen, sätt *Varning under* över garagets temperatur och
   *Larma efter* till 1 minut. Vänta på notisen och ställ tillbaka.

Gränserna ändras i appen med samma lösenord som pumpens inställningar (`write_password`) och gäller direkt.
Värdena under `[garage]` i `config.toml` används tills du ändrar i appen. Ändrar du sedan samma rad i
`config.toml` och startar om gäller den igen.

## Steg 1: Slå på Modbus i pumpen

1. **Meny 5.2 – Nätverksinställningar:** se till att pumpen är ansluten till nätverket (kabel rekommenderas).
2. **Meny 7.5.9 – Modbus TCP/IP:** aktivera. Pumpen lyssnar då på port 502.
3. **Meny 3.1.13 – Anslutningar:** skriv upp pumpens IP-adress.
   Läget *Endast läsning av Modbus* är på från början. Låt det vara på så länge du bara vill övervaka.
   Stäng av det först när du vill ändra inställningar från appen.
   Med *IP-adressbegränsning* kan du släppa in bara Raspberry Pi:n.
4. Ge pumpen en fast IP i routern (DHCP-reservation), annars kan adressen ändras.

Tips: med ett USB-minne i pumpen kan du i meny 7.5.9 välja *Exportera alla register*. Då får du
Nibes egen lista för just din pump och mjukvaruversion.

## Steg 2: Installera appen

Appen behöver en dator som alltid är på i samma nätverk som pumpen, till exempel en Raspberry Pi,
en NAS med Docker eller en gammal dator.

**Har du en ny Raspberry Pi?** Följ [Raspberry Pi:n, steg för steg](RASPBERRY.md). Den tar med allt från minneskortet till
att nå appen utanför hemmet.

### Med Docker (enklast)

Kräver ett 64-bitars operativsystem, på Raspberry Pi alltså *Raspberry Pi OS (64-bit)*.
GitHub bygger en färdig image vid varje ändring på `main`, så Raspberry Pi:n behöver inte bygga något.

```bash
git clone -b main https://github.com/thjo100/dragonheat.git
cd dragonheat/egen-app
cp config.example.toml config.toml
nano config.toml          # fyll i pumpens IP och gärna ntfy och heartbeat
./uppgradera.sh           # hämtar och startar senaste versionen
```

Öppna sedan `http://<datorns-ip>:8080` i mobilen.

Versionsnumret syns överst i appen. Vill du köra en egen ändring utan att gå via GitHub:
`docker compose -f compose.yml -f compose.bygg.yml up -d --build`.

`config.toml` och `data/` ligger i `.gitignore` och hamnar aldrig på GitHub.

### Uppgradera från en annan dator

Raspberry Pi:n behöver SSH påslaget (väljs i Raspberry Pi Imager när kortet skrivs). Användaren ska få köra
Docker: `sudo usermod -aG docker $USER` på Pi:n en gång, och logga sedan in på nytt.

Från Windows (PowerShell), Mac eller Linux på samma nätverk:

```bash
ssh pi@raspberrypi.local dragonheat/egen-app/uppgradera.sh          # senaste versionen
ssh pi@raspberrypi.local dragonheat/egen-app/uppgradera.sh 0.3.0    # gå till en viss version och stanna där
```

Byt `pi@raspberrypi.local` mot ditt användarnamn och Pi:ns namn eller IP-adress. Versionerna och vad som är
nytt står i [CHANGELOG.md](CHANGELOG.md). Inget uppgraderas av sig självt.

Så här skyddas dina uppgifter:

- `config.toml` och `data/` ligger på Pi:n utanför containern och följer med både framåt och bakåt.
- Historiken kopieras till `data/backup/` före varje byte. De fem senaste kopiorna sparas.
- Startar den nya versionen inte går skriptet tillbaka till den som kördes innan.
- Kopiorna ligger på samma minneskort. Hämta en till din dator ibland:
  `scp -r pi@raspberrypi.local:dragonheat/egen-app/data/backup .`

Behöver du läsa tillbaka en kopia: `docker compose down`, lägg kopian som `data/nibe.db`, ta bort
`data/nibe.db-wal` och `data/nibe.db-shm` om de finns, och kör `docker compose up -d` (med `sudo` för filerna).

### Utan Docker (Raspberry Pi OS, Debian, Ubuntu)

```bash
git clone -b main https://github.com/thjo100/dragonheat.git
cd dragonheat/egen-app
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp config.example.toml config.toml && nano config.toml
venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8080
```

För att den ska starta automatiskt: kopiera `nibe.service` till `/etc/systemd/system/`, justera
sökvägar och användare, och kör `sudo systemctl enable --now nibe`.

Kräver Python 3.11 eller senare.

## Steg 3: Push-larm till mobilen (ntfy)

1. Installera appen **ntfy** (gratis, iOS och Android).
2. Hitta på ett långt, hemligt ämnesnamn, till exempel `varmepump-8f3k29xq`. Den som känner till namnet kan läsa larmen, så gör det svårgissat.
3. Prenumerera på ämnet i ntfy-appen.
4. Skriv samma namn i `ntfy_topic` i `config.toml` och starta om appen.

Kritiska larm skickas med högsta prioritet, så de hörs även när telefonen står på ljudlöst om du tillåter det i ntfy.

## Steg 4: Heartbeat (rekommenderas)

1. Skapa ett gratiskonto på [healthchecks.io](https://healthchecks.io) och lägg till en check.
2. Sätt *Period* till 5 minuter och *Grace* till 5 minuter.
3. Koppla checken till e-post, eller till ntfy/Pushover/Telegram under *Integrations*.
4. Klistra in ping-adressen i `heartbeat_url`.

Appen pingar så länge pumpen svarar. Om pingen uteblir larmar healthchecks.io. Det fungerar oavsett
om felet är pumpen, strömmen, routern eller datorn som kör appen.

## Nå appen utanför hemmet

Öppna **inte** port 502 eller 8080 mot internet. Modbus har ingen inloggning, så vem som helst skulle
kunna ändra pumpen. Använd i stället [Tailscale](https://tailscale.com) (gratis för privat bruk) på
datorn som kör appen och på mobilen. Då når du appen var du än är, utan öppna portar.
Så gör du steg för steg: [Raspberry Pi:n](RASPBERRY.md).

Lägg till sidan på hemskärmen (Dela → Lägg till på hemskärmen) så ser den ut som en vanlig app.
Dra nedåt högst upp på sidan för att uppdatera den, till exempel efter en uppgradering.

## Ändra inställningar från appen

Skrivning är avstängd tills du gör två saker: sätter `write_password` i `config.toml`, och stänger av
*Endast läsning av Modbus* i pumpens meny 7.5.9. Låt gärna båda vara kvar tills avläsningen fungerar. Varje ändring loggas under
*Händelser*. Tryck på en rad under *Styrning* för att ändra den. Appen kontrollerar att värdet ligger inom pumpens tillåtna intervall, men tänk på att
fel värden i de mer avancerade registren kan påverka driften. Ändra en sak i taget och skriv upp vad
det var innan.

## Stoppa elpatronen när det är varmt inne

Under *Styrning* finns en regel som stoppar elpatronen för värme när rumsgivaren visar att huset är varmt nog.
Den är avstängd från början. Kompressorn går som vanligt.

- **Så gör den:** den sänker *Stopp av tillsats* (register 40186, meny 7.1.10.2) till regelns köldgräns, −15 °C från
  början. Pumpen låter bara elpatronen gå när medeltemperaturen ute är under det värdet. När elpatronen ska få gå
  igen skrivs ditt eget värde tillbaka, det som stod i pumpen innan. Fabriksvärdet är 10 °C. Regeln höjer aldrig
  över ditt eget värde: står det på −5 °C håller pumpen elpatronen stoppad över −5 °C i medeltal, även om garaget är kallt.
- **Bara i driftläge Auto.** *Tillåt tillsats* (40181) hör till läget Manuellt och används inte.
- **Elpatronen får alltid gå** när det är kallare ute än köldgränsen, när garaget är för kallt, när pumpen eller
  garaget larmar och när ett värde saknas. Utan givare vid garagets port gör regeln därför ingenting.
- **Slå på elpatronen för hand:** höj *Stopp av tillsats* i pumpens meny 7.1.10.2, till exempel till 10 °C. Regeln
  märker det och stänger av sig.
- **Om datorn dör** medan elpatronen är stoppad ligger −15 °C kvar i pumpen. Den släpper då på elpatronen först när
  medeltemperaturen ute, normalt över 24 timmar, är under −15 °C. Heartbeat säger till om datorn dör, så slå på den.
- **Inte kontrollerat på en riktig pump:** om stoppet också gäller varmvattnet, till exempel höjningen mot legionella.

## Prova utan pump

Det finns en simulerad S735 för att testa appen och larmen:

```bash
venv/bin/python simulator.py                    # normal drift, port 5020
venv/bin/python simulator.py --fault start      # kompressorn startar inte, till exempel löst säkring
venv/bin/python simulator.py --fault compressor # kompressorn står still med värmebehov
venv/bin/python simulator.py --fault cycle      # kompressorn går av och på var 20:e sekund
venv/bin/python simulator.py --shelly-port 5080 --garage 3   # kallt garage, moduler på port 5080 och 5081
venv/bin/python simulator.py --fault alarm      # pumpen visar ett larm
venv/bin/python simulator.py --fault readonly   # pumpen står i "Endast läsning av Modbus"
```

Sätt `host = "127.0.0.1"` och `port = 5020` i `config.toml` medan du testar.

## Tester

```bash
pip install -r requirements-dev.txt
ruff check .
pytest
```

`tests/test_units.py`, `test_energy.py`, `test_garage.py` och `test_alerts.py` är enhetstester utan nätverk.
`.github/upgrade-test.sh` provar uppgradering, återgång och en trasig version med riktiga containrar.
Övriga tester startar den simulerade pumpen och appen på riktigt. GitHub Actions kör dem vid varje ändring.

## Ge ut en ny version

1. Höj `__version__` i `app/__init__.py` och skriv vad som är nytt överst i `CHANGELOG.md`. Ett test kontrollerar att de stämmer överens.
2. Slå ihop till `main`. Är kontrollerna gröna publiceras imagen som både `latest` och versionsnumret.

Ett publicerat versionsnummer ändras aldrig. Utan höjt nummer flyttas bara `latest`.

## Prototypen

`prototyp/varmepumpen.html` är hela appen i en fil med påhittade värden. Öppna den i en webbläsare.
Den byggs av samma `index.html` som appen: `python prototyp/bygg.py`. Kör om det när du ändrat sidan.

## Teknisk information

- Registerlistan kommer från Python-paketet [`nibe`](https://github.com/yozik04/nibe).
- Register 3xxxx läses som input registers (funktion 4), 4xxxx som holding registers (funktion 3, skrivs med funktion 16).
  Modbus-adressen är numret minus 30001 respektive 40001.
- 32-bitarsvärden: S-serien skickar det låga ordet först vid läsning. Appen kontrollerar det automatiskt
  vid start (`word_order = "auto"`) genom att läsa kompressorns drifttid, som är ett litet tal i en ny pump.
  Visar energi eller drifttider orimligt stora värden, sätt `word_order` till `high_first` eller `low_first`.
- Register för tillbehör som inte finns svarar med fel eller "saknas" och visas inte på översikten.
- Historiken sparas i SQLite (`data/nibe.db`) och rensas efter 400 dagar. Energin per timme sparas för alltid.
- API: `/api/status`, `/api/history?keys=supply,return&hours=24`, `/api/energy?days=30`, `/api/energy/2026-12-22`,
  `/api/energy.csv`, `/api/events`, `/api/registers?q=...`,
  `/api/registers/{nr}` (GET läser, POST skriver).

## Filer

```
app/main.py           webbserver och avläsning var 30:e sekund
app/modbus_client.py  läsning och skrivning över Modbus TCP
app/registers.py      vilka register som visas och vilka inställningar som har egna reglage
app/alerts.py         larmregler, ntfy och heartbeat
app/energy.py         el per timme och dygn, COP
app/garage.py         garagets givare och fryslarm
app/garage_limits.py  garagets larmgränser, som ändras i appen
app/add_rule.py       regeln som stoppar elpatronen när det är varmt inne
app/guide.py          förklaringar, normalvärden, bedömning och texterna om notiser
app/airflow.py        påminnelse om luftfiltret
app/store.py          historik i SQLite
app/backup.py         säkerhetskopia av historiken
app/static/           själva appen (en sida)
prototyp/             prototypen och koden som bygger den
installera.sh         gör en ny Raspberry Pi klar
uppgradera.sh         uppgradera eller gå tillbaka
simulator.py          låtsaspump för test
config.example.toml   alla inställningar med förklaringar
```
