"""CAMS Europe TEST2: six pollutants, one forecast hour, Zagreb. Read-only."""
import datetime as dt
import json
import os
from pathlib import Path
import zipfile

import cdsapi
import numpy as np
import xarray as xr

OUT = Path('output/cams-test2')
OUT.mkdir(parents=True, exist_ok=True)
VARIABLES = {
    'PM2.5': 'particulate_matter_2.5um',
    'PM10': 'particulate_matter_10um',
    'NO2': 'nitrogen_dioxide',
    'O3': 'ozone',
    'SO2': 'sulphur_dioxide',
    'CO': 'carbon_monoxide',
}
key = os.environ.get('ADS_API_KEY', '').strip()
if not key:
    raise RuntimeError('Missing ADS_API_KEY secret')
day = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)
request = {
    'variable': list(VARIABLES.values()),
    'model': ['ensemble'],
    'level': [0],
    'date': f'{day:%Y-%m-%d}/{day:%Y-%m-%d}',
    'type': 'forecast',
    'time': '00:00',
    'leadtime_hour': [0],
    'data_format': 'netcdf',
    'area': [46.1, 15.5, 45.5, 16.4],
}
(OUT / 'request.json').write_text(json.dumps(request, indent=2), encoding='utf-8')
report = {'date': str(day), 'location': {'name': 'Zagreb', 'latitude': 45.8077, 'longitude': 15.9441},
          'model': 'CAMS Europe ensemble', 'forecast_hour': 0, 'pollutants': {}, 'files': [], 'status': 'pending'}
try:
    client = cdsapi.Client(url='https://ads.atmosphere.copernicus.eu/api', key=key)
    target = OUT / 'cams_europe_six_download'
    client.retrieve('cams-europe-air-quality-forecasts', request, str(target))
    files = []
    if zipfile.is_zipfile(target):
        with zipfile.ZipFile(target) as z:
            for info in z.infolist():
                if info.filename.lower().endswith('.nc'):
                    p = OUT / Path(info.filename).name
                    p.write_bytes(z.read(info))
                    files.append(p)
    else:
        files.append(target)
    for p in files:
        with xr.open_dataset(p) as ds:
            report['files'].append({'name': p.name, 'variables': list(ds.data_vars)})
            for name, field in ds.data_vars.items():
                if name == 'time_bounds':
                    continue
                lat = next((c for c in ('latitude', 'lat') if c in field.coords), None)
                lon = next((c for c in ('longitude', 'lon') if c in field.coords), None)
                if not lat or not lon:
                    continue
                point = field.sel({lat: 45.8077, lon: 15.9441}, method='nearest').squeeze()
                if point.size != 1:
                    continue
                val = float(point.values)
                report['pollutants'][name] = {'value': val if np.isfinite(val) else None,
                                              'units': field.attrs.get('units', 'unknown'),
                                              'long_name': field.attrs.get('long_name', ''),
                                              'source_file': p.name}
    report['status'] = 'ok' if len(report['pollutants']) >= 6 else 'partial'
except Exception as exc:
    report['status'] = 'error'
    report['error'] = str(exc)
    raise
finally:
    (OUT / 'report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(report, indent=2, ensure_ascii=False))
