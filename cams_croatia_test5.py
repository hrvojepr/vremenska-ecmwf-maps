#!/usr/bin/env python3
"""CAMS Europe Croatia TEST5-FIX3: validated hourly JSON, 10 cities."""
import datetime as dt
import json
import os
import sys
import zipfile
from pathlib import Path

import cdsapi
import numpy as np
import xarray as xr

DATASET = 'cams-europe-air-quality-forecasts'
OUT = Path('cams-air-quality')
WORK = Path('cams-test5-work')
OUT.mkdir(exist_ok=True)
WORK.mkdir(exist_ok=True)
POLLUTANTS = {
    'pm25': 'particulate_matter_2.5um', 'pm10': 'particulate_matter_10um',
    'no2': 'nitrogen_dioxide', 'o3': 'ozone',
    'so2': 'sulphur_dioxide', 'co': 'carbon_monoxide',
}
VARIABLES = {
    'pm25': ('pm2p5_conc', 'pm2p5'), 'pm10': ('pm10_conc', 'pm10'),
    'no2': ('no2_conc', 'no2'), 'o3': ('o3_conc', 'o3'),
    'so2': ('so2_conc', 'so2'), 'co': ('co_conc',),
}
CITIES = {
    'Zagreb': (45.8077, 15.9441), 'Split': (43.5081, 16.4402),
    'Rijeka': (45.3271, 14.4422), 'Osijek': (45.5549, 18.6955),
    'Zadar': (44.1194, 15.2314), 'Dubrovnik': (42.6507, 18.0944),
    'Sibenik': (43.7350, 15.8952), 'Vinkovci': (45.2883, 18.8047),
    'Glina': (45.3381, 16.0881), 'Pula': (44.8666, 13.8496),
}


def pollutant_name(name):
    return next((k for k, aliases in VARIABLES.items() if name.lower() in aliases), None)


def concentration(values, units):
    u = str(units).lower().replace(' ', '').replace('µ', 'u').replace('μ', 'u').replace('³', '3')
    if u in ('ug/m3', 'ugm-3', 'ugm^-3'):
        factor = 1
    elif u in ('mg/m3', 'mgm-3', 'mgm^-3'):
        factor = 1000
    else:
        raise ValueError(f'Unknown concentration units: {units!r}')
    result = np.asarray(values, dtype=float) * factor
    if not np.all(np.isfinite(result)) or np.any(result < 0):
        raise ValueError('Missing, infinite or negative concentrations')
    return [round(float(x), 3) for x in result]


def series(field, lat, lon, reference):
    lat_name = next((n for n in ('latitude', 'lat') if n in field.coords), None)
    lon_name = next((n for n in ('longitude', 'lon') if n in field.coords), None)
    if not lat_name or not lon_name:
        raise ValueError(f'Missing lat/lon coordinates in {field.name}')
    point = field.sel({lat_name: lat, lon_name: lon}, method='nearest').squeeze(drop=True)
    if point.ndim != 1:
        raise ValueError(f'Unexpected dimensions {point.dims} in {field.name}')
    axis = point.dims[0]
    if axis not in point.coords:
        raise ValueError(f'No time coordinate for {field.name}')
    times = np.asarray(point[axis].values)
    if len(times) != 97:
        raise ValueError(f'Expected 97 hours in {field.name}, got {len(times)}')
    if np.issubdtype(times.dtype, np.datetime64):
        expected = np.datetime64(reference) + np.arange(97).astype('timedelta64[h]')
        if not np.array_equal(times.astype('datetime64[s]'), expected.astype('datetime64[s]')):
            raise ValueError(f'Unexpected time stamps for {field.name}')
    elif np.issubdtype(times.dtype, np.number):
        # Numeric time coordinates must explicitly represent 0..96 hours.
        if not np.array_equal(times.astype(float), np.arange(97, dtype=float)):
            raise ValueError(f'Unexpected numeric time axis for {field.name}: {times[:4]}')
    else:
        raise ValueError(f'Unsupported time axis {times.dtype} in {field.name}')
    return concentration(point.values, field.attrs.get('units', ''))


def main():
    key = os.environ.get('ADS_API_KEY', '').strip()
    if not key:
        raise RuntimeError('Missing ADS_API_KEY GitHub secret')
    date = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)
    reference = f'{date.isoformat()}T00:00:00'
    request = {
        'variable': list(POLLUTANTS.values()), 'model': ['ensemble'],
        'level': [0], 'date': f'{date}/{date}', 'type': 'forecast',
        'time': '00:00', 'leadtime_hour': list(range(97)),
        'data_format': 'netcdf', 'area': [46.7, 13.3, 42.2, 19.6],
    }
    report = {'status': 'started', 'date': str(date), 'variables': [], 'errors': []}
    report_path = WORK / 'report.json'
    def save_report():
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    save_report()
    datasets = []
    try:
        target = WORK / 'download'
        print('Retrieving CAMS Europe for', date, flush=True)
        cdsapi.Client(url='https://ads.atmosphere.copernicus.eu/api', key=key).retrieve(DATASET, request, str(target))
        paths = []
        if zipfile.is_zipfile(target):
            with zipfile.ZipFile(target) as z:
                for i, item in enumerate(z.infolist()):
                    if item.filename.lower().endswith('.nc'):
                        path = WORK / f'{i}_{Path(item.filename).name}'
                        path.write_bytes(z.read(item))
                        paths.append(path)
        else:
            paths.append(target)
        if not paths:
            raise RuntimeError('No NetCDF data found')
        for path in paths:
            datasets.append(xr.open_dataset(path))
        result = {
            'schema_version': 1, 'source': 'ECMWF CAMS Europe', 'model': 'ensemble',
            'generated_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
            'forecast_reference_utc': reference + 'Z',
            'forecast_hours': list(range(97)), 'units': 'ug/m3',
            'cities': {name: {'latitude': lat, 'longitude': lon, 'hourly': {}}
                       for name, (lat, lon) in CITIES.items()},
        }
        found = set()
        for ds in datasets:
            for var, field in ds.data_vars.items():
                p = pollutant_name(var)
                if p is None or p in found:
                    continue
                print('Processing', p, var, flush=True)
                for city, (lat, lon) in CITIES.items():
                    result['cities'][city]['hourly'][p] = series(field, lat, lon, reference)
                found.add(p)
                report['variables'].append(var)
        if found != set(POLLUTANTS):
            raise RuntimeError(f'Missing pollutants: {sorted(set(POLLUTANTS) - found)}')
        temp = OUT / 'latest.tmp'
        temp.write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        temp.replace(OUT / 'latest.json')
        report['status'] = 'ok'
        save_report()
        print('SUCCESS: cams-air-quality/latest.json', flush=True)
    except Exception as exc:
        report['status'] = 'failed'
        report['errors'].append(str(exc))
        save_report()
        raise
    finally:
        for ds in datasets:
            ds.close()


if __name__ == '__main__':
    main()
