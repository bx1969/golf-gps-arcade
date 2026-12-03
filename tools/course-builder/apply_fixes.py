#!/usr/bin/env python3
"""Apply a course's recorded fixes to its built package.

    python3 apply_fixes.py <course-id> [--data public/data] [--fixes tools/course-builder/fixes]

Fixes live in fixes/<course-id>.json, one entry per correction, so they survive a rebuild of the course
(auto_build.py runs this after building) and record where each came from (usually a player's report):

    {"course": "memorial-park-golf-course",
     "fixes": [{"id": "r1a2b3c", "kind": "building_remove", "lat": 39.9496619, "lon": -85.390602,
                "note": "concrete cart path with planters, not a building", "osm": "w944425666",
                "report": {"uid": "...", "id": "..."}}]}

kinds
    building_remove  drop the building whose footprint holds the point (or the nearest one within 15 m)
    tree_remove      clear the canopy and any lone tree within r metres (default 6) of the point
    tree_add         add a lone tree there, crown radius r metres (default 4); lone trees stand even in the line of play

Every hole whose area holds the point is changed (holes overlap, so one spot can be on several).
Running it again changes nothing. Prints what it changed; exits 1 if a fix found nothing to change.
"""
import argparse, json, math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
KINDS = ('building_remove', 'tree_remove', 'tree_add')


def metres(lat):
    return 110860.0, 111320.0 * math.cos(math.radians(lat))      # metres per degree of latitude, longitude


def in_bbox(b, lat, lon, pad=0.0):                                  # bbox is [lon0, lat0, lon1, lat1]
    return b[0] - pad <= lon <= b[2] + pad and b[1] - pad <= lat <= b[3] + pad


def house_dist(h, lat, lon):
    """metres from the point to the house's rectangle (0 inside). h = [lat, lon, w, d, angle]"""
    la, lo, w, d, ang = h
    my, mx = metres(la)
    x, z = (lon - lo) * mx, -(lat - la) * my                      # game axes: x east, z south
    c, s = math.cos(-ang), math.sin(-ang)
    u, v = x * c - z * s, x * s + z * c
    du, dv = max(0.0, abs(u) - w / 2), max(0.0, abs(v) - d / 2)
    return math.hypot(du, dv)


def fix_building(hole, f):
    hs = hole.get('houses') or []
    if not hs: return 0
    dist = [house_dist(h, f['lat'], f['lon']) for h in hs]
    i = min(range(len(hs)), key=dist.__getitem__)
    if dist[i] > 15: return 0
    del hs[i]
    return 1


def fix_tree_remove(hole, f):
    r = float(f.get('r') or 6); n = 0
    my, mx = metres(f['lat'])
    lone = hole.get('lone') or []
    keep = [t for t in lone if math.hypot((t[0] - f['lat']) * my, (t[1] - f['lon']) * mx) > r + t[2]]
    n += len(lone) - len(keep); hole['lone'] = keep
    t = hole.get('trees')
    if t and t.get('rows'):
        rows = [list(row) for row in t['rows']]; TH, TW = len(rows), len(rows[0])
        x0, y0, x1, y1 = t['bbox']
        for cy in range(TH):
            lat = y1 - (cy + 0.5) / TH * (y1 - y0)
            for cx in range(TW):
                if rows[cy][cx] != 'T': continue
                lon = x0 + (cx + 0.5) / TW * (x1 - x0)
                if math.hypot((lat - f['lat']) * my, (lon - f['lon']) * mx) <= r: rows[cy][cx] = '_'; n += 1
        t['rows'] = [''.join(row) for row in rows]
    return n


def fix_tree_add(hole, f):
    r = float(f.get('r') or 4)
    my, mx = metres(f['lat'])
    lone = hole.setdefault('lone', [])
    if any(math.hypot((t[0] - f['lat']) * my, (t[1] - f['lon']) * mx) < 2 for t in lone): return 0
    lone.append([round(f['lat'], 7), round(f['lon'], 7), round(r, 1)])
    return 1


def apply(pkg, fixes, log=print):
    missed = []
    for f in fixes:
        if f.get('kind') not in KINDS: log(f"skip {f.get('id')}: unknown kind {f.get('kind')}"); continue
        changed, holes = 0, []
        for hole in pkg['holes']:
            area = (hole.get('trees') or {}).get('bbox') or hole['dem']['bbox']
            if not in_bbox(area, f['lat'], f['lon'], pad=0.0002): continue
            n = {'building_remove': fix_building, 'tree_remove': fix_tree_remove, 'tree_add': fix_tree_add}[f['kind']](hole, f)
            if n: changed += n; holes.append(hole['num'])
        log(f"{f.get('id')}: {f['kind']} at {f['lat']:.6f},{f['lon']:.6f} -> " + (f"{changed} change(s) on hole(s) {holes}" if changed else 'nothing to change'))
        if not changed: missed.append(f)
    return missed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('course')
    ap.add_argument('--data', default=os.path.join(ROOT, 'public', 'data'))
    ap.add_argument('--fixes', default=os.path.join(HERE, 'fixes'))
    ap.add_argument('--only', help='apply just this fix id')
    a = ap.parse_args()
    fx_path = os.path.join(a.fixes, a.course + '.json')
    if not os.path.exists(fx_path): print('no fixes for', a.course); return 0
    fixes = json.load(open(fx_path))['fixes']
    if a.only: fixes = [f for f in fixes if f.get('id') == a.only]
    path = os.path.join(a.data, a.course + '.json')
    pkg = json.load(open(path))
    missed = apply(pkg, fixes)
    json.dump(pkg, open(path, 'w'), separators=(',', ':'))
    return 1 if a.only and missed else 0


if __name__ == '__main__':
    sys.exit(main())
