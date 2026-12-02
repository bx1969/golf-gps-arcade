# fetch 4-band NAIP (R,G,B,NIR) in UTM 17N at a given pixel size from the USGS NAIP Plus ImageServer
import sys, json, subprocess, os, time, urllib.parse, numpy as np, tifffile
from pyproj import Transformer
out, ps = sys.argv[1], float(sys.argv[2])
la0, la1, lo0, lo1 = map(float, sys.argv[3:7])
EPSG = int(sys.argv[7]) if len(sys.argv) > 7 else 26917   # NAD83 / UTM zone of the course
tr = Transformer.from_crs(4326, EPSG, always_xy=True)
xs, ys = zip(*[tr.transform(lo, la) for lo in (lo0, lo1) for la in (la0, la1)])
X0, X1, Y0, Y1 = int(min(xs)) - 1, int(max(xs)) + 2, int(min(ys)) - 1, int(max(ys)) + 2
W, H = int((X1 - X0) / ps), int((Y1 - Y0) / ps)
print('grid', W, H)
B = 'https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPPlus/ImageServer/exportImage'
full = np.zeros((H, W, 4), np.uint8)
T = 2000
os.makedirs(out + '_tiles', exist_ok=True)
for ty in range(0, H, T):
    for tx in range(0, W, T):
        w, h = min(T, W - tx), min(T, H - ty)
        bb = f'{X0+tx*ps},{Y1-(ty+h)*ps},{X0+(tx+w)*ps},{Y1-ty*ps}'
        q = {'bbox': bb, 'bboxSR': EPSG, 'imageSR': EPSG, 'size': f'{w},{h}', 'format': 'tiff', 'pixelType': 'U8', 'bandIds': '0,1,2,3', 'interpolation': 'RSP_BilinearInterpolation', 'f': 'image'}
        fn = f'{out}_tiles/{ty}_{tx}.tif'
        for attempt in range(6):
            r = subprocess.run(['curl', '-s', '-m', '300', '-o', fn, '-w', '%{http_code}', B + '?' + urllib.parse.urlencode(q)], capture_output=True, text=True)
            try:
                a = tifffile.imread(fn)
                if a.shape[0] == 4: a = np.moveaxis(a, 0, -1)
                if a.shape[:2] == (h, w): break
            except Exception: pass
            print('retry', fn, r.stdout); time.sleep(5)
        else: sys.exit('failed ' + fn)
        full[ty:ty+h, tx:tx+w] = a[..., :4]
        print(fn, a.shape, a.mean(axis=(0, 1)))
np.savez(out, img=full, X0=X0, Y1=Y1, ps=ps)
