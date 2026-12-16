"""F1345 Service Pro telemetry. Values on the wire are already scaled."""
FIELDS = {
    40004: ("Outdoor temperature BT1", "°C"),
    40067: ("Outdoor temperature average", "°C"),
    40071: ("Supply BT25", "°C"),
    40152: ("Return BT71", "°C"),
    43009: ("Calculated supply S1", "°C"),
    40013: ("Hot water top BT7", "°C"),
    40014: ("Hot water charging BT6", "°C"),
    40940: ("Degree minutes", "DM"),
    43086: ("Priority", None),
    45001: ("Alarm code", None),
    47007: ("Heating curve S1", None),
    47011: ("Curve offset S1", None),
}
for label, unit, ep14, ep15 in (
    ("State", None, 43427, 43426),
    ("Starts", None, 43416, 43414),
    ("Operating hours", "h", 43420, 43418),
    ("Hot gas BT14", "°C", 40018, 40087),
    ("Condenser out BT12", "°C", 40017, 40086),
    ("Return BT3", "°C", 40012, 40011),
    ("Brine in BT10", "°C", 40015, 40100),
    ("Brine out BT11", "°C", 40016, 40085),
    ("Charge pump speed", "%", 43437, 43436),
    ("Brine pump speed", "%", 43439, 43438),
):
    FIELDS[ep14] = (f"EP14 {label}", unit)
    FIELDS[ep15] = (f"EP15 {label}", unit)
