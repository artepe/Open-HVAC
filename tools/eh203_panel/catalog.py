"""EH-203 emergency display. Units/offsets come from fields.csv, never from the browser.

See EH-203 Finnish manual pp. 6, 22–29, 31 and MODBUS-200 pp. 8–15 for
labels and bounds. These are deliberately conservative editing limits.
Native byte positions and allowed blocks are independent of Modbus addresses.
"""
from __future__ import annotations

# short LCD name, Finnish name, group, min, max, step
SPEC = {}


def add(key, short, name, group, low, high, step=1):
    SPEC[key] = (short, name, group, low, high, step)


HEAT = {
    "room_setpoint": ("Huone", "Huonelämpötilan tavoite", "Asetusarvot", 5, 35, .5),
    "night_reduction": ("Pudotus", "Yöpudotuksen määrä", "Asetusarvot", 0, 20),
    "supply_min": ("Minimiraja", "Menoveden alaraja", "Asetusarvot", 5, 60),
    "supply_max": ("Maksimiraja", "Menoveden yläraja", "Asetusarvot", 20, 95),
    "parallel_shift": ("Sivusiirto", "Käyrän suuntaissiirto", "Asetusarvot", -15, 15),
    "autumn_drying": ("Kuivaus", "Syyskuivauksen korotus", "Asetusarvot", 0, 15),
    "mv_min_0": ("MV min 0", "Jäätymissuoja ulkolämpötilassa 0 °C", "Suojarajat", 5, 20),
    "mv_min_minus20": ("MV min -20", "Jäätymissuoja ulkolämpötilassa −20 °C", "Suojarajat", 10, 50),
    "motor_type": ("Moottori", "Venttiilimoottorin tyyppi", "Moottori", 0, 3),
    "actuator_time": ("Ajoaika", "Moottorin ajoaika", "Moottori", 5, 300),
    "summer_valve_close": ("Kesäsulku", "Venttiili kesäpysäytyksessä", "Moottori", 0, 1),
    "curve_type": ("Pisteitä", "Käyrätyyppi molemmille piireille", "Säätökäyrä", 0, 1),
}
TUNING = {
    "p_band": ("P-alue", "P-alue", "Viritys", 10, 300),
    "i_time": ("I-aika", "I-aika", "Viritys", 5, 300),
    "d_time": ("D-aika", "D-aika", "Viritys", 0, 10, .1),
    "deviation_alarm": ("Poikk.häl", "Menoveden poikkeamahälytys", "Suojarajat", 1, 75),
}
for circuit in ("l1", "l2"):
    for suffix, spec in HEAT.items():
        add(f"{circuit}_{suffix}", *spec)
    add(f"{circuit}_outdoor_delay", "Ulko.hid", "Ulkolämpötilan hidastus", "Asetusarvot",
        0, 20 if circuit == "l1" else 10)
    for i in range(1, 6):
        add(f"{circuit}_curve_y{i}", f"Menovesi {i}", f"Piste {i} · menovesi", "Säätökäyrä", 10, 95)
    for i in range(2, 5):
        add(f"{circuit}_curve_x{i}", f"Ulko {i}", f"Piste {i} · ulkolämpötila", "Säätökäyrä", -19, 19)
for circuit in ("l1", "l2", "dhw"):
    for suffix, spec in TUNING.items():
        add(f"{circuit}_{suffix}", *spec)
