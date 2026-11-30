"""ADT Pulse mode select.

Pulse modes ("At Home", "Vacation", ...) choose which Pulse rules and
schedules run. They don't arm or disarm the panel.
"""

import logging

from pyadtpulse.site import ADTPulseSite
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.config_entries import ConfigEntry
from homeassistant.components.select import SelectEntity
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import ADTPULSE_DOMAIN
from .utils import get_mode_unique_id
from .base_entity import ADTPulseEntity
from .coordinator import MODE_CONTEXT, ADTPulseDataUpdateCoordinator

logger = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Pulse mode select."""
    coordinator: ADTPulseDataUpdateCoordinator = hass.data[ADTPULSE_DOMAIN][
        entry.entry_id
    ]
    site = coordinator.adtpulse.site
    if not hasattr(site, "async_set_mode"):
        logger.info("This pyadtpulse can't read Pulse modes; no mode select")
        return
    try:
        await site.async_update_modes()
    except Exception as err:
        # the entity still shows the mode the orb reports, and reads the list
        # again before the next switch
        logger.warning("Could not read the Pulse modes: %s", err)
    async_add_entities([ADTPulseModeSelect(coordinator, site)])


class ADTPulseModeSelect(ADTPulseEntity, SelectEntity):
    """Shows and switches the Pulse mode."""

    _attr_icon = "mdi:home-switch"

    def __init__(self, coordinator: ADTPulseDataUpdateCoordinator, site: ADTPulseSite):
        """Initialize the mode select."""
        logger.debug("%s: adding mode select for %s", ADTPULSE_DOMAIN, site.id)
        super().__init__(coordinator, MODE_CONTEXT)

    @property
    def name(self) -> str:
        """Return the entity name, shown after the device name."""
        return "Mode"

    @property
    def unique_id(self) -> str:
        """Return HA unique id."""
        return get_mode_unique_id(self._site)

    @property
    def device_info(self) -> DeviceInfo:
        """Put the select on the site's alarm panel device."""
        return DeviceInfo(identifiers={(ADTPULSE_DOMAIN, self._site.id)})

    @property
    def options(self) -> list[str]:
        """Return the modes the site offers."""
        options = [mode.label for mode in self._site.modes]
        current = self._site.mode
        if current is not None and current not in options:
            # the list couldn't be read yet; show at least the current mode
            options.append(current)
        return options

    @property
    def current_option(self) -> str | None:
        """Return the current mode."""
        return self._site.mode

    async def async_select_option(self, option: str) -> None:
        """Switch the Pulse mode."""
        try:
            await self._site.async_set_mode(option)
        except Exception as err:
            logger.warning("Could not switch Pulse mode to %s: %s", option, err)
            raise HomeAssistantError(
                f"Could not switch Pulse mode to {option}: {err}"
            ) from err
        finally:
            self.async_write_ha_state()
