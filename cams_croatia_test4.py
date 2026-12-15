"""CAMS Europe TEST4: Croatia, six pollutants, hourly 0-96h forecast. No app changes."""
import datetime as dt
import json
import os
from pathlib import Path
import zipfile
import cdsapi
import numpy as np
import xarray as xr

OUT = Path('output/cams-test4'); OUT.mkdir(parents=True, exist_ok=True)
CITIES = {'Zagreb': (45.8077,15.9441), 'Split': (43.5081,16.4402),
          'Rijeka': (45.3271,14.4422), 'Osijek': (45.5549,18.6955),
          'Zadar': (44.1194,15.2314), 'Dubrovnik': (42.6507,18.0944),
          'Sibenik': (43.7350,15.8952), 'Vinkovci': (45.2883,18.8047),
          'Glina': (45.3381,16.0881), 'Pula': (44.8666,13.8496)}
NAMES = {'co_conc':'CO', 'no2_conc':'NO2', 'o3_conc':'O3',
         'pm10_conc':'PM10', 'pm2p5_conc':'PM2.5', 'so2_conc':'SO2'}
VARIABLES = ['particulate_matter_2.5um','particulate_matter_10um',
             'nitrogen_dioxide','ozone','sulphur_dioxide','carbon_monoxide']
key = os.environ.get('ADS_API_KEY','').strip()
if not key: raise RuntimeError('Missing ADS_API_KEY secret')
day = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)
request = {'variable': VARIABLES, 'model':['ensemble'], 'level':[0],
           'date': f'{day:%Y-%m-%d}/{day:%Y-%m-%d}', 'type':'forecast',
           'time':'00:00', 'leadtime_hour':list(range(0,97)),
           'data_format':'netcdf', 'area':[46.7,13.3,42.3,19.5]}
(OUT/'request.json').write_text(json.dumps(request,indent=2),encoding='utf-8')
report = {'status':'pending','date':str(day),'source':'ECMWF CAMS Europe ensemble',
          'requested_lead_hours':request['leadtime_hour'], 'cities':{},'variables_found':[]}
try:
    client = cdsapi.Client(url='https://ads.atmosphere.copernicus.eu/api',key=key)
    target = OUT/'croatia_download'
    client.retrieve('cams-europe-air-quality-forecasts',request,str(target))
    paths=[]
    if zipfile.is_zipfile(target):
        with zipfile.ZipFile(target) as z:
            for item in z.infolist():
                if item.filename.lower().endswith('.nc'):
                    path=OUT/Path(item.filename).name
                    path.write_bytes(z.read(item)); paths.append(path)
    else: paths=[target]
    for path in paths:
        with xr.open_dataset(path) as ds:
            report['variables_found'].extend(list(ds.data_vars))
            for variable,field in ds.data_vars.items():
                if variable not in NAMES: continue
                lat=next((x for x in ('latitude','lat') if x in field.coords),None)
                lon=next((x for x in ('longitude','lon') if x in field.coords),None)
                if not lat or not lon: continue
                for city,(latitude,longitude) in CITIES.items():
                    point=field.sel({lat:latitude,lon:longitude},method='nearest').squeeze()
                    vals=np.asarray(point.values).reshape(-1)
                    timecoord=next((x for x in ('time','valid_time','step') if x in point.coords),None)
                    times=[str(v) for v in np.asarray(point.coords[timecoord].values).reshape(-1)] if timecoord else []
                    report['cities'].setdefault(city,{'latitude':latitude,'longitude':longitude,'pollutants':{}})
                    report['cities'][city]['pollutants'][NAMES[variable]]={
                        'values':[round(float(v),3) if np.isfinite(v) else None for v in vals],
                        'units':field.attrs.get('units','unknown'),'times':times}
    report['status']='ok' if len(report['cities'])==len(CITIES) and all(len(c['pollutants'])==6 and all(len(v['values'])==97 for v in c['pollutants'].values()) for c in report['cities'].values()) else 'partial'
except Exception as exc:
    report['status']='error';report['error']=str(exc)
    raise
finally:
    (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('TEST4 status:',report['status'],'cities:',len(report['cities']))
    if 'error' in report: print(report['error'])
