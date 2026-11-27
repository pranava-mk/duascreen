"""Synthetic monitor fixtures (no real serial numbers)."""

EDP = {"name": "eDP-1", "description": "BOE 0x08E2", "make": "BOE", "model": "0x08E2",
       "serial": "", "width": 1920, "height": 1080, "x": 2599, "y": 143, "scale": 1,
       "physicalWidth": 340, "physicalHeight": 190}
DP = {"name": "DP-1", "description": "BNQ BenQ EW270Q EXAMPLE0001", "make": "BNQ",
      "model": "BenQ EW270Q", "serial": "EXAMPLE0001", "width": 2560, "height": 1440,
      "x": 4519, "y": -217, "scale": 1, "physicalWidth": 600, "physicalHeight": 340}
PROJECTOR = {"name": "HDMI-A-1", "description": "Example Projector 0", "make": "EXP",
             "model": "Projector", "serial": "", "width": 1920, "height": 1080,
             "x": 0, "y": 0, "scale": 1, "physicalWidth": 0, "physicalHeight": 0}

DUAL = [EDP, DP]
SINGLE = [EDP]
ZERO_MM = [EDP, PROJECTOR]
