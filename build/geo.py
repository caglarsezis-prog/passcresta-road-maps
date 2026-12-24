"""Shared helpers: Geofabrik .poly files, grid cells (same grid as Valhalla tiles)."""
import math, os
from shapely.geometry import Polygon, MultiPolygon, box
from shapely.ops import unary_union

LEVEL_SIZE = {0: 4.0, 1: 1.0, 2: 0.25}


_IDX = None


def _norm(url):
    """'.../europe/netherlands/netherlands-latest.osm.pbf' -> 'europe/netherlands' (classic download path)."""
    path = url.split('download.geofabrik.de/')[1].replace('-latest.osm.pbf', '')
    parts = path.split('/')
    if len(parts) >= 2 and parts[-1] == parts[-2]:
        parts = parts[:-1]
    return '/'.join(parts)


def _index():
    """Geofabrik index with outlines (build/polys/index-v1.json, kept in the repository)."""
    global _IDX
    if _IDX is None:
        import json
        f = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'polys', 'index-v1.json')
        feats = json.load(open(f, encoding='utf-8'))['features']
        _IDX = {}
        for x in feats:
            url = x['properties']['urls']['pbf']
            _IDX[_norm(url)] = x
    return _IDX


def fetch_poly(path, cache=None):
    from shapely.geometry import shape
    x = _index().get(path)
    if x is None:
        raise KeyError(path)
    from shapely.geometry import box as _box
    # some outlines reach past the antimeridian (e.g. 180.5 for the Aleutians): keep the valid world
    return shape(x['geometry']).buffer(0).intersection(_box(-180, -90, 180, 90))


def read_poly(f):
    polys, rings, cur, hole = [], [], None, False
    lines = [l.strip() for l in open(f, encoding='utf-8') if l.strip()]
    for l in lines[1:]:
        if cur is None:
            if l == 'END':
                break
            cur, hole = [], l.startswith('!')
            continue
        if l == 'END':
            rings.append((hole, cur))
            cur = None
            continue
        x, y = l.split()[:2]
        cur.append((float(x), float(y)))
    for hole, r in rings:
        if len(r) < 3:
            continue
        if not hole:
            polys.append([r, []])
        elif polys:
            polys[-1][1].append(r)
    g = unary_union([Polygon(s, h).buffer(0) for s, h in polys])
    return g


def write_poly(geom, f, name='area'):
    geoms = geom.geoms if isinstance(geom, MultiPolygon) else [geom]
    out, n = [name], 0
    for p in geoms:
        n += 1
        out.append(str(n))
        out += [f'{x:.6f} {y:.6f}' for x, y in p.exterior.coords]
        out.append('END')
        for h in p.interiors:
            n += 1
            out.append(f'!{n}')
            out += [f'{x:.6f} {y:.6f}' for x, y in h.coords]
            out.append('END')
    out.append('END')
    open(f, 'w', encoding='utf-8').write('\n'.join(out) + '\n')


def cell_index(level, lon, lat):
    s = LEVEL_SIZE[level]
    ncol = int(round(360 / s))
    r = int(math.floor((lat + 90) / s))
    c = int(math.floor((lon + 180) / s))
    return r * ncol + c


def cell_box(level, idx):
    s = LEVEL_SIZE[level]
    ncol = int(round(360 / s))
    r, c = divmod(idx, ncol)
    return box(-180 + c * s, -90 + r * s, -180 + (c + 1) * s, -90 + (r + 1) * s)


def cells_intersecting(level, geom):
    from shapely import prepared
    pg = prepared.prep(geom)
    s = LEVEL_SIZE[level]
    w, so, e, n = geom.bounds
    ncol = int(round(360 / s))
    out = []
    r0, r1 = int(math.floor((so + 90) / s)), int(math.floor((n + 90) / s))
    c0, c1 = int(math.floor((w + 180) / s)), int(math.floor((e + 180) / s))
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            if pg.intersects(box(-180 + c * s, -90 + r * s, -180 + (c + 1) * s, -90 + (r + 1) * s)):
                out.append(r * ncol + c)
    return out


def zoom_level(z):
    """Map zoom -> unit level: z7-8 in 4 degree cells, z9-11 in 1 degree, z12-14 in 0.25 degree."""
    return 0 if z <= 8 else (1 if z <= 11 else 2)


def tile_center(z, x, y):
    n = 2 ** z
    lon = (x + 0.5) / n * 360 - 180
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 0.5) / n))))
    return lon, lat


def geofabrik_index(cache=None):
    return {x['properties']['id']: x['properties'] for x in _index().values()}


def leaf_extracts(path, idx):
    """Smallest Geofabrik extracts that together make up `path` (e.g. German states for germany)."""
    pid = path.split('/')[-1]
    pid = {'great-britain': 'united-kingdom'}.get(pid, pid)  # GB has no sub-extracts; the UK's counties do
    kids = {}
    for p in idx.values():
        if p.get('parent'):
            kids.setdefault(p['parent'], []).append(p['id'])
    out, todo = [], [pid]
    while todo:
        x = todo.pop()
        if kids.get(x):
            todo += kids[x]
        elif x in idx:
            out.append(_norm(idx[x]['urls']['pbf']))
    return out or [path]
