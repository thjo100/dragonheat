# Dragonheat

Övervakning och styrning av en frånluftsvärmepump Nibe S735 över Modbus TCP i det lokala nätverket.
Här finns två alternativ. Välj ett av dem:

| Mapp | Vad | Passar när |
|---|---|---|
| [`homeassistant/`](homeassistant) | Paket med larm och en färdig panel till Home Assistant | Du vill ha det vanligaste upplägget, med mobilapp och notiser inbyggt. **Rekommenderas.** |
| [`egen-app/`](egen-app) | Fristående webbapp i Python med el per dygn, COP, fryslarm för garaget, historik, larm och simulerad pump | Du vill äga hela koden och slippa Home Assistant |

Båda larmar om pumpen slutar svara, om kompressorn står still trots värmebehov och om pumpen själv larmar.
El per dygn, COP och garagets fryslarm finns bara i den egna appen. Installationen står i respektive mapp.

**Status:** testat mot en simulerad pump, ännu inte mot en riktig S735.

## Vad GitHub Actions gör

Vid varje ändring och pull request ([`ci.yml`](.github/workflows/ci.yml)):

- **Egen app:** kodkontroll och tester mot den simulerade pumpen, bland annat en kompressor som inte startar, och av COP-beräkningen.
- **Home Assistant:** en riktig Home Assistant kontrollerar att paketet går att ladda.
- **Docker:** imagen byggs och startas mot den simulerade pumpen, och uppgradering och återgång provas.

På `main` publiceras dessutom `ghcr.io/thjo100/dragonheat`, som `latest` och med versionsnummer,
för Raspberry Pi (64-bitars) och vanlig PC, om alla kontroller är gröna. Inget installeras automatiskt på Raspberry Pi:n, du uppdaterar när du vill.

Dependabot föreslår uppdateringar av beroenden en gång i månaden.

## Säkerhet

Repot är publikt. Lägg aldrig in `config.toml`, `secrets.yaml`, ntfy-ämne, healthchecks-adress eller lösenord.
Öppna aldrig port 502 eller 8080 mot internet.
