"""Share counts only. Map keys, firmware fields and errors can contain site details."""
from collections import Counter


async def async_get_config_entry_diagnostics(hass, entry):
    coordinator = entry.runtime_data
    points = coordinator.data or {}
    missing = Counter()
    for point in points.values():
        if point.value is None:
            reason = "read_error" if (point.attributes or {}).get("error") else "no_value"
            missing[reason] += 1
    return {
        "profile": entry.data["profile"],
        "changes_allowed": coordinator.connection.get("allow_writes") is True,
        "last_update_success": coordinator.last_update_success,
        "points": len(points),
        "settings": sum(p.setting is not None for p in points.values()),
        "missing": dict(missing),
    }
