# merge OSM tiles into one JSON: nodes {id:[lat,lon]}, ways {id:{nodes,tags}}, rels {id:{members,tags}}
import xml.etree.ElementTree as ET, json, glob, sys
src, out = sys.argv[1], sys.argv[2]
nodes, ways, rels, ntags = {}, {}, {}, {}
for f in sorted(glob.glob(src + '/*.xml')):
    r = ET.parse(f).getroot()
    for n in r.iter('node'):
        nodes[n.get('id')] = [float(n.get('lat')), float(n.get('lon'))]
        t = {x.get('k'): x.get('v') for x in n.findall('tag')}
        if t: ntags[n.get('id')] = t
    for w in r.iter('way'):
        ways[w.get('id')] = {'nodes': [x.get('ref') for x in w.findall('nd')], 'tags': {x.get('k'): x.get('v') for x in w.findall('tag')}}
    for rl in r.iter('relation'):
        rels[rl.get('id')] = {'members': [[m.get('type'), m.get('ref'), m.get('role')] for m in rl.findall('member')], 'tags': {x.get('k'): x.get('v') for x in rl.findall('tag')}}
json.dump({'nodes': nodes, 'ways': ways, 'rels': rels, 'ntags': ntags}, open(out, 'w'))
print(len(nodes), len(ways), len(rels))
