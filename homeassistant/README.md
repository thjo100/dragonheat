# Nibe S735 i Home Assistant (prototyp 1)

Det vanligaste sättet att koppla en Nibe S-pump via Modbus TCP är **Home Assistant** med den inbyggda
integrationen *Nibe Heat Pump*. Den använder samma registerlista som den egna appen, och den sköter
läsning, skrivning, historik, grafer och mobilappen med push-notiser. Den här mappen innehåller det som
gör den till "din" app: larm, kompressorns stopptid och orsak, och en färdig panel på svenska.

## 1. Hårdvara

Något av följande:

- **Raspberry Pi 5 (4 GB)** med officiellt nätaggregat (27 W), fodral och ett minneskort på 64 GB av typen "high endurance".
  Bättre och tåligare: en liten NVMe-disk via ett M.2-tillägg.
- **Home Assistant Green**: en färdig låda med allt installerat. Enklast, men du kan inte köra annat än Home Assistant på den.

Koppla den med nätverkskabel till routern. Sätt den gärna på en liten UPS tillsammans med routern, så att
den kan larma även när strömmen går.

## 2. Installera Home Assistant

1. Ladda ner **Raspberry Pi Imager** på datorn.
2. Välj *Other specific-purpose OS → Home assistants and home automation → Home Assistant*, och skriv till minneskortet.
3. Sätt i kortet, koppla nätverkskabel och ström. Efter ca 10 minuter: öppna `http://homeassistant.local:8123` och skapa ditt konto.

## 3. Koppla pumpen

1. I pumpen: meny **7.5.9** → aktivera *Modbus TCP/IP*. Kolla IP-adressen i meny **3.1.13** och ge pumpen fast IP i routern.
   Så länge *Endast läsning av Modbus* är på i samma meny går allt att läsa men inget att ändra. Stäng av den först när
   avläsningen fungerar och du vill kunna ändra inställningar från panelen.
2. I Home Assistant: *Inställningar → Enheter och tjänster → Lägg till integration → Nibe Heat Pump → Modbus*.
3. Fyll i: Modell **S735**, adress `tcp://<pumpens-ip>:502`, Modbus-enhet **1**.
4. Integrationen skapar en enhet som heter **S735** med över tusen entiteter. **Alla är avstängda från början.**
   Öppna enheten och slå på dessa (sök på numret):

| Nummer | Vad |
|---|---|
| 30002, 30006, 30008, 31018, 30009, 30010, 30020, 30021, 30027 | Temperaturer |
| 31101, 31047, 31049, 31029, 40012 | Kompressor på/av, frekvens, effekt, prioritet, gradminuter |
| 31820, 31531, 31133, 32175 | Avfrostning, tid till omstart, blockering |
| 31976, 32196, 30143 | Larm |
| 30051, 30049, 30047 | Ström per fas (om strömkännare finns) |
| 31028, 32306 | Eltillsats, effekt just nu |
| 40027, 40031, 40035, 40039, 40238, 40103 | Värmekurva, förskjutning, min/max fram, driftläge, max eltillsats |
| 40057, 40066, 40105, 40110 | Varmvattenbehov, periodisk höjning, ventilation, fläkt |
| knappen *Reset alarm* och *Hot Water* | Återställ larm och varmvattenkontroll |

Integrationen läser pumpen en gång i minuten.

## 4. Lägg in paketet

1. Installera tillägget **File editor** (*Inställningar → Tillägg*).
2. Lägg till i `configuration.yaml`:
   ```yaml
   homeassistant:
     packages: !include_dir_named packages
   ```
3. Skapa mappen `packages` och lägg `nibe_s735.yaml` där.
4. I `secrets.yaml`: `healthchecks_nibe: https://hc-ping.com/<din-kod>` (se punkt 6).
5. Byt `notify.mobile_app_din_telefon` i slutet av filen mot din telefon (installera först appen, punkt 5).
6. *Utvecklarverktyg → Kontrollera konfiguration*, sedan *Starta om*.

## 5. Mobilappen och larm

Installera **Home Assistant**-appen (iOS/Android) och logga in. Då får du:

- Panelen i mobilen.
- Push-notiser. Kritiska larm (pumpen svarar inte, fas saknas, kompressorn står still, pumpens egna larm)
  skickas som *critical*. På iPhone går de igenom ljudlöst läge, och på Android används larmkanalen.

Larmen i paketet:

| Larm | När |
|---|---|
| Pumpen svarar inte | Ingen kontakt på 3 minuter, till exempel en löst säkring på fasen som driver styrningen |
| Fas saknas | En fas på 0 A medan en annan har last, i 2 minuter (kräver strömkännare) |
| Kompressorn står still trots värmebehov | Gradminuter under −400 i 30 minuter. Notisen säger varför enligt pumpen |
| Pumpen larmar | Larmnummer eller klass 1-larm |
| Låg framledning | Under 18 °C i 15 minuter när det är under +5 ute |
| Eltillsatsen går | I mer än 10 minuter (går att stänga av i panelen) |

Gränserna ändras direkt i panelen under *Inställningar → Larmgränser*.

## 6. Heartbeat (larm även när allt är dött)

Skapa en check på [healthchecks.io](https://healthchecks.io) (gratis), period 5 min och grace 5 min.
Home Assistant pingar var 2:a minut så länge pumpen svarar. Uteblir pingen får du mejl eller push från
healthchecks.io. Det täcker strömavbrott, nere internet och en död Raspberry Pi.

## 7. Panelen

*Inställningar → Paneler → Lägg till panel → Ny panel från början*. Öppna den, klicka på pennan och
välj *Raw-konfigurationsredigerare* i menyn med tre punkter. Klistra in `nibe_dashboard.yaml`.

Panelen har tre flikar:
- **Översikt:** kompressorn går eller inte, hur länge, varför den står still, förra stoppets längd,
  starter och drifttid idag, temperaturer, ström per fas och eltillsats.
- **Grafer:** kompressor och orsak över dygnet, frekvens och gradminuter, värmesystemet, varmvatten,
  faser och drifttid per dag.
- **Inställningar:** värmekurva, förskjutning, min/max framledning, driftläge, max eltillsats,
  varmvattenbehov, periodisk varmvattenhöjning, ventilation, fläkt och larmgränser.

## Om kompressorns stopptid och orsak

Pumpen säger inte uttryckligen varför kompressorn står still, så paketet gissar i den här ordningen:
larm → avfrostning → blockerad → väntar på omstart (pumpens skydd mot täta starter) → inget behov →
okänd. Frånluftsvärmepumpar avfrostar sällan, så de flesta stopp är *inget behov* eller *väntar på omstart*.
En stopptid som börjar om vid omstart av Home Assistant är normalt.

## Bra att veta

- Kör inte den egna appen och Home Assistant mot pumpen samtidigt innan du har sett att pumpen klarar två
  Modbus-anslutningar. Välj den ena.
- Öppna aldrig port 502 mot internet. För åtkomst hemifrån: Home Assistants egen molntjänst (Nabu Casa)
  eller tillägget Tailscale.
