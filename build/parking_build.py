"""RV and truck parking from OpenStreetMap (ODbL), as 5°x5° offline tiles.

Reads `osmium export -f geojsonseq` on stdin, writes <out>/parking_<lat>_<lon>.json.gz
and <out>/parking_stats.json.

Only facts present in OSM are written; a missing tag stays missing (never guessed).
No websites, phones, booking links or opening adverts are kept.

Categories:
  rv     tourism=caravan_site; amenity=parking with motorhome/caravan=yes|designated;
         tourism=camp_site with caravans/motorhome=yes|designated
  truck  amenity=parking with hgv=yes|designated; highway=rest_area|services with hgv=yes|designated
  rest   highway=rest_area|services (other), not hgv=no
  truck + fuel (USA only)  amenity=fuel with hgv=yes|designated or truck_stop=yes: fuel stations
         whose OSM data says they take trucks; ordinary fuel stations are not included.
"""
import gzip
import json
import math
import os
import re
import sys
from collections import defaultdict

out_dir = sys.argv[1]
region = sys.argv[2] if len(sys.argv) > 2 else "?"
os.makedirs(out_dir, exist_ok=True)
YES = {"yes", "designated"}
US_ONLY_FUEL = True


def num(v, kind):
    """maxheight/maxwidth/maxlength in metres, maxweight in tonnes; None if not parseable."""
    if not v:
        return None
    s = v.strip().lower().replace(",", ".")
    m = re.match(r"^(\d+)'\s*(\d+(?:\.\d+)?)?\"?$", s)  # 12'6"
    if m and kind != "t":
        return round(int(m.group(1)) * 0.3048 + float(m.group(2) or 0) * 0.0254, 2)
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(m|ft|t|st|lbs?|kg)?$", s)
    if not m:
        return None
    x, u = float(m.group(1)), m.group(2) or ""
    if kind == "t":
        x = {"": x, "t": x, "st": x * 0.90718474, "lb": x * 0.00045359237, "lbs": x * 0.00045359237, "kg": x / 1000}.get(u)
    else:
        x = {"": x, "m": x, "ft": x * 0.3048}.get(u)
    if x is None or x <= 0 or x > (200 if kind == "t" else 60):
        return None
    return round(x, 2)


def intval(v):
    try:
        n = int(str(v).strip())
        return n if 0 < n < 100000 else None
    except Exception:
        return None


def yesno(v):
    if v is None:
        return None
    v = str(v).strip().lower()
    if v in ("yes", "designated", "customers") or v.isdigit() and int(v) > 0:
        return 1
    if v in ("no", "0"):
        return 0
    return None


def centre(g):
    t = g.get("type")
    c = g.get("coordinates")
    if t == "Point":
        return c[1], c[0]
    pts = []
    def walk(x):
        if isinstance(x, list) and x and isinstance(x[0], (int, float)):
            pts.append(x)
        elif isinstance(x, list):
            for y in x:
                walk(y)
    walk(c)
    if not pts:
        return None
    return sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts)


def classify(t):
    amen, tour, hw = t.get("amenity"), t.get("tourism"), t.get("highway")
    hgv = t.get("hgv")
    if tour == "caravan_site":
        return "rv"
    if tour == "camp_site" and (t.get("caravans") in YES or t.get("motorhome") in YES):
        return "rv"
    if amen == "parking":
        if t.get("access") in ("private", "no"):
            return None
        if hgv in YES:
            return "truck"
        if t.get("motorhome") in YES or t.get("caravan") in YES:
            return "rv"
        return None
    if amen == "fuel":
        # Only in the USA, and only when OSM says trucks are accepted.
        if US_ONLY_FUEL and (hgv in YES or t.get("truck_stop") in YES):
            return "truck"
        return None
    if hw in ("rest_area", "services"):
        if hgv in YES:
            return "truck"
        if hgv == "no":
            return None
        return "rest"
    return None


tiles = defaultdict(list)
stats = defaultdict(int)
seen = set()
for line in sys.stdin:
    line = line.strip().lstrip("\x1e")
    if not line:
        continue
    try:
        f = json.loads(line)
    except Exception:
        continue
    t = f.get("properties") or {}
    cat = classify(t)
    if not cat:
        continue
    c = centre(f.get("geometry") or {})
    if not c:
        continue
    lat, lon = c
    if t.get("amenity") == "fuel" and not (-180 <= lon <= -60 and 15 <= lat <= 72):
        continue
    oid = f"{t.get('@type', '?')[0]}{t.get('@id', '')}"
    if oid in seen:
        continue
    seen.add(oid)
    p = {"y": round(lat, 5), "x": round(lon, 5), "c": cat, "id": oid}
    name = (t.get("name") or "").strip()
    if name:
        p["n"] = name[:80]
    for k, src in (("cap", "capacity"), ("capHgv", "capacity:hgv"), ("capRv", "capacity:motorhome"), ("capCar", "capacity:caravan")):
        v = intval(t.get(src))
        if v:
            p[k] = v
    fee = yesno(t.get("fee"))
    if fee is not None:
        p["fee"] = fee
    for k, src, kind in (("maxH", "maxheight", "m"), ("maxW", "maxwidth", "m"), ("maxL", "maxlength", "m"), ("maxT", "maxweight", "t")):
        v = num(t.get(src), kind)
        if v:
            p[k] = v
    for k, srcs in (("water", ("drinking_water", "water_point")), ("power", ("power_supply", "electricity")),
                    ("shower", ("shower", "showers")), ("toilet", ("toilets",)), ("dump", ("sanitary_dump_station",))):
        for s in srcs:
            v = yesno(t.get(s))
            if v is not None:
                p[k] = v
                break
    if t.get("hgv") in YES or t.get("hgv") == "no":
        p["hgv"] = 1 if t.get("hgv") in YES else 0
    if t.get("motorhome") in YES or t.get("motorhome") == "no":
        p["mh"] = 1 if t.get("motorhome") in YES else 0
    if t.get("amenity") == "fuel":
        p["fuel"] = 1
        stats["truckFuel"] += 1
    if t.get("maxstay"):
        p["stay"] = str(t.get("maxstay"))[:20]
    key = (int(math.floor(lat / 5) * 5), int(math.floor(lon / 5) * 5))
    tiles[key].append(p)
    stats[cat] += 1

files = []
for (la, lo), items in sorted(tiles.items()):
    name = f"parking_{la}_{lo}.json.gz"
    with gzip.open(os.path.join(out_dir, name), "wt", encoding="utf-8", compresslevel=9) as g:
        json.dump({"v": 1, "tile": [la, lo, la + 5, lo + 5], "source": "© OpenStreetMap contributors, ODbL 1.0",
                   "items": items}, g, ensure_ascii=False, separators=(",", ":"))
    files.append(name)
json.dump({"region": region, "counts": dict(stats), "total": sum(stats.values()), "tiles": len(files)},
          open(os.path.join(out_dir, f"parking_stats_{region}.json"), "w"), indent=1)
print(region, dict(stats), "tiles", len(files))
