#!/usr/bin/env python3
"""Build a requested course end to end, with no hand-made config.

  auto_build.py --osm r1783123 --name "TPC Sawgrass" --city "Ponte Vedra Beach" --state FL [--which Stadium] [--holes 18]
                --repo <checkout> --work <scratch dir>

1. reads the course outline from OpenStreetMap and picks its holes (golf=hole lines, numbered 1-9 or 1-18; at a club with
   several courses, the one named in --which, else the one whose name matches the request, else the longest 18)
2. finds the newest 1 m USGS lidar there and its flight dates, fetches OSM, the DEM and NAIP
3. asks Claude (web search) for the official scorecard and checks it against the map; if it can't be trusted the tee
   sets are spread over the mapped tee boxes instead
4. runs build_course.py into the repo, adds the course to public/data/courses.json, draws QA overlays
5. writes <work>/result.json: {"status": "ok" | "no_data" | "failed", "reason", "id", "label", "summary"}

"no_data" means the course can't be built from what's mapped (exit 0); a crash exits non-zero.
"""
import argparse, json, math, os, re, subprocess, sys, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
A = None   # the command line (set at the bottom)

class NoData(Exception): pass
def result(status, **kw):
    json.dump({'status': status, 'osm': A.osm, **kw}, open(os.path.join(A.work, 'result.json'), 'w'), indent=1)
def get(url, data=None, headers=None, timeout=120, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers or {'User-Agent': 'golf-gps-arcade course builder'})
            with urllib.request.urlopen(req, timeout=timeout) as r: return r.read()
        except Exception as e:
            if i == tries - 1: raise
            print('retry', url[:100], e); time.sleep(4 * (i + 1))
def run(*args):
    print('$', ' '.join(map(str, args)), flush=True)
    subprocess.run([sys.executable, *map(str, args)], check=True)
def slug(s): return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')
def norm(s): return re.sub(r'[^a-z0-9 ]+', ' ', (s or '').lower()).split()

# ------------------------------------------------------------------ 1. the course outline and its holes
def outline():
    kind, oid = {'r': 'relation', 'w': 'way'}[A.osm[0]], A.osm[1:]
    root = ET.fromstring(get(f'https://api.openstreetmap.org/api/0.6/{kind}/{oid}/full'))
    nodes = {n.get('id'): (float(n.get('lat')), float(n.get('lon'))) for n in root.iter('node')}
    ways = {w.get('id'): [x.get('ref') for x in w.findall('nd')] for w in root.iter('way')}
    if kind == 'way': ids = [oid]
    else: ids = [m.get('ref') for m in root.find('relation').findall('member') if m.get('type') == 'way' and m.get('role') in ('outer', '')]
    pts = [nodes[n] for w in ids for n in ways.get(w, []) if n in nodes]
    if not pts: raise NoData('the course outline is missing from OpenStreetMap')
    with open(os.path.join(A.work, 'outline.xml'), 'wb') as f: f.write(ET.tostring(root))
    return pts, [[nodes[n] for n in ways[w] if n in nodes] for w in ids if w in ways]

