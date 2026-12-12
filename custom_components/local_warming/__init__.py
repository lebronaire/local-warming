"""Local Warming: holds what each room feels like, not an air temperature."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from . import websocket
from .const import (
    CONF_OVERRIDES,
    DOMAIN,
    OLD_COMFORTABLE_RANGE,
    SIGNAL_STATUS,
    SUBENTRY_ROOM,
    carry_over_comfortable_range,
)
from .house import House
from .room import RoomRunner
from .units import defaults

PLATFORMS = [Platform.BUTTON, Platform.CLIMATE, Platform.SENSOR, Platform.SWITCH]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# The admin-only Local Warming panel in the sidebar.
PANEL_URL = "local-warming"
PANEL_COMPONENT = "local-warming-panel"
PANEL_FILE = f"{PANEL_COMPONENT}.js"
PANEL_STATIC = f"/{DOMAIN}_panel"
PANEL_DIR = Path(__file__).parent / "frontend"


CARD_FILE = "local-warming-room-card.js"


def _frontend_version() -> str:
    """A fingerprint of the panel and card files: when one changes they get a new
    address, so browsers load them afresh instead of keeping an old copy."""
    fingerprint = hashlib.sha256()
    for file in sorted(PANEL_DIR.glob("*.js")):
        fingerprint.update(file.read_bytes())
    return fingerprint.hexdigest()[:12]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    websocket.async_register(hass)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(PANEL_STATIC, str(PANEL_DIR), False)]
    )
    return True


@dataclass
class LocalWarmingData:
    house: House
    rooms: dict[str, RoomRunner]


type LocalWarmingConfigEntry = ConfigEntry[LocalWarmingData]


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Bring a house saved by an older version up to date.

    One step, to minor version 3: the comfortable range became a near side and a far
    side. Before that it was one distance, and then four start points by the weather.
    """
    options = carry_over_comfortable_range(entry.options)
    new = defaults(hass)
    for key in OLD_COMFORTABLE_RANGE:
        options.setdefault(key, new[key])
    for room in entry.get_subentries_of_type(SUBENTRY_ROOM):
        overrides = carry_over_comfortable_range(room.data[CONF_OVERRIDES])
        hass.config_entries.async_update_subentry(
            entry, room, data={**room.data, CONF_OVERRIDES: overrides}
        )
    hass.config_entries.async_update_entry(entry, options=options, minor_version=3)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: LocalWarmingConfigEntry
) -> bool:
    house = House(hass, entry)
    stop_sampling = await house.async_start()
    if stop_sampling is not None:
        entry.async_on_unload(stop_sampling)
    entry.async_on_unload(house.async_stop)

    rooms = {
        subentry.subentry_id: RoomRunner(hass, entry, subentry, house)
        for subentry in entry.get_subentries_of_type(SUBENTRY_ROOM)
    }
    for removed in await house.async_set_rooms(list(rooms)):
        await _remove_room_data(
            hass, removed
        )  # a removed room takes its history with it

    for room in rooms.values():
        for unsubscribe in await room.async_start():
            entry.async_on_unload(unsubscribe)
        entry.async_on_unload(room.async_stop)

    entry.runtime_data = LocalWarmingData(house=house, rooms=rooms)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    for room in rooms.values():
        await room.async_check("Local Warming started")
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    # Tell the panel once the house is running again, e.g. after a settings change.
    entry.async_on_unload(
        entry.async_on_state_change(lambda: async_dispatcher_send(hass, SIGNAL_STATUS))
    )
    version = await hass.async_add_executor_job(_frontend_version)
    # The room card, there to add on any dashboard.
    card_url = f"{PANEL_STATIC}/{CARD_FILE}?v={version}"
    if frontend.DATA_EXTRA_MODULE_URL in hass.data:  # Home Assistant's frontend is on
        frontend.add_extra_js_url(hass, card_url)
        entry.async_on_unload(lambda: frontend.remove_extra_js_url(hass, card_url))
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL,
        webcomponent_name=PANEL_COMPONENT,
        sidebar_title="Local Warming",
        sidebar_icon="mdi:fire",
        module_url=f"{PANEL_STATIC}/{PANEL_FILE}?v={version}",
        require_admin=True,
        config_panel_domain=DOMAIN,
    )
    entry.async_on_unload(lambda: frontend.async_remove_panel(hass, PANEL_URL))
    return True


async def _async_reload(hass: HomeAssistant, entry: LocalWarmingConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(
    hass: HomeAssistant, entry: LocalWarmingConfigEntry
) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """The house was removed: delete every room's saved state and history."""
    house_store = Store(hass, 1, f"{DOMAIN}.house")
    saved = await house_store.async_load() or {}
    for room_id in saved.get("rooms", []):
        await _remove_room_data(hass, room_id)
    await house_store.async_remove()


async def _remove_room_data(hass: HomeAssistant, room_id: str) -> None:
    for name in (f"room_{room_id}", f"history_{room_id}"):
        await Store(hass, 1, f"{DOMAIN}.{name}").async_remove()
