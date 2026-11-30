"""Tests for who last armed or disarmed, on the ADT Pulse alarm panel entity."""

import asyncio
from datetime import datetime
from unittest.mock import MagicMock, patch

from pyadtpulse.const import DEFAULT_API_HOST
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.util.dt import as_local
from pyadtpulse.alarm_panel import ADT_ALARM_OFF, ADT_ALARM_HOME, ADTPulseAlarmPanel
from pyadtpulse.pyadtpulse_async import PulseUpdate
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.adtpulse.const import (
    CONF_HOSTNAME,
    ADTPULSE_DOMAIN,
    CONF_FINGERPRINT,
)

from .conftest import make_pulse

DISARMED_AT = 1796040000
ARMED_AT = 1796051940


def _panel(changed_by: str | None, changed_at: int | None) -> MagicMock:
    """Return a disarmed panel; pyadtpulse fills changed_by from ADT's history."""
    panel = MagicMock(spec=["status", "last_update", "manufacturer", "model"])
    panel.status = ADT_ALARM_OFF
    panel.last_update = DISARMED_AT
    panel.manufacturer = "ADT"
    panel.model = "Safewatch Pro 3000"
    panel.changed_by = changed_by
    panel.changed_at = changed_at
    return panel


async def _setup(hass, panel) -> tuple[MockConfigEntry, MagicMock, asyncio.Event]:
    """Set up an entry with the alarm panel only, whose client reports one update.

    The update is released by setting the returned event; later waits block.
    """
    pulse = make_pulse()
    pulse.site.alarm_control_panel = panel
    pulse.site.gateway.is_online = True
    pulse.site.zones_as_dict = {}
    pulse.site.zones = []
    release = asyncio.Event()
    calls = 0

    async def wait_for_update() -> PulseUpdate:
        nonlocal calls
        calls += 1
        if calls == 1:
            await release.wait()
            return PulseUpdate(alarm_changed=True, updated_zones=set())
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    pulse.async_wait_for_update = wait_for_update
    entry = MockConfigEntry(
        domain=ADTPULSE_DOMAIN,
        data={
            CONF_USERNAME: "user@example.com",
            CONF_PASSWORD: "test-password",
            CONF_HOSTNAME: DEFAULT_API_HOST,
            CONF_FINGERPRINT: "fingerprint",
        },
    )
    entry.add_to_hass(hass)
    with (
        patch("custom_components.adtpulse.PyADTPulseAsync", return_value=pulse),
        patch(
            "custom_components.adtpulse.SUPPORTED_PLATFORMS", ["alarm_control_panel"]
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry, pulse, release


def _state(hass):
    """Return the state of the one alarm panel entity."""
    (entity_id,) = hass.states.async_entity_ids("alarm_control_panel")
    return hass.states.get(entity_id)


async def _unload(hass, entry: MockConfigEntry) -> None:
    with patch(
        "custom_components.adtpulse.SUPPORTED_PLATFORMS", ["alarm_control_panel"]
    ):
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def test_changed_by_at_startup(hass):
    """The entity shows who made the change pyadtpulse read at login."""
    entry, _, _ = await _setup(hass, _panel("Master access code 2", DISARMED_AT))
    try:
        state = _state(hass)
        assert state.state == "disarmed"
        assert state.attributes["changed_by"] == "Master access code 2"
        assert state.attributes["changed_at"] == as_local(
            datetime.fromtimestamp(DISARMED_AT)
        )
    finally:
        await _unload(hass, entry)


async def test_changed_by_follows_updates(hass):
    """A new arm state, and later who made it, reach the entity's attributes."""
    panel = _panel("Master access code 2", DISARMED_AT)
    entry, _, release = await _setup(hass, panel)
    try:
        # pyadtpulse reports the arm with its author once ADT's history has it
        panel.status = ADT_ALARM_HOME
        panel.changed_by = "Test User"
        panel.changed_at = ARMED_AT
        release.set()
        await hass.async_block_till_done()
        state = _state(hass)
        assert state.state == "armed_home"
        assert state.attributes["changed_by"] == "Test User"
        assert state.attributes["changed_at"] == as_local(
            datetime.fromtimestamp(ARMED_AT)
        )
    finally:
        await _unload(hass, entry)


async def test_changed_by_unknown(hass):
    """Until ADT's history shows the change, both attributes are empty."""
    entry, _, _ = await _setup(hass, _panel(None, None))
    try:
        state = _state(hass)
        assert state.attributes["changed_by"] is None
        assert state.attributes["changed_at"] is None
    finally:
        await _unload(hass, entry)


async def test_changed_by_with_released_pyadtpulse(hass):
    """A pyadtpulse panel without changed_by (3.0.1 and older) leaves it empty."""
    panel = ADTPulseAlarmPanel()
    panel.status = ADT_ALARM_OFF
    entry, _, _ = await _setup(hass, panel)
    try:
        state = _state(hass)
        assert state.state == "disarmed"
        assert state.attributes["changed_by"] is None
        assert state.attributes["changed_at"] is None
    finally:
        await _unload(hass, entry)
