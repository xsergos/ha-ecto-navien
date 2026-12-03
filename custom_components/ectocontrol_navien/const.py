from datetime import timedelta
from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "ectocontrol_navien"
PLATFORMS: Final = [
    Platform.BINARY_SENSOR,
    Platform.CLIMATE,
    Platform.SENSOR,
    Platform.WATER_HEATER,
]

API_BASE_URL: Final = "https://my.ectocontrol.ru/api/v4"
API_TIMEOUT: Final = 30
UPDATE_INTERVAL: Final = timedelta(seconds=30)

CONF_SYSTEM_ID: Final = "system_id"
CONF_TOKEN: Final = "token"
CONF_OBJECT_ID: Final = "object_id"

MANUFACTURER: Final = "Ectocontrol"

HEATING_TEMP_STEP: Final = 10

COMMAND_SET_SETTINGS: Final = 0
COMMAND_TIMEOUT: Final = 300

GROUP_DEVICE: Final = 1

CLASS_SYSTEM: Final = 1
CLASS_BATTERY: Final = 2
CLASS_LEAK: Final = 3
CLASS_SMOKE: Final = 6
CLASS_GAS: Final = 7
CLASS_VOLTAGE: Final = 9
CLASS_TEMPERATURE: Final = 12
CLASS_HUMIDITY: Final = 13
CLASS_BOILER: Final = 36

STATUS_NO_CONNECTION: Final = 0
STATUS_NOT_CONNECTED: Final = 1
STATUS_CONNECTED: Final = 3
STATUS_NORM: Final = 7
STATUS_ALARM: Final = 8
STATUS_BOILER_ERROR: Final = 15
STATUS_HEATING: Final = 26
STATUS_VOLTAGE_PRESENT: Final = 59

UNAVAILABLE_STATUSES: Final = frozenset({STATUS_NO_CONNECTION, STATUS_NOT_CONNECTED})

BOILER_STATUSES: Final = {
    0: "no_connection",
    15: "boiler_error",
    16: "no_connection_with_boiler",
    26: "heating",
    27: "idle",
    28: "circulation",
    29: "dhw_take_off",
    30: "dhw_heating",
    51: "disabled",
}
BOILER_STATUS_UNKNOWN: Final = "unknown"

QUERY_FIELDS: Final = [
    "name",
    "type",
    "state",
    "dashboard",
    "settings",
    "serial_number",
    "system_id",
    "parent_id",
    "blocked",
]
