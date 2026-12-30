"""Report transport outcomes without controller identity, maps or point identifiers."""
from collections import Counter


async def async_get_config_entry_diagnostics(hass, entry):
    coordinator = entry.runtime_data
    events = coordinator.last_events
    exceptions = Counter(event["exception_code"] for event in events
                         if type(event.get("exception_code")) is int)
    return {
        "points": len(coordinator.points),
        "write_enabled": coordinator.write_enabled,
        "last_update_success": coordinator.last_update_success,
        "failed_points": len(coordinator.point_errors),
        "last_write_confirmed": bool(coordinator.last_write and coordinator.last_write.get("success")),
        "requests": len(events),
        "successful_requests": sum(event.get("success") is True for event in events),
        "exception_counts": dict(exceptions),
    }
