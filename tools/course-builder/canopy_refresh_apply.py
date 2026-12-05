import json, numpy as np
from pyproj import Transformer
P = '/home/claude/golf-gps-arcade/public/data/hearthstone-country-club-wolf-corner.json'
z = np.load('wc.npz'); X0, Y1, ps = float(z['X0']), float(z['Y1']), float(z['ps']); M = np.load('mask.npy')
tr = Transformer.from_crs(4326, 26915, always_xy=True)
d = json.load(open(P))
for h in d['holes']:
    t = h['trees']; rows = t['rows']; W, H = len(rows[0]), len(rows); b0, b1, b2, b3 = t['bbox']; sub = 8
    lo = b0 + (np.arange(W * sub) + .5) / (W * sub) * (b2 - b0); la = b3 - (np.arange(H * sub) + .5) / (H * sub) * (b3 - b1)
    LO, LA = np.meshgrid(lo, la); x, y = tr.transform(LO.ravel(), LA.ravel())
    c = ((np.asarray(x) - X0) / ps).astype(int); r = ((Y1 - np.asarray(y)) / ps).astype(int)
    ok = (c >= 0) & (c < M.shape[1]) & (r >= 0) & (r < M.shape[0])
    v = np.zeros(c.shape, bool); v[ok] = M[r[ok], c[ok]]
    frac = v.reshape(H, sub, W, sub).mean(axis=(1, 3))
    before = sum(row.count('T') for row in rows)
    t['rows'] = [''.join('T' if (rows[i][j] == 'T' or frac[i, j] >= 0.45) else '_' for j in range(W)) for i in range(H)]
    print(h['num'], before, '->', sum(row.count('T') for row in t['rows']))
json.dump(d, open(P, 'w'), separators=(',', ':'))
