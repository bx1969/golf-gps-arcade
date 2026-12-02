#!/usr/bin/env python3
"""Build a golf-gps-arcade course package (public/data/<id>.json + hole photos) from
OpenStreetMap, the USGS 3DEP 1 m lidar DEM and NAIP aerial imagery.

Usage: build_course.py config.json

The config names the OSM extract (osm_merge.py output), the DEM (fetch_dem.py output), the NAIP
mosaic (fetch_naip.py output), which OSM hole lines make up the course, and the scorecard.
"""
import json, math, sys, os
import numpy as np, cv2
from scipy import ndimage
from PIL import Image
from pyproj import Transformer
from shapely.geometry import Polygon, LineString, Point, box, MultiPolygon
from shapely.ops import split, unary_union
from shapely import affinity

CFG = json.load(open(sys.argv[1]))
OUT_JSON, PHOTO_DIR = CFG['out_json'], CFG['photo_dir']
EPSG = CFG.get('utm_epsg', 26917)   # the UTM zone the DEM and NAIP were fetched in (26917 = NAD83 / UTM 17N)
TO_UTM = Transformer.from_crs(4326, EPSG, always_xy=True)
TO_LL = Transformer.from_crs(EPSG, 4326, always_xy=True)
YD = 1.0936

# ------------------------------------------------------------------ inputs
osm = json.load(open(CFG['osm']))
NODES, WAYS, RELS = osm['nodes'], osm['ways'], osm['rels']
dem_npz = np.load(CFG['dem']); DEM, DX0, DY1 = dem_npz['z'], float(dem_npz['X0']), float(dem_npz['Y1'])
naip_npz = np.load(CFG['naip']); NAIP, NX0, NY1, NPS = naip_npz['img'], float(naip_npz['X0']), float(naip_npz['Y1']), float(naip_npz['ps'])

def utm(lat, lon): return TO_UTM.transform(lon, lat)
def way_ll(wid):
    w = WAYS.get(wid)
    if not w: return None
    pts = [NODES[n] for n in w['nodes'] if n in NODES]
    return pts if len(pts) == len(w['nodes']) else None   # incomplete way: skip

def r7(v): return round(v, 7)
def llpt(p): return [r7(p[0]), r7(p[1])]

def assemble_rings(way_ids):
    """join member ways into closed rings (lists of node ids)"""
    segs = [list(WAYS[w]['nodes']) for w in way_ids if w in WAYS and way_ll(w)]
    rings = []
    while segs:
        cur = segs.pop(0)
        changed = True
        while cur[0] != cur[-1] and changed:
            changed = False
            for i, s in enumerate(segs):
                if s[0] == cur[-1]: cur += s[1:]
                elif s[-1] == cur[-1]: cur += s[::-1][1:]
                elif s[-1] == cur[0]: cur = s[:-1] + cur
                elif s[0] == cur[0]: cur = s[::-1][:-1] + cur
                else: continue
                segs.pop(i); changed = True; break
        if cur[0] == cur[-1] and len(cur) >= 4: rings.append([NODES[n] for n in cur])
    return rings

# ------------------------------------------------------------------ OSM features
GOLF_POLY = {'green': 'green', 'fairway': 'fairway', 'tee': 'tee', 'bunker': 'bunker', 'water_hazard': 'water_hazard',
             'lateral_water_hazard': 'water_hazard', 'rough': 'fairway_cut'}
def kind_of(t):
    g = t.get('golf')
    if g in GOLF_POLY: return GOLF_POLY[g]
    if t.get('natural') == 'water' or t.get('water') or t.get('landuse') in ('reservoir', 'basin'): return 'water_hazard'
    if t.get('natural') == 'sand' and t.get('golf') is None: return None
    if 'building' in t: return 'building'
    return None

polys = []   # {k, rings:[outer ring ll], holes:[inner rings ll], lv}
rel_members = {}
for rid, r in RELS.items():
    t = r['tags']
    if t.get('type') != 'multipolygon': continue
    k = kind_of(t)
    if not k: continue
    outers = [m[1] for m in r['members'] if m[0] == 'way' and m[2] in ('outer', '')]
    inners = [m[1] for m in r['members'] if m[0] == 'way' and m[2] == 'inner']
    for w in outers + inners: rel_members.setdefault(w, set()).add(k)
    orings, irings = assemble_rings(outers), assemble_rings(inners)
    for o in orings:
        po = Polygon([(p[1], p[0]) for p in o])
        hs = [i for i in irings if po.contains(Point(i[0][1], i[0][0]))]
        polys.append({'k': k, 'ring': o, 'holes': hs, 'lv': t.get('building:levels'), 'src': 'r' + rid})
    if not orings and irings and k == 'fairway':   # inner-only relation (cuts in a fairway mapped elsewhere)
        for i in irings: polys.append({'k': 'fairway_cut', 'ring': i, 'holes': [], 'src': 'r' + rid})
