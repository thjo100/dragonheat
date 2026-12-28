"""Förklaringar i klarspråk: vad varje värde betyder, vad som är normalt, vad man kan göra och när mobilen larmar.

Gränserna kommer från Nibes installatörshandbok för S735, andras erfarenheter av systermodellen F730 och
avläsningar på den här pumpen. `source` säger vilket, så att det syns vad som är fakta och vad som är tumregler:
nibe = Nibes handbok eller produktblad, forum = andra användare, egen = bedömning för det här huset.
"""
from __future__ import annotations

from .config import Config

MIN_AIRFLOW = 90          # m³/h, Nibes minsta flöde för S735-7 (25 l/s)
AIRFLOW_OK = (150, 230)   # runt 180 m³/h är riktvärdet för 145 kvm (0,35 l/s per kvm)
START_COMPRESSOR_DM = 60  # vanligt startvärde för kompressorn, går inte att läsa ur pumpen
MILD_C = -5               # varmare än så ska kompressorn oftast klara värmen själv
COP_LOW = 2.0
COP_OK = 2.5              # Nibe anger 2,55 vid full effekt


def num(v: float, d: int = 0) -> str:
    return f"{v:.{d}f}".replace(".", ",").replace("-", "−")


def entry(key, group, name, what, normal, source, more="", less="", fix=(), setting=""):
    return {"key": key, "group": group, "name": name, "what": what, "normal": normal, "source": source,
            "more": more, "less": less, "fix": list(fix), "setting": setting}


HEAT, WATER, COMP, AIR, SET = "Värme", "Varmvatten", "Kompressor och el", "Luft", "Inställningar"

