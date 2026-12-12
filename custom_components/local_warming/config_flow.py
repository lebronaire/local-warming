"""Installing creates the house with no questions; everything else is in the panel."""

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN
from .units import defaults


class LocalWarmingConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up the house."""

    VERSION = 1
    MINOR_VERSION = 2

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_create_entry(
            title=self.hass.config.location_name, data={}, options=defaults(self.hass)
        )