for wid, w in WAYS.items():
    t = w['tags']; k = kind_of(t)
    if not k or w['nodes'][0] != w['nodes'][-1] or len(w['nodes']) < 4: continue
    if k in rel_members.get(wid, ()): continue          # drawn by its multipolygon (keeps islands/holes intact)
    pts = way_ll(wid)
    if pts: polys.append({'k': k, 'ring': pts, 'holes': [], 'lv': t.get('building:levels'), 'src': 'w' + wid})

# golf=rough paints rough over fairway, so keep only the patches that sit inside a fairway (rough wrapped round a whole hole would erase it)
def _poly(p): return Polygon([(q[1], q[0]) for q in p['ring']]).buffer(0)
_fw = unary_union([_poly(p) for p in polys if p['k'] == 'fairway'])
polys = [p for p in polys if p['k'] != 'fairway_cut' or _poly(p).intersection(_fw).area >= 0.5 * _poly(p).area]

lines = []   # cartpaths, roads, waterways, bridges
ROAD_W = {'motorway': 13, 'trunk': 13, 'primary': 13, 'secondary': 11, 'tertiary': 9, 'unclassified': 7, 'residential': 7.5,
          'living_street': 7.5, 'service': 4.5, 'motorway_link': 9, 'trunk_link': 9, 'primary_link': 9, 'secondary_link': 9, 'tertiary_link': 7.5}
for wid, w in WAYS.items():
    t = w['tags']; pts = None
    if t.get('golf') == 'cartpath' or (t.get('highway') in ('path', 'track') and t.get('golf') == 'cartpath'):
        pts = way_ll(wid); kind = 'cartpath'
    elif t.get('highway') in ROAD_W and t.get('area') != 'yes' and t.get('tunnel') != 'yes':
        pts = way_ll(wid); kind = 'road'
    elif t.get('waterway') in ('stream', 'ditch', 'drain', 'river', 'canal'):
        pts = way_ll(wid); kind = 'waterway'
    else: kind = None
    if kind and pts:
        lines.append({'kind': kind, 'pts': pts, 'tags': t, 'w': ROAD_W.get(t.get('highway'), 4.5)})
    if t.get('bridge') == 'yes' and t.get('highway'):
        p2 = way_ll(wid)
        if p2: lines.append({'kind': 'bridge', 'pts': p2, 'tags': t, 'w': 3.6 if t.get('highway') in ('path', 'footway', 'cycleway', 'track') else ROAD_W.get(t['highway'], 4.5)})

# club property (bounds): outer rings of the course's leisure=golf_course relation
if CFG.get('club_relation'):
    club = RELS[CFG['club_relation']]
    BOUND_RINGS = assemble_rings([m[1] for m in club['members'] if m[0] == 'way' and m[2] == 'outer'])
else:   # the course is a single closed way
    BOUND_RINGS = [r for r in [way_ll(CFG['club_way'])] if r]
print('features', len(polys), 'lines', len(lines), 'bound rings', len(BOUND_RINGS))

# hole lines
HOLES = {}
if CFG.get('hole_ways'):            # {hole number: OSM way id}, chosen by auto_build.py
    for n, wid in CFG['hole_ways'].items(): HOLES[int(n)] = {'pts': way_ll(str(wid)), 'tags': WAYS[str(wid)]['tags'], 'id': str(wid)}
else:                               # every golf=hole whose name starts with the prefix, numbered by ref
    for wid, w in WAYS.items():
        t = w['tags']
        if t.get('golf') == 'hole' and t.get('name', '').startswith(CFG['hole_prefix']):
            HOLES[int(t['ref'])] = {'pts': way_ll(wid), 'tags': t, 'id': wid}
NH = len(HOLES)
assert sorted(HOLES) == list(range(1, NH + 1)) and NH in (9, 18), sorted(HOLES)
REPORT = {'notes': [], 'greens': {}, 'synth_fairways': [], 'line_tees': []}

