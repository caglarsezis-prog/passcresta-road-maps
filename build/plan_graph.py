"""Small planning graph of the main road network (OpenStreetMap, ODbL).

    python3 plan_graph.py <roads.osm.pbf> <out.bin.gz>

<roads.osm.pbf> holds only motorway, trunk, primary (and their links) and ferry / shuttle train ways.
The graph is just enough to find, before any detailed routing tiles are on the phone, roughly
where a trip will go, so that only the tiles along it are downloaded.

Format (little endian, gzip):
  'RCP1', u32 nodes, u32 edges
  nodes: i32 lat*1e6, i32 lon*1e6                    (nodes x 8 bytes)
  first: u32 index of the first outgoing edge       (nodes + 1)
  edges: u32 to, u32 length m, u8 speed km/h, u8 flags (1 = ferry)   (edges x 10 bytes)
Nodes are junctions, way ends, and points every ~2 km along a way (so the planned line follows
the road closely enough to choose tiles around it).
"""
import gzip
import json
import math
import re
import struct
import sys
from array import array

import osmium

SRC, OUT = sys.argv[1], sys.argv[2]
ROADS = {'motorway': 110, 'motorway_link': 60, 'trunk': 90, 'trunk_link': 50, 'primary': 70, 'primary_link': 45}
NO = {'no', 'private'}
STEP = 2000.0


def usable(t):
    hw = t.get('highway')
    ferry = t.get('route') in ('ferry', 'shuttle_train')
    if not (hw in ROADS or ferry):
        return None
    if t.get('access') in NO or t.get('motor_vehicle') in NO or t.get('motorcar') in NO:
        return None
    if t.get('area') == 'yes' or hw == 'construction':
        return None
    return 'ferry' if ferry and hw not in ROADS else hw


def speed(t, kind):
    if kind == 'ferry':
        return 20
    m = re.match(r'^\s*(\d+)\s*(mph)?', t.get('maxspeed') or '')
    if m:
        v = int(m.group(1)) * (1.609 if m.group(2) else 1)
        if 5 <= v <= 150:
            return int(v)
    return ROADS[kind]


def meters(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371000 * math.asin(min(1, math.sqrt(h)))


class Count(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.use = {}

    def way(self, w):
        if usable(w.tags) is None:
            return
        refs = [n.ref for n in w.nodes]
        for i, r in enumerate(refs):
            # ends count twice, so they are always nodes of the graph
            self.use[r] = self.use.get(r, 0) + (2 if i in (0, len(refs) - 1) else 1)


class Build(osmium.SimpleHandler):
    def __init__(self, use):
        super().__init__()
        self.use = use
        self.idx = {}
        self.lat = array('i')
        self.lon = array('i')
        self.adj = []  # per node: list of (to, len, speed, flags)

    def node_id(self, ref, loc):
        i = self.idx.get(ref)
        if i is None:
            i = self.idx[ref] = len(self.lat)
            self.lat.append(int(round(loc[0] * 1e6)))
            self.lon.append(int(round(loc[1] * 1e6)))
            self.adj.append([])
        return i

    def way(self, w):
        t = w.tags
        kind = usable(t)
        if kind is None:
            return
        try:
            pts = [(n.ref, (n.location.lat, n.location.lon)) for n in w.nodes]
        except osmium.InvalidLocationError:
            pts = [(n.ref, (n.location.lat, n.location.lon)) for n in w.nodes if n.location.valid()]
        if len(pts) < 2:
            return
        ow = t.get('oneway')
        fwd, back = True, True
        if ow in ('yes', 'true', '1') or (ow is None and (kind in ('motorway', 'motorway_link') or t.get('junction') in ('roundabout', 'circular'))):
            back = False
        elif ow == '-1':
            fwd = False
        elif ow == 'reversible':
            return
        sp = speed(t, kind)
        fl = 1 if kind == 'ferry' else 0
        last = self.node_id(*pts[0])
        acc = 0.0
        for k in range(1, len(pts)):
            acc += meters(pts[k - 1][1], pts[k][1])
            ref, loc = pts[k]
            if k == len(pts) - 1 or self.use.get(ref, 0) > 1 or acc >= STEP:
                cur = self.node_id(ref, loc)
                L = max(1, int(round(acc)))
                if fwd:
                    self.adj[last].append((cur, L, sp, fl))
                if back:
                    self.adj[cur].append((last, L, sp, fl))
                last, acc = cur, 0.0


c = Count()
c.apply_file(SRC, locations=False)
b = Build(c.use)
b.apply_file(SRC, locations=True, idx='flex_mem')
n = len(b.lat)
first = array('I', [0])
edges = bytearray()
ne = 0
for a in b.adj:
    for to, L, sp, fl in a:
        edges += struct.pack('<IIBB', to, L, min(255, sp), fl)
        ne += 1
    first.append(ne)
with gzip.open(OUT, 'wb', compresslevel=9) as g:
    g.write(b'RCP1' + struct.pack('<II', n, ne))
    for i in range(n):
        g.write(struct.pack('<ii', b.lat[i], b.lon[i]))
    g.write(first.tobytes())
    g.write(bytes(edges))
raw = 12 + n * 8 + (n + 1) * 4 + ne * 10
print(json.dumps({'nodes': n, 'edges': ne, 'raw': raw}))
