"""Printed register numbers from Daikin D-EIGOC00201-25_01EN, section 5 and Annex A."""

# Each tuple is one contiguous read. Keep all three alarm blocks close in time.
BLOCKS = (
    (296, 4), (396, 4), (496, 4),
    (11, 7), (24, 1), (62, 1), (101, 1),
    (300, 1), (321, 1), (325, 2), (400, 1), (421, 1), (425, 2),
)
PUMP_BLOCKS = ((153, 1), (157, 1))

# Bits not marked for R454C stay visible by register and bit, without a guessed label.
UNIT = {
    299: {7: "Demand limit", 10: "Water inlet sensor", 11: "Water flow loss",
          12: "Freeze protection"},
    298: {1: "External alarm", 15: "Water outlet reset"},
    297: {0: "Outdoor sensor", 1: "Expansion option"},
    296: {0: "ACS link", 1: "Pump link", 2: "Hot water", 3: "Invalid clock",
          9: "Tank sensor", 10: "Water overtemperature", 11: "Disinfection cycle",
          12: "pCOe link"},
}
CIRCUIT = {
    399: {0: "Condenser pressure sensor", 1: "Discharge sensor",
          4: "Economizer pressure sensor", 5: "Economizer temperature sensor",
          6: "Evaporator pressure sensor", 10: "Fan fault",
          13: "High condensing pressure", 14: "High discharge temperature"},
    398: {0: "Motor overtemperature", 2: "Drive overcurrent", 6: "Low discharge superheat",
          7: "Low evaporating pressure", 8: "Low pressure ratio",
          10: "High pressure switch", 11: "No pressure at start",
          12: "No pressure change at start", 15: "Pumpdown failed"},
    397: {5: "Suction sensor", 7: "Compressor drive link", 8: "Compressor drive fault"},
    396: {2: "Fan drive link"},
}
ALARMS = {address + shift: (group, bits)
          for group, shift, table in (("Unit", 0, UNIT), ("C1", 0, CIRCUIT), ("C2", 100, CIRCUIT))
          for address, bits in table.items()}


def active_alarms(words):
    """Include unknown bits and distinguish the same alarm on two circuits."""
    return {f"{group} {names.get(bit, 'Unknown')} [{address}.{bit}]"
            for address, (group, names) in ALARMS.items()
            for bit in range(16) if words[address] & (1 << bit)}


def signed(word):
    return word - 65536 if word & 0x8000 else word


def readings(words):
    """Convert metric readings. The pump request does not prove that water is flowing."""
    values = {
        "mode": words[11], "target_C": signed(words[12]) / 10,
        "capacity_pct": signed(words[13]) / 10, "capacity_limit_pct": signed(words[14]) / 10,
        "status": words[15], "inlet_C": signed(words[16]) / 10,
        "outlet_C": signed(words[17]) / 10, "outdoor_C": signed(words[24]) / 10,
        "defrost": words[62], "pump_request": words[101],
    }
    if 153 in words:
        values.update(pump_pct=signed(words[153]), unit_dp_kPa=signed(words[157]))
    for number, offset in ((1, 0), (2, 100)):
        values[f"c{number}_state"] = words[300 + offset]
        values[f"c{number}_compressor"] = words[321 + offset]
        values[f"c{number}_capacity_pct"] = signed(words[325 + offset]) / 10
        values[f"c{number}_rla_pct"] = signed(words[326 + offset]) / 10
    return values


def scan(read, base=1, pump=False):
    """Check the controller family before logging. Never fill gaps with zeroes."""
    if base not in (0, 1):
        raise ValueError("Address base must be 0 or 1")
    if read(201 - base, 1) != [7]:
        raise ValueError("Expected POL468 (201 = 7). Check model, unit ID and address base.")
    words = {}
    for start, count in BLOCKS + (PUMP_BLOCKS if pump else ()):
        block = read(start - base, count)
        if len(block) != count or any(type(w) is not int or not 0 <= w <= 65535 for w in block):
            raise ValueError(f"Invalid block starting at register {start}")
        words.update(enumerate(block, start))
    return words
