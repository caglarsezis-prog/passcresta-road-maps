"""Fetch once, slowly, every Geofabrik .poly the builds need (region extracts, their sub-extracts,
US states) and the Geofabrik index, into build/polys (kept in the repository, so builds do not
send hundreds of small requests to the Geofabrik server)."""
import json, os, time, subprocess
import geo

os.chdir(os.path.dirname(os.path.abspath(__file__)))
idx = geo.geofabrik_index()
cfg = json.load(open('regions.json'))['regions']
paths = set()
for r in cfg:
    for e in r['extracts']:
        paths.add(e)
        for leaf in geo.leaf_extracts(e, idx):
            paths.add(leaf)
for p in idx.values():
    if p.get('parent') == 'us':
        paths.add('north-america/us/' + p['id'])
n = 0
for p in sorted(paths):
    f = os.path.join('polys', p.replace('/', '_') + '.poly')
    if os.path.exists(f):
        continue
    try:
        geo.fetch_poly(p)
        n += 1
    except Exception as e:
        print('missing', p, e)
    time.sleep(1.0)
print('fetched', n, 'of', len(paths))
