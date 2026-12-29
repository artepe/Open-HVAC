"""A simulated heat distribution centre for a compiled design: two heating circuits and hot water on district heat.

The plant takes the valve signals and pump commands of the application and gives back its sensors. It is an energy
balance with round numbers and not a model of any real building. It shows whether the control loops and the
alarms do their work. It says nothing about the right settings for a real site.
"""

import argparse
import json
import math
from dataclasses import dataclass
from datetime import datetime

from ouflex_app import Trial, compile_design, load
from ouflex_blocks import SENSOR_FAULT

CIRCUITS = "L1", "L2", "LV"
COMMANDS = {f"{circuit}{name}" for circuit in CIRCUITS for name in ("Valve", "Pump")}  # what the plant reads
SENSORS = {f"{circuit}{name}" for circuit in CIRCUITS for name in ("Supply", "PumpRuns")} | \
    {"Outdoor", "PrimarySupply", "PrimaryReturn", "LVCirculation", "L1Room", "L1Return", "L2Return", "L1Pressure", "L2Pressure"}
CP = 4.19  # kJ/(kg K), water
AROUND = 20.0  # °C in the plant room


def flow_share(position):
    """The share of the full flow through an equal percentage valve, closed at zero."""
    return (20 ** (position / 100 - 1) - 1 / 20) / (1 - 1 / 20)


def exchanged(primary, hot, secondary, cold, conductance):
    """Heat flow in kW through a counterflow exchanger. The flows are kg/s, the inlet temperatures °C."""
    one, two = primary * CP, secondary * CP
    if one <= 0 or two <= 0:
        return 0.0
    small, ratio = min(one, two), min(one, two) / max(one, two)
    units = conductance / small
    if ratio > 0.999:
        share = units / (1 + units)
    else:
        decay = math.exp(-units * (1 - ratio))
        share = (1 - decay) / (1 - ratio * decay)
    return share * small * (hot - cold)


def fits(design):
    """Whether a design has the points that the plant needs."""
    return all(design.section.get(name) == "sensors" for name in SENSORS) and all(name in design.real for name in COMMANDS)


@dataclass
class Exchanger:
    """A heat exchanger with its valve, actuator, pump and supply sensor."""
    primary: float  # kg/s through an open valve
    conductance: float  # kW/K
    flow: float  # kg/s that the pump moves
    drive: float  # seconds from closed to open
    water: float = 10.0  # kg in the exchanger
    supply: float = AROUND
    sensor: float = AROUND
    position: float = 0.0
    back: float = AROUND  # district heat return
    heat: float = 0.0
    pump_broken: bool = False
    runs: bool = False

    def step(self, signal, command, hot, cold, seconds, extra=0.0):
        """Move the valve, exchange heat and return the secondary flow. `extra` is a flow that needs no pump."""
        self.runs = bool(command) and not self.pump_broken
        limit = 100 * seconds / self.drive
        self.position += min(max(signal - self.position, -limit), limit)
        flow = max((self.flow if self.runs else 0.0) + extra, 0.005)  # a little moves by itself
        primary = self.primary * flow_share(self.position)
        self.heat = exchanged(primary, hot, flow, cold, self.conductance)
        self.back = hot - self.heat / (primary * CP) if primary > 1e-6 else self.back + (AROUND - self.back) * seconds / 3600
        loss = 0.002 * (self.supply - AROUND)
        self.supply += (self.heat - flow * CP * (self.supply - cold) - loss) * seconds / (self.water * CP)
        self.sensor += (self.supply - self.sensor) * seconds / 5
        return flow


@dataclass
class Building:
    """Radiators or a floor in two parts, and the rooms that they heat."""
    loss: float  # kW/K to the outside
    emission: float
    exponent: float
    mass: float  # kg of water that would hold the same heat, in each part
    first: float = AROUND
    second: float = AROUND
    room: float = 21.0

    def step(self, supply, flow, outdoor, seconds):
        given = 0.0
        for name, inlet in (("first", supply), ("second", self.first)):
            now = getattr(self, name)
            out = self.emission / 2 * max(now - self.room, 0) ** self.exponent
            given += out
            setattr(self, name, now + (flow * CP * (inlet - now) - out) * seconds / (self.mass * CP))
        gains = 4 * self.loss  # people, sun and electricity carry the building for four degrees
        self.room += (given + gains - self.loss * (self.room - outdoor)) * seconds / (60 * 3600 * self.loss)


