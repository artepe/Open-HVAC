"""Register maps of the Genesis platform and the points that the recorder follows.

registers.json lists every address of the Mega in Thermia's Modbus manuals for Genesis 10, 12, 14
and 17.1.
Addresses are zero-based: FC04 address 5 is register 30006 in the manuals.
"""
import json
import re
from pathlib import Path
from typing import NamedTuple

MAPS = json.loads(Path(__file__).with_name("registers.json").read_text(encoding="utf-8"))
VERSIONS = tuple(MAPS["versions"])


class Point(NamedTuple):
    fc: int
    address: int
    name: str
    kind: str = "u16"  # u16, s16, u32 (high word first), u32le (low word first), bit or alarm
    divisor: int = 1
    unit: str = ""

    def decode(self, words):
        number = words[0]
        if self.kind == "u32":
            number = words[0] << 16 | words[1]
        elif self.kind == "u32le":
            number = words[1] << 16 | words[0]
        elif self.kind == "s16" and number >= 0x8000:
            number -= 0x10000
        return number / self.divisor


# What the pump is doing: values of the "demand" point, from footnote 1 of the Genesis 12 manual
DEMANDS = {1: "manual operation", 2: "defrost", 3: "hot water", 4: "heating", 5: "active cooling",
           6: "pool", 7: "anti-legionella", 8: "passive cooling", 98: "standby", 99: "no demand",
           100: "off"}

POINTS = [
    Point(4, 1, "demand"),
    Point(4, 5, "compressor_rpm", unit="rpm"),
    Point(4, 7, "discharge_temperature", "s16", 100, "°C"),
    Point(4, 8, "condenser_in", "s16", 100, "°C"),
    Point(4, 9, "condenser_out", "s16", 100, "°C"),
    Point(4, 10, "brine_in", "s16", 100, "°C"),
    Point(4, 11, "brine_out", "s16", 100, "°C"),
    Point(4, 12, "supply_temperature", "s16", 100, "°C"),
    Point(4, 13, "outdoor_temperature", "s16", 100, "°C"),
    Point(4, 15, "hot_water_top", "s16", 100, "°C"),
    Point(4, 16, "hot_water_lower", "s16", 100, "°C"),
    Point(4, 17, "hot_water_weighted", "s16", 100, "°C"),
    Point(4, 18, "supply_target", "s16", 100, "°C"),
    Point(4, 39, "condenser_pump", "u16", 100, "%"),
    Point(4, 44, "brine_pump", "u16", 100, "%"),
    Point(4, 48, "compressor_hours", "u32", 1, "h"),
    Point(4, 50, "hot_water_hours", "u32", 1, "h"),
    Point(4, 52, "external_heater_hours", "u32", 1, "h"),
    Point(4, 54, "compressor_percent", "u16", 100, "%"),
    Point(4, 57, "software_major"),
    Point(4, 58, "software_minor"),
    Point(4, 59, "software_micro"),
    Point(4, 60, "start_block_timer", unit="s"),
    Point(4, 61, "current_gear", "u16", 100),
    Point(4, 69, "meter_l1_current", "u16", 100, "A"),
    Point(4, 70, "meter_l2_current", "u16", 100, "A"),
    Point(4, 71, "meter_l3_current", "u16", 100, "A"),
    Point(4, 72, "meter_l1_voltage", "u16", 100, "V"),
    Point(4, 73, "meter_l2_voltage", "u16", 100, "V"),
    Point(4, 74, "meter_l3_voltage", "u16", 100, "V"),
    Point(4, 78, "meter_l1_power", "s16", 1, "W"),
    Point(4, 79, "meter_l2_power", "s16", 1, "W"),
    Point(4, 80, "meter_l3_power", "s16", 1, "W"),
    Point(4, 83, "meter_energy", "u32le", 10, "kWh"),
    Point(4, 122, "high_side_bubble_point", "s16", 100, "°C"),
    Point(4, 123, "high_side_dew_point", "s16", 100, "°C"),
    Point(4, 124, "low_side_dew_point", "s16", 100, "°C"),
    Point(4, 125, "superheat", "s16", 100, "K"),
    Point(4, 126, "subcooling", "s16", 100, "K"),
    Point(4, 127, "low_pressure", "s16", 100, "bar(g)"),
    Point(4, 128, "high_pressure", "s16", 100, "bar(g)"),
    Point(4, 129, "liquid_line_temperature", "s16", 100, "°C"),
    Point(4, 130, "suction_temperature", "s16", 100, "°C"),
    Point(4, 131, "heating_integral", "s16"),
    Point(4, 132, "gear_p", "s16", 100),
    Point(4, 133, "gear_i", "s16", 100),
    Point(4, 134, "gear_d", "s16", 100),
    Point(4, 139, "hot_water_desired_gear"),
    Point(4, 140, "heating_desired_gear"),
    Point(4, 143, "available_secondaries"),
    Point(4, 145, "distributed_gears"),
    Point(4, 152, "hot_gas_end_tank_disconnected"),
    Point(4, 311, "control_major"),
    Point(4, 312, "control_minor"),
    Point(4, 313, "control_micro"),
    Point(4, 315, "expansion_valve", "u16", 100, "%"),
    Point(4, 319, "inverter_temperature", "s16", 1, "°C"),
    Point(2, 9, "high_pressure_alarm", "alarm"),
    Point(2, 10, "low_pressure_alarm", "alarm"),
    Point(2, 11, "high_discharge_alarm", "alarm"),
    Point(2, 12, "pressure_limit_indication", "bit"),
    Point(2, 22, "phase_alarm", "alarm"),
    Point(2, 23, "inverter_alarm", "alarm"),
    Point(2, 25, "low_compressor_speed_alarm", "alarm"),
    Point(2, 26, "low_superheat_alarm", "alarm"),
    Point(2, 27, "pressure_ratio_alarm", "alarm"),
    Point(2, 28, "compressor_envelope_alarm", "alarm"),
    Point(2, 66, "sum_alarm", "alarm"),
    Point(2, 75, "inverter_communication_alarm", "alarm"),
    Point(2, 86, "oil_boost", "bit"),
    Point(2, 199, "compressor_command", "bit"),
    Point(2, 206, "external_heater_command", "bit"),
    Point(2, 213, "hot_gas_pump_command", "bit"),
    Point(2, 218, "brine_pump_command", "bit"),
    Point(2, 221, "external_heater_active", "bit"),
    Point(2, 224, "heat_pump_stopping", "bit"),
    Point(2, 225, "start_permitted", "bit"),
    Point(2, 246, "compressor_cannot_speed_up", "bit"),
    Point(1, 14, "hot_gas_pump_enabled", "bit"),
    Point(3, 71, "hot_gas_start_temperature", "s16", 100, "°C"),
    Point(3, 72, "hot_gas_lower_stop_temperature", "s16", 100, "°C"),
    Point(3, 73, "hot_gas_upper_stop_temperature", "s16", 100, "°C"),
]