ENTRIES = [
    entry("degree_minutes", HEAT, "Gradminuter",
          "Pumpens minne av hur mycket värme huset ligger efter med. Minus betyder underskott. Ju större minus, desto "
          "mer jobbar pumpen, och vid ett stort underskott hjälper elpatronen till.",
          "Mellan 0 och ungefär −{add_start}. Därunder får elpatronen starta. Det svänger hela tiden, och större "
          "underskott är vanligt när det är riktigt kallt eller när pumpen gör varmvatten.", "nibe",
          more="Vill du att elpatronen ska vänta längre: höj startvärdet för tillsats i pumpens meny 7.1.10.3. "
               "Huset kan då bli svalare vid kyla.",
          fix=["Elda i kaminen när det är som kallast.", "Sänk värmen i garaget ett par grader.",
               "Vänta ett dygn. Underskottet hämtas ofta in när det blir mildare."]),
    entry("supply", HEAT, "Framledning",
          "Temperaturen på vattnet som går ut till elementen och garaget.",
          "Nära det pumpen siktar på, oftast 30 till 45 °C på vintern. Upp mot 60 °C en stund är normalt när pumpen gör varmvatten.",
          "egen",
          more="Höj förskjutningen ett steg om det är kallt inne jämt. Höj värmekurvan ett steg om det bara är kallt inne när det är kallt ute.",
          less="Sänk förskjutningen eller kurvan ett steg. Lägre framledning ger bättre COP.",
          fix=["Se om kompressorn går.", "Öppna termostaterna på elementen helt i de flesta rummen."], setting="heat_offset"),
    entry("return", HEAT, "Retur",
          "Temperaturen på vattnet när det kommer tillbaka från elementen och garaget.",
          "Ungefär 3 till 10 grader lägre än framledningen när kompressorn värmer.", "egen",
          fix=["Liten skillnad: vattnet går för fort, eller så är många element stängda.",
               "Stor skillnad: vattnet går för sakta. Lufta elementen och titta på trycket."]),
    entry("flow", HEAT, "Flöde i värmesystemet",
          "Hur mycket vatten som pumpas runt till elementen och garaget varje minut.",
          "Hos dig runt 14 l/min när pumpen värmer (avläst i december). Det viktiga är att det inte plötsligt sjunker.", "egen",
          fix=["Öppna termostaterna på elementen.", "Lufta elementen.",
               "Titta på tryckmätaren. Runt 1 bar är normalt, fyll på vatten om det är klart lägre."]),
    entry("outdoor", HEAT, "Utetemperatur",
          "Givaren ute. Pumpen bestämmer värmen efter den, inte efter hur varmt det är inne.",
          "Ska stämma ungefär med en vanlig termometer i skugga.", "egen",
          fix=["Visar den klart fel: se om givaren sitter i sol eller nära en ventil."]),
    entry("garage_air", HEAT, "Luften i garaget",
          "Givaren vid porten. Det är den som larmar om garaget blir för kallt.",
          "Den temperatur du har valt, i dag runt 16 °C. Appen varnar under {garage_warn} °C.", "egen",
          more="Öka på garagets egen shunt.",
          less="Sänk på garagets shunt, ett par grader i taget. Då räcker pumpen längre till huset.",
          fix=["Stäng porten.", "Känn om golvvärmens rör är varmt vid shunten.", "Ställ dit en extra värmekälla om det närmar sig 5 °C."]),

    entry("hw_top", WATER, "Varmvatten",
          "Temperaturen högst upp i tanken, alltså på vattnet du får i kranen.",
          "Ungefär 40 till 60 °C. Det sjunker när ni duschar och stiger när pumpen laddar.", "egen",
          more="Välj Medel i stället för Litet, eller tryck på Mer varmvatten inför besök.",
          less="Välj Litet. Det drar minst el.",
          fix=["Vänta en timme efter många duschar.", "Se om kompressorn går.", "Är pumpen i semesterläge? Stäng av det."],
          setting="hw_mode"),

    entry("cop", COMP, "COP",
          "Hur mycket värme du får för varje kWh el. COP 3 betyder tre delar värme för en del el.",
          "Ungefär 2,5 till 4 för kompressorn över ett dygn. Nibe anger 2,55 när den går för fullt och 5,19 när den går "
          "lugnt med svalt vatten. Lägre är normalt vid sträng kyla.", "nibe",
          more="Sänk värmekurvan ett steg om det är varmt nog inne. Håll garaget svalare. Se till att filtret är rent.",
          fix=["Titta på luftflödet.", "Titta om framledningen är onödigt hög.", "Många avfrostningar sänker också COP."],
          setting="heat_curve"),
    entry("add_heat_power", COMP, "Elpatron",
          "Vanlig elvärme som hjälper till när kompressorn inte räcker. Den ger bara en kWh värme per kWh el.",
          "Av när det är mildare än ungefär −5 °C. Hos dig hjälpte den till med 2 kW vid −11 °C, och det är väntat.", "egen",
          less="Elda, håll garaget svalare eller sänk kurvan ett steg. Du kan också sänka Max eltillsats, men stäng inte "
               "av den helt på vintern. Under Styrning finns en regel som stoppar elpatronen när det redan är varmt inne.",
          fix=["Går den i milt väder: se att kompressorn går och att luftflödet är normalt.",
               "En kort stund då och då är normalt när pumpen värmer varmvattnet extra mot legionella."],
          setting="max_add_heat"),
    entry("compressor_freq", COMP, "Kompressorns fart",
          "Hur hårt kompressorn jobbar. Den ändrar farten själv efter hur mycket värme som behövs.",
          "Ungefär 25 till 95 Hz. Lägre är snålare. Att den går för fullt länge är normalt när det är kallt.", "forum",
          less="Allt som minskar värmebehovet: lägre kurva, svalare garage eller en brasa.",
          fix=["Står den på 0 är det oftast för att ingen värme behövs eller för att den avfrostar.",
               "Den väntar upp till 30 minuter mellan två starter. Det är normalt."]),
    entry("power_now", COMP, "Effekt",
          "Hur mycket el hela värmepumpen drar just nu.",
          "Ungefär 0,1 kW i vila och 0,5 till 3 kW när kompressorn går. Elpatronen kommer ovanpå, hos dig högst 5 kW.", "egen",
          less="Se Elpatron och COP."),
    entry("starts", COMP, "Starter",
          "Hur många gånger kompressorn har startat. Få och långa körningar är bäst.",
          "Upp till ungefär 20 per dygn. Avfrostningar kan ge extra starter.", "forum",
          less="Öppna fler termostater, så att vattnet får mer att värma. Sänk kurvan om den startar ofta i milt väder.",
          fix=["Händer det många dygn i rad: be installatören se över startvärdet för gradminuter."]),
    entry("defrost", COMP, "Avfrostning",
          "Det bildas is där pumpen tar värme ur luften. Då stannar kompressorn en stund och isen smälts.",
          "7 till 10 minuter åt gången och upp till ungefär en gång i timmen.", "forum",
          less="Byt filtret om det är smutsigt och se att inga ventiler är stängda.",
          fix=["Håller den på längre än 30 minuter larmar appen. Kontakta installatören om det upprepas."]),
    entry("discharge", COMP, "Hetgas",
          "Temperaturen på köldmediet när det lämnar kompressorn. Pumpen vaktar den själv.",
          "Högre när kompressorn jobbar hårt. Nibe anger ingen gräns i handboken för S735, så appen bedömer inte värdet.", "egen"),

    entry("airflow", AIR, "Luftflöde",
          "Hur mycket luft pumpen suger ut ur huset. Det är både ventilationen och pumpens värmekälla.",
          "Runt 180 m³/h för ditt hus på 145 kvm. Nibe kräver minst 90 m³/h.", "nibe",
          more="Höj fläktens normalfart några procent, eller byt filtret.",
          less="Sänk fläkten försiktigt, och inte under 150 m³/h. För lite luft ger fukt i huset och mer avfrostning.",
          fix=["Byt frånluftsfiltret. Nibe säger att det ska bytas, inte tvättas, minst en gång om året.",
               "Öppna och torka av frånluftsventilerna i badrum och kök.",
               "Hjälper det inte: låt installatören mäta flödet."], setting="fan_normal"),
    entry("exhaust_air", AIR, "Frånluft från rummen",
          "Temperaturen på luften som pumpen tar värme ur.",
          "Ungefär som inne, 19 till 24 °C. Under 10 °C stoppar pumpen kompressorn och värmer bara med el.", "nibe",
          fix=["Är det kallt inne också? Se om pumpen värmer.", "Annars kan det läcka in kall luft i kanalen, till exempel på vinden."]),
    entry("extract_air", AIR, "Avluft ut ur huset",
          "Luften som blåses ut när pumpen har tagit värmen ur den.",
          "Från ungefär −15 till +5 °C. Kall avluft är bra, då har pumpen tagit vara på mycket värme.", "forum"),
    entry("exhaust_fan", AIR, "Fläkt",
          "Farten på fläkten som suger ut luften.",
          "Det du har ställt in som normalt, hos dig 65 %.", "egen",
          more="Höj fläkt normal i små steg.", less="Sänk i små steg och se att luftflödet håller sig över 150 m³/h.",
          setting="fan_normal"),

    entry("heat_curve", SET, "Värmekurva",
          "Hur mycket varmare vattnet ska bli när det blir kallare ute.",
          "Hos dig 7. Ungefär 6 till 9 är vanligt med element.", "forum",
          more="Höj ett steg om det är kallt inne bara när det är riktigt kallt ute.",
          less="Sänk ett steg om det är för varmt inne när det är kallt ute.",
          fix=["Ändra ett steg i taget och vänta minst ett dygn."]),
    entry("heat_offset", SET, "Förskjutning värmekurva",
          "Höjer eller sänker värmen lika mycket oavsett väder.", "0, eller något steg upp eller ner.", "nibe",
          more="Höj ett steg om det är för kallt inne jämt.",
          less="Sänk ett steg om det är för varmt jämt, eller när du eldar mycket."),
    entry("min_supply", SET, "Min framledning", "Lägsta temperatur på vattnet till elementen och garaget.",
          "20 °C, som du har nu.", "nibe", more="Höj bara om garagets golv blir för kallt i milt väder."),
    entry("max_supply", SET, "Max framledning", "Högsta temperatur på vattnet till elementen och garaget.",
          "55 till 60 °C med element. Du har 60.", "nibe",
          less="Sänk inte under det som kurvan behöver när det är som kallast."),
    entry("hw_mode", SET, "Varmvattenbehov", "Hur varmt och hur mycket varmvatten pumpen håller redo.",
          "Litet räcker för få personer. Medel är Nibes normalläge.", "nibe",
          more="Välj Medel om varmvattnet tar slut.", less="Välj Litet för att spara el."),
    entry("ventilation_mode", SET, "Ventilation", "Tillfälligt högre eller lägre fart på fläkten.",
          "Normal.", "nibe", more="Välj en högre hastighet vid matos eller många gäster.",
          less="Undvik låg fart en längre tid. Pumpen får då mindre värme att ta av."),
    entry("fan_normal", SET, "Fläkt normal", "Fläktens fart till vardags.",
          "65 %, som är fabriksvärdet. Luftflödet är viktigare än procenten.", "nibe",
          more="Höj om luftflödet är under 150 m³/h trots nytt filter.",
          less="Sänk inte för att spara värme. Luften är pumpens värmekälla."),
    entry("oper_mode", SET, "Driftläge", "Vad pumpen får använda för att värma.",
          "Auto. Endast tillsats betyder bara elpatron och blir dyrt.", "nibe"),
    entry("max_add_heat", SET, "Max eltillsats", "Hur mycket effekt elpatronen får använda som mest.",
          "Hos dig 5 kW, som också är det högsta som går att välja i appen. Elpatronen klarar 9 kW.", "nibe",
          more="Högre än 5 kW går bara att ställa in på pumpen. Kontrollera först att husets säkring klarar det.",
          less="Sänk för att kapa effekttoppar, men inte till 0 på vintern."),
    entry("periodic_hw", SET, "Periodisk varmvattenhöjning", "Värmer vattnet extra varmt ibland mot legionella.",
          "På.", "nibe"),
    entry("periodic_hw_days", SET, "Dagar mellan höjningarna", "Hur ofta vattnet värms extra.",
          "7 till 14 dagar.", "egen"),
    entry("spa_active", SET, "Smart prisanpassning", "Låter pumpen värma mer när elen är billig.",
          "Av, om du inte har timpris och har ställt in elpriset i pumpen.", "egen"),
]

