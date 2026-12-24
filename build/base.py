"""Light overview map (Europe incl. Turkey + USA, zoom 0-6) as MBTiles, and the offline style.
Usage: base.py <europe.pmtiles> <usa.pmtiles> <style-light.json> <out-dir>"""
import json, sqlite3, sys, os
from pmtiles.reader import Reader, MmapSource, all_tiles

eu, us, style_in, out = sys.argv[1:5]
os.makedirs(out, exist_ok=True)
db_path = os.path.join(out, 'overview.mbtiles')
if os.path.exists(db_path):
    os.remove(db_path)
db = sqlite3.connect(db_path)
db.execute('CREATE TABLE metadata (name text, value text)')
db.execute('CREATE TABLE tiles (zoom_level integer, tile_column integer, tile_row integer, tile_data blob)')
db.execute('CREATE UNIQUE INDEX tile_index on tiles (zoom_level, tile_column, tile_row)')
meta = {}
n = 0
for src in (eu, us):
    with open(src, 'r+b') as f:
        r = Reader(MmapSource(f))
        meta = meta or r.metadata()
        for (z, x, y), data in all_tiles(MmapSource(f)):
            db.execute('INSERT OR REPLACE INTO tiles VALUES (?,?,?,?)', (z, x, (1 << z) - 1 - y, data))
            n += 1
for k, v in {'name': 'overview', 'format': 'pbf', 'minzoom': '0', 'maxzoom': '6', 'bounds': '-180,17,47,72',
             'type': 'baselayer', 'attribution': '© OpenStreetMap contributors',
             'json': json.dumps({'vector_layers': meta.get('vector_layers', [])})}.items():
    db.execute('INSERT INTO metadata VALUES (?,?)', (k, v))
db.commit()
db.execute('VACUUM')
db.close()
print('overview tiles', n, os.path.getsize(db_path))

s = json.load(open(style_in, encoding='utf-8'))
s['glyphs'] = '{base}fonts/{fontstack}/{range}.pbf'
s['sprite'] = '{base}sprites/light'
att = s['sources']['protomaps'].get('attribution', '© OpenStreetMap contributors')
s['sources'] = {
    'protomaps': {'type': 'vector', 'url': '{offline}', 'attribution': att},
    'overview': {'type': 'vector', 'url': '{overview}', 'attribution': att},
}
# The overview draws below everything; offline tiles (zoom 7+) cover it where downloaded.
keep = {'earth': None, 'landcover': None, 'water': None, 'water_river': None, 'boundaries_country': None,
        'boundaries': None, 'roads_highway': 7, 'roads_major': 7, 'water_label_ocean': 7,
        'places_country': 7, 'places_region': 7, 'places_locality': 7}
over = []
for l in s['layers']:
    if l['id'] in keep:
        c = json.loads(json.dumps(l))
        c['id'] = 'ov_' + l['id']
        c['source'] = 'overview'
        if keep[l['id']]:
            c['maxzoom'] = keep[l['id']]
        over.append(c)
fills = [c for c in over if c['type'] in ('fill', 'line')]
labels = [c for c in over if c['type'] == 'symbol']
bg = [l for l in s['layers'] if l['type'] == 'background']
rest = [l for l in s['layers'] if l['type'] != 'background']
s['layers'] = bg + fills + rest + labels
json.dump(s, open(os.path.join(out, 'style2-light.json'), 'w', encoding='utf-8'), ensure_ascii=False)
print('style layers', len(s['layers']))
