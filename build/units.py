"""Split routing tiles and map tiles into small download units.

Unit = one grid cell at one level (same grid as Valhalla: 4, 1 and 0.25 degree cells).
  routing unit r<level>_<cell>: the Valhalla graph tile of that cell (gzip inside the unit)
  map unit     m<level>_<cell>: vector tiles whose centre lies in the cell
               (z7-8 in 4 degree cells, z9-11 in 1 degree, z12-14 in 0.25 degree; gzip MVT as served,
               without the layers in DROP_LAYERS, default 'buildings')
Units are concatenated into part files under 1.9 GB (GitHub limit 2 GiB per file); the index
gives part, offset, length, unpacked bytes and SHA-256 of every unit, so a client downloads
exactly the units it needs with HTTP range requests and never the same unit twice.

Unit format: b'RCU1', uint32 entry count, then per entry:
  uint16 path length, path (utf-8), uint8 flags (1 = gzip, unpack before use),
  uint32 unpacked length, uint32 stored length, stored bytes.   (little endian)

Usage:
  units.py routing <tiles-dir> <prep.json> <work-dir>
  units.py map <file.pmtiles> <prep.json> <work-dir>
  units.py pack <work-dir> <out-dir> <file-prefix> <index.json>
"""
import gzip, hashlib, json, os, struct, sys
import geo

PART_MAX = 1_900_000_000
# Vector tile layers left out of the map units: not needed to navigate (measured: build/layer_size.py).
DROP_LAYERS = {x for x in os.environ.get('DROP_LAYERS', 'buildings').split(',') if x}


def _varint(b, o):
    v = s = 0
    while True:
        c = b[o]; o += 1
        v |= (c & 0x7f) << s; s += 7
        if c < 0x80:
            return v, o


def drop_layers(data):
    """The tile without the DROP_LAYERS layers (protobuf level; other layers byte for byte unchanged)."""
    if not DROP_LAYERS:
        return data
    gz = data[:2] == b'\x1f\x8b'
    t = gzip.decompress(data) if gz else data
    out, o, dropped = [], 0, False
    while o < len(t):
        st = o
        key, o = _varint(t, o)
        if key & 7 != 2:
            return data  # not a plain MVT: keep as is
        ln, o = _varint(t, o)
        body = t[o:o + ln]; o += ln
        name = None
        if key >> 3 == 3:
            p = 0
            while p < len(body):
                k2, p = _varint(body, p)
                w = k2 & 7
                if w == 2:
                    l2, p = _varint(body, p)
                    if k2 >> 3 == 1:
                        name = body[p:p + l2].decode('utf-8', 'replace'); break
                    p += l2
                elif w == 0:
                    _, p = _varint(body, p)
                elif w == 5:
                    p += 4
                elif w == 1:
                    p += 8
                else:
                    break
        if name in DROP_LAYERS:
            dropped = True
            continue
        out.append(t[st:o])
    if not dropped:
        return data
    k = b''.join(out)
    return gzip.compress(k, 6) if gz else k


def entry(path, data, raw, flags):
    p = path.encode()
    return struct.pack('<H', len(p)) + p + struct.pack('<BII', flags, raw, len(data)) + data


def add(work, uid, blob, counts, raws):
    with open(os.path.join(work, uid), 'ab') as f:
        f.write(blob)
    counts[uid] = counts.get(uid, 0) + 1


def load_meta(work):
    f = os.path.join(work, '_meta.json')
    return json.load(open(f)) if os.path.exists(f) else {'counts': {}, 'raw': {}}


def save_meta(work, m):
    json.dump(m, open(os.path.join(work, '_meta.json'), 'w'))


def routing(tiles, prepf, work):
    prep = json.load(open(prepf))
    want = {int(l): set(v) for l, v in prep['routing'].items()}
    os.makedirs(work, exist_ok=True)
    m = load_meta(work)
    n = 0
    for root, _, files in os.walk(tiles):
        for fn in files:
            if not fn.endswith('.gph'):
                continue
            rel = os.path.relpath(os.path.join(root, fn), tiles).replace(os.sep, '/')
            parts = rel[:-4].split('/')
            lvl, idx = int(parts[0]), int(''.join(parts[1:]))
            if lvl not in want or idx not in want[lvl]:
                continue
            raw = open(os.path.join(root, fn), 'rb').read()
            uid = f'r{lvl}_{idx}'
            add(work, uid, entry(rel, gzip.compress(raw, 6), len(raw), 1), m['counts'], m['raw'])
            m['raw'][uid] = m['raw'].get(uid, 0) + len(raw)
            n += 1
    save_meta(work, m)
    print('routing tiles', n)


def mapunits(pm, prepf, work):
    from pmtiles.reader import Reader, MmapSource, all_tiles
    prep = json.load(open(prepf))
    own = {int(l): set(v) for l, v in prep['claim'].items()}
    os.makedirs(work, exist_ok=True)
    m = load_meta(work)
    n = 0
    with open(pm, 'r+b') as f:
        for (z, x, y), data in all_tiles(MmapSource(f)):
            if z < 7 or z > 14:
                continue
            lvl = geo.zoom_level(z)
            idx = geo.cell_index(lvl, *geo.tile_center(z, x, y))
            if idx not in own[lvl]:
                continue
            uid = f'm{lvl}_{idx}'
            data = drop_layers(data)
            add(work, uid, entry(f'{z}/{x}/{y}', data, len(data), 0), m['counts'], m['raw'])
            m['raw'][uid] = m['raw'].get(uid, 0) + len(data)
            n += 1
    save_meta(work, m)
    print('map tiles', n)


def pack(work, out, prefix, indexf):
    m = load_meta(work)
    os.makedirs(out, exist_ok=True)
    parts, rows = [], []
    cur, cur_n, cur_h = None, 0, None

    def close():
        if cur:
            cur.close()
            parts[-1].update(bytes=cur_n, sha256=cur_h.hexdigest())

    for uid in sorted(m['counts'], key=lambda u: (u[0], int(u[1]), int(u.split('_')[1]))):
        body = open(os.path.join(work, uid), 'rb').read()
        blob = b'RCU1' + struct.pack('<I', m['counts'][uid]) + body
        if cur is None or cur_n + len(blob) > PART_MAX:
            close()
            name = f'{prefix}-{len(parts) + 1:03d}.bin'
            parts.append({'file': name})
            cur, cur_n, cur_h = open(os.path.join(out, name), 'wb'), 0, hashlib.sha256()
        rows.append([uid, len(parts) - 1, cur_n, len(blob), m['raw'][uid], hashlib.sha256(blob).hexdigest()])
        cur.write(blob)
        cur_h.update(blob)
        cur_n += len(blob)
        os.remove(os.path.join(work, uid))
    close()
    idx = json.load(open(indexf)) if os.path.exists(indexf) else {}
    idx.setdefault('parts', [])
    base = len(idx['parts'])
    idx['parts'] += parts
    idx.setdefault('units', [])
    idx['units'] += [[r[0], r[1] + base] + r[2:] for r in rows]
    json.dump(idx, open(indexf, 'w'), separators=(',', ':'))
    os.remove(os.path.join(work, '_meta.json'))
    print(prefix, 'units', len(rows), 'parts', len(parts), 'bytes', sum(p['bytes'] for p in parts))


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'routing':
        routing(*sys.argv[2:5])
    elif cmd == 'map':
        mapunits(*sys.argv[2:5])
    elif cmd == 'pack':
        pack(*sys.argv[2:6])
