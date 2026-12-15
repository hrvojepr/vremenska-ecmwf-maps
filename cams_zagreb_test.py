"""Read-only CAMS Europe PM2.5 trial for Zagreb; does not modify the Android app."""
import datetime as dt
import json
import os
from pathlib import Path
import zipfile

import cdsapi
import numpy as np
import xarray as xr

OUT = Path('output')
OUT.mkdir(exist_ok=True)
key = os.environ.get('ADS_API_KEY', '').strip()
if not key:
    raise RuntimeError('GitHub secret ADS_API_KEY is missing')

# Previous day's 00 UTC forecast, for a reproducible small test.
day = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)
request = {
    'variable': ['particulate_matter_2.5um'],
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
client = cdsapi.Client(url='https://ads.atmosphere.copernicus.eu/api', key=key, quiet=False)
target = OUT / 'cams_europe_zagreb_download'
report = {'date': str(day), 'request': request, 'files': [], 'variables': [], 'zagreb_pm25': None}
try:
    client.retrieve('cams-europe-air-quality-forecasts', request, str(target))
    files = []
    if zipfile.is_zipfile(target):
        with zipfile.ZipFile(target) as archive:
            for info in archive.infolist():
                if info.filename.lower().endswith('.nc'):
                    safe = OUT / Path(info.filename).name
                    safe.write_bytes(archive.read(info))
                    files.append(safe)
    else:
        files.append(target)
    for path in files:
        with xr.open_dataset(path) as ds:
            report['files'].append(path.name)
            report['variables'].extend(list(ds.data_vars))
            coords = list(ds.coords)
            report.setdefault('coordinates', {})[path.name] = coords
            latname = next((c for c in coords if c.lower() in ('latitude', 'lat')), None)
            lonname = next((c for c in coords if c.lower() in ('longitude', 'lon')), None)
            if latname is None or lonname is None:
                continue
            for name, field in ds.data_vars.items():
                if latname not in field.coords or lonname not in field.coords:
                    continue
                try:
                    point = field.sel({latname: 45.8077, lonname: 15.9441}, method='nearest').squeeze()
                    if point.size == 1:
                        value = float(point.values)
                        report['zagreb_pm25'] = {
                            'variable': name,
                            'value': value if np.isfinite(value) else None,
                            'units': field.attrs.get('units', 'unknown'),
                        }
                        break
                except (ValueError, TypeError, KeyError):
                    pass
    if not report['files']:
        report['warning'] = 'No readable NetCDF file found in download.'
except Exception as exc:
    report['error'] = str(exc)
    raise
finally:
    (OUT / 'report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(report, indent=2, ensure_ascii=False))