def pick_holes(osm, rings):
    from shapely.geometry import Point, LineString
    from shapely.ops import unary_union, polygonize
    polys = list(polygonize(unary_union([LineString([(p[1], p[0]) for p in r]) for r in rings if len(r) > 1])))
    area = unary_union(polys).buffer(0.0006) if polys else None   # ~60 m slack: holes are often mapped to the fence line
    N = osm['nodes']; groups = {}
    for wid, w in osm['ways'].items():
        t = w['tags']
        if t.get('golf') != 'hole': continue
        pts = [N[n] for n in w['nodes'] if n in N]
        if len(pts) < 2 or (area is not None and not any(area.contains(Point(p[1], p[0])) for p in pts)): continue
        name = t.get('name', '')
        num = t.get('ref') or (re.findall(r'\d+', name) or [None])[-1]
        try: num = int(str(num).strip())
        except (TypeError, ValueError): continue
        key = re.sub(r'\b(hole|no\.?|#)\b', ' ', re.sub(r'\d+', ' ', name), flags=re.I)
        key = ' '.join(key.split()).strip(' -·,') or t.get('golf:course:name', '')
        L = sum(math.dist((pts[i][0] * 110860, pts[i][1] * 96000), (pts[i + 1][0] * 110860, pts[i + 1][1] * 96000)) for i in range(len(pts) - 1))
        groups.setdefault(key, {}).setdefault(num, []).append((wid, L, t))
    cands = []
    for key, g in groups.items():
        for n in (18, 9):
            if all(len(g.get(i, [])) == 1 for i in range(1, n + 1)) and (n == 18 or not all(len(g.get(i, [])) == 1 for i in range(10, 19))):
                ways = {i: g[i][0][0] for i in range(1, n + 1)}
                cands.append({'key': key, 'n': n, 'ways': ways, 'len': sum(g[i][0][1] for i in range(1, n + 1)),
                              'par': [g[i][0][2].get('par') for i in range(1, n + 1)], 'hcp': [g[i][0][2].get('handicap') for i in range(1, n + 1)]})
                break
    if not cands:
        found = sum(len(v) for g in groups.values() for v in g.values())
        raise NoData(f'the holes aren\'t mapped as numbered golf=hole lines in OpenStreetMap ({found} found)' if found else 'no holes are mapped in OpenStreetMap')
    want = set(norm(A.which)) or set()
    namew = set(norm(A.name))
    def score(c):
        kw = set(norm(c['key']))
        return (bool(want and kw and want <= kw | namew), bool(kw and kw & want), bool(kw and kw <= namew),
                A.holes == c['n'], c['n'] == 18, c['len'])
    cands.sort(key=score, reverse=True)
    return cands[0], cands

# ------------------------------------------------------------------ 2. lidar
def lidar_at(lat, lon):
    q = urllib.parse.urlencode({'where': '1=1', 'geometry': f'{lon},{lat}', 'geometryType': 'esriGeometryPoint', 'inSR': 4326,
                                'spatialRel': 'esriSpatialRelIntersects', 'outFields': 'Name,title,AcquisitionDate', 'returnGeometry': 'false', 'f': 'json'})
    feats = json.loads(get('https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/query?' + q))['features']
    one_m = [f['attributes'] for f in feats if str(f['attributes'].get('title') or '').startswith('USGS 1 Meter')]
    if not one_m: raise NoData('there is no 1 m USGS lidar elevation here yet')
    best = max(one_m, key=lambda a: a.get('AcquisitionDate') or 0)
    month = lambda ms: datetime.fromtimestamp(ms / 1000, timezone.utc).strftime('%Y-%m')
    project, frm = best['Name'], None; to = month(best['AcquisitionDate']) if best.get('AcquisitionDate') else None
    try:   # flight dates of the work unit (WESM); the DEM catalogue only has the project's end date
        q = urllib.parse.urlencode({'geometry': f'{lon},{lat}', 'geometryType': 'esriGeometryPoint', 'inSR': 4326, 'spatialRel': 'esriSpatialRelIntersects',
                                    'outFields': 'project,workunit,collect_start,collect_end', 'returnGeometry': 'false', 'f': 'json'})
        wu = [f['attributes'] for f in json.loads(get('https://index.nationalmap.gov/arcgis/rest/services/3DEPElevationIndex/MapServer/8/query?' + q, tries=2))['features']]
        wu = [a for a in wu if a.get('project') == project and a.get('collect_start')] or [a for a in wu if a.get('collect_start')]
        if wu:
            a = max(wu, key=lambda a: a['collect_end'] or 0); frm, to = month(a['collect_start']), month(a['collect_end'] or a['collect_start'])
    except Exception as e: print('WESM lookup failed:', e)
    return {'project': project, 'from': frm or to, 'to': to}

