"""Descriptive health counters for sampled EH-201/V evidence."""
from collections import deque
from statistics import mean, pstdev


class HealthWindow:
    def __init__(self, size=360):
        self.samples = deque(maxlen=size)

    def add(self, snapshot):
        points = snapshot["points"]
        self.samples.append((points["dhw_supply"]["value"], points["dhw_valve_position"]["value"]))

    def gap(self):
        if self.samples and self.samples[-1] != (None, None):
            self.samples.append((None, None))

    def report(self):
        temperatures = [temperature for temperature, _ in self.samples if temperature is not None]
        result = {}
        if len(temperatures) >= 3:
            result["dhw_temperature"] = {
                "samples": len(temperatures), "min_c": min(temperatures),
                "max_c": max(temperatures), "mean_c": round(mean(temperatures), 2),
                "stddev_c": round(pstdev(temperatures), 2),
            }
        previous = direction = None
        changes = reversals = pairs = 0
        for _, position in self.samples:
            if position is None:
                previous = direction = None
                continue
            if previous is not None:
                pairs += 1
                delta = position - previous
                if delta:
                    changed_to = 1 if delta > 0 else -1
                    changes += 1
                    reversals += int(direction is not None and direction != changed_to)
                    direction = changed_to
            previous = position
        if pairs:
            result["reported_valve_position"] = {
                "sample_pairs": pairs, "changes": changes, "direction_reversals": reversals,
            }
        return result