BY_HAND = [
    ["Frånluftsfiltret", "Byt minst en gång om året, oftare om det är dammigt. Det ska bytas, inte tvättas."],
    ["Trycket i värmesystemet", "Runt 1 bar på tryckmätaren. Appen kan inte läsa det. Fyll på om det sjunker, och leta läckor om det händer ofta."],
    ["Golvbrunnen under pumpen", "Pumpen droppar vatten dit. Se ibland efter att det rinner undan."],
]


def notices(cfg: Config) -> list[dict]:
    """Alla notiser som appen kan skicka. Texten använder gränserna i config.toml."""
    def n(code, level, title, when, *do):
        return {"code": code, "level": level, "title": title, "when": when, "do": list(do)}

    g = num
    fuse = "Titta på pumpens säkringar, alla tre faserna."
    installer = "Kontakta installatören om det inte hjälper."
    return [
        n("comm_lost", "critical", "Värmepumpen svarar inte",
          f"Inget svar på {cfg.comm_fail_count} försök i rad, ungefär {g(cfg.comm_fail_count * cfg.poll_seconds / 60, 1)} minuter.",
          fuse, "Se om pumpens skärm lyser.", "Lyser den som vanligt: starta om routern och kontrollera nätverkskabeln."),
        n("pump_alarm", "critical", "Pumpen visar larm", "Direkt, när pumpen själv larmar. Vanlig avfrostning räknas inte.",
          "Läs vad som står på pumpens skärm.", "Välj Återställ larm och försök igen, en gång.", installer),
        n("compressor_idle", "critical", "Kompressorn står still trots värmebehov",
          f"Gradminuter under {g(cfg.dm_should_run)} och ingen kompressor på {cfg.compressor_idle_minutes} minuter.",
          fuse, "Se om pumpens skärm visar ett larm.", "Elda om det är kallt.", installer),
        n("garage_freeze", "critical", "Frysrisk i garaget",
          f"Under {g(cfg.garage_critical_c)} °C vid porten i {g(cfg.garage_delay_minutes)} minuter.",
          "Stäng porten.", "Ställ dit en extra värmekälla.", "Se om pumpen går och om röret till golvet är varmt."),
        n("add_rule_stuck", "critical", "Elpatronen går inte att släppa på",
          "När regeln vill tillåta elpatronen och pumpen har sagt nej tre gånger i rad.",
          "Gå till pumpens meny 7.1.10.2 och höj Stopp av tillsats, till exempel till 10 °C.",
          "Se att Endast läsning av Modbus är av i meny 7.5.9.", "Håll koll på garaget."),
        n("start_failed", "warning", "Kompressorn startar inte",
          f"Pumpen vill starta men kompressorn står still i {cfg.start_fail_minutes} minuter.", fuse,
          "Se om pumpens skärm visar ett larm."),
        n("heat_deficit", "warning", "Värmen räcker inte till",
          f"Gradminuter under {g(cfg.dm_deep)} i {g(cfg.dm_deep_hours)} timmar fast kompressorn går.",
          "Elda i kaminen.", "Sänk värmen i garaget.", "Se att Max eltillsats inte är för lågt inställd."),
        n("airflow_low", "warning", "För lite luft genom pumpen",
          f"Luftflöde under {g(cfg.airflow_min)} m³/h i 30 minuter.", "Byt frånluftsfiltret.",
          "Se att frånluftsventilerna är öppna.", "Kontrollera att fläkten står på Normal.", installer),
        n("exhaust_cold", "warning", "Kall frånluft",
          f"Under {g(cfg.exhaust_min_c)} °C i en timme. Vid 10 °C stoppar pumpen kompressorn.",
          "Känn om det är kallt inne. Elda i så fall.", "Är det varmt inne kan kanalen läcka in kall luft, ofta på vinden."),
        n("supply_low", "warning", "Låg framledningstemperatur",
          f"Under {g(cfg.supply_min_c)} °C när det är kallare än 5 °C ute.",
          "Se om kompressorn går.", "Håll koll på garaget, golvvärmen får svalt vatten."),
        n("return_low", "warning", "Låg returtemperatur",
          f"Under {g(cfg.return_min_c)} °C när det är kallare än 5 °C ute.",
          "Se om pumpen värmer.", "Håll koll på garaget."),
        n("hw_low", "warning", "Lågt varmvatten", f"Under {g(cfg.hot_water_min_c)} °C högst upp i tanken.",
          "Har ni duschat mycket? Vänta en timme.", "Välj Medel som varmvattenbehov om det händer ofta."),
        n("garage_cold", "warning", "Kallt i garaget",
          f"Under {g(cfg.garage_warn_c)} °C vid porten i {g(cfg.garage_delay_minutes)} minuter.",
          "Stäng porten.", "Öka på garagets shunt."),
        n("garage_air_lost", "warning", "Garagets givare vid porten svarar inte",
          f"Tyst i {g(cfg.garage_lost_minutes)} minuter.", "Se om garaget har ström och wifi."),
        n("garage_floor_lost", "warning", "Garagets givare vid shunten svarar inte",
          f"Tyst i {g(cfg.garage_lost_minutes)} minuter.", "Se om modulen vid shunten har ström och wifi."),
        n("filter", "info", "Dags att titta på luftfiltret",
          f"Luftflödet är {g(cfg.filter_drop_percent)} % sämre än som bäst." if cfg.filter_drop_percent else "Avstängd.",
          "Byt frånluftsfiltret. Det ska inte tvättas."),
        n("add_mild", "info", "Elpatronen gick mycket fast det var milt",
          f"Minst {g(cfg.add_mild_kwh)} kWh på ett dygn som var varmare än {g(MILD_C)} °C i snitt.",
          "Titta på luftflödet och filtret.", "Se att driftläget är Auto.", "Sänk kurvan ett steg om det är varmt nog inne."),
        n("add_rule_no_effect", "info", "Elpatronen går trots regeln",
          "Elpatronen har värmt huset i 30 minuter fast regeln har stoppat den.",
          "Se att driftläget är Auto.", "Stäng av regeln under Styrning. Den gör ingen nytta om pumpen inte följer den."),
        n("cop_low", "info", "Låg COP igår", f"Under {g(COP_LOW, 1)} ett dygn som var varmare än −10 °C.",
          "Titta på luftflödet och filtret.", "Händer det flera dygn i rad: be installatören titta på pumpen."),
        n("many_starts", "info", "Kompressorn startade ofta igår", f"Minst {cfg.starts_per_day} starter på ett dygn.",
          "Öppna fler termostater.", "Sänk kurvan ett steg om det var milt."),
        n("many_defrosts", "info", "Många avfrostningar igår", f"Minst {cfg.defrosts_per_day} på ett dygn.",
          "Byt filtret om det är smutsigt.", "Se att frånluftsventilerna är öppna."),
        n("add_heat", "info", "Eltillsatsen går",
          "Varje gång elpatronen startar." if cfg.notify_add_heat
          else "Skickas inte till mobilen, eftersom det är normalt vid kyla. Den syns under Händelser.",
          "Inget. Se Elpatron om den går ofta."),
    ]


