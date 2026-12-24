"""A pump with made-up values on this computer only. Run with python -m tools.ctc.simulator."""
import argparse
import socketserver
import struct

from .ctc_bms import ALARM_LIST, COUNT, INFO_LIST, documented, registers

PRODUCT = "EcoZenith i350"
# Equipment that the simulated house does not have
ABSENT = ("pool", "solar", "wood", "boiler", "ehs", "diff_thermostat", "cooling", "ventilation",
          "exhaust_fan", "co2", "humidity", "filter_days", "night_cooling", "hs3", "hs4",
          "additional_heat", "e1", "current")
VALUES = {
    "hot_water_mode": 1, "hot_water_outlet": 50, "hot_water_manual_stop": 55, "vacation_days": 0,
    "hs1_program": 1, "hs1_room_setting": 21.5, "hs1_inclination": 45, "hs1_adjustment": 0,
    "hs1_heating_off": 18, "hs1_night_room": -2, "hs1_night_flow": -3, "hs1_max_flow": 55,
    "hs2_program": 1, "hs2_room_setting": 22, "hs2_inclination": 35, "hs2_adjustment": -2,
    "hs2_heating_off": 18, "hs2_night_room": -2, "hs2_night_flow": -3, "hs2_max_flow": 45,
    "hp1_allowed": 1, "hp1_max_speed": 100, "start_degree_minute": -60, "outdoor": -8.3,
    "hot_water_stop": 55, "hot_water_outlet_setpoint": 50, "hot_water": 49.6, "status": 4,
    "hs1_flow_setpoint": 41.2, "hs1_flow": 40.7, "hs2_flow_setpoint": 32.4, "hs2_flow": 32.1,
    "return": 34.9, "hp1_status": 3, "hp1_in": 35.1, "hp1_out": 41.6, "hp1_discharge_gas": 78.4,
    "hp1_suction_gas": 3.2, "hp1_high_pressure": 26.4, "hp1_low_pressure": 7.1,
    "hp1_brine_in": 1.8, "hp1_brine_out": -1.4, "hp1_charge_pump": 58, "hp1_brine_pump": 64,
    "hp1_outdoor": -8.3, "degree_minute": -42.5, "running_time": 70123, "heater_energy": 66210,
    "hp1_speed": 62, "hp1_running_time": 41877, "hp1_running_time_24h": 17, "hs1_room": 21.3,
    "hs2_room": 22.1, "hs1_status": 3, "hs2_status": 3, "tank_upper": 52.8, "tank_lower": 44.7,
    "hot_water_capacity": 87, "hp1_power": 2.3, "hp1_energy": 98431,
    "software_month_day": 211, "software_year": 2026,
}
# The pump's own minimum, maximum and step
OWN = {
    "hot_water_mode": (0, 2, 1), "hot_water_outlet": (38, 65, 1), "extra_hot_water": (0, 10, 0.5),
    "vacation_days": (0, 300, 1),
    **{f"hs{n}_{setting}": limits for n in range(1, 5) for setting, limits in {
        "program": (0, 3, 1), "room_setting": (10, 30, 0.5), "inclination": (25, 85, 1),
        "adjustment": (-20, 20, 1), "heating_off": (2, 30, 1), "night_room": (-40, 0, 1),
        "night_flow": (-40, 0, 1)}.items()},
}
ALARM = [(0, 155), (0, 158)], [(0, 2), (0, 3)]  # The example in CTC's document


class Simulator(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, product=PRODUCT, port=0):
        self.words = dict.fromkeys(documented(), 0)
        self.alarms, self.infos = [], []
        for key, register in registers().items():
            if product in register.products and not key.startswith(ABSENT):
                self.words[register.use[0]] |= 1 << register.use[1]
        self.set(VALUES)
        for key, (low, high, step) in OWN.items():
            register = registers()[key]
            for address, value in zip(register.limits, (high, low, step)):
                self.words[address] = round(value * register.divisor) & 0xFFFF
        super().__init__(("127.0.0.1", port), Handler)

    def set(self, values):
        for key, value in values.items():
            register = registers()[key]
            raw = round(value * register.divisor)
            for address in register.addresses:
                self.words[address] = raw & 0xFFFF
                raw >>= 16

    def reply(self, function, body):
        """Answer one request."""
        address, count = struct.unpack(">HH", body[:4])
        if function == 16 and body[4:5] == bytes([2 * count]) and len(body) == 5 + 2 * count:
            if not 61500 <= address <= address + count <= 62000:
                return bytes((function | 128, 2))
            words = struct.unpack(f">{count}H", body[5:])
            self.words.update(enumerate(words, address))
            return bytes([function]) + body[:4]
        if function != 3:
            return bytes((function | 128, 1))
        if not 1 <= count <= 100:
            return bytes((function | 128, 3))
        if address == COUNT in self.words:  # Like the real display, this fills the lists
            self.words[COUNT] = len(self.infos) << 8 | len(self.alarms)
            for place, found in ((ALARM_LIST, self.alarms), (INFO_LIST, self.infos)):
                pairs = [word for pair in found for word in pair] + [0] * len(place)
                self.words.update(zip(place, pairs))
        try:
            words = [self.words[number] for number in range(address, address + count)]
        except KeyError:
            return bytes((function | 128, 2))
        return struct.pack(f">BB{count}H", function, 2 * count, *words)


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            while header := self.rfile.read(7):
                transaction, _, length, unit = struct.unpack(">HHHB", header)
                function, *body = self.rfile.read(length - 1)
                answer = self.server.reply(function, bytes(body))
                self.wfile.write(struct.pack(">HHHB", transaction, 0, len(answer) + 1, unit)
                                 + answer)
        except OSError:
            pass  # The client closed the connection


def main():
    cli = argparse.ArgumentParser(prog="python -m tools.ctc.simulator", description=__doc__)
    cli.add_argument("--port", type=int, default=15021)
    cli.add_argument("--product", default=PRODUCT, metavar="NAME",
                     choices=sorted({name for register in registers().values()
                                     for name in register.products}))
    cli.add_argument("--alarm", action="store_true", help="show two alarms and two texts")
    args = cli.parse_args()
    with Simulator(args.product, args.port) as pump:
        if args.alarm:
            pump.alarms, pump.infos = ALARM
        port = pump.server_address[1]
        print(f"Simulated pump at 127.0.0.1 port {port}. Stop with Ctrl+C.", flush=True)
        try:
            pump.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