# ------------------------------------------------------------------ helpers in metres
class Frame:
    """local east/north metres around a hole (the same flat projection the app uses)"""
    def __init__(s, lat0, lon0): s.lat0, s.lon0, s.MX, s.MZ = lat0, lon0, 111320 * math.cos(math.radians(lat0)), 110860
    def xy(s, p): return ((p[1] - s.lon0) * s.MX, (p[0] - s.lat0) * s.MZ)
    def ll(s, x, y): return [s.lat0 + y / s.MZ, s.lon0 + x / s.MX]
def centroid_ll(ring): P = Polygon([(p[1], p[0]) for p in ring]); c = P.centroid; return [c.y, c.x]

def dem_sample(lats, lons, blur=0):
    """bilinear sample of the 1 m UTM DEM at lat/lon arrays"""
    x, y = TO_UTM.transform(lons, lats)
    src = DEM if not blur else ndimage.uniform_filter(DEM, blur)
    c = (np.asarray(x) - DX0) - 0.5; r = (DY1 - np.asarray(y)) - 0.5
    return ndimage.map_coordinates(src, [r, c], order=1, mode='nearest')
DEM_2M = ndimage.uniform_filter(DEM, 2)
def grid_ll(bbox, w, h):
    lon0, lat0, lon1, lat1 = bbox
    lons = lon0 + (np.arange(w) + 0.5) / w * (lon1 - lon0)
    lats = lat1 - (np.arange(h) + 0.5) / h * (lat1 - lat0)
    LO, LA = np.meshgrid(lons, lats)
    return LA, LO
def sample_grid(src, bbox, w, h):
    LA, LO = grid_ll(bbox, w, h)
    x, y = TO_UTM.transform(LO.ravel(), LA.ravel())
    c = (np.asarray(x) - DX0) - 0.5; r = (DY1 - np.asarray(y)) - 0.5
    return ndimage.map_coordinates(src, [r, c], order=1, mode='nearest').reshape(h, w)

