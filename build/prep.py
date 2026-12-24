"""Prepare one region: core polygon, build clip polygon (core + 0.5 deg), neighbour extracts,
map cells owned by this region and routing cells it publishes.
Usage: prep.py <region-id> <out-dir>"""
import json, sys, os
from shapely.geometry import mapping
from shapely.ops import unary_union
import geo

rid, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
cfg = json.load(open(os.path.join(os.path.dirname(__file__), 'regions.json')))['regions']
cores, ext_poly = {}, {}
for r in cfg:
    for e in r['extracts']:
        ext_poly[e] = geo.fetch_poly(e)
    cores[r['id']] = unary_union([ext_poly[e] for e in r['extracts']]).buffer(0)
import shapely
for g in cores.values():
    shapely.prepare(g)
me = next(r for r in cfg if r['id'] == rid)
core = cores[rid]
from shapely.geometry import box as _box
_world = _box(-180, -90, 180, 90)
clip = core.buffer(0.5).simplify(0.01).intersection(_world)
cover = core.buffer(0.3).intersection(_world)
mine = set(me['extracts'])
gidx = geo.geofabrik_index()
neighbours = []
for e, g in ext_poly.items():
    if me.get('isolated') or e in mine or not g.intersects(clip):
        continue
    # only the smallest sub-extracts that reach into the strip (e.g. one French region, not all of France)
    for leaf in geo.leaf_extracts(e, gidx):
        try:
            lg = geo.fetch_poly(leaf)
        except Exception:
            lg = g
        if lg.intersects(clip) and leaf not in neighbours:
            neighbours.append(leaf)
geo.write_poly(clip, os.path.join(out, 'clip.poly'), rid)
order = [r['id'] for r in cfg]
claim, routing = {}, {}
for lvl in (0, 1, 2):
    owned = []
    for idx in geo.cells_intersecting(lvl, core):
        b = geo.cell_box(lvl, idx)
        first = next(o for o in order if cores[o].intersects(b))
        if first == rid:
            owned.append(idx)
    claim[lvl] = owned
    routing[lvl] = geo.cells_intersecting(lvl, cover)
bb = unary_union([geo.cell_box(l, i) for l in claim for i in claim[l]]).bounds
# Map extraction areas: z7-11 over the region's 4 and 1 degree cells, z12-14 only over its 0.25 degree
# cells (a bounding box would be far too big for irregular regions, or the whole world for Alaska).
for name, levels in (('map_low', (0, 1)), ('map_high', (2,))):
    area = unary_union([geo.cell_box(l, i) for l in levels for i in claim[l]])
    json.dump({'type': 'Feature', 'properties': {}, 'geometry': mapping(area.simplify(0.001))},
              open(os.path.join(out, f'{name}.geojson'), 'w'))
json.dump({'region': rid, 'name': me['name'], 'extracts': me['extracts'], 'neighbours': neighbours,
           'claim': claim, 'routing': routing, 'mapBbox': [round(v, 4) for v in bb],
           'core': mapping(core.simplify(0.02))},
          open(os.path.join(out, 'prep.json'), 'w'))
print(rid, 'neighbours', neighbours, 'map cells', {l: len(v) for l, v in claim.items()},
      'routing cells', {l: len(v) for l, v in routing.items()}, 'bbox', bb)
