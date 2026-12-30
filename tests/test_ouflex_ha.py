"""Ouflex integration tests with minimal stand-ins for Home Assistant classes."""
from __future__ import annotations
import asyncio
from dataclasses import replace
import importlib
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_ouflex_lab import fixture, WireSocket, sim


class FrameworkEntity:
    def __init__(self,coordinator=None):
        self.coordinator=coordinator

    @property
    def available(self):
        return self.coordinator.last_update_success


class FrameworkCoordinator:
    def __init__(self,hass,*args,**kwargs):
        self.hass=hass
        self.data={}
        self.last_update_success=True

    def async_set_updated_data(self,data):
        self.data=data

    async def async_request_refresh(self):
        self.data=await self._async_update_data()


class AbortFlow(Exception):
    pass


class FrameworkFlow:
    """Records the unique ID and aborts when it is in `configured`, as Home Assistant does."""
    configured = ()

    def __init_subclass__(cls, domain=None):
        pass

    async def async_set_unique_id(self, unique_id):
        self.unique_id = unique_id

    def _abort_if_unique_id_configured(self):
        if self.unique_id in self.configured:
            raise AbortFlow('already_configured')

    def result(self, **kwargs):
        return kwargs

    async_create_entry = async_show_form = result


class SchemaField:
    def __init__(self, name, default=None):
        self.name, self.default = name, default


class AdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        modules={}
        def module(name,**attrs):
            m=types.ModuleType(name);m.__dict__.update(attrs);modules[name]=m
        module('homeassistant')
        module('homeassistant.helpers')
        module('homeassistant.helpers.update_coordinator', CoordinatorEntity=FrameworkEntity,
               DataUpdateCoordinator=FrameworkCoordinator,UpdateFailed=RuntimeError)
        module('homeassistant.helpers.entity',EntityCategory=types.SimpleNamespace(DIAGNOSTIC='diagnostic'))
        module('homeassistant.exceptions',HomeAssistantError=RuntimeError)
        module('homeassistant.components')
        for kind,classname in [('sensor','SensorEntity'),('binary_sensor','BinarySensorEntity'),
                               ('number','NumberEntity'),('select','SelectEntity'),('switch','SwitchEntity')]:
            attrs={classname:type(classname,(),{})}
            if kind=='number':attrs['NumberMode']=types.SimpleNamespace(BOX='box')
            if kind=='binary_sensor':attrs['BinarySensorDeviceClass']=types.SimpleNamespace(CONNECTIVITY='connectivity')
            module('homeassistant.components.'+kind,**attrs)
        module('homeassistant.config_entries', ConfigFlow=FrameworkFlow, OptionsFlow=FrameworkFlow)
        module('homeassistant.helpers.selector', TextSelector=dict, TextSelectorConfig=dict)
        module('voluptuous', Schema=dict, Required=SchemaField, Optional=SchemaField,
               All=lambda *a: a, Coerce=lambda kind: kind, Range=dict)
        cls.patch=patch.dict(sys.modules,modules)
        cls.patch.start()
        cls.coordinator_module=importlib.import_module('custom_components.ouman_ouflex.coordinator')
        cls.entities={k:importlib.import_module('custom_components.ouman_ouflex.'+k)
                      for k in ('sensor','binary_sensor','number','select','switch','diagnostics','config_flow')}

    @classmethod
    def tearDownClass(cls):
        cls.patch.stop()

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.doc,self.points,self.policy=fixture()
        self.entry=types.SimpleNamespace(entry_id='test',data=dict(map_json=json.dumps(self.doc),
            host='synthetic',port=502,unit_id=1),options={},runtime_data=None)
        async def executor(function,*args):return function(*args)
        self.hass=types.SimpleNamespace(async_add_executor_job=executor,
            config=types.SimpleNamespace(path=lambda *p:str(Path(self.temp.name).joinpath(*p))))
        self.model=sim.Model()
        self.model.holding[0]=0
        self.socket_patch=patch('socket.create_connection',side_effect=lambda *a,**k:WireSocket(self.model))
        self.socket_patch.start();self.addCleanup(self.socket_patch.stop)

    def coordinator(self,enabled=False):
        self.entry.options=dict(allow_writes=enabled)
        async def construct():
            return self.coordinator_module.OuflexCoordinator(self.hass,self.entry)
        c=asyncio.run(construct())
        self.entry.runtime_data=c
        return c

    def test_mapped_default_and_imported_permissions(self):
        async def construct():
            return self.coordinator_module.OuflexCoordinator(self.hass, self.entry)
        c = asyncio.run(construct())
        self.assertFalse(c.can_write(self.points[1]))
        c = self.coordinator(True)
        self.assertTrue(c.can_write(self.points[1]))
        c.data = asyncio.run(c._async_update_data())
        asyncio.run(c.async_write(self.points[1], 21.5))
        self.assertEqual(c.last_write["interpreted"], 21.5)
        self.doc["imported_permissions_only"] = True
        self.entry.data["map_json"] = json.dumps(self.doc)
        c = asyncio.run(construct())
        self.assertFalse(c.can_write(self.points[1]))

    def test_explicit_read_only_and_entity_fallback(self):
        c=self.coordinator()
        c.data=asyncio.run(c._async_update_data())
        self.assertEqual(c.data['target'],-12.3)
        self.assertFalse(c.can_write(self.points[0]))
        added=[]
        asyncio.run(self.entities['sensor'].async_setup_entry(self.hass,self.entry,added.extend))
        self.assertEqual(len(added),2)
        self.assertTrue(added[0].available)
        self.assertTrue(all(p[0] in (3,4) for p in self.model.requests))

    def test_number_switch_write_readback(self):
        c=self.coordinator(True)
        c.data=asyncio.run(c._async_update_data())
        number=self.entities['number'].OuflexNumber(c,self.points[1])
        self.assertEqual(number.native_step,.1)
        asyncio.run(number.async_set_native_value(-21.2))
        self.assertEqual(number.native_value,-21.2)
        switch=self.entities['switch'].OuflexSwitch(c,self.points[0])
        asyncio.run(switch.async_turn_on())
        self.assertTrue(switch.is_on)
        self.assertTrue(Path(self.temp.name,'.storage','ouflex_test.jsonl').exists())

    def test_changed_or_missing_reading_blocks_ha_write(self):
        c = self.coordinator(True)
        for data, success in (({}, True), ({"target": -12.3}, False), ({"target": 22.5}, True)):
            c.data, c.last_update_success = data, success
            with self.assertRaises(ValueError):
                asyncio.run(c.async_write(self.points[1], 21))
        self.assertNotIn("target", c.data)
        self.assertTrue(all(p[0] in (3, 4) for p in self.model.requests))

    def test_writes_disabled_and_manual_points(self):
        self.assertFalse(self.coordinator(False).can_write(self.points[1]))
        manual=replace(self.points[1],manual_reg=9)
        self.assertFalse(self.coordinator(True).can_write(manual))

    def test_polling_is_not_journaled(self):
        c=self.coordinator()
        asyncio.run(c._async_update_data())
        self.assertFalse(Path(self.temp.name,'.storage','ouflex_test.jsonl').exists())
        self.assertIsNotNone(c.client.audit)

    def test_partial_and_total_failure(self):
        c=self.coordinator()
        self.model.holding.pop(0)
        c.data=asyncio.run(c._async_update_data())
        self.assertIn('flag',c.point_errors)
        self.assertNotIn('flag',c.data)
        entity=self.entities['sensor'].OuflexSensor(c,self.points[0])
        self.assertFalse(entity.available)
        self.model.reject_reads=True
        with self.assertRaises(RuntimeError):asyncio.run(c._async_update_data())

    def test_silent_controller_ends_the_round(self):
        c = self.coordinator()
        c.points = [replace(self.points[0], key=f'p{i}') for i in range(100)]
        with patch('socket.create_connection', side_effect=TimeoutError('timed out')) as connect:
            with self.assertRaisesRegex(RuntimeError, 'timed out'):
                asyncio.run(c._async_update_data())
        self.assertEqual(connect.call_count, 3)
        self.assertEqual(len(c.point_errors), 100)

        # One lost reply costs one point. Exceptions are replies and never end the round.
        answers = iter([TimeoutError('lost')] + [None] * 2 + [TimeoutError('lost')] * 2 + [None] * 95)
        def connection(*args, **kwargs):
            error = next(answers)
            if error:
                raise error
            return WireSocket(self.model)
        with patch('socket.create_connection', side_effect=connection):
            values = asyncio.run(c._async_update_data())
        self.assertEqual((len(values), set(c.point_errors)), (97, {'p0', 'p3', 'p4'}))
        self.model.holding.pop(0)
        good = replace(self.points[1], key='good')
        c.points = c.points[:10] + [good]
        self.assertEqual(set(asyncio.run(c._async_update_data())), {'good'})

    def test_sensor_statistics(self):
        c = self.coordinator()
        cases = {'°C': ('temperature', 'measurement'), 'bar': (None, 'measurement'),
                 'MWh': (None, None), 'h': (None, None), None: (None, None)}
        for unit, expected in cases.items():
            entity = self.entities['sensor'].OuflexSensor(c, replace(self.points[1], unit=unit))
            self.assertEqual((getattr(entity, '_attr_device_class', None),
                              getattr(entity, '_attr_state_class', None)), expected)

    def test_select_and_alarm_semantics(self):
        c=self.coordinator(True)
        c.data={'flag':1}
        selectpoint=replace(self.points[0],entity='select',enums={'0':'Off','1':'On'})
        entity=self.entities['select'].OuflexSelect(c,selectpoint)
        self.assertEqual(entity.current_option,'On')
        self.assertEqual(entity.options,['Off','On'])
        with self.assertRaises(ValueError):asyncio.run(entity.async_select_option('invalid'))
        alarm=replace(self.points[0],entity='alarm')
        c.data={'flag':39}
        entity=self.entities['binary_sensor'].OuflexBinary(c,alarm)
        self.assertTrue(entity.is_on)
        self.assertEqual(entity.extra_state_attributes['priority'],1)
        masks = {'active': 4, 'unacknowledged': 2, 'priority': 24, 'group': 224}
        alarm = replace(alarm, metadata={'alarm_masks': masks})
        entity = self.entities['binary_sensor'].OuflexBinary(c, alarm)
        for raw, active in ((4, True), (1, False)):
            c.data = {'flag': raw}
            self.assertIs(entity.is_on, active)
            self.assertIs(entity.extra_state_attributes['active'], active)

    def add_controller(self, configured=()):
        module = self.entities['config_flow']
        flow = module.OuflexFlow()
        flow.hass, flow.configured = self.hass, configured
        with patch.object(module.Client, 'read') as read:
            try:
                result = asyncio.run(flow.async_step_user({**self.entry.data, 'auto_ftp_map': False}))
            except AbortFlow as error:
                result = str(error)
        return result, read.call_count

    def test_adding_a_configured_controller_aborts_before_connecting(self):
        self.assertEqual(self.add_controller({'synthetic:502:1'}), ('already_configured', 0))
        result, reads = self.add_controller({'synthetic:502:2'})
        self.assertEqual((result['title'], result['options'], reads),
                         ('Ouflex synthetic', {'allow_writes': True}, 1))

    def test_write_access_form_shows_the_current_permission(self):
        flow = self.entities['config_flow'].OuflexOptions()
        flow.config_entry = self.entry
        for options, shown in (({}, False), ({'allow_writes': False}, False), ({'allow_writes': True}, True)):
            self.entry.options = options
            field, = asyncio.run(flow.async_step_write_access())['data_schema']
            self.assertIs(field.default, shown)

    def test_diagnostics_redact_endpoint_and_names(self):
        c=self.coordinator()
        c.data=asyncio.run(c._async_update_data())
        c.doc = {**c.doc, 'identity': {'application': 'private-site', 'serial': 'private-serial'}}
        c.point_errors = {'private-key': 'private-error'}
        c.last_events = [{'exception_code': 2, 'address': 9753, 'ip': 'private-host'},
                         {'exception_code': 2, 'name': 'private-point'}, {'success': True}]
        result=asyncio.run(self.entities['diagnostics'].async_get_config_entry_diagnostics(self.hass,self.entry))
        self.assertEqual(result["failed_points"], 1)
        self.assertEqual(result["exception_counts"], {2: 2})
        self.assertEqual(result["successful_requests"], 1)
        text=json.dumps(result)
        self.assertNotIn('synthetic',text)
        self.assertNotIn('Synthetic U16',text)
        self.assertNotIn('map_json',text)
        self.assertNotIn('private-', text)
        self.assertNotIn('9753', text)


if __name__=='__main__':unittest.main()
