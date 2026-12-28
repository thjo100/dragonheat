# Versioner

Versionsnumret syns överst i appen. Samma nummer finns som tagg på imagen, så det går att gå tillbaka.

## 0.9.0

- Ny regel under Styrning: elpatronen stoppas för värme när rumsgivaren visar 20,5 °C och tillåts igen under 20,0 °C.
  Regeln är avstängd från början och gränserna går att ändra i appen.
- Elpatronen får alltid gå när det är kallare än −15 °C ute, när garaget är under 10 °C, när pumpen eller garaget
  larmar, när ett värde saknas och när driftläget inte är Auto.
- Regeln ändrar Stopp av tillsats i pumpen (meny 7.1.10.2) och återställer värdet när den stängs av eller appen stängs.
  Ändras värdet för hand på pumpen stänger regeln av sig själv.
- Nya notiser: om elpatronen inte går att släppa på, och om den går trots regeln.

## 0.8.0

- Dra nedåt högst upp på sidan för att uppdatera, när appen ligger på iPhones hemskärm. Hela appen laddas om, så
  även en ny version kommer fram, och du blir kvar på samma flik. Når appen inte servern ligger sidan kvar som den var.
- Webbläsaren frågar alltid om det finns en nyare sida, så att den gamla inte blir kvar efter en uppgradering.

## 0.7.0

- Garagets larmgränser går att ändra i appen, under Styrning eller från rutan Garaget: varning, frysrisk,
  hur länge det ska ha varit för kallt, hur ofta larmet påminner och när en tyst givare larmar. De gäller direkt, utan omstart, och skickas inte till pumpen.
- Värdena i config.toml används tills du ändrar i appen. Ändrar du sedan i config.toml gäller den igen.
- Garagets larm har en egen påminnelsetid, så att pumpens larm inte påverkas.
- Ett garagelarm som pågår släpper inte för att väntetiden förlängs.

## 0.6.1

- Garagets givare hittas på riktiga Shelly Pill. De syns inte i `Shelly.GetStatus`, så appen läser nu
  `Shelly.GetComponents`. Tidigare hade fryslarmet inte fått någon temperatur från dem.

## 0.6.0

- Fliken Styrning är omgjord. Inställningarna är en lista med dagens värden, i grupper. Tryck på en rad för att ändra.
- Allt om en ändring finns i samma ruta: förklaring, plus och minus, vad som är vanligt, lösenord och eventuellt fel.
  Spara går bara att trycka på när något är ändrat, och efteråt går det att ångra.
- Rutan varnar innan du sparar något som kan ge problem, till exempel Endast tillsats.
- Max eltillsats går inte att höja över 5 kW från appen, inte heller under Alla register. Förut stod det 45.
- Inställningarna syns även när ändringar är avstängda.

## 0.5.0

- Fliken Förklaringar: vad varje värde betyder, vad som är normalt och hur du ökar, minskar eller åtgärdar.
- Värdena på Idag har fått en bedömning (Normalt, Håll koll eller Åtgärda) och går att trycka på.
- Larmen visar vad du ska göra, steg för steg.
- Nya notiser: för lite luft genom pumpen, kall frånluft och att värmen inte räcker till.
- Gårdagen bedöms varje morgon: elpatron i milt väder, låg COP, många starter eller avfrostningar.
- Notisen varje gång elpatronen startar är avstängd från början, eftersom det är normalt vid kyla. Den som har
  `notify_add_heat = true` i sin config.toml får den fortfarande.
- Larmnummer från pumpen får en kort förklaring, från Nibes lista för äldre modeller.

## 0.4.0

Bygger på en genomläsning av alla register i en riktig S735-7.

- COP räknas utan elpatronens värme. Pumpen räknar in den i sin energilogg, så COP blev för hög när elpatronen gick.
- COP sedan installationen, ur pumpens egna totaler.
- Appen säger till när kompressorn går för fullt, så att det syns varför elpatronen hjälper till.
- Fläktens fart hämtas från rätt register.
- Påminnelse om luftfiltret när luftflödet har sjunkit.

## 0.3.0

- Versionsnumret visas i appen, i händelseloggen vid uppgradering och på `/api/version`.
- `uppgradera.sh`: uppgradera eller gå tillbaka med ett kommando, även från en annan dator. Historiken
  säkerhetskopieras först, och startar den nya versionen inte går skriptet tillbaka av sig självt.
- Prototypen och koden som bygger den ligger i `prototyp/`.
- Larmnummer 221 under en vanlig avfrostning ger inget larm, bara om det blir kvar.
- Pumpens register för blockerade kompressorer används inte längre. Det visar 2 även vid normal drift och hade tystat larmet när kompressorn inte startar.
- Sidan uppdateras direkt när du öppnar appen igen i mobilen.

## 0.2.0

- El per dygn och timme, COP, kostnad och CSV-export.
- Garagets temperaturer från två Shelly Pill, med fryslarm.
- Larm när kompressorn inte startar. Fasströmkännarna borttagna.

## 0.1.0

- Första versionen: övervakning, larm, grafer och inställningar över Modbus TCP.
