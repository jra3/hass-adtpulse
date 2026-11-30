"""Tests for the ADT Pulse mode select."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.exceptions import HomeAssistantError
from pyadtpulse.pyadtpulse_async import PulseUpdate
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.adtpulse.const import ADTPULSE_DOMAIN
from custom_components.adtpulse.select import ADTPulseModeSelect, async_setup_entry
from custom_components.adtpulse.coordinator import (
    MODE_CONTEXT,
    ADTPulseDataUpdateCoordinator,
)

LABELS = ["At Home", "Out for the Day", "Asleep", "Vacation", "Custom 1"]


def _site(current: str | None = "At Home", labels=LABELS) -> MagicMock:
    """Return a site that offers labels and shows current as its mode."""
    site = MagicMock()
    site.id = "12345"
    site.gateway.is_online = True
    site.mode = current
    site.modes = tuple(
        SimpleNamespace(id=f"shiftModes/shiftName{i}", label=label)
        for i, label in enumerate(labels, 1)
    )
    site.async_update_modes = AsyncMock()

    async def set_mode(mode: str) -> None:
        site.mode = mode

    site.async_set_mode = AsyncMock(side_effect=set_mode)
    return site


def _coordinator(site: MagicMock) -> MagicMock:
    coordinator = MagicMock()
    coordinator.adtpulse.site = site
    coordinator.last_exception = None
    return coordinator


async def _setup(hass, site: MagicMock) -> list:
    """Run the platform setup and return the entities it added."""
    entry = MockConfigEntry(domain=ADTPULSE_DOMAIN)
    hass.data.setdefault(ADTPULSE_DOMAIN, {})[entry.entry_id] = _coordinator(site)
    added: list = []
    await async_setup_entry(hass, entry, added.extend)
    return added


async def test_setup_reads_modes(hass):
    """Setup reads the modes once and adds one select showing them."""
    site = _site()
    (entity,) = await _setup(hass, site)
    site.async_update_modes.assert_awaited_once()
    assert entity.options == LABELS
    assert entity.current_option == "At Home"
    assert entity.unique_id == "adt_pulse_mode_12345"
    assert entity.name == "Mode"
    assert entity.available


async def test_setup_survives_unreadable_modes(hass):
    """If the list can't be read, the select still shows the orb's mode."""
    site = _site(current="Custom 1", labels=[])
    site.async_update_modes.side_effect = RuntimeError("Unrecognized response")
    (entity,) = await _setup(hass, site)
    assert entity.options == ["Custom 1"]
    assert entity.current_option == "Custom 1"


async def test_setup_skips_old_pyadtpulse(hass):
    """A pyadtpulse without modes adds no select."""
    site = MagicMock(spec=["id", "gateway", "alarm_control_panel"])
    assert await _setup(hass, site) == []


async def test_select_switches_mode(hass):
    """Choosing an option switches the Pulse mode."""
    site = _site()
    entity = ADTPulseModeSelect(_coordinator(site), site)
    entity.async_write_ha_state = MagicMock()
    await entity.async_select_option("Vacation")
    site.async_set_mode.assert_awaited_once_with("Vacation")
    assert entity.current_option == "Vacation"
    entity.async_write_ha_state.assert_called()


async def test_select_failure_raises(hass):
    """A switch Pulse refuses shows as an error, and the state is rewritten."""
    site = _site()
    site.async_set_mode.side_effect = RuntimeError(
        "Pulse still shows mode At Home after switching to Vacation"
    )
    entity = ADTPulseModeSelect(_coordinator(site), site)
    entity.async_write_ha_state = MagicMock()
    with pytest.raises(HomeAssistantError, match="still shows mode At Home"):
        await entity.async_select_option("Vacation")
    assert entity.current_option == "At Home"
    entity.async_write_ha_state.assert_called()


async def test_every_update_refreshes_mode(hass):
    """The mode entity's listener runs on every update, alarm change or not."""
    coordinator = ADTPulseDataUpdateCoordinator(hass, MagicMock())
    listener = MagicMock()
    coordinator.async_add_listener(listener, MODE_CONTEXT)
    coordinator.data = PulseUpdate(alarm_changed=False, updated_zones=set())
    coordinator.async_update_listeners()
    listener.assert_called_once()
