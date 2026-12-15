#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Vremenska 2.1 - CAMS Europe Hrvatska TEST5-FIX2

Direct ECMWF ADS download.
Six pollutants, ten cities, hourly forecast 0-96 h.
Validated JSON output for Android integration.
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


DATASET = "cams-europe-air-quality-forecasts"

OUTPUT_DIR = Path("cams-air-quality")
WORK_DIR = Path("cams-test5-work")
OUTPUT_FILE = OUTPUT_DIR / "latest.json"
REPORT_FILE = WORK_DIR / "report.json"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
WORK_DIR.mkdir(parents=True, exist_ok=True)

UTC = dt.timezone.utc

POLLUTANTS = {
    "pm25": "particulate_matter_2.5um",
    "pm10": "particulate_matter_10um",
    "no2": "nitrogen_dioxide",
    "o3": "ozone",
    "so2": "sulphur_dioxide",
    "co": "carbon_monoxide",
}

VARIABLE_NAMES = {
    "pm25": ["pm2p5_conc", "pm2p5"],
    "pm10": ["pm10_conc", "pm10"],
    "no2": ["no2_conc", "no2"],
    "o3": ["o3_conc", "o3"],
    "so2": ["so2_conc", "so2"],
    "co": ["co_conc"],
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
AREA = [46.7, 13.3, 42.2, 19.6]


def log(message):
    print(message, flush=True)


def save_report(report):
    REPORT_FILE.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def detect_pollutant(variable_name):
    name = variable_name.lower()

    for pollutant, names in VARIABLE_NAMES.items():
        if name in names:
            return pollutant

    return None


def normalize_units(value, units):
    unit = (
        str(units)
        .lower()
        .replace(" ", "")
        .replace("µ", "u")
        .replace("μ", "u")
        .replace("³", "3")
    )

    if unit in ("ug/m3", "ugm-3", "ugm^-3"):
        return value

    if unit in ("mg/m3", "mgm-3", "mgm^-3"):
        return value * 1000.0

    raise ValueError(f"Unsupported units: {units}")


def find_coordinate(field, names):
    for name in names:
        if name in field.coords:
            return name

    return None


def get_time_dimension(point):
    for name in (
        "time",
        "valid_time",
        "leadtime",
        "leadtime_hour",
        "step",
    ):
        if name in point.dims:
            return name

    if point.ndim == 1:
        return point.dims[0]

    raise ValueError(
        f"Cannot identify time dimension: {point.dims}"
    )


def validate_time_axis(point, time_dimension, run_date):
    """
    Validate that the time axis contains 97 hourly values.
    """

    if time_dimension not in point.coords:
        raise ValueError(
            f"Missing time coordinate: {time_dimension}"
        )

    coordinate = point.coords[time_dimension]

    if coordinate.size != 97:
        raise ValueError(
            f"Expected 97 times, got {coordinate.size}"
        )

    values = np.asarray(coordinate.values)

    if np.issubdtype(values.dtype, np.datetime64):
        expected = np.datetime64(
            f"{run_date}T00:00:00"
        ) + np.arange(97).astype(
            "timedelta64[h]"
        )

        if not np.array_equal(values, expected):
            raise ValueError(
                "Forecast timestamps do not match 0-96h"
            )

    elif np.issubdtype(values.dtype, np.number):
        expected = np.arange(97)

        if not np.array_equal(values, expected):
            raise ValueError(
                "Forecast hours are not ordered 0-96"
            )

    else:
        raise ValueError(
            f"Unsupported time coordinate type: {values.dtype}"
        )


def extract_series(field, latitude, longitude, run_date):
    lat_name = find_coordinate(
        field, ("latitude", "lat")
    )

    lon_name = find_coordinate(
        field, ("longitude", "lon")
    )

    if lat_name is None or lon_name is None:
        raise ValueError(
            f"Missing lat/lon: {field.dims}"
        )

    point = field.sel(
        {
            lat_name: latitude,
            lon_name: longitude,
        },
        method="nearest",
    ).squeeze(drop=True)

    if point.ndim != 1:
        raise ValueError(
            f"Unexpected dimensions: {point.dims}"
        )

    time_dimension = get_time_dimension(point)

    validate_time_axis(
        point,
        time_dimension,
        run_date,
    )

    values = np.asarray(
        point.values,
        dtype=float,
    ).flatten()

    if len(values) != 97:
        raise ValueError(
            f"Expected 97 values, got {len(values)}"
        )

    if not np.all(np.isfinite(values)):
        raise ValueError(
            "Non-finite concentration values"
        )

    units = field.attrs.get("units", "")

    cleaned = []

    for value in values:
        converted = normalize_units(
            float(value),
            units,
        )

        if converted < 0:
            raise ValueError(
                "Negative concentration"
            )

        cleaned.append(round(converted, 3))

    return cleaned


def main():
    api_key = os.environ.get(
        "ADS_API_KEY", ""
    ).strip()

    if not api_key:
        raise RuntimeError(
            "Missing ADS_API_KEY secret"
        )

    today = dt.datetime.now(UTC).date()
    run_date = today - dt.timedelta(days=1)
    date_string = run_date.isoformat()

    request = {
        "variable": list(POLLUTANTS.values()),
        "model": ["ensemble"],
        "level": [0],
        "date": f"{date_string}/{date_string}",
        "type": "forecast",
        "time": "00:00",
        "leadtime_hour": LEADTIMES,
        "data_format": "netcdf",
        "area": AREA,
    }

    report = {
        "status": "started",
        "date": date_string,
        "dataset": DATASET,
        "cities": len(CITIES),
        "pollutants": len(POLLUTANTS),
        "forecast_hours": len(LEADTIMES),
        "variables_found": [],
        "errors": [],
    }

    save_report(report)

    datasets = []

    try:
        log("================================")
        log("CAMS EUROPE CROATIA TEST5-FIX2")
        log("================================")
        log(f"Date: {date_string}")
        log(f"Cities: {len(CITIES)}")
        log(f"Pollutants: {len(POLLUTANTS)}")
        log(f"Forecast hours: {len(LEADTIMES)}")

        client = cdsapi.Client(
            url="https://ads.atmosphere.copernicus.eu/api",
            key=api_key,
            quiet=False,
        )

        target = WORK_DIR / "cams_download"

        log("Downloading CAMS Europe...")

        client.retrieve(
            DATASET,
            request,
            str(target),
        )

        log("Download completed.")

        nc_files = []

        if zipfile.is_zipfile(target):
            with zipfile.ZipFile(target) as archive:
                for member in archive.infolist():
                    if member.filename.lower().endswith(".nc"):
                        output = WORK_DIR / Path(
                            member.filename
                        ).name

                        output.write_bytes(
                            archive.read(member)
                        )

                        nc_files.append(output)
        else:
            nc_files.append(target)

        if not nc_files:
            raise RuntimeError(
                "No NetCDF files"
            )

        for file in nc_files:
            dataset = xr.open_dataset(file)
            datasets.append(dataset)
            log(f"Opened: {file.name}")

        result = {
            "schema_version": 1,
            "source": "ECMWF CAMS Europe",
            "model": "ensemble",
            "generated_utc": dt.datetime.now(
                UTC
            ).isoformat(),
            "forecast_reference_utc":
                f"{date_string}T00:00:00Z",
            "forecast_hours": LEADTIMES,
            "units": "ug/m3",
            "cities": {},
        }

        for city, coordinates in CITIES.items():
            latitude, longitude = coordinates

            result["cities"][city] = {
                "latitude": latitude,
                "longitude": longitude,
                "hourly": {
                    pollutant: []
                    for pollutant in POLLUTANTS
                },
            }

        processed = set()

        for dataset in datasets:
            for variable_name, field in dataset.data_vars.items():

                pollutant = detect_pollutant(
                    variable_name
                )

                if pollutant is None:
                    continue

                if pollutant in processed:
                    continue

                log(
                    f"Processing {pollutant}: "
                    f"{variable_name}"
                )

                report["variables_found"].append(
                    variable_name
                )

                for city, coordinates in CITIES.items():
                    latitude, longitude = coordinates

                    series = extract_series(
                        field,
                        latitude,
                        longitude,
                        date_string,
                    )

                    result["cities