# ------------------------------------------------------------------ 3. scorecard
TEESETS = ['back', 'middle', 'forward', 'short']
def ask_claude(course_desc, n, pars):
    key = os.environ.get('ANTHROPIC_API_KEY')
    if not key: print('no ANTHROPIC_API_KEY: skipping the scorecard search'); return None
    prompt = f"""Find the official scorecard for {course_desc}. It has {n} holes; the map gives these pars, hole 1 first: {pars}.
Use the club's own site or its published scorecard PDF if you can; otherwise a well-known golf course directory.
Reply with only this JSON, no other text:
{{"found": true or false, "source_url": "...", "holes": [{{"par": 4, "hcp": 11}}, ... one per hole, hole 1 first],
  "tees": [{{"name": "Blue", "yards": [... one per hole ...], "total": 6670}}, ...],
  "blurb": "one short factual line about the course for a course card, under 70 characters"}}
List only real single tee sets (leave out combo or blended tees and ladies' duplicates of the same yardages). Use hcp null when the card has no handicaps.
Give found false if you can't find this exact course's card."""
    msgs = [{'role': 'user', 'content': prompt}]
    for _ in range(6):
        body = json.dumps({'model': 'claude-sonnet-5-5', 'max_tokens': 8000, 'messages': msgs,
                           'tools': [{'type': 'web_search_20250305', 'name': 'web_search', 'max_uses': 8}]}).encode()
        r = json.loads(get('https://api.anthropic.com/v1/messages', data=body, timeout=300, tries=3, headers={
            'x-api-key': key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'}))
        if r.get('stop_reason') == 'pause_turn':
            msgs = msgs[:1] + [{'role': 'assistant', 'content': r['content']}]; continue
        text = ''.join(b.get('text', '') for b in r['content'] if b.get('type') == 'text')
        m = re.search(r'\{.*\}', text, re.S)
        if not m: print('scorecard: no JSON in the reply'); return None
        try: return json.loads(m.group(0))
        except ValueError: print('scorecard: bad JSON'); return None
    return None

def check_card(card, n, osm_pars, line_yds):
    """the card is used only if it is internally consistent and agrees with the map"""
    why = []
    if not card or not card.get('found'): return None, 'no scorecard found'
    holes, tees = card.get('holes') or [], [t for t in card.get('tees') or [] if len(t.get('yards') or []) == n]
    if len(holes) != n: why.append(f'{len(holes)} holes on the card')
    if not tees: why.append('no tee set with a yardage for every hole')
    for t in tees:
        if t.get('total') and abs(sum(t['yards']) - t['total']) > 3: why.append(f"{t.get('name')} yardages don't add up to its total")
    if holes and osm_pars and sum(1 for a, b in zip(osm_pars, holes) if a and str(a) != str(b.get('par'))) > 1: why.append("pars don't match the map")
    if tees:
        back = max(tees, key=lambda t: sum(t['yards']))['yards']
        off = [i + 1 for i, (y, L) in enumerate(zip(back, line_yds)) if L and not (0.75 * L <= y <= 1.3 * L)]
        if len(off) > 2: why.append(f'yardages far from the mapped hole lengths on holes {off}')
    if why: return None, '; '.join(why)
    tees = sorted(tees, key=lambda t: -sum(t['yards']))
    if len(tees) <= 4: pick = (tees + [tees[-1]] * 4)[:4] if len(tees) < 4 else tees
    else:  # back = longest, short = shortest, middle / forward = nearest a third and two thirds of the way down
        tot = [sum(t['yards']) for t in tees]; hi, lo = tot[0], tot[-1]
        near = lambda f: min(tees[1:-1], key=lambda t: abs(sum(t['yards']) - (hi - (hi - lo) * f)))
        pick = [tees[0], near(1 / 3), near(2 / 3), tees[-1]]
        if pick[1] is pick[2]: pick[2] = tees[[id(t) for t in tees].index(id(pick[1])) + 1]
    return {'holes': holes, 'sets': dict(zip(TEESETS, pick)), 'source': card.get('source_url'), 'blurb': card.get('blurb')}, None

# ------------------------------------------------------------------ main
def main():
    pts, rings = outline()
    la = [p[0] for p in pts]; lo = [p[1] for p in pts]
    pad_la, pad_lo = 400 / 110860, 400 / (111320 * math.cos(math.radians(sum(la) / len(la))))
    box = (min(la) - pad_la, max(la) + pad_la, min(lo) - pad_lo, max(lo) + pad_lo)
    if (box[1] - box[0]) * 110860 > 6000 or (box[3] - box[2]) * 111320 * math.cos(math.radians(box[0])) > 6000:
        raise NoData('the mapped course area is too large to build in one piece')
    clat, clon = (min(la) + max(la)) / 2, (min(lo) + max(lo)) / 2
    lidar = lidar_at(clat, clon)                       # fails fast before the big downloads
    epsg = 26900 + int((clon + 180) // 6) + 1          # NAD83 / UTM zone
    W = A.work; raw = os.path.join(W, 'raw'); os.makedirs(raw, exist_ok=True)
    run(os.path.join(HERE, 'fetch_osm.py'), f'{raw}/tiles', *box)
    os.replace(os.path.join(W, 'outline.xml'), f'{raw}/tiles/zz_outline.xml')
    run(os.path.join(HERE, 'osm_merge.py'), f'{raw}/tiles', f'{raw}/osm.json')
    osm = json.load(open(f'{raw}/osm.json'))
    sel, allc = pick_holes(osm, rings)
    n = sel['n']
    multi = len({c['key'] for c in allc}) > 1
    print('holes:', sel['key'] or '(unnamed)', n, 'of', [(c['key'], c['n']) for c in allc])

    # greens at the end of the hole lines
    from shapely.geometry import Polygon, Point
    N = osm['nodes']
    greens = [Polygon([(N[x][1], N[x][0]) for x in w['nodes'] if x in N]) for w in osm['ways'].values()
              if w['tags'].get('golf') == 'green' and len(w['nodes']) > 3]
    line_yds, missing = [], []
    for i in range(1, n + 1):
        hp = [N[x] for x in osm['ways'][sel['ways'][i]]['nodes'] if x in N]
        end = Point(hp[-1][1], hp[-1][0])
        if not any(g.distance(end) < 0.0004 for g in greens): missing.append(i)
        mx = 111320 * math.cos(math.radians(hp[0][0]))   # one east-west scale for the whole line (a per-point scale adds phantom length)
        line_yds.append(sum(math.dist((hp[k][0] * 110860, hp[k][1] * mx), (hp[k + 1][0] * 110860, hp[k + 1][1] * mx)) for k in range(len(hp) - 1)) * 1.0936)
    if missing: raise NoData(f"no green is mapped at the end of hole {', '.join(map(str, missing))}")

    # scorecard
    course_name = sel['key'] if multi else (A.which or '')
    desc = f"the {course_name + ' course' if course_name else 'golf course'} at {A.name}" + (f" in {A.city}, {A.state}" if A.city or A.state else '')
    try: raw_card = ask_claude(desc, n, sel['par'])
    except Exception as e: print('scorecard search failed:', e); raw_card = None
    card, why = check_card(raw_card, n, sel['par'], line_yds)
    print('scorecard:', 'used ' + str(card['source']) if card else 'not used — ' + why)
    if raw_card and raw_card.get('found'):   # what Claude found, for checking a rejection
        print('  found:', raw_card.get('source_url'), '| pars', [h.get('par') for h in raw_card.get('holes') or []],
              '|', ', '.join(f"{t.get('name')} {sum(t.get('yards') or [])}" for t in raw_card.get('tees') or []))
        print('  map hole-line yards:', [round(y) for y in line_yds])
        if not card: why += f" (card found at {raw_card.get('source_url')})"
    holes_cfg = []
    for i in range(n):
        osm_par = sel['par'][i]; ch = card['holes'][i] if card else {}
        par = int(osm_par) if osm_par and str(osm_par).isdigit() else ch.get('par') or (3 if line_yds[i] < 250 else 4 if line_yds[i] < 480 else 5)
        hcp = ch.get('hcp') if card and ch.get('hcp') else (int(sel['hcp'][i]) if sel['hcp'][i] and str(sel['hcp'][i]).isdigit() else 0)
        yds = {k: card['sets'][k]['yards'][i] for k in TEESETS} if card else None
        holes_cfg.append({'par': int(par), 'hcp': int(hcp), 'name': None, 'yds': yds})

    # ids and labels
    repo = A.repo; courses_path = os.path.join(repo, 'public/data/courses.json')
    courses = json.load(open(courses_path))
    if any(c.get('osm') == A.osm and (not multi or c.get('course', '').lower().startswith(course_name.lower())) for c in courses):
        raise NoData('this course is already on the site')
    club = A.name; course = (course_name.title() if course_name and course_name.islower() else course_name) if multi else ''
    cid = slug(club + (' ' + course if course else ''))
    while any(c['id'] == cid for c in courses): cid += '-2'

    run(os.path.join(HERE, 'fetch_dem.py'), f'{raw}/dem', lidar['project'], *box, epsg)
    run(os.path.join(HERE, 'fetch_naip.py'), f'{raw}/naip', 0.5, *box, epsg)
    cfg = {'id': cid, 'club': club, 'course': course, 'osm': f'{raw}/osm.json', 'dem': f'{raw}/dem.npz', 'naip': f'{raw}/naip.npz',
           'club_relation': A.osm[1:] if A.osm[0] == 'r' else None, 'club_way': A.osm[1:] if A.osm[0] == 'w' else None, 'hole_ways': sel['ways'], 'utm_epsg': epsg, 'lidar': lidar,
           'out_json': f'{repo}/public/data/{cid}.json', 'photo_dir': f'{repo}/public/data/photo', 'card_out': f'{repo}/public/img/{cid}.jpg',
           'report': f'{W}/report.json', 'scorecard': holes_cfg,
           'scorecard_source': card['source'] if card else f'none ({why}): tee sets spread over the mapped tee boxes'}
    json.dump(cfg, open(f'{W}/{cid}.config.json', 'w'), indent=1)
    run(os.path.join(HERE, 'build_course.py'), f'{W}/{cid}.config.json')
    run(os.path.join(HERE, 'apply_fixes.py'), cid, '--data', os.path.dirname(cfg['out_json']))   # player-reported fixes survive a rebuild
    run(os.path.join(HERE, 'qa_render.py'), cfg['out_json'], cfg['photo_dir'], f'{W}/qa')
    rep = json.load(open(f'{W}/report.json'))

    entry = {'id': cid, 'label': club + (' · ' + course if course else ''), 'file': f'data/{cid}.json', 'club': club, 'course': course,
             'holes': n, 'par': rep['par'], 'lidar': lidar, 'greenFlags': rep['greenFlags'], 'teeTotals': rep['teeTotals'],
             'loc': ', '.join(x for x in (A.city, A.state) if x), 'osm': A.osm,
             'blurb': ((card or {}).get('blurb') or f'{n} holes in {A.city or A.state}').strip()[:90], 'img': True, 'lat': round(clat, 4), 'lon': round(clon, 4)}
    courses.append(entry)
    with open(courses_path, 'w', encoding='utf8') as f: f.write('[\n' + ',\n'.join(json.dumps(c, ensure_ascii=False) for c in courses) + '\n]\n')

    summary = [f"**{entry['label']}** · {entry['loc']} · {n} holes · par {rep['par']}",
               f"- Holes: OSM `golf=hole` lines" + (f" named \"{sel['key']}\"" if sel['key'] else '') + (f" (other courses here: {', '.join(sorted({c['key'] or '(unnamed)' for c in allc} - {sel['key']}))})" if multi else ''),
               f"- Lidar: {lidar['project']}, flown {lidar['from']} – {lidar['to']}",
               f"- Scorecard: {card['source'] if card else 'not used — ' + why + '. Tee sets are spread over the mapped tee boxes.'}",
               f"- Tee totals (measured): " + ' / '.join(f"{k} {v}" for k, v in rep['teeTotals'].items()),
               f"- Tees placed on the hole line (no mapped box at that distance): {', '.join(rep['line_tees']) or 'none'}",
               f"- Fairways synthesised (none mapped): {', '.join(map(str, rep['synth_fairways'])) or 'none'}",
               f"- Greens flagged as not matching the lidar: {', '.join(k for k, v in rep['greens'].items() if v[1] == 'mismatch') or 'none'}"]
    result('ok', id=cid, label=entry['label'], summary='\n'.join(summary))
    print('\n'.join(summary))

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--osm', required=True); ap.add_argument('--name', required=True)
    ap.add_argument('--city', default=''); ap.add_argument('--state', default='')
    ap.add_argument('--which', default=''); ap.add_argument('--holes', type=int, default=0)
    ap.add_argument('--repo', required=True); ap.add_argument('--work', required=True)
    A = ap.parse_args()
    os.makedirs(A.work, exist_ok=True)
    try: main()
    except NoData as e:
        print('NO DATA:', e); result('no_data', reason=str(e))
    except Exception as e:
        result('failed', reason=f'{type(e).__name__}: {e}'[:300]); raise
