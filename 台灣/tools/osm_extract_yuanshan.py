"""Extract the National Freeway 1 Yuanshan section from the raw Overpass dump.

Outputs (in osm/):
  yuanshan_section.geojson      WGS84 lon/lat, all OSM tags kept (open in QGIS / geojson.io)
  yuanshan_section_twd97.json   TWD97 TM2 (EPSG:3826) metres + local metres for Blender

Local frame: x = east, y = north, metres, origin = ORIGIN (rounded TWD97 point),
so 1 Blender unit = 1 m and every point can be converted back to lat/lon exactly.
Run:  "<blender>/5.3/python/bin/python.exe" -I tools/osm_extract_yuanshan.py
"""
import json
import math
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "osm", "yuanshan_freeway1_raw.json")

# Section scope: from just east of Taipei IC, over Yuanshan Bridge (Keelung River),
# through Yuanshan IC, to just east of the Jianguo/Xinsheng elevated area.
LON_MIN, LON_MAX = 121.5150, 121.5450
LAT_MIN, LAT_MAX = 25.0650, 25.0820
KEEP_NAMES = {"中山高速公路", "汐止五股高架道路", "圓山大橋", "圓山交流道"}

# ---- TWD97 TM2 (EPSG:3826): GRS80, lon0 121E, k0 0.9999, FE 250000 ----
A = 6378137.0
F = 1 / 298.257222101
K0 = 0.9999
LON0 = math.radians(121.0)
FE = 250000.0
E2 = F * (2 - F)
EP2 = E2 / (1 - E2)


def _meridian_arc(phi):
    e4, e6 = E2 * E2, E2 ** 3
    return A * ((1 - E2 / 4 - 3 * e4 / 64 - 5 * e6 / 256) * phi
                - (3 * E2 / 8 + 3 * e4 / 32 + 45 * e6 / 1024) * math.sin(2 * phi)
                + (15 * e4 / 256 + 45 * e6 / 1024) * math.sin(4 * phi)
                - (35 * e6 / 3072) * math.sin(6 * phi))


def to_tm2(lat, lon):
    phi, lam = math.radians(lat), math.radians(lon)
    n = A / math.sqrt(1 - E2 * math.sin(phi) ** 2)
    t = math.tan(phi) ** 2
    c = EP2 * math.cos(phi) ** 2
    a = (lam - LON0) * math.cos(phi)
    x = FE + K0 * n * (a + (1 - t + c) * a ** 3 / 6
                       + (5 - 18 * t + t * t + 72 * c - 58 * EP2) * a ** 5 / 120)
    y = K0 * (_meridian_arc(phi) + n * math.tan(phi) * (
        a * a / 2 + (5 - t + 9 * c + 4 * c * c) * a ** 4 / 24
        + (61 - 58 * t + t * t + 600 * c - 330 * EP2) * a ** 6 / 720))
    return x, y


def in_scope(g):
    return any(LON_MIN <= p["lon"] <= LON_MAX and LAT_MIN <= p["lat"] <= LAT_MAX for p in g)


def main():
    with open(RAW, encoding="utf-8") as f:
        raw = json.load(f)

    ways = []
    for el in raw["elements"]:
        if el.get("type") != "way":
            continue
        tags = el.get("tags", {})
        name = tags.get("name", "")
        if name not in KEEP_NAMES and tags.get("ref") != "1":
            continue
        if not in_scope(el["geometry"]):
            continue
        ways.append(el)

    # origin: centre of the kept geometry, rounded to 10 m in TWD97
    xs, ys = [], []
    for w in ways:
        for p in w["geometry"]:
            x, y = to_tm2(p["lat"], p["lon"])
            xs.append(x)
            ys.append(y)
    ox = round((min(xs) + max(xs)) / 2, -1)
    oy = round((min(ys) + max(ys)) / 2, -1)

    features, out_ways = [], []
    for w in ways:
        g = w["geometry"]
        features.append({
            "type": "Feature",
            "properties": {"osm_id": w["id"], **w.get("tags", {})},
            "geometry": {"type": "LineString", "coordinates": [[p["lon"], p["lat"]] for p in g]},
        })
        pts = []
        for nid, p in zip(w["nodes"], g):
            x, y = to_tm2(p["lat"], p["lon"])
            pts.append({"node": nid, "lat": p["lat"], "lon": p["lon"],
                        "tm2": [round(x, 3), round(y, 3)],
                        "local": [round(x - ox, 3), round(y - oy, 3)]})
        out_ways.append({"osm_id": w["id"], "tags": w.get("tags", {}), "points": pts})

    with open(os.path.join(ROOT, "osm", "yuanshan_section.geojson"), "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f, ensure_ascii=False, indent=1)
    with open(os.path.join(ROOT, "osm", "yuanshan_section_twd97.json"), "w", encoding="utf-8") as f:
        json.dump({
            "crs": "EPSG:3826 (TWD97 / TM2 zone 121)",
            "local_frame": "x=east, y=north, metres, local = tm2 - origin",
            "origin_tm2": [ox, oy],
            "scope_bbox_wgs84": [LON_MIN, LAT_MIN, LON_MAX, LAT_MAX],
            "source": "OpenStreetMap contributors, ODbL, via Overpass API",
            "ways": out_ways,
        }, f, ensure_ascii=False, indent=1)

    by_name = {}
    for w in ways:
        by_name.setdefault(w.get("tags", {}).get("name", "(無名)"), []).append(w)
    print(f"kept ways: {len(ways)}")
    for k, v in by_name.items():
        print(f"  {k}: {len(v)}")
    print(f"origin TM2: {ox:.0f}, {oy:.0f}")
    print(f"local extent x: {min(xs)-ox:.0f}..{max(xs)-ox:.0f} m, y: {min(ys)-oy:.0f}..{max(ys)-oy:.0f} m")
    # sanity check: known control point, TWD97 of 25N 121.5E is about (300,467, 2,765,..)
    print("check 25.0,121.5 ->", [round(v, 1) for v in to_tm2(25.0, 121.5)])


if __name__ == "__main__":
    main()
