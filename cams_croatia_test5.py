#!/usr/bin/env python3
"""
Vremenska 2.1
ECMWF CAMS Europe Croatia TEST5

- Six pollutants
- Hourly forecast, 0-96 hours
- Ten Croatian cities
- Compact JSON output
- Validation before publishing
"""

import datetime as dt
import json
import os
import sys
import zipfile

from pathlib import Path

import cdsapi
import numpy as np
import xarray as xr


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

DATASET = "cams-europe-air-quality-forecasts"

OUTPUT_DIR = Path("cams-air-quality")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

WORK_DIR = Path("cams-test5-work")
WORK_DIR.mkdir(parents=True, exist_ok=True)

OUTPUT_FILE = OUTPUT_DIR / "latest.json"

POLLUTANTS = {
    "pm25": "particulate_matter_2.5um",
    "pm10": "particulate_matter_10um",
    "no2": "nitrogen_dioxide",
    "o3": "ozone",
    "so2": "sulphur_dioxide",
    "co": "carbon_monoxide",
}

CITIES = {
    "Zagreb": (45.8077, 15.9441),
    "Split": (43.5081, 16.4402),
    "Rijeka": (45.3271, 14.4422),
    "Osijek": (45.5549, 18.6955),
    "Zadar": (44.1194, 15.2314),
    "Dubrovnik": (42.6507, 18.0944),
    "Sibenik": (43.7350, 15.8952),
    "Vinkovci": (45.2883, 18.8047),
    "Glina": (45.3381, 16.0881),
    "Pula": (44.8666, 13.8496),
}

LEADTIMES = list(range(97))

AREA = [
    46.7,
    13.3,
    42.2,
    19.6,
]


# --------------------------------------------------
# API KEY
# --------------------------------------------------

API_KEY = os.environ.get("ADS_API_KEY", "").strip()

if not API_KEY:
    raise RuntimeError(
        "Missing GitHub secret ADS_API_KEY"
    )


# --------------------------------------------------
# DATE
# --------------------------------------------------

UTC = dt.timezone.utc

today = dt.datetime.now(UTC).date()

# Use previous UTC day for availability.
run_date = today - dt.timedelta(days=1)

date_string = run_date.isoformat()


# --------------------------------------------------
# ECMWF REQUEST
# --------------------------------------------------

request = {
    "variable": list(POLLUTANTS.values()),
   
