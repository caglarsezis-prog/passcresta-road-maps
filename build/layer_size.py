"""How much of the map units is each vector tile layer? (measurement for slimmer packs)

    python3 layer_size.py <region> [<region> ...] > report.md

Samples map units of the latest release of each region (HTTP range requests), splits every tile
into its layers (protobuf level, geometry untouched) and reports the share of each layer and the
unit size with the 'buildings' layer left out (re-compressed the same way, gzip).
"""
import gzip, hashlib, json, struct, sys, time, urllib.request
from collections import defaultdict

REPO = 'caglarsezis-prog/passcresta-road-maps'


def get(url, rng=None):
    rq = urllib.request.Request(url, headers={'User-Agent': 'layer-size'})
    if rng:
        rq.add_header('Range', f'bytes={rng[0]}-{rng[1]}')
    for i in range(5):
        try:
            with urllib.request.urlopen(rq, timeout=180) as r:
                return r.read()
        except Exception:
            time.sleep(3 + i * 5)
    raise RuntimeError(url)


def varint(b, o):
    v = s = 0
    while True:
        c = b[o]; o += 1
        v |= (c & 0x7f) << s; s += 7
        if c < 0x80:
            return v, o


def layers(tile):
    """[(name, raw bytes of the whole field incl. key and length)] of an MVT tile."""
    out, o = [], 0
    while o < len(tile):
        st = o
        key, o = varint(tile, o)
        wt = key & 7
        if wt == 2:
            ln, o = varint(tile, o)
            body = tile[o:o + ln]; o += ln
            name = '?'
            if key >> 3 == 3:
                p = 0
                while p < len(body):
                    k2, p = varint(body, p)
                    if k2 & 7 == 2:
                        l2, p = varint(body, p)
                        if k2 >> 3 == 1:
                            name = body[p:p + l2].decode('utf-8', 'replace'); break
                        p += l2
                    elif k2 & 7 == 0:
                        _, p = varint(body, p)
                    elif k2 & 7 == 5:
                        p += 4
                    elif k2 & 7 == 1:
                        p += 8
                    else:
                        break
            out.append((name, tile[st:o]))
        elif wt == 0:
            _, o = varint(tile, o); out.append(('?', tile[st:o]))
        else:
            raise ValueError('wire type')
    return out


rels = json.loads(get(f'https://api.github.com/repos/{REPO}/releases?per_page=100'))
print('| Region | Level | Units sampled | Size now | Without buildings | Saving | Largest layers (share of raw MVT) |')
print('|---|---|---|---|---|---|---|')
for region in sys.argv[1:]:
    tag = sorted(x['tag_name'] for x in rels if x['tag_name'].startswith(f'r-{region}-'))[-1]
    j = json.loads(get(f'https://github.com/{REPO}/releases/download/{tag}/index-{region}.json'))
    for lvl, n in (('m2', 40), ('m1', 8)):
        us = sorted((u for u in j['units'] if u[0].startswith(lvl + '_')), key=lambda u: u[0])
        if not us:
            continue
        step = max(1, len(us) // n)
        sample = us[::step][:n]
        now = slim = 0
        share = defaultdict(int)
        rawtot = 0
        for uid, part, off, ln, rw, sha in sample:
            b = get(f"https://github.com/{REPO}/releases/download/{tag}/{j['parts'][part]['file']}", (off, off + ln - 1))
            assert hashlib.sha256(b).hexdigest() == sha
            cnt, = struct.unpack_from('<I', b, 4); o = 8
            for _ in range(cnt):
                pl, = struct.unpack_from('<H', b, o); o += 2 + pl
                flags, unpacked, sl = struct.unpack_from('<BII', b, o); o += 9
                data = b[o:o + sl]; o += sl
                gz = data[:2] == b'\x1f\x8b'
                mvt = gzip.decompress(data) if gz else data
                ls = layers(mvt)
                for name, raw in ls:
                    share[name] += len(raw)
                rawtot += len(mvt)
                kept = b''.join(raw for name, raw in ls if name != 'buildings')
                now += len(data)
                slim += len(gzip.compress(kept, 6)) if gz else len(kept)
        top = ', '.join(f'{k} {v * 100 / max(1, rawtot):.0f}%' for k, v in sorted(share.items(), key=lambda x: -x[1])[:5])
        print(f'| {region} | {lvl} (z{"12-14" if lvl == "m2" else "9-11"}) | {len(sample)} | {now / 1048576:.1f} MB | '
              f'{slim / 1048576:.1f} MB | {100 - slim * 100 / max(1, now):.0f}% | {top} |')
        sys.stdout.flush()
