# fetch a 1 m DEM (UTM 17N, NAD83) for the course area from the USGS 3DEP ImageServer, in tiles, locked to the given project
import sys, json, subprocess, os, time, urllib.parse, numpy as np, tifffile
from pyproj import Transformer
out, project = sys.argv[1], sys.argv[2]
la0, la1, lo0, lo1 = map(float, sys.argv[3:7])
EPSG = int(sys.argv[7]) if len(sys.argv) > 7 else 26917   # NAD83 / UTM zone of the course
tr = Transformer.from_crs(4326, EPSG, always_xy=True)
xs, ys = zip(*[tr.transform(lo, la) for lo in (lo0, lo1) for la in (la0, la1)])
X0, X1, Y0, Y1 = int(min(xs)) - 1, int(max(xs)) + 2, int(min(ys)) - 1, int(max(ys)) + 2
W, H = X1 - X0, Y1 - Y0
print('grid', W, H, X0, Y1)
B = 'https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage'
mosaic = json.dumps({'mosaicMethod': 'esriMosaicAttribute', 'where': f"Name='{project}'", 'sortField': 'AcquisitionDate', 'ascending': False}) if project != '-' else ''
full = np.full((H, W), np.nan, np.float32)
T = 1500
os.makedirs(out + '_tiles', exist_ok=True)
for ty in range(0, H, T):
    for tx in range(0, W, T):
        w, h = min(T, W - tx), min(T, H - ty)
        bb = f'{X0+tx},{Y1-ty-h},{X0+tx+w},{Y1-ty}'
        q = {'bbox': bb, 'bboxSR': EPSG, 'imageSR': EPSG, 'size': f'{w},{h}', 'format': 'tiff', 'pixelType': 'F32', 'noData': -9999, 'interpolation': 'RSP_BilinearInterpolation', 'f': 'image'}
        if mosaic: q['mosaicRule'] = mosaic
        fn = f'{out}_tiles/{ty}_{tx}.tif'
        for attempt in range(6):
            r = subprocess.run(['curl', '-s', '-m', '300', '-o', fn, '-w', '%{http_code}', B + '?' + urllib.parse.urlencode(q)], capture_output=True, text=True)
            try:
                a = tifffile.imread(fn).astype(np.float32)
                if a.shape[:2] == (h, w): break
            except Exception as e: pass
            print('retry', fn, r.stdout); time.sleep(5)
        else: sys.exit('failed ' + fn)
        a[a < -1000] = np.nan
        full[ty:ty+h, tx:tx+w] = a
        print(fn, a.shape, np.nanmin(a), np.nanmax(a), np.isnan(a).mean())
np.savez_compressed(out, z=full, X0=X0, Y1=Y1)
print('saved', out, full.shape, np.isnan(full).mean())
