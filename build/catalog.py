"""Catalog of the offline data (schema 2): regions (routing graphs), country and US state packs
(the units each needs, with download and storage size), the base assets and parking tiles.
Usage: catalog.py <dir with index-*.json> <releases.json> <out catalog2.json>"""
import json, sys, os, glob, subprocess
from shapely.geometry import shape
import shapely
import geo

idx_dir, rel_file, out = sys.argv[1:4]
rels = json.load(open(rel_file))
cfg = json.load(open(os.path.join(os.path.dirname(__file__), 'regions.json')))['regions']
gp = geo.geofabrik_index()

try:
    from babel import Locale
    LOCALES = {l: Locale.parse(l) for l in ['en', 'es', 'de', 'fr', 'it', 'pt', 'nl', 'pl', 'ro', 'tr', 'cs']}
except Exception:
    LOCALES = {}

indexes, mapunits = {}, {}
regions = []
for r in cfg:
    f = os.path.join(idx_dir, f'index-{r["id"]}.json')
    if not os.path.exists(f):
        continue
    j = json.load(open(f))
    indexes[r['id']] = j
    for u in j['units']:
        if u[0].startswith('m'):
            mapunits[u[0]] = u
    regions.append({'id': r['id'], 'name': r['name'], 'graph': j['graph'], 'version': j['version'], 'tag': j['tag'],
                    'index': os.path.basename(f), 'bytes': os.path.getsize(f),
                    'sha256': subprocess.check_output(['sha256sum', f]).decode().split()[0],
                    'core': j['core'], 'gateways': j['gateways']})


def names(p):
    n = {'en': p.get('name', p['id'])}
    iso = (p.get('iso3166-1:alpha2') or [None])[0]
    if iso and LOCALES:
        for l, loc in LOCALES.items():
            t = loc.territories.get(iso)
            if t:
                n[l] = t
    return n


packs = []


def add_pack(pid, kind, region, poly, p):
    j = indexes[region]
    have = {u[0]: u for u in j['units']}
    g = poly.buffer(0.1)
    shapely.prepare(g)
    keys, dl, raw = [], 0, 0
    for lvl in (0, 1, 2):
        for c in geo.cells_intersecting(lvl, g):
            m = mapunits.get(f'm{lvl}_{c}')
            if m:
                keys.append(m[0]); dl += m[3]; raw += m[4]
            r = have.get(f'r{lvl}_{c}')
            if r:
                keys.append(f'{region}/{r[0]}'); dl += r[3]; raw += r[4]
    w, s, e, n = poly.bounds
    packs.append({'id': pid, 'kind': kind, 'region': region, 'name': names(p), 'bbox': [round(v, 3) for v in (w, s, e, n)],
                  'download': dl, 'storage': raw, 'units': keys})


for r in cfg:
    if r['id'] not in indexes:
        continue
    if r['id'].startswith('us-'):
        core = shape(indexes[r['id']]['core'])
        for p in gp.values():
            path = geo._norm(p['urls']['pbf'])
            if p.get('parent') != 'us' or not path.startswith('north-america/us/'):
                continue  # states only (not the multi-state region extracts)
            poly = geo.fetch_poly(path)
            if core.contains(poly.representative_point()):
                add_pack(p['id'] if p['id'].startswith('us/') else 'us/' + p['id'], 'state', r['id'], poly, p)
    else:
        for e in r['extracts']:
            pid = e.split('/')[-1]
            add_pack(pid, 'country', r['id'], geo.fetch_poly(e), gp.get(pid, {'id': pid, 'name': pid}))

base = rels.get('base')
parking = rels.get('parking')
cat = {'schema': 2, 'updated': rels.get('date'),
       'license': 'Map and routing data © OpenStreetMap contributors, ODbL 1.0. Basemap: Protomaps. Routing tiles: Valhalla (MIT).',
       'mirrors': ['https://github.com/caglarsezis-prog/passcresta-road-maps/releases/download/{tag}/{file}'],
       'regions': regions, 'packs': sorted(packs, key=lambda p: (p['kind'], p['name']['en'])),
       'base': base, 'parking': parking}
json.dump(cat, open(out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print('regions', len(regions), 'packs', len(packs), 'bytes', os.path.getsize(out))
