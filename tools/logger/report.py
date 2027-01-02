"""Generate a self-contained, read-only snapshot of a logger history."""

import json
from pathlib import Path
from statistics import mean

from . import Sample


def render(samples: list[Sample]) -> str:
    """Render one source, in chronological order, without bridging failed reads."""
    # A point can disappear, or even change units during a recording. Index the
    # actual observations, rather than padding every new series to the full length.
    series = {}
    for index, sample in enumerate(samples):
        if sample.error:
            continue
        for name, point in sample.points.items():
            key = (name, point.unit)
            if key not in series:
                series[key] = {"name": name, "unit": point.unit, "values": {}, "quality": {}}
            item = series[key]
            if point.quality and point.quality != "ok":
                item["quality"][index] = point.quality
            value = point.value
            if value is not None:
                item["values"][index] = int(value) if isinstance(value, bool) else value

    for item in series.values():
        values = item["values"].values()
        item["count"] = len(values)
        item["stats"] = [min(values), mean(values), max(values)] if values else None

    data = {
        "source": samples[0].source if samples else "",
        "times": [s.at for s in samples],
        "errors": {i: s.error for i, s in enumerate(samples) if s.error},
        "series": sorted(series.values(), key=lambda s: (not s["count"], s["name"], s["unit"])),
    }
    # Script elements use raw text, even when their MIME type is application/json.
    # Escaping '<' prevents a point name containing a closing tag from ending it.
    payload = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    return template.replace("<!--HISTORY-->", payload)
