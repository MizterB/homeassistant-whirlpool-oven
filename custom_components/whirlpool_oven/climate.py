"""Climate (cooking control) for Whirlpool Appliances ovens."""

from __future__ import annotations

from typing import Any

from whirlpool.oven import Cavity, CookMode

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_OVEN, DOMAIN
from .device import WhirlpoolOvenDevice
from .entity import WhirlpoolEntity

# Human-readable cook-mode labels shown as climate preset modes (Standby is not
# selectable). Kept independent of the cook-mode sensor's slug values.
COOK_MODE_LABELS = {
    CookMode.Bake: "Bake",
    CookMode.ConvectBake: "Convection Bake",
    CookMode.Broil: "Broil",
    CookMode.ConvectBroil: "Convection Broil",
    CookMode.ConvectRoast: "Convection Roast",
    CookMode.KeepWarm: "Keep Warm",
    CookMode.AirFry: "Air Fry",
}
_LABEL_TO_COOK_MODE = {label: mode for mode, label in COOK_MODE_LABELS.items()}
PRESET_MODES = list(COOK_MODE_LABELS.values())

# set_cook requires a target temp; used when a mode/start is requested while the
# oven has no target set yet. ~350 °F.
DEFAULT_TEMP_C = 175.0


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Whirlpool oven climate entities from a config entry."""
    for oven_device in hass.data[DOMAIN][config_entry.entry_id][CONF_OVEN].values():
        oven_device: WhirlpoolOvenDevice
        entities = []
        for cavity in (Cavity.Upper, Cavity.Lower):
            if oven_device.oven.get_oven_cavity_exists(cavity):
                entities.append(WhirlpoolOvenClimate(oven_device, cavity))
        async_add_entities(entities)


class WhirlpoolOvenClimate(WhirlpoolEntity, ClimateEntity):
    """Cooking control for an oven cavity."""

    _attr_icon = "mdi:stove"
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT]
    _attr_preset_modes = PRESET_MODES
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    # Oven range, in °C (HA converts to the user's display unit). ~140–550 °F.
    _attr_min_temp = 60
    _attr_max_temp = 290
    _attr_target_temperature_step = 5

    def __init__(self, device: WhirlpoolOvenDevice, cavity: Cavity) -> None:
        """Initialize the oven climate entity."""
        self.cavity = cavity
        super().__init__(device)

    @property
    def name(self) -> str:
        """Return the name of the climate entity."""
        return self.device.get_cavity_name(self.cavity)

    @property
    def current_temperature(self) -> float | None:
        """Return the current cavity temperature."""
        return self.device.current_temperature(self.cavity)

    @property
    def target_temperature(self) -> float | None:
        """Return the target cavity temperature."""
        return self.device.target_temperature(self.cavity)

    @property
    def hvac_mode(self) -> HVACMode:
        """Return HEAT while preheating/cooking, otherwise OFF."""
        if self.device.cavity_state(self.cavity) in ("preheating", "cooking"):
            return HVACMode.HEAT
        return HVACMode.OFF

    @property
    def hvac_action(self) -> HVACAction:
        """Return the current action."""
        if self.device.cavity_state(self.cavity) in ("preheating", "cooking"):
            return HVACAction.HEATING
        return HVACAction.OFF

    @property
    def preset_mode(self) -> str | None:
        """Return the current cook mode label, if it is a selectable one."""
        return COOK_MODE_LABELS.get(self.device.raw_cook_mode(self.cavity))

    def _active_mode(self) -> CookMode:
        """Current cook mode, defaulting to Bake when idle."""
        mode = self.device.raw_cook_mode(self.cavity)
        if mode is None or mode == CookMode.Standby:
            return CookMode.Bake
        return mode

    def _active_target(self) -> float:
        """Current target temp (°C), defaulting when none is set."""
        return self.device.target_temperature(self.cavity) or DEFAULT_TEMP_C

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set a new target temperature (keeps the current cook mode)."""
        temp = kwargs.get(ATTR_TEMPERATURE)
        if temp is None:
            return
        await self.device.set_cook(self.cavity, self._active_mode(), float(temp))

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Set the cook mode (keeps the current/last target temperature)."""
        mode = _LABEL_TO_COOK_MODE.get(preset_mode)
        if mode is None:
            return
        await self.device.set_cook(self.cavity, mode, self._active_target())

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Start or stop cooking."""
        if hvac_mode == HVACMode.OFF:
            await self.device.stop_cook(self.cavity)
        else:
            await self.device.set_cook(
                self.cavity, self._active_mode(), self._active_target()
            )

    async def async_turn_on(self) -> None:
        """Start cooking with the current/default mode and target."""
        await self.async_set_hvac_mode(HVACMode.HEAT)

    async def async_turn_off(self) -> None:
        """Stop cooking."""
        await self.device.stop_cook(self.cavity)
