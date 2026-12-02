#!/usr/bin/env python3
"""QA: draw a package's layout over its hole photos (outlines, hole line, tee spots, canopy cells, lone trees)."""
import json, sys, os
from PIL import Image, ImageDraw
pkg_path, photo_dir, out_dir = sys.argv[1], sys.argv[2], sys.argv[3]
holes = [int(x) for x in sys.argv[4].split(',')] if len(sys.argv) > 4 else None
P = json.load(open(pkg_path)); os.makedirs(out_dir, exist_ok=True)
COL = {'green': (0, 255, 0), 'fairway': (120, 255, 120), 'tee': (0, 200, 255), 'bunker': (255, 255, 0), 'water_hazard': (0, 80, 255),
       'fairway_cut': (255, 120, 0), 'building': (255, 0, 0), 'cartpath': (200, 200, 200), 'hole': (255, 0, 255)}
TC = {'back': (0, 0, 0), 'middle': (0, 0, 255), 'forward': (255, 255, 255), 'short': (0, 160, 0)}
for h in P['holes']:
    if holes and h['num'] not in holes: continue
    im = Image.open(f"{photo_dir}/{P['id']}-{h['num']}.jpg").convert('RGB'); W, H = im.size
    bx0, by0, bx1, by1 = h['photo']['bbox']
    px = lambda la, lo: ((lo - bx0) / (bx1 - bx0) * W, (by1 - la) / (by1 - by0) * H)
    d = ImageDraw.Draw(im, 'RGBA')
    t = h['trees']; tb = t['bbox']; TW, TH = len(t['rows'][0]), len(t['rows'])
    for j, row in enumerate(t['rows']):
        for i, ch in enumerate(row):
            if ch == 'T':
                a = px(tb[3] - j / TH * (tb[3] - tb[1]), tb[0] + i / TW * (tb[2] - tb[0])); b = px(tb[3] - (j + 1) / TH * (tb[3] - tb[1]), tb[0] + (i + 1) / TW * (tb[2] - tb[0]))
                d.rectangle([a, b], fill=(255, 0, 255, 40))
    for f in h['feats']:
        rings = f['pts'] if isinstance(f['pts'][0][0], list) else [f['pts']]
        for r in rings:
            pts = [px(*p) for p in r]
            if f['k'] in ('cartpath', 'hole'): d.line(pts, fill=COL[f['k']] + (255,), width=3 if f['k'] == 'hole' else 1)
            else: d.line(pts + [pts[0]], fill=COL.get(f['k'], (255, 255, 255)) + (255,), width=2)
    for r in h['roads']: d.line([px(*p) for p in r['pts']], fill=(255, 80, 80, 200), width=2)
    for w in h['waterways']: d.line([px(*p) for p in w['pts']], fill=(0, 255, 255, 255), width=2)
    for la, lo, rr in h['lone']:
        x, y = px(la, lo); s = rr / 0.6; d.ellipse([x - s, y - s, x + s, y + s], outline=(255, 0, 0, 255), width=2)
    for k, (la, lo, y) in h['tees'].items():
        x, yy = px(la, lo); d.ellipse([x - 5, yy - 5, x + 5, yy + 5], fill=TC[k] + (255,), outline=(255, 0, 0, 255))
        d.text((x + 7, yy - 6), f'{k[0].upper()}{y}', fill=(255, 255, 255, 255))
    d.text((6, 6), f"#{h['num']} par {h['par']}  green {h['greenCheck']}", fill=(255, 255, 255, 255))
    im.save(f"{out_dir}/qa-{h['num']}.jpg", quality=80)
