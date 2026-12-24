"""Border points between this region and its neighbours: where motorways, trunk and primary
roads cross the region border, plus ferry / car-shuttle landings in a neighbouring region.
Both regions' routing data cover these points, so a route can be joined there.
Usage: gateways.py <roads.geojsonseq> <prep.json> <out.json>"""
import json, sys, os
import shapely
from shapely.geometry import shape, Point
from shapely.ops import unary_union
import geo

roads, prepf, outf = sys.argv[1:4]
prep = json.load(open(prepf))
cfg = json.load(open(os.path.join(os.path.dirname(__file__), 'regions.json')))['regions']
cores = {r['id']: unary_union([geo.fetch_poly(e) for e in r['extracts']]).buffer(0) for r in cfg}
me = prep['region']
core = cores[me]
others = {k: v for k, v in cores.items() if k != me and v.intersects(core.buffer(0.6))}
for g in list(others.values()) + [core]:
    shapely.prepare(g)
edge = core.boundary
shapely.prepare(edge)
rank = {'motorway': 0, 'trunk': 1, 'primary': 2, 'ferry': 1, 'shuttle_train': 0}
pts = []


def region_at(p):
    best, bd = None, 0.05
    for k, g in others.items():
        d = g.distance(p)
        if d < bd:
            best, bd = k, d
    return best


for line in open(roads, encoding='utf-8'):
    line = line.strip().lstrip('\x1e')
    if not line:
        continue
    f = json.loads(line)
    g = shape(f['geometry'])
    if g.geom_type != 'LineString':
        continue
    t = f.get('properties', {})
    kind = t.get('route') if t.get('route') in ('ferry', 'shuttle_train') else t.get('highway')
    if kind not in rank:
        continue
    if kind in ('ferry', 'shuttle_train'):
        a, b = Point(g.coords[0]), Point(g.coords[-1])
        for p, q in ((a, b), (b, a)):
            if core.contains(q) and not core.contains(p):
                r = region_at(p)
                if r:
                    pts.append((r, p.y, p.x, rank[kind], kind))
        continue
    if not edge.intersects(g):
        continue
    x = g.intersection(edge)
    for p in getattr(x, 'geoms', [x]):
        if p.geom_type != 'Point':
            continue
        r = region_at(p)
        if r:
            pts.append((r, p.y, p.x, rank[kind], kind))
pts.sort(key=lambda t: t[3])
keep = []
for r, y, x, k, kind in pts:
    if any(r == q[0] and abs(y - q[1]) < 0.01 and abs(x - q[2]) < 0.015 for q in keep):
        continue
    keep.append((r, y, x, k, kind))
json.dump([{'to': r, 'lat': round(y, 6), 'lon': round(x, 6), 'kind': kind} for r, y, x, k, kind in keep],
          open(outf, 'w'))
from collections import Counter
print('gateways', len(keep), dict(Counter(q[0] for q in keep)))