class Plant:
    """The process around an application whose points have the names of the three-circuit design."""

    def __init__(self, trial, outdoor=-10.0, *, warm=True):
        self.trial, self.outdoor, self.tap, self.circulation = trial, outdoor, 0.0, AROUND
        self.primary, self.pressure, self.faults = None, dict(L1=1.5, L2=1.5), {}  # sensor name: value to report, or None
        self.exchangers = dict(L1=Exchanger(0.45, 5.7, 1.2, 60), L2=Exchanger(0.25, 2.5, 1.6, 60), LV=Exchanger(0.8, 11, 0.12, 20, water=6))
        self.buildings = dict(L1=Building(2.13, 1.59, 1.3, 750), L2=Building(0.85, 3.0, 1.1, 8500))
        if warm:  # as after a day of heating, so that a test does not have to wait for the building
            for circuit, high, low in (("L1", 60, 40), ("L2", 36, 30)):
                share = min(max((17 - outdoor) / 43, 0), 1)
                building, exchanger = self.buildings[circuit], self.exchangers[circuit]
                building.second = 21 + (low - 21) * share
                building.first = (high + low) / 2 * share + 21 * (1 - share)
                exchanger.supply = exchanger.sensor = 21 + (high - 21) * share
            self.exchangers["LV"].supply = self.exchangers["LV"].sensor = self.circulation = 55.0
        self.report()

    @property
    def hot(self):
        """District heat: 115 °C at −26 °C outside and 75 °C in mild weather."""
        return self.primary if self.primary is not None else min(max(75 + (8 - self.outdoor) * 40 / 34, 75), 115)

    def step(self, seconds=1.0):
        read, hot = self.trial.read, self.hot
        for circuit, building in self.buildings.items():
            exchanger = self.exchangers[circuit]
            flow = exchanger.step(read(f"{circuit}Valve"), read(f"{circuit}Pump"), hot, building.second, seconds)
            building.step(exchanger.supply, flow, self.outdoor, seconds)
        water = self.exchangers["LV"]
        circulating = water.flow if water.runs else 0.0
        cold = (self.tap * 8 + circulating * self.circulation) / (self.tap + circulating) if self.tap + circulating else AROUND
        water.step(read("LVValve"), read("LVPump"), hot, cold, seconds, extra=self.tap)
        goal, pace = (water.supply - 4, 120) if water.runs else (AROUND, 7200)  # the pipes lose four degrees
        self.circulation += (goal - self.circulation) * seconds / pace
        self.report()

    def report(self):
        """Give the sensors to the application. A fault replaces the measured value."""
        primary = [e.primary * flow_share(e.position) for e in self.exchangers.values()]
        back = sum(p * e.back for p, e in zip(primary, self.exchangers.values())) / sum(primary) if sum(primary) > 1e-6 else AROUND
        values = dict(Outdoor=self.outdoor, PrimarySupply=self.hot, PrimaryReturn=back, LVCirculation=self.circulation,
                      L1Room=self.buildings["L1"].room, L1Pressure=self.pressure["L1"], L2Pressure=self.pressure["L2"])
        for circuit, exchanger in self.exchangers.items():
            values |= {f"{circuit}Supply": exchanger.sensor, f"{circuit}PumpRuns": exchanger.runs}
        values |= {f"{circuit}Return": building.second for circuit, building in self.buildings.items()}
        for name, value in values.items():
            broken = name in self.faults
            if broken and self.faults[name] is not None:
                value = self.faults[name]
            self.trial.write(name, value if isinstance(value, bool) else round(value, 2),
                             status=SENSOR_FAULT if broken and self.faults[name] is None else 0)

    def run(self, seconds, watch=None):
        """Run the application and the plant together. `watch` is called after every second."""
        for _ in range(round(seconds)):
            self.trial.run(1)
            self.step()
            if watch:
                watch(self)
        return self


def main():
    parser = argparse.ArgumentParser(description="Run a three-circuit design against the simulated heat distribution centre.")
    parser.add_argument("design")
    parser.add_argument("--start", type=datetime.fromisoformat, default=datetime(2026, 1, 14, 12, 0))
    parser.add_argument("--outdoor", type=float, default=-10)
    parser.add_argument("--tap", type=float, default=0.0, help="hot water use, kg/s")
    parser.add_argument("--minutes", type=int, default=30)
    parser.add_argument("--show", nargs="*", default="L1Setpoint L1Supply L1Valve L2Setpoint L2Supply L2Valve LVSupply LVValve".split())
    args = parser.parse_args()
    try:
        plant = Plant(Trial(compile_design(load(args.design)), args.start), args.outdoor)
        plant.tap = args.tap
        for minute in range(1, args.minutes + 1):
            plant.run(60)
            print(json.dumps(dict(minute=minute, **{name: round(plant.trial.read(name), 2) for name in args.show}, alarms=plant.trial.active())))
    except (OSError, ValueError, LookupError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