add("l1_room_gain", "Huonekomp", "Huonekompensoinnin kerroin", "Asetusarvot", 0, 7, .1)
add("l1_return_min_0", "Pal.min 0", "Paluuveden alaraja ulkona 0 °C", "Suojarajat", 5, 20)
add("l1_return_min_minus20", "Pal.min -20", "Paluuveden alaraja ulkona −20 °C", "Suojarajat", 10, 50)
add("l1_return_max", "Pal.max", "Paluuveden yläraja", "Suojarajat", 25, 95)
add("dhw_setpoint", "Käyttövesi", "Käyttöveden tavoite", "Asetusarvot", 20, 75, .5)
add("dhw_boost", "Korotus", "Käyttöveden korotuksen määrä", "Asetusarvot", 0, 25)
add("dhw_high_alarm", "Ylilämpö", "Ylilämpöhälytys", "Suojarajat", 65, 120)
add("dhw_alarm_delay", "Häl.viive", "Ylilämpöhälytyksen viive", "Suojarajat", 0, 700, 10)
add("dhw_feedforward", "Ennakointi", "Ennakointi", "Viritys", 50, 250)
add("dhw_fast_drive", "Pika-ajo", "Pika-ajo", "Viritys", 0, 100)
add("room_delay", "Huone.hid", "Huonelämpötilan hidastus", "Kompensointi", 0, 2, .5)
add("signal_min", "Alaraja", "Kompensointisignaalin alaraja", "Kompensointi", 0, 100)
add("signal_max", "Yläraja", "Kompensointisignaalin yläraja", "Kompensointi", 0, 100)
add("r1_config", "R1 tapa", "Releen 1 käyttötapa", "Releet", 0, 8)
add("r2_config", "R2 tapa", "Releen 2 käyttötapa", "Releet", 0, 8)
add("r1_burner_threshold", "Poltin", "R1 · polttimen käynnistysraja", "Releet", 5, 95)
add("r1_burner_hysteresis", "R1 ero", "R1 · polttimen eroalue", "Releet", 1, 10)
add("r2_heater_threshold", "Vastus", "R2 · sähkövastuksen käynnistysraja", "Releet", 5, 95)
add("r2_heater_hysteresis", "R2 ero", "R2 · sähkövastuksen eroalue", "Releet", 1, 10)
add("r1_outdoor_threshold", "R1 ulko", "R1 · ulkolämpötilaraja", "Releet", -30, 20)
add("r1_temperature_threshold", "R1 lämpö", "R1 · lämpötilaraja", "Releet", 0, 100)
add("pump_summer_threshold", "Kesäraja", "Pumppujen kesäpysäytysraja", "Pumput", 5, 50)
add("r2_pump_type", "P2 tyyppi", "Toisen pumpun tyyppi", "Pumput", 0, 2)
add("pump_indication", "Indikointi", "Pumpun indikointi", "Pumput", 0, 1)
add("energy_pulse_factor", "Energia", "Kaukolämpöenergia / pulssi", "Mittarit", 0, 25, .1)
add("district_water_pulse", "KL-vesi", "Kaukolämpövesi / pulssi", "Mittarit", 0, 100)
add("consumption_water_pulse", "Käyttövesi", "Käyttövesi / pulssi", "Mittarit", 0, 100)
add("power_limit", "Tehoraja", "Kaukolämmön huipputehoraja", "Mittarit", 0, 999)
add("pressure_range", "Alue", "Painemittauksen alue", "Paine", 0, 16, .1)
add("pressure_upper_alarm", "Yläraja", "Paineen ylärajahälytys", "Paine", 0, 10, .1)
add("pressure_filling_alarm", "Täyttöraja", "Paineen täyttöhälytys", "Paine", 0, 10, .1)
add("pressure_lower_alarm", "Alaraja", "Paineen alarajahälytys", "Paine", 0, 10, .1)
add("consumption_alarm_interval", "Kulutus", "Kulutushälytyksen tarkkailujakso", "Hälytysviiveet", 0, 99)
add("deviation_alarm_delay", "Poikkeama", "Menoveden poikkeamahälytyksen viive", "Hälytysviiveet", 0, 90, 10)

# Only native control layouts observed on 2.16. Preserve the adjacent nibble of ID 42.
CONTROLS = {
    "l1_mode": (42, 1, "low"), "l2_mode": (42, 1, "high"), "dhw_mode": (42, 0, "low"),
    "r1_override": (58, 2, "u8"), "r2_override": (59, 2, "u8"),
}
MODES = {0: "Automaatti", 1: "Jatkuva päivä", 2: "Jatkuva yö", 3: "Alasajo",
         4: "Käsiajo, mekaaninen", 5: "Käsiajo, sähköinen"}
RELAY = {0: "Automaatti", 16: "Pakko-ohjaus päälle", 32: "Pakko-ohjaus pois"}
OPTIONS = {
    "l1_mode": MODES, "l2_mode": MODES,
    "dhw_mode": {0: MODES[0], 4: MODES[4], 5: MODES[5], 6: "Ei korotuksia", 7: "Jatkuva korotus"},
    "r1_override": RELAY, "r2_override": RELAY,
    "r1_config": {0: "Ei käytössä", 1: "Aikaohjaus", 4: "3-pisteohjaus", 5: "Pumppu",
                  6: "Aika ja ulkolämpötila", 7: "Lämpötila", 8: "Poltin"},
    "r2_config": {0: "Ei käytössä", 1: "Aikaohjaus", 3: "Rinnakkaispumppu",
                  4: "3-pisteohjaus", 8: "Sähkövastus"},
    "r2_pump_type": {0: "Varapumppu", 1: "LKV-pumppu", 2: "Vuorottelupumppu"},
    "pump_indication": {0: "Ylivirtasuoja", 1: "Käyntitila"},
}
for circuit in ("l1", "l2"):
    OPTIONS[circuit + "_motor_type"] = {0: "3-tila 24 V", 1: "0–10 V", 2: "2–10 V", 3: "3-tila 230 V"}
    OPTIONS[circuit + "_summer_valve_close"] = {0: "Säätö sallittu", 1: "Suljettu"}
    OPTIONS[circuit + "_curve_type"] = {0: "5 pistettä", 1: "3 pistettä"}
for key in CONTROLS:
    relay = key.endswith("_override")
    label = key[:2].upper() + " pakko-ohjaus" if relay else "Ohjaustapa"
    add(key, label, label, "Ohjaukset", 0, max(OPTIONS[key]))


def supported(key, version):
    """Retain the original setpoint support on other 2.x versions."""
    return version == 216 or (version >= 200 and (
        key.endswith(("_setpoint", "_supply_min", "_supply_max", "_night_reduction", "_parallel_shift"))
        or "_curve_y" in key))