# canopy mask on the NAIP grid (0.5 m): dark or textured vegetation, not water
def canopy_mask():
    im = NAIP.astype(np.float32); R, G, B, N = [im[..., i] for i in range(4)]
    ndvi = (N - R) / (N + R + 1); L = (R + G + B) / 3
    m = cv2.blur(L, (7, 7)); s = np.sqrt(np.maximum(cv2.blur(L * L, (7, 7)) - m * m, 0)); Lb = cv2.blur(L, (5, 5))
    water = (ndvi < 0.0) & (Lb < 90)
    t = ((Lb < 85) & (ndvi > 0.12)) | ((s > 16) & (ndvi > 0.05) & (Lb < 130)) | ((R > G + 8) & (s > 12) & (Lb < 140))
    t &= ~water
    t = cv2.morphologyEx(t.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    t = cv2.morphologyEx(t, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    return t.astype(bool)
CANOPY = canopy_mask()
# knock out mapped water and buildings (dark roofs and dark water read as canopy)
def burn(mask, rings, val):
    for ring in rings:
        xy = [TO_UTM.transform(p[1], p[0]) for p in ring]
        pts = np.array([[(x - NX0) / NPS, (NY1 - y) / NPS] for x, y in xy], np.int32)
        cv2.fillPoly(mask, [pts], val)
ko = np.zeros(CANOPY.shape, np.uint8)
burn(ko, [p['ring'] for p in polys if p['k'] == 'water_hazard'], 1)
burn(ko, [h for p in polys if p['k'] == 'water_hazard' for h in p['holes']], 0)   # islands keep their trees
burn(ko, [p['ring'] for p in polys if p['k'] in ('building', 'green', 'bunker')], 1)
CANOPY &= ~ko.astype(bool)
LAB, NLAB = ndimage.label(CANOPY)
AREA = ndimage.sum(np.ones_like(LAB), LAB, index=np.arange(NLAB + 1)) * NPS * NPS
print('canopy', CANOPY.mean(), 'blobs', NLAB)

def naip_frac(mask, bbox, w, h):
    """fraction of mask inside each cell of a w x h lon/lat grid"""
    sub = 8
    LA, LO = grid_ll(bbox, w * sub, h * sub)
    x, y = TO_UTM.transform(LO.ravel(), LA.ravel())
    c = np.clip(((np.asarray(x) - NX0) / NPS).astype(int), 0, mask.shape[1] - 1)
    r = np.clip(((NY1 - np.asarray(y)) / NPS).astype(int), 0, mask.shape[0] - 1)
    v = mask[r, c].reshape(h, sub, w, sub).mean(axis=(1, 3))
    return v

def naip_rgb(bbox, w, h):
    LA, LO = grid_ll(bbox, w, h)
    x, y = TO_UTM.transform(LO.ravel(), LA.ravel())
    c = (np.asarray(x) - NX0) / NPS - 0.5; r = (NY1 - np.asarray(y)) / NPS - 0.5
    out = np.stack([ndimage.map_coordinates(NAIP[..., b].astype(np.float32), [r, c], order=1, mode='nearest') for b in range(3)], -1)
    return np.clip(out.reshape(h, w, 3), 0, 255).astype(np.uint8)

# ------------------------------------------------------------------ per hole
def bbox_ll(pts, F, margin):
    xs, ys = zip(*[F.xy(p) for p in pts])
    a, b = F.ll(min(xs) - margin, min(ys) - margin), F.ll(max(xs) + margin, max(ys) + margin)
    return [r7(a[1]), r7(a[0]), r7(b[1]), r7(b[0])]

def any_in(pts, bb):
    return any(bb[0] <= p[1] <= bb[2] and bb[1] <= p[0] <= bb[3] for p in pts)
def ring_hits(ring, bb):
    if any_in(ring, bb): return True
    try: return Polygon([(p[1], p[0]) for p in ring]).intersects(box(*bb))
    except Exception: return False

def split_holes(ring, holes):
    """break a polygon with holes into hole-free pieces (the app fills every ring, so an island must not sit inside one)"""
    P = Polygon([(p[1], p[0]) for p in ring], [[(q[1], q[0]) for q in h] for h in holes]).buffer(0)
    out, todo = [], [P]
    while todo:
        g = todo.pop()
        if g.is_empty: continue
        if isinstance(g, MultiPolygon): todo += list(g.geoms); continue
        if not g.interiors: out.append(g); continue
        hc = Polygon(g.interiors[0]).centroid; x0, y0, x1, y1 = g.bounds
        cut = LineString([(hc.x, y0 - 1), (hc.x, y1 + 1)])
        todo += list(split(g, cut).geoms)
    return [[[r7(y), r7(x)] for x, y in g.exterior.coords] for g in out if g.area > 0]

def clip_ring(ring, bb, pad_deg):
    """big polygons (lakes, marsh) cut down to the hole's box so the package stays small"""
    P = Polygon([(p[1], p[0]) for p in ring]).buffer(0)
    g = P.intersection(box(bb[0] - pad_deg, bb[1] - pad_deg, bb[2] + pad_deg, bb[3] + pad_deg))
    gs = list(g.geoms) if hasattr(g, 'geoms') else [g]
    return [[[r7(y), r7(x)] for x, y in q.exterior.coords] for q in gs if isinstance(q, Polygon) and q.area > 0]

def min_rect(ring, F):
    P = Polygon([F.xy(p) for p in ring]); R = P.minimum_rotated_rectangle
    c = list(R.exterior.coords)[:4]
    e1 = (c[1][0] - c[0][0], c[1][1] - c[0][1]); e2 = (c[2][0] - c[1][0], c[2][1] - c[1][1])
    l1, l2 = math.hypot(*e1), math.hypot(*e2)
    if l2 > l1: e1, e2, l1, l2 = e2, e1, l2, l1
    ang = math.atan2(e1[1], e1[0])
    if ang > math.pi / 2: ang -= math.pi
    if ang < -math.pi / 2: ang += math.pi
    cc = R.centroid
    return F.ll(cc.x, cc.y), l1, l2, ang, P.area

def path_yards(tee_xy, line_xy, green_xy):
    """tee -> the hole line's turning points still ahead of the tee -> centre of the green"""
    mids = line_xy[1:-1]; i = 0
    while i < len(mids):   # skip turning points the tee is already past
        a = line_xy[i]; b = mids[i]
        if (b[0] - tee_xy[0]) * (b[0] - a[0]) + (b[1] - tee_xy[1]) * (b[1] - a[1]) > 0: break
        i += 1
    path = [tee_xy] + mids[i:] + [green_xy]
    return sum(math.dist(path[k], path[k + 1]) for k in range(len(path) - 1)) * YD

def point_along(line_xy, s):
    """point s metres along the hole line from its start (negative: behind the start, along the first leg)"""
    if s <= 0:
        a, b = line_xy[0], line_xy[1]; L = math.dist(a, b)
        return (a[0] + (a[0] - b[0]) / L * -s, a[1] + (a[1] - b[1]) / L * -s)
    for k in range(len(line_xy) - 1):
        a, b = line_xy[k], line_xy[k + 1]; L = math.dist(a, b)
        if s <= L: return (a[0] + (b[0] - a[0]) * s / L, a[1] + (b[1] - a[1]) * s / L)
        s -= L
    return line_xy[-1]

TEESETS = ['back', 'middle', 'forward', 'short']
course_tot = {k: 0 for k in TEESETS}
os.makedirs(PHOTO_DIR, exist_ok=True)
holes_out, green_flags = [], 0
for num in range(1, NH + 1):
    H = HOLES[num]; hl = H['pts']; card = CFG['scorecard'][num - 1]
    F = Frame(hl[0][0], hl[0][1])
    hxy = [F.xy(p) for p in hl]
    # our green: the one nearest the end of the hole line
    greens = [p for p in polys if p['k'] == 'green']
    gpoly = min(greens, key=lambda p: Polygon([F.xy(q) for q in p['ring']]).distance(Point(hxy[-1])))
    gP = Polygon([F.xy(q) for q in gpoly['ring']]); gc = gP.centroid; gxy = (gc.x, gc.y)
    gc_vert = [sum(F.xy(q)[0] for q in gpoly['ring'][:-1]) / (len(gpoly['ring']) - 1), sum(F.xy(q)[1] for q in gpoly['ring'][:-1]) / (len(gpoly['ring']) - 1)]

    # ---- tee positions for each tee set, inside this hole's mapped tee boxes
    aim = next((q for q in hxy[1:] if math.hypot(*q) >= 50), hxy[-1])     # direction of play off the tee
    ux, uy = aim; L = math.hypot(ux, uy); ux /= L; uy /= L
    total = sum(math.dist(hxy[k], hxy[k + 1]) for k in range(len(hxy) - 1))
    other_tees = [Point(HOLES[m]['pts'][0][1], HOLES[m]['pts'][0][0]) for m in HOLES if m != num]
    def tee_leg(m):   # a hole's tee-shot line in this frame: from 80 m behind its start to its first aiming point
        q = [F.xy(p) for p in HOLES[m]['pts']]; a = next((v for v in q[1:] if math.dist(v, q[0]) >= 50), q[-1])
        L_ = math.dist(a, q[0]) or 1; u = ((a[0] - q[0][0]) / L_, (a[1] - q[0][1]) / L_)
        return LineString([(q[0][0] - u[0] * 80, q[0][1] - u[1] * 80), a])
    legs = {m: tee_leg(m) for m in HOLES}
    cands = []
    for p in polys:
        if p['k'] != 'tee': continue
        TP = Polygon([F.xy(q) for q in p['ring']])
        if not TP.is_valid: TP = TP.buffer(0)
        c = TP.centroid; along = c.x * ux + c.y * uy; lat = abs(-c.x * uy + c.y * ux)
        if along < -220 or along > min(200, total * 0.55) or lat > 25 + max(0, -along) * 0.2: continue
        # a box sitting at another hole's start belongs to that hole
        mine = math.hypot(c.x, c.y)
        if any(math.dist(F.xy((o.y, o.x)), (c.x, c.y)) < min(40, mine) for o in other_tees): continue
        # a box lined up with another hole's tee shot is that hole's
        if min(legs[m].distance(c) for m in HOLES if m != num) < legs[num].distance(c) - 2: continue
        x0, y0, x1, y1 = TP.bounds
        for xx in np.arange(x0 + 0.5, x1, 1.0):
            for yy in np.arange(y0 + 0.5, y1, 1.0):
                pt = Point(xx, yy)
                if TP.contains(pt): cands.append((xx, yy, TP.exterior.distance(pt)))
    tees = {}
    yds = dict(card.get('yds') or {})
    if any(yds.get(k) is None for k in TEESETS):
        # no scorecard yardage: spread the four sets over this hole's own tee boxes, longest to shortest
        cy = sorted({round(path_yards((xx, yy), hxy, gxy)) for xx, yy, _ in cands}) or [round(path_yards(hxy[0], hxy, gxy))]
        # one run of boxes: walk back from the front tee and stop at the first gap over 70 yd
        run_ = [cy[0]]
        for y in cy[1:]:
            if y - run_[-1] > 70: break
            run_.append(y)
        cy = run_; hi, lo = max(cy), min(cy)
        if hi - lo < 15: lo = hi * 0.82
        for i, k in enumerate(TEESETS):   # even steps, each moved to the nearest real tee box
            if yds.get(k) is None: want = hi - (hi - lo) * i / 3; yds[k] = round(min(cy, key=lambda y: abs(y - want)))
    for k in TEESETS:
        target = yds[k]
        best = None
        for xx, yy, inset in cands:
            y = path_yards((xx, yy), hxy, gxy)
            score = abs(y - target) - min(inset, 2.5) * 0.4
            if best is None or score < best[0]: best = (score, xx, yy, y)
        if best is None or abs(best[3] - target) > 12:
            # no mapped tee box at that distance: put the tee on the hole line at the scorecard distance
            lo_, hi_ = -250.0, total - 40
            for _ in range(60):
                mid = (lo_ + hi_) / 2; y = path_yards(point_along(hxy, mid), hxy, gxy)
                if y > target: lo_ = mid
                else: hi_ = mid
            # never in water, sand or on a green: slide along the line to the nearest dry spot
            wet = unary_union([Polygon([F.xy(q) for q in p['ring']]).buffer(3) for p in polys if p['k'] in ('water_hazard', 'bunker', 'green')
                               and any_in(p['ring'], bbox_ll(list(hl), F, 300))])
            xx, yy = point_along(hxy, mid)
            if wet.contains(Point(xx, yy)):
                # first try sideways at the same distance (a forward tee on the bank), then along the line
                a, b = point_along(hxy, mid - 1), point_along(hxy, mid + 1); dl = math.dist(a, b) or 1
                nx_, ny_ = -(b[1] - a[1]) / dl, (b[0] - a[0]) / dl
                spot = next(((xx + nx_ * o, yy + ny_ * o) for o in sorted(np.arange(-60, 60.1, 1.0), key=abs)
                             if not wet.contains(Point(xx + nx_ * o, yy + ny_ * o))), None)
                if spot is None:
                    spot = next((point_along(hxy, mid + o) for o in sorted(np.arange(-90, 90.1, 1.0), key=abs)
                                 if not wet.contains(Point(*point_along(hxy, mid + o)))), (xx, yy))
                xx, yy = spot
            y = path_yards((xx, yy), hxy, gxy)
            print(f'  hole {num} {k}: no tee box within 12 yd of {target} (best {None if best is None else round(best[3])}), placed on the line')
            REPORT['line_tees'].append(f'{num} {k}')
            best = (0, xx, yy, y)
        tees[k] = F.ll(best[1], best[2]) + [int(round(best[3]))]
        course_tot[k] += tees[k][2]

    # ---- the box: hole line + tees + green, 80 m all round
    pts = list(hl) + [t[:2] for t in tees.values()] + gpoly['ring']
    bb = bbox_ll(pts, F, 80)
    Wm, Hm = (bb[2] - bb[0]) * F.MX, (bb[3] - bb[1]) * F.MZ
    dw, dh = int(round(Wm / 2)), int(round(Hm / 2))
    Z = sample_grid(DEM_2M, bb, dw, dh)
    base = float(np.floor(Z.min() * 100) / 100)
    dem = {'bbox': bb, 'w': dw, 'h': dh, 'base': base, 'step': 0.05, 'z': np.round((Z - base) / 0.05).astype(int).tolist()}

    # ---- 1 m green grid
    gx0, gy0, gx1, gy1 = gP.bounds; side = max(gx1 - gx0, gy1 - gy0) + 32; n = int(math.ceil(side))
    cx, cy = (gx0 + gx1) / 2, (gy0 + gy1) / 2
    a, b2 = F.ll(cx - n / 2, cy - n / 2), F.ll(cx + n / 2, cy + n / 2)
    gbb = [r7(a[1]), r7(a[0]), r7(b2[1]), r7(b2[0])]
    G = sample_grid(DEM, gbb, n, n)
    gbase = float(np.floor(G.min() * 100) / 100)
    green = {'bbox': gbb, 'n': n, 'base': gbase, 'step': 0.01, 'z': np.round((G - gbase) / 0.01).astype(int).tolist()}

    # ---- green check: does the mapped outline sit on a putting surface in the lidar?
    Gs = ndimage.gaussian_filter(G, 1.2)
    gy_, gx_ = np.gradient(Gs); slope = np.hypot(gx_, gy_)
    LA, LO = grid_ll(gbb, n, n)
    inside = np.array([gP.buffer(-1.0).contains(Point(F.xy((la, lo)))) for la, lo in zip(LA.ravel(), LO.ravel())]).reshape(n, n)
    # ratio = share of the outline steeper than 8 % (no putting surface is), against 15 % of it: over 1 = the outline runs onto banks
    ratio = round(float((slope[inside] > 0.08).mean()) / 0.15, 2) if inside.sum() > 20 else 0.0
    flag = 'ok' if ratio < 0.8 else ('check' if ratio <= 1.0 else 'mismatch')
    if flag == 'mismatch': green_flags += 1
    REPORT['greens'][num] = [ratio, flag]

    # ---- canopy (4 m cells) and lone trees
    tw, th = int(Wm // 4), int(Hm // 4)
    tbb = [bb[0], r7(bb[3] - th * 4 / F.MZ), r7(bb[0] + tw * 4 / F.MX), bb[3]]
    frac = naip_frac(CANOPY, tbb, tw, th)
    rows = [''.join('T' if v >= 0.5 else '_' for v in row) for row in frac]
    lone = []
    x0u, y0u = TO_UTM.transform(bb[0], bb[1]); x1u, y1u = TO_UTM.transform(bb[2], bb[3])
    c0, c1 = int((x0u - NX0) / NPS), int((x1u - NX0) / NPS); r0, r1 = int((NY1 - y1u) / NPS), int((NY1 - y0u) / NPS)
    sub = LAB[max(0, r0):r1, max(0, c0):c1]
    for lab in np.unique(sub):
        if lab == 0: continue
        ar = AREA[lab]
        if not (12 <= ar <= 230): continue
        rr, cc = np.nonzero(sub == lab)
        if len(rr) * NPS * NPS < ar * 0.95: continue           # blob runs out of the box
        my, mx = rr.mean() + max(0, r0), cc.mean() + max(0, c0)
        rad = math.sqrt(ar / math.pi)
        # isolated: nothing else in the canopy within a ring a few metres out
        R0 = int((rad + 6) / NPS); ys, xs = int(my), int(mx)
        win = LAB[max(0, ys - R0):ys + R0, max(0, xs - R0):xs + R0]
        if np.any((win != 0) & (win != lab)): continue
        ux_, uy_ = NX0 + (mx + 0.5) * NPS, NY1 - (my + 0.5) * NPS
        lo_, la_ = TO_LL.transform(ux_, uy_)
        if not (bb[0] < lo_ < bb[2] and bb[1] < la_ < bb[3]): continue
        lone.append([r7(la_), r7(lo_), round(rad, 1)])

    # ---- layout features
    feats = []
    pad = 30 / F.MX
    for p in polys:
        if not ring_hits(p['ring'], bb): continue
        k = p['k']
        if k in ('water_hazard', 'bunker') and p['holes']:
            for piece in split_holes(p['ring'], p['holes']):
                if ring_hits(piece, bb):
                    for q in (clip_ring(piece, bb, pad) if len(piece) > 300 else [piece]): feats.append({'k': k, 'pts': q})
            continue
        rings = clip_ring(p['ring'], bb, pad) if (len(p['ring']) > 300 and k in ('water_hazard', 'fairway_cut')) else [[llpt(q) for q in p['ring']]]
        for ring in rings:
            f = {'k': k, 'pts': ring}
            if k == 'building' and p.get('lv'):
                try: f['lv'] = int(float(p['lv']))
                except ValueError: pass
            feats.append(f)
        if k == 'fairway':
            for h in p['holes']:
                if ring_hits(h, bb): feats.append({'k': 'fairway_cut', 'pts': [llpt(q) for q in h]})
    for ln in lines:
        if ln['kind'] == 'cartpath' and any_in(ln['pts'], bb): feats.append({'k': 'cartpath', 'pts': [llpt(q) for q in ln['pts']]})
    # no fairway mapped along a par 4/5: lay a 30 m corridor down the hole line, from 100 m off the back tee to short of the green
    if card['par'] > 3:
        tb_xy = F.xy(tees['back']); line = LineString([tb_xy] + hxy[1:-1] + [gxy])
        mid_line = LineString([line.interpolate(d) for d in np.linspace(100, line.length - 25, 30)])
        fw_here = [Polygon([F.xy(q) for q in f['pts']]).buffer(0) for f in feats if f['k'] == 'fairway']
        covered = sum(mid_line.intersection(P).length for P in fw_here) / mid_line.length if fw_here else 0
        if covered < 0.3:
            corridor = mid_line.buffer(15, quad_segs=8)
            for f in feats:
                if f['k'] in ('water_hazard', 'green', 'tee'): corridor = corridor.difference(Polygon([F.xy(q) for q in f['pts']]).buffer(0))
            pieces = list(corridor.geoms) if hasattr(corridor, 'geoms') else [corridor]
            for g in pieces:
                if g.area > 400:
                    g = g.simplify(0.3)
                    feats.append({'k': 'fairway', 'pts': [llpt(F.ll(x, y)) for x, y in g.exterior.coords], 'synth': 1})
            print(f'  hole {num}: fairway synthesised (mapped fairway covers {covered:.0%} of the line)')
            REPORT['synth_fairways'].append(num)
    feats.append({'k': 'hole', 'pts': [llpt(q) for q in hl]})
    roads = [{'w': ln['w'], 'pts': [llpt(q) for q in ln['pts']]} for ln in lines if ln['kind'] == 'road' and any_in(ln['pts'], bb)]
    waterways = [{'k': ln['tags']['waterway'], 'pts': [llpt(q) for q in ln['pts']]} for ln in lines if ln['kind'] == 'waterway' and any_in(ln['pts'], bb)]
    bridges = [{'w': ln['w'], 'pts': [llpt(q) for q in ln['pts']]} for ln in lines if ln['kind'] == 'bridge' and any_in(ln['pts'], bb)]
    houses = []
    for p in polys:
        if p['k'] != 'building' or not all(bb[0] <= q[1] <= bb[2] and bb[1] <= q[0] <= bb[3] for q in p['ring']): continue
        (la_, lo_), w_, d_, ang, area = min_rect(p['ring'], F)
        if 12 <= area <= 1200: houses.append([r7(la_), r7(lo_), round(w_, 1), round(d_, 1), round(ang, 3)])
    bounds = [[llpt(q) for q in r] for r in BOUND_RINGS if ring_hits(r, bb)]

    # ---- aerial photo of the box (0.6 m/px)
    pw, ph = int(round(Wm / 0.6)), int(round(Hm / 0.6))
    Image.fromarray(naip_rgb(bb, pw, ph)).save(f"{PHOTO_DIR}/{CFG['id']}-{num}.jpg", quality=78, optimize=True)

    holes_out.append({'num': num, 'par': card['par'], 'hcp': card['hcp'], 'name': card.get('name'),
                      'dem': dem, 'green': green, 'trees': {'bbox': tbb, 'rows': rows}, 'feats': feats, 'roads': roads,
                      'houses': houses, 'waterways': waterways, 'bridges': bridges, 'lone': lone, 'bounds': bounds,
                      'tees': tees, 'lidar': CFG['lidar'], 'greenCheck': {'ratio': ratio, 'flag': flag},
                      'photo': {'src': f"data/photo/{CFG['id']}-{num}.jpg", 'bbox': bb}})
    print(f"#{num} par{card['par']} dem {dw}x{dh} green n{n} trees {tw}x{th} ({sum(r.count('T') for r in rows)} T) lone {len(lone)} "
          f"feats {len(feats)} roads {len(roads)} houses {len(houses)} ww {len(waterways)} br {len(bridges)} bounds {len(bounds)} "
          f"tees {[(k, v[2], yds[k]) for k, v in tees.items()]} green {ratio} {flag}")

pkg = {'id': CFG['id'], 'club': CFG['club'], 'course': CFG['course'], 'holes': holes_out,
       'teeTotals': course_tot, 'lidar': CFG['lidar'], 'greenFlags': green_flags}
json.dump(pkg, open(OUT_JSON, 'w'), separators=(',', ':'))

# course card: a 3:1 aerial strip around the last green (or the spot the config names)
if CFG.get('card_out'):
    last = holes_out[-1]; gb = last['green']['bbox']
    cl = CFG.get('card') or {'lat': (gb[1] + gb[3]) / 2, 'lon': (gb[0] + gb[2]) / 2, 'w_m': 420}
    Fc = Frame(cl['lat'], cl['lon']); a, b = Fc.ll(-cl['w_m'] / 2, -cl['w_m'] / 6), Fc.ll(cl['w_m'] / 2, cl['w_m'] / 6)
    Image.fromarray(naip_rgb([a[1], a[0], b[1], b[0]], 928, 309)).save(CFG['card_out'], quality=86)
if CFG.get('report'):
    REPORT.update({'teeTotals': course_tot, 'greenFlags': green_flags, 'holes': NH, 'par': sum(h['par'] for h in holes_out)})
    json.dump(REPORT, open(CFG['report'], 'w'), indent=1)
print('teeTotals', course_tot, 'greenFlags', green_flags, 'size', os.path.getsize(OUT_JSON))
