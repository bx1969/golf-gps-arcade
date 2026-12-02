# download OpenStreetMap data for a lat/lon box from the OSM API in 0.008-degree tiles (the API caps each request)
import subprocess, os, sys
out = sys.argv[1]; la0, la1, lo0, lo1 = map(float, sys.argv[2:6])
os.makedirs(out, exist_ok=True)
st, i, la = 0.008, 0, la0
while la < la1:
    lo = lo0
    while lo < lo1:
        b = f"{lo:.4f},{la:.4f},{min(lo + st, lo1):.4f},{min(la + st, la1):.4f}"
        fn = f"{out}/t{i:02d}.xml"
        if not os.path.exists(fn) or os.path.getsize(fn) < 1000:
            r = subprocess.run(['curl', '-s', '-m', '120', '-o', fn, '-w', '%{http_code}', f'https://api.openstreetmap.org/api/0.6/map?bbox={b}'], capture_output=True, text=True)
            print(fn, b, r.stdout)
        i += 1; lo += st
    la += st
