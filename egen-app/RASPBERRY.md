# Raspberry Pi:n, steg för steg

Räkna med ungefär en halvtimme när Pi:n har kommit. Steg 1 och 2 går att göra redan innan.

I guiden heter Pi:n `varmepump` och användaren `pi`. Väljer du andra namn byter du dem i kommandona.

## Innan Pi:n kommer

### 1. Skriv minneskortet

Behöver bara själva microSD-kortet och en kortläsare. Allt på kortet raderas.

1. Öppna **Raspberry Pi Imager** och välj din modell av Raspberry Pi.
2. Välj **Raspberry Pi OS (other)** och sedan **Raspberry Pi OS Lite (64-bit)**.
3. Välj minneskortet. Kontrollera att storleken stämmer, så att du inte raderar en annan disk.
4. Fyll i anpassningen:
   - **Hostname:** `varmepump`
   - **Localisation:** Stockholm
   - **User:** `pi` och ett eget lösenord som du sparar
   - **Wi-Fi:** hoppa över om Pi:n sitter med kabel i routern, vilket är säkrast
   - **Remote access:** slå på **SSH** med lösenord
5. Skriv kortet.

### 2. Tailscale på mobilen och datorn

Tailscale är ett eget privat nät mellan dina enheter. Inga portar öppnas i routern, och bara enheter som är
inloggade på ditt konto når appen.

1. Installera **Tailscale** på iPhone och logga in. Då skapas kontot. Slå på tvåstegsverifiering på det konto du loggar in med.
2. Installera [Tailscale på Windows](https://tailscale.com/download) och logga in med **samma konto**.
3. Vill du slippa slå på Tailscale för hand på mobilen: tryck på profilbilden i Tailscale-appen, välj
   **VPN On Demand** och sätt mobilnätet på **Always**.

## När Pi:n har kommit

### 3. Starta den

Sätt i minneskortet, nätverkskabeln till routern och sist strömmen. Vänta några minuter vid första starten.

Öppna **PowerShell** på Windows-datorn, på samma nätverk, och logga in:

```bash
ssh pi@varmepump.local
```

Svara `yes` på frågan om nyckeln och skriv lösenordet. Det syns inte när du skriver.
Hittas inte namnet: ta IP-adressen från routerns lista över anslutna enheter och skriv `ssh pi@<adressen>`.

Ge gärna Pi:n en fast adress i routern, på samma sätt som pumpen.

### 4. Installera allt

Byt `192.168.1.50` mot pumpens IP-adress:

```bash
sudo apt update && sudo apt full-upgrade -y && sudo apt install -y git curl
git clone -b main https://github.com/thjo100/dragonheat.git
dragonheat/egen-app/installera.sh 192.168.1.50
```

[Skriptet](installera.sh) installerar Docker och Tailscale med deras egna installationsskript, skriver in pumpens
adress i `config.toml` och startar appen. Till sist visar det en länk. Öppna den i webbläsaren på datorn och logga
in med samma Tailscale-konto.

Avbryts något kör du samma kommando igen. Det skriver aldrig över dina inställningar.

### 5. Stäng av nyckelns slutdatum

**Hoppa inte över det här.** Annars loggas Pi:n ut från Tailscale efter 180 dagar, och då når du den inte utifrån.

1. Öppna [Machines hos Tailscale](https://login.tailscale.com/admin/machines).
2. Tryck på menyn med tre punkter på raden `varmepump`.
3. Välj **Disable Key Expiry**.

### 6. Prova

1. Hemma: öppna `http://varmepump.local:8080`.
2. Stäng av wifi på mobilen, slå på Tailscale och öppna `http://varmepump:8080`. Skriv med `http://` först.
3. Välj **Dela** och **Lägg till på hemskärmen**. Använd den här adressen, för den fungerar både hemma och borta när
   Tailscale är på.
4. Dra ur strömmen till Pi:n, sätt i den igen och se att appen kommer tillbaka av sig själv.

Slå sedan på [larm i mobilen](README.md#steg-3-push-larm-till-mobilen-ntfy) och
[heartbeat](README.md#steg-4-heartbeat-rekommenderas). Larmen fungerar utan Tailscale.

## Uppgradera utifrån

Med Tailscale på datorn fungerar det var du än är:

```bash
ssh pi@varmepump dragonheat/egen-app/uppgradera.sh
```

## Om det krånglar

| Problem | Prova |
|---|---|
| Appen syns hemma men inte utifrån | Är Tailscale på i mobilen, och är det samma konto? Syns `varmepump` som ansluten i Tailscale-appen? |
| Namnet `varmepump` fungerar inte | Använd adressen som börjar på `100.` i Tailscale-appen: `http://100.x.y.z:8080` |
| Mobilen säger att sidan inte är säker | Det är väntat, eftersom adressen börjar med `http`. Genom Tailscale är trafiken ändå krypterad. |
| Appen säger att pumpen inte svarar | Stämmer adressen i `config.toml`? Är Modbus påslaget i pumpens meny 7.5.9? |
| Se vad appen skriver | `cd dragonheat/egen-app && docker compose logs --tail 50` |

**Använd inte Tailscale Funnel och öppna inga portar i routern.** Då kan vem som helst på internet nå appen.
