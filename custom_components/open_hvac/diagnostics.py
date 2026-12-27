"""Diagnostics without addresses, device paths, point names or the point map."""


async def async_get_config_entry_diagnostics(hass, entry):
    coordinator = entry.runtime_data
    points = coordinator.data or {}
    return {
        "profile": entry.data["profile"],
        "firmware": entry.data.get("firmware"),
        "changes_allowed": entry.options.get("allow_writes") is True,
        "last_update_success": coordinator.last_update_success,
        "points": len(points),
        "settings": sum(p.setting is not None for p in points.values()),
        "missing": {key: (p.attributes or {}).get("error") for key, p in points.items() if p.value is None},
    }