def build(cfg: Config, values: dict | None = None) -> dict:
    """Allt som fliken Förklaringar behöver."""
    add_start = START_COMPRESSOR_DM + (((values or {}).get("start_add_dm") or {}).get("value") or 400)
    fill = {"{add_start}": num(add_start), "{garage_warn}": num(cfg.garage_warn_c)}

    def text(s: str) -> str:
        for k, v in fill.items():
            s = s.replace(k, v)
        return s
    return {"entries": [{**e, "normal": text(e["normal"])} for e in ENTRIES], "notices": notices(cfg),
            "by_hand": BY_HAND}


def health(cfg: Config, v: dict, day: dict | None = None, garage_air: float | None = None,
           add_stopped: bool = False) -> dict[str, dict]:
    """Bedömer värdena just nu. ok = normalt, watch = håll koll, bad = gör något. Saknat värde bedöms inte."""
    def g(k):
        return (v.get(k) or {}).get("value")

    out: dict[str, dict] = {}

    def put(key, state, note=""):
        out[key] = {"state": state, "note": note}

    outdoor, comp_on = g("outdoor"), g("compressor_status") == 1 or (g("compressor_freq") or 0) > 0
    mild = outdoor is not None and outdoor > MILD_C
    heating = comp_on and g("priority") == 30

    dm = g("degree_minutes")
    if dm is not None:
        limit = -(START_COMPRESSOR_DM + (g("start_add_dm") or 400))
        if add_stopped and dm < limit:
            put("degree_minutes", "watch", "Underskott, men huset är varmt och elpatronen stoppad av din regel")
        elif dm < cfg.dm_deep:
            put("degree_minutes", "bad", "Stort underskott på värme")
        elif dm < limit:
            put("degree_minutes", "watch", "Elpatronen får hjälpa till")
        else:
            put("degree_minutes", "ok")

    supply, target, back = g("supply"), g("calc_supply"), g("return")
    if supply is not None:
        cold = outdoor is not None and outdoor < 5
        if cold and supply < cfg.supply_min_c:
            put("supply", "bad", "Kallare än den borde vara")
        elif heating and target is not None and supply < target - 5:
            put("supply", "watch", "Ligger efter det pumpen siktar på")
        else:
            put("supply", "ok")
    if heating and None not in (supply, back):
        diff = supply - back
        put("return", *(("ok",) if 3 <= diff <= 12 else ("watch", "Ovanligt liten skillnad mot framledningen" if diff < 3
                                                        else "Ovanligt stor skillnad mot framledningen")))
    if heating and g("flow") is not None:
        put("flow", *(("ok",) if g("flow") >= 7 else ("watch", "Ovanligt lågt flöde")))

    hw = g("hw_top")
    if hw is not None:
        put("hw_top", *(("bad", "Räcker knappt till en dusch") if hw < cfg.hot_water_min_c
                        else ("watch", "Snart slut på varmvatten") if hw < cfg.hot_water_min_c + 5 else ("ok",)))

    add = g("add_heat_power")
    if add is not None:
        if add > 0 and mild and g("priority") != 20:
            put("add_heat_power", "watch", "Går fast det är milt ute")
        else:
            put("add_heat_power", "ok", "Väntat när det är kallt" if add > 0 and not mild else "")

    air = g("airflow")
    if air is not None:
        put("airflow", *(("bad", "Under Nibes lägsta gräns") if air < cfg.airflow_min
                         else ("watch", "Lägre än riktvärdet för huset") if air < AIRFLOW_OK[0]
                         else ("watch", "Mer ventilation än huset behöver") if air > AIRFLOW_OK[1] else ("ok",)))
    ex = g("exhaust_air")
    if ex is not None:
        put("exhaust_air", *(("bad", "För kallt för pumpen") if ex < cfg.exhaust_min_c
                             else ("watch", "Svalare än normalt") if ex < 18 else ("ok",)))

    if garage_air is not None:
        put("garage_air", *(("bad", "Frysrisk") if garage_air < cfg.garage_critical_c
                            else ("watch", "Kallare än normalt") if garage_air < cfg.garage_warn_c else ("ok",)))
    if day:
        cop = day.get("cop")
        if cop is not None:
            put("cop", *(("ok",) if cop >= COP_OK else ("watch", "Lägre än vanligt")))
        put("starts", *(("ok",) if day["starts"] < cfg.starts_per_day else ("watch", "Startar ofta")))
        put("defrost", *(("ok",) if day["defrosts"] < cfg.defrosts_per_day else ("watch", "Fler än vanligt")))
    return out


# Nibes larmlista för äldre modeller. S735 kan använda andra nummer (221 visas till exempel vid avfrostning).
ALARMS = {
    1: "utegivaren", 2: "framledningsgivaren", 3: "returgivaren", 6: "varmvattengivaren (laddning)",
    7: "varmvattengivaren (topp)", 16: "givaren vid förångaren", 20: "frånluftsgivaren", 21: "avluftsgivaren",
    27: "lågtrycksgivaren", 50: "högt tryck i kylkretsen", 55: "för het gas från kompressorn",
    63: "lågt luftflöde", 64: "för kall frånluft", 83: "misslyckad avfrostning",
    100: "ingen kontakt med invertern", 155: "för het gas från kompressorn",
    162: "för varmt vatten ut från kondensorn", 163: "för varmt vatten in till kondensorn",
    181: "den extra varmvattenhöjningen nådde inte ända fram", 182: "säkringsvakten begränsar effekten",
    184: "dags för filtret", 200: "ingen kontakt med invertern", 221: "lågt tryck i kylkretsen",
}


def alarm_text(number: int) -> str:
    known = ALARMS.get(number)
    return f"larmnummer {number}" + (f" (på äldre Nibe: {known})" if known else "")
