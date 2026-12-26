"""Polls the mapped points. Polling and writes share one lock."""
from __future__ import annotations
import asyncio
from datetime import timedelta
from functools import partial
import json
import logging
import os
from pathlib import Path

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from .modbus import Client
from .pointmap import load_map, decode
from .session import Session

_LOGGER = logging.getLogger(__name__)
MAX_SILENT = 3  # Points in a row without any reply. Each costs a full timeout (3 s).


def entity_platform(point, allowed):
    if point.entity in ('number', 'select', 'switch') and not allowed:
        return 'sensor'
    return 'binary_sensor' if point.entity == 'alarm' else point.entity


class OuflexCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(hass, _LOGGER, name='Ouman Ouflex',
                         update_interval=timedelta(seconds=30))
        self.config_entry = entry
        self.doc, self.points = load_map(entry.options.get('map_json', entry.data['map_json']))
        selected = entry.options.get('selected_points')
        if selected is not None:
            self.points = [p for p in self.points if p.key in selected]
            if not self.points:
                raise ValueError('Select at least one mapped point')
        self.lock = asyncio.Lock()
        self.point_errors = {}
        self.last_write = None
        self.last_events = []
        self.write_enabled = entry.options.get('allow_writes') is True
        self.client = Client(entry.data['host'], entry.data.get('port', 502),
                             entry.data.get('unit_id', 1), 3, self._audit)
        # The map decides what is writable; ouflex_lab.py keeps the separate policy file.
        self.session = Session(self.client, self.doc, self.points, {},
                               self.write_enabled, mapped_controls=True)

    def _audit(self, event):
        # Audit failures propagate and prevent write attempts at intent phase.
        path = Path(self.hass.config.path('.storage', 'ouflex_' + self.config_entry.entry_id + '.jsonl'))
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + '\n')
            stream.flush()
            os.fsync(stream.fileno())

    def can_write(self, point):
        try:
            self.session.permitted(point.key)
            return point.manual_reg is None
        except ValueError:
            return False

    def _poll(self):
        values, errors, silent = {}, {}, 0
        self.client.events.clear()
        # Only write transactions go to the persistent journal. Polling every
        # point would otherwise grow the file without limit. Writes hold the
        # same lock, so the callback cannot be missing during a write.
        audit, self.client.audit = self.client.audit, None
        try:
            for number, point in enumerate(self.points):
                try:
                    raw = self.client.read(point.offset, point.count, point.function,
                                           name=point.name, datatype=point.kind,
                                           decoder=lambda raw, point=point: decode(raw, point))
                    values[point.key] = decode(raw, point)
                except Exception as err:
                    errors[point.key] = str(err)
                # A Modbus exception is a reply: only that point is missing. When the controller
                # stays silent, waiting for every point would take minutes and block writes.
                silent = 0 if self.client.events[-1]['modbus_response'] else silent + 1
                if silent == MAX_SILENT:
                    errors.update({p.key: 'Not read: the controller stopped answering'
                                   for p in self.points[number + 1:]})
                    break
        finally:
            self.client.audit = audit
        self.point_errors = errors
        self.last_events = self.client.events[-256:]
        return values

    async def _async_update_data(self):
        async with self.lock:
            values = await self.hass.async_add_executor_job(self._poll)
        if not values:
            reason = next(iter(self.point_errors.values()), 'no points')
            raise UpdateFailed(f'No Ouflex Modbus point could be read ({reason}); see diagnostics')
        return values

    async def async_write(self, point, value):
        if not self.can_write(point):
            raise ValueError('Point is not enabled for writing')
        expected = (self.data or {}).get(point.key)
        if not self.last_update_success or expected is None:
            raise ValueError('A current reading is required before writing')
        async with self.lock:
            if not self.last_update_success or (self.data or {}).get(point.key) != expected:
                raise ValueError('The reading changed while waiting to write')
            write = partial(self.session.write, point.key, value, expected=expected)
            self.last_write = None
            try:
                self.last_write = await self.hass.async_add_executor_job(write)
            except Exception:
                # Do not publish a stale value after a failed comparison or uncertain write.
                self.async_set_updated_data({k: v for k, v in self.data.items() if k != point.key})
                raise
            self.async_set_updated_data({**self.data, point.key: self.last_write["interpreted"]})
        await self.async_request_refresh()
