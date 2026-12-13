"""Shared settings. Distances in metres, times in seconds, speeds in m/s."""

DOMAIN = "binnacle"
VERSION = "1.0.0"
DEFAULTS = {
    "departure": 30,
    "arrival": 120,
    "stop": 300,
    "jitter": 20,
    "accuracy": 100,
    "gap": 1800,
    "battery_low": 20,
    "retention": 90,
    "tiles": "offline",
}
AUXILIARY = ("battery", "charging", "activity", "address")
ACTIONS = ("check_in", "sos")