# Alarm inputs that the manuals describe with a sentence
LONG_NAMES = {83: "no_contact_with_primary_unit_alarm", 84: "another_primary_unit_alarm",
              85: "missing_secondary_unit_alarm"}

# Read on every round. The other points take turns.
FAST = {"sum_alarm", "phase_alarm", "inverter_alarm", "inverter_communication_alarm",
        "compressor_rpm", "compressor_command", "inverter_temperature"}


def inventory(version):
    """Every address in one map, as dictionaries with the columns of registers.json."""
    for row in MAPS["versions"][version]:
        row = dict(zip(MAPS["columns"], row))
        row["name"] = row["name"] or f"FC{row['fc']:02d}/{row['address']}"
        yield row


def alarm_inputs(version):
    """Every alarm input in the map. The classes A-E tell the severity of an alarm, not its cause."""
    known = {(p.fc, p.address): p for p in POINTS}
    points = []
    for row in inventory(version):
        address, text = row["address"], row["name"].lower()
        if row["fc"] != 2 or "alarm" not in text:
            continue
        if address < 5:
            point = Point(2, address, "alarm_class_" + "abcde"[address], "bit")
        else:
            words = re.findall(r"[a-z0-9]+", re.sub(r"\(em\d?\)", "", text))
            name = LONG_NAMES.get(address) or "_".join(words)
            point = known.get((2, address)) or Point(2, address, name, "alarm")
        points.append(point)
    return points


def recorded(version):
    """The points above that this map has, and the rest of its alarm inputs."""
    documented = {(row["fc"], row["address"]) for row in inventory(version)}
    points = [p for p in POINTS if (p.fc, p.address) in documented]
    return points + [p for p in alarm_inputs(version) if p not in points]
