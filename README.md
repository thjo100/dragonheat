# Dragonheat

En egen app som håller koll på en frånluftsvärmepump Nibe S735. Den visar om kompressorn går, hur mycket el
pumpen drar per dygn och vilken COP den har, och den larmar i mobilen när något är fel, till exempel en löst
säkring eller ett garage som håller på att bli för kallt.

Appen pratar direkt med pumpen i hemmets nätverk, utan molntjänst, och körs på en Raspberry Pi.

![El per dygn och COP på en dator](bilder/dator-el.png)

*Bilderna visar appen med påhittade mätvärden.*

## Så ser den ut i mobilen

| Idag | El och COP | Styrning | Ändra ett värde |
|---|---|---|---|
| ![Dagens COP, el och garagets temperaturer](bilder/mobil-idag.png) | ![El per dygn](bilder/mobil-el.png) | ![Lista med inställningar och deras värden](bilder/mobil-styrning.png) | ![Rutan där värmekurvan ändras](bilder/mobil-andra.png) |

**När något är fel** står det överst i appen, och du får en notis:

| Frysrisk i garaget | Kompressorn står still | Pumpen svarar inte |
|---|---|---|
| ![Larm om frysrisk i garaget](bilder/mobil-frysrisk.png) | ![Larm om att kompressorn står still](bilder/mobil-kompressor.png) | ![Larm om att pumpen inte svarar](bilder/mobil-svarar-inte.png) |

Vill du klicka runt själv? Ladda ner [prototypen](egen-app/prototyp/varmepumpen.html) och öppna den i en webbläsare.

## Vad den gör

- **Kompressorn:** går den, hur länge har den gått eller stått still, och varför står den still?
- **El per dygn och timme**, uppdelat på värme, varmvatten och elpatron, med kostnad om du anger elpriset.
- **COP** per timme, dygn och period, för värme och varmvatten var för sig.
- **Garaget:** temperaturen vid porten och i golvvärmen, med fryslarm. Mäts av två Shelly-moduler, skilt från pumpen.
- **Grafer** från 6 timmar till en månad, och export till Excel (CSV).
- **Styrning** av värmekurva, framledning, varmvatten och ventilation. Avstängt tills du själv slår på det.
- **Larm i mobilen** via ntfy, och ett separat larm om appen, strömmen eller nätet dör.

![Grafer över eleffekt och värmesystemet](bilder/dator-grafer.png)

## Så hänger det ihop

```mermaid
flowchart LR
    P["Nibe S735"] -- "Modbus TCP" --> A
    S1["Shelly vid porten"] -- wifi --> A
    S2["Shelly vid shunten"] -- wifi --> A
    A["Raspberry Pi<br>appen i en container"] --> M["Mobil och dator<br>i hemmets nätverk"]
    A -- "larm via ntfy" --> N["Notis i mobilen"]
    A -- "livstecken" --> H["healthchecks.io<br>larmar om appen tystnar"]
```

## Kom igång

Du behöver en Raspberry Pi med ett minneskort, i samma nätverk som pumpen.

1. Slå på Modbus TCP/IP i pumpens meny 7.5.9 och låt *Endast läsning av Modbus* vara på.
2. Ge pumpen en fast IP-adress i routern.
3. Följ [Raspberry Pi:n, steg för steg](egen-app/RASPBERRY.md). Ett skript installerar allt, även Tailscale så att du
   når appen utanför hemmet utan att öppna portar:

   ```bash
   git clone -b main https://github.com/thjo100/dragonheat.git
   dragonheat/egen-app/installera.sh <pumpens-ip>
   ```

4. Öppna `http://varmepump.local:8080` hemma, eller `http://varmepump:8080` med Tailscale på.

Larm i mobilen, garagets moduler och installation utan Docker beskrivs i [den fullständiga guiden](egen-app/README.md).

### Uppgradera från en annan dator

```bash
ssh pi@varmepump dragonheat/egen-app/uppgradera.sh          # senaste versionen
ssh pi@varmepump dragonheat/egen-app/uppgradera.sh 0.3.0    # en viss version
```

Inställningar och historik ligger kvar, och historiken säkerhetskopieras först. Startar den nya versionen inte
går den tillbaka till den förra. Versionsnumret syns överst i appen, och nyheterna står i
[CHANGELOG](egen-app/CHANGELOG.md).

## Status

| Del | Läge |
|---|---|
| Läsa av pumpen | Alla 1 224 kända register lästa från en riktig S735-7 med ett separat testskript |
| Hela appen | Testad mot en simulerad pump, ännu inte körd mot den riktiga |
| Garagets moduler | Testat mot simulerade moduler |
| Ändra inställningar | Testat mot en simulerad pump |

## För dig som utvecklar

Python med FastAPI, historik i SQLite och en webbsida utan ramverk. Koden ligger i [`egen-app/`](egen-app).
Där finns också en simulerad pump, så allt går att köra utan att ha en riktig.

[GitHub Actions](.github/workflows/ci.yml) kör kodkontroll, enhetstester och tester av hela appen vid varje ändring,
och provar uppgradering och återgång med riktiga containrar. När en ändring kommer in i `main` och allt är grönt
publiceras `ghcr.io/thjo100/dragonheat` för Raspberry Pi och vanlig PC. Inget installeras av sig självt hemma.

## Säkerhet

- Öppna aldrig port 502 eller 8080 mot internet. Använd Tailscale för att nå appen utifrån.
- Repot är publikt. Lägg aldrig in `config.toml`, ntfy-ämne, healthchecks-adress eller lösenord.
