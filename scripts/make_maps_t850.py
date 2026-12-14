#!/usr/bin/env python3
"""ECMWF IFS T850 maps; stage complete 85-frame cycle before publishing."""
import json, shutil, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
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
REPORT = {'status': 'started', 'frames': []}
client = Client(source='ecmwf', model='ifs', resol='0p25')
# Wetterzentrale-inspired vivid temperature scale (not an exact copy).
# Fixed two-degree bands keep the same colors across all 85 forecast frames.
from matplotlib.colors import LinearSegmentedColormap
LEVELS = list(range(-36, 35, 2))
ANCHORS = [
    (0.00, '#39004e'), (0.13, '#9400ed'), (0.25, '#0039ff'),
    (0.37, '#00b8ff'), (0.46, '#00e8e6'), (0.53, '#00e848'),
    (0.60, '#b8f000'), (0.67, '#ffff00'), (0.76, '#ff9a00'),
    (0.85, '#e34a00'), (0.93, '#db005b'), (1.00, '#f000d9')
]
_gradient = LinearSegmentedColormap.from_list('t850_vivid', ANCHORS, N=512)
COLORS = [_gradient((i + 0.5) / (len(LEVELS) - 1)) for i in range(len(LEVELS) - 1)]
CMAP = ListedColormap(COLORS)
NORM = BoundaryNorm(LEVELS, CMAP.N, clip=True)

def generate(cycle, stage):
    manifest = {'schema_version':1, 'model':'ECMWF IFS', 'parameter':'t',
                'level_hpa':850, 'units':'degC', 'region':'Europe',
                'cycle_utc':cycle.isoformat(),
                'license':'ECMWF Open Data CC BY 4.0', 'frames':[]}
    for count, step in enumerate(STEPS, 1):
        t0 = time.monotonic()
        grib = stage / 'temporary.grib2'
        try:
            client.retrieve(date=cycle.strftime('%Y%m%d'), time=cycle.hour,
                            stream='oper', type='fc', levtype='pl', levelist=850,
                            param='t', step=step, target=str(grib))
            with grib.open('rb') as handle:
                gid = codes_grib_new_from_file(handle)
                if gid is None:
                    raise RuntimeError(f'No GRIB at step {step}')
                try:
                    if int(codes_get(gid, 'level')) != 850:
                        raise RuntimeError('Unexpected pressure level')
                    ni, nj = int(codes_get(gid,'Ni')), int(codes_get(gid,'Nj'))
                    lat = codes_get_array(gid,'latitudes').reshape(nj,ni)
                    lon = codes_get_array(gid,'longitudes').reshape(nj,ni)
                    temp = codes_get_array(gid,'values').reshape(nj,ni)-273.15
                finally:
                    codes_release(gid)
        finally:
            grib.unlink(missing_ok=True)
        lon = ((lon+180)%360)-180
        mask = (lat>=30)&(lat<=72)&(lon>=-15)&(lon<=45)
        iy, ix = np.where(mask)
        if not len(iy):
            raise RuntimeError('No Europe coordinates')
        rows = np.arange(iy.min(),iy.max()+1)
        cols = np.where((lon[0]>=-15)&(lon[0]<=45))[0]
        cols = cols[np.argsort(lon[0,cols])]
        if not len(cols):
            raise RuntimeError('No Europe longitude columns')
        x,y,t = lon[np.ix_(rows,cols)],lat[np.ix_(rows,cols)],temp[np.ix_(rows,cols)]
        fig = plt.figure(figsize=(9,7),dpi=140)
        try:
            ax = fig.add_axes([0,0,1,1],projection=ccrs.PlateCarree())
            ax.set_extent([-15,45,30,72],crs=ccrs.PlateCarree())
            ax.set_aspect('auto')
            ax.pcolormesh(x,y,t,cmap=CMAP,norm=NORM,shading='nearest',transform=ccrs.PlateCarree())
            if np.nanmin(t) <= 0 <= np.nanmax(t):
                ax.contour(x,y,t,levels=[0],colors=['#202020'],linewidths=1.5,
                           transform=ccrs.PlateCarree(),zorder=19)
            ax.coastlines(resolution='50m',linewidth=0.9,color='#202020',zorder=20)
            ax.add_feature(cfeature.BORDERS.with_scale('50m'),facecolor='none',
                           edgecolor='#202020',linewidth=1.1,zorder=21)
            ax.set_axis_off()
            filename = f'europe_t850_{step:03d}.webp'
            fig.savefig(stage/filename,format='webp',pad_inches=0)
        finally:
            plt.close(fig)
        valid = cycle+timedelta(hours=step)
        item = {'step_hours':step,'valid_utc':valid.isoformat(),
                'image':filename,'webp_bytes':(stage/filename).stat().st_size}
        manifest['frames'].append(item)
        REPORT['frames'].append({**item,'seconds':round(time.monotonic()-t0,2)})
        print(f'{count}/85 {filename}',flush=True)
    if len(manifest['frames']) != 85:
        raise RuntimeError('Incomplete forecast')
    return manifest

try:
    now = datetime.now(timezone.utc)
    hour = 12 if now.hour>=12 else 0
    latest = now.replace(hour=hour,minute=0,second=0,microsecond=0)
    last_error = None
    for cycle in [latest,latest-timedelta(hours=12)]:
        stage = OUT / ('stage_'+cycle.strftime('%Y%m%d%H'))
        if stage.exists(): shutil.rmtree(stage)
        stage.mkdir()
        REPORT['frames'] = []
        try:
            manifest = generate(cycle,stage)
            break
        except Exception as exc:
            last_error = str(exc)
            print('Cycle unavailable:',cycle.isoformat(),last_error,flush=True)
            shutil.rmtree(stage)
    else:
        raise RuntimeError('No complete ECMWF cycle: '+str(last_error))
    # Prepare a complete Pages directory; workflow must publish only after success.
    publish = OUT/'pages_t850_ready'
    if publish.exists(): shutil.rmtree(publish)
    publish.mkdir()
    for item in manifest['frames']:
        shutil.copy2(stage/item['image'],publish/item['image'])
    (publish/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    (publish/'index.html').write_text('<!doctype html><meta charset="utf-8"><title>Vremenska T850</title><h1>ECMWF IFS T850</h1><p>85 temperature maps at 850 hPa. ECMWF Open Data CC BY 4.0.</p><a href="manifest.json">manifest.json</a>',encoding='utf-8')
    # Do not replace live site in this test build.
    REPORT['status']='success'
    REPORT['cycle_utc']=manifest['cycle_utc']
    REPORT['prepared_site']=str(publish)
except Exception as exc:
    REPORT['status']='failed'
    REPORT['error']=str(exc)
    raise
finally:
    REPORT['total_seconds']=round(time.monotonic()-START,2)
    REPORT['completed_frames']=len(REPORT['frames'])
    (OUT/'report_t850.json').write_text(json.dumps(REPORT,indent=2),encoding='utf-8')
