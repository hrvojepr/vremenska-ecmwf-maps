#!/usr/bin/env python3
"""Generate 85 real ECMWF maps and atomically prepare a GitHub Pages artifact."""
import json
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import cartopy.crs as ccrs
import cartopy.feature as cfeature
from eccodes import codes_get, codes_get_array, codes_grib_new_from_file, codes_release
from ecmwf.opendata import Client

STEPS = list(range(0, 145, 3)) + list(range(150, 361, 6))
assert len(STEPS) == 85
OUT, SITE = Path('output'), Path('site')
OUT.mkdir(exist_ok=True)
START = time.monotonic()
REPORT = {'status':'started','frames':[]}
client = Client(source='ecmwf', model='ifs', resol='0p25')

def run(cycle):
    for file in OUT.glob('europe_t2m_*.webp'):
        file.unlink()
    manifest = {'schema_version':1, 'model':'ECMWF IFS', 'parameter':'2t',
                'units':'degC', 'region':'Europe', 'cycle_utc':cycle.isoformat(),
                'license':'ECMWF Open Data CC BY 4.0', 'frames':[]}
    REPORT['frames'] = []
    for count, step in enumerate(STEPS, 1):
        t0 = time.monotonic()
        grib = OUT / 'temporary.grib2'
        client.retrieve(date=cycle.strftime('%Y%m%d'), time=cycle.hour,
                        stream='oper', type='fc', param='2t', step=step, target=str(grib))
        with grib.open('rb') as file:
            gid = codes_grib_new_from_file(file)
            if gid is None:
                raise RuntimeError('No GRIB at step '+str(step))
            try:
                ni, nj = int(codes_get(gid,'Ni')), int(codes_get(gid,'Nj'))
                lat = codes_get_array(gid,'latitudes').reshape(nj,ni)
                lon = codes_get_array(gid,'longitudes').reshape(nj,ni)
                temp = codes_get_array(gid,'values').reshape(nj,ni)-273.15
            finally:
                codes_release(gid)
        grib.unlink()
        lon = ((lon+180)%360)-180
        mask = (lat>=30)&(lat<=72)&(lon>=-15)&(lon<=45)
        iy, ix = np.where(mask)
        if len(iy)==0:
            raise RuntimeError('No Europe coordinates')
        rows = np.arange(iy.min(), iy.max()+1)
        cols = np.where((lon[0]>=-15)&(lon[0]<=45))[0]
        cols = cols[np.argsort(lon[0,cols])]
        if len(cols)==0:
            raise RuntimeError('No Europe longitude columns')
        x, y, t = lon[np.ix_(rows,cols)], lat[np.ix_(rows,cols)], temp[np.ix_(rows,cols)]
        fig = plt.figure(figsize=(9,7), dpi=140)
        ax = fig.add_axes([0,0,1,1], projection=ccrs.PlateCarree())
        ax.set_extent([-15,45,30,72], crs=ccrs.PlateCarree())
        ax.set_aspect('auto')
        ax.pcolormesh(x,y,t,cmap='coolwarm',vmin=-25,vmax=35,shading='nearest',transform=ccrs.PlateCarree())
        ax.coastlines(resolution='50m',linewidth=0.9,color='#202020',zorder=20)
        ax.add_feature(cfeature.BORDERS.with_scale('50m'),facecolor='none',
                       edgecolor='#202020',linewidth=1.1,zorder=21)
        ax.set_axis_off()
        filename = f'europe_t2m_{step:03d}.webp'
        fig.savefig(OUT/filename, format='webp', pad_inches=0)
        plt.close(fig)
        valid = cycle + timedelta(hours=step)
        item = {'step_hours':step, 'valid_utc':valid.isoformat(),
                'image':filename, 'webp_bytes':(OUT/filename).stat().st_size}
        manifest['frames'].append(item)
        REPORT['frames'].append({**item, 'seconds':round(time.monotonic()-t0,2)})
        print(f'{count}/85 {filename}', flush=True)
    if len(manifest['frames'])!=85:
        raise RuntimeError('Incomplete forecast')
    return manifest

try:
    now = datetime.now(timezone.utc)
    # Try the latest 00/12 UTC cycle, then the previous one if not fully available.
    hour = 12 if now.hour>=12 else 0
    latest = now.replace(hour=hour,minute=0,second=0,microsecond=0)
    candidates = [latest, latest-timedelta(hours=12)]
    last_error = None
    for cycle in candidates:
        try:
            manifest = run(cycle)
            break
        except Exception as exc:
            last_error = str(exc)
            print('Cycle unavailable:',cycle.isoformat(),last_error,flush=True)
    else:
        raise RuntimeError('No complete ECMWF cycle: '+str(last_error))
    SITE.mkdir(exist_ok=True)
    for item in manifest['frames']:
        shutil.copy2(OUT/item['image'],SITE/item['image'])
    (SITE/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    (SITE/'index.html').write_text('<!doctype html><meta charset="utf-8"><title>Vremenska ECMWF</title><h1>Vremenska ECMWF IFS</h1><p>85 temperature maps. Source: ECMWF Open Data CC BY 4.0.</p><a href="manifest.json">manifest.json</a>',encoding='utf-8')
    REPORT['status']='success'
    REPORT['cycle_utc']=manifest['cycle_utc']
except Exception as exc:
    REPORT['status']='failed'
    REPORT['error']=str(exc)
    raise
finally:
    REPORT['total_seconds']=round(time.monotonic()-START,2)
    REPORT['completed_frames']=len(REPORT['frames'])
    OUT.mkdir(exist_ok=True)
    (OUT/'report.json').write_text(json.dumps(REPORT,indent=2),encoding='utf-8')
