#!/usr/bin/env python3
"""The course-report workflow's helper. The report comes in the REPORT environment variable (JSON from the app,
passed on by the courseReported Cloud Function), so nothing a player typed ever reaches a shell command line.

    report_job.py prepare <out dir>          check the report; write issue.md / title.txt; print key=value lines for $GITHUB_OUTPUT
    report_job.py fix <issue number>         record the fix in fixes/<course>.json and apply it; exit 0 if it changed the course
    report_job.py pr-body <issue> <preview>  print the pull request description
"""
import json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
CATS = {'tree_remove': 'Tree shouldn’t be here', 'tree_add': 'Missing tree', 'building_remove': 'Building shouldn’t be here',
        'fairway': 'Fairway shape', 'water': 'Water / ditch', 'bunker': 'Bunker', 'tee': 'Tee box', 'green': 'Green slope / shape', 'other': 'Other'}
FIXABLE = ('tree_remove', 'tree_add', 'building_remove')       # fixes apply_fixes.py can make from a spot on the map


def report():
    r = json.loads(os.environ.get('REPORT') or 'null') or {}
    bad = []
    if not re.fullmatch(r'[a-z0-9]{4,24}', str(r.get('id', ''))): bad.append('id')
    if not re.fullmatch(r'[A-Za-z0-9_-]{6,128}', str(r.get('uid', ''))): bad.append('uid')
    if not re.fullmatch(r'[a-z0-9-]{1,80}', str(r.get('course', ''))) or not os.path.exists(os.path.join(ROOT, 'public', 'data', f"{r.get('course')}.json")): bad.append('course')
    if not isinstance(r.get('hole'), int) or not 1 <= r['hole'] <= 36: bad.append('hole')
    if r.get('cat') not in CATS: bad.append('category')
    for k in ('lat', 'lon'):
        if r.get(k) is not None and not isinstance(r[k], (int, float)): bad.append(k)
    if bad: sys.exit('bad report: ' + ', '.join(bad))
    r['note'] = str(r.get('note') or '')[:500]
    return r


def course_label(cid):
    for c in json.load(open(os.path.join(ROOT, 'public', 'data', 'courses.json'))):
        if c['id'] == cid: return (c.get('club') or c.get('label') or cid) + (f" · {c['course']}" if c.get('course') else '') + (f" ({c['loc']})" if c.get('loc') else '')
    return cid


def quiet(t):   # a player's words must not @-mention anyone or close issues
    return re.sub(r'@', '@​', t).replace('\r', '')


def prepare(out):
    r = report(); os.makedirs(out, exist_ok=True)
    label, cat = course_label(r['course']), CATS[r['cat']]
    site = f"https://{os.environ.get('FIREBASE_PROJECT_ID') or 'golf-gps-arcade'}.web.app/#{r['course']}-{r['hole']}"
    lines = [f"@{os.environ.get('GITHUB_REPOSITORY_OWNER', '')} a player reported a problem.", '',
             f"**Course:** {label} · hole {r['hole']}", f"**Issue:** {cat}"]
    if r['note']: lines += ['', '> ' + '\n> '.join(quiet(r['note']).splitlines() or [''])]
    if r.get('lat') is not None:
        la, lo = r['lat'], r['lon']
        lines += ['', f"**Spot:** {la:.6f}, {lo:.6f}" + (f" · {r['surf']}" if r.get('surf') else '') + (f" · {r['ydsFromTee']} yds from the tee" if r.get('ydsFromTee') else ''),
                  f"[OpenStreetMap](https://www.openstreetmap.org/?mlat={la}&mlon={lo}#map=19/{la}/{lo}) · "
                  f"[satellite](https://www.google.com/maps/@{la},{lo},60m/data=!3m1!1e3) · [edit the map](https://www.openstreetmap.org/edit#map=20/{la}/{lo})"]
    else: lines += ['', '**Spot:** the whole hole (no spot picked)']
    lines += ['', f"[Play the hole]({site}) · report `{r['id']}` from player `{r['uid'][:8]}…`"]
    if r['cat'] in FIXABLE and r.get('lat') is not None:
        lines += ['', 'This kind of report is fixed automatically: a pull request with a preview follows if the fix finds something to change.']
    if r['cat'] == 'building_remove':
        lines += ['', 'Buildings come from OpenStreetMap. Fixing the map there (wrong `building=yes`) helps every map and keeps it right in future builds.']
    if r['cat'] not in FIXABLE:
        lines += ['', 'This one needs a person: the course data has to be edited, or the map fixed in OpenStreetMap and the course rebuilt.']
    open(os.path.join(out, 'issue.md'), 'w').write('\n'.join(lines) + '\n')
    open(os.path.join(out, 'title.txt'), 'w').write(f"Report: {label.split(' (')[0]} #{r['hole']} · {cat}")
    print(f"course={r['course']}\nid={r['id']}\nuid={r['uid']}\ncat={r['cat']}\nfixable={'true' if r['cat'] in FIXABLE and r.get('lat') is not None else 'false'}")


def fix(issue):
    r = report(); path = os.path.join(HERE, 'fixes', r['course'] + '.json')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    doc = json.load(open(path)) if os.path.exists(path) else {'course': r['course'], 'fixes': []}
    fid = 'r' + r['id']
    if not any(f.get('id') == fid for f in doc['fixes']):
        doc['fixes'].append({'id': fid, 'kind': r['cat'], 'lat': round(r['lat'], 7), 'lon': round(r['lon'], 7),
                             'note': quiet(r['note'])[:300], 'report': {'uid': r['uid'], 'id': r['id']}, 'issue': int(issue)})
    json.dump(doc, open(path, 'w'), indent=1, ensure_ascii=False); open(path, 'a').write('\n')
    return subprocess.run([sys.executable, '-I', os.path.join(HERE, 'apply_fixes.py'), r['course'], '--only', fid]).returncode


def pr_body(issue, preview):
    r = report()
    return '\n'.join([f"Automatic fix for #{issue}: {CATS[r['cat']].lower()} on hole {r['hole']} of {course_label(r['course'])}.", '',
                      f"**Try it:** {preview or 'the preview link is in the workflow run'}", '',
                      'Check the spot in the preview. Merging puts the fix live and marks the player’s report fixed; '
                      f"the fix is recorded in `tools/course-builder/fixes/{r['course']}.json`, so rebuilding the course keeps it.", '',
                      f"Fixes #{issue}"])


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'prepare': prepare(sys.argv[2])
    elif cmd == 'fix': sys.exit(fix(sys.argv[2]))
    elif cmd == 'pr-body': print(pr_body(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ''))
