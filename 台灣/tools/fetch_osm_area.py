"""抓一個點周圍的 OpenStreetMap 資料（道路、建築、水、綠地、鐵路），存成 osm/<名稱>_area_raw.json。

用法："<blender>/5.3/python/bin/python.exe" -I tools/fetch_osm_area.py <名稱> <緯度> <經度> [半徑公尺=400]
"""
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME, LAT, LON = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
R = float(sys.argv[4]) if len(sys.argv) > 4 else 400.0
dlat = R / 111320
dlon = R / (111320 * math.cos(math.radians(LAT)))
bb = f"{LAT - dlat:.6f},{LON - dlon:.6f},{LAT + dlat:.6f},{LON + dlon:.6f}"
URLS = ["https://overpass.private.coffee/api/interpreter", "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
q = f"""[out:json][timeout:180];
(
  way["highway"]({bb});
  way["building"]({bb});
  relation["building"]({bb});
  way["building:part"]({bb});
  way["natural"]({bb});
  way["landuse"]({bb});
  way["leisure"]({bb});
  way["waterway"]({bb});
  way["railway"]({bb});
  way["amenity"="parking"]({bb});
  node["highway"]({bb});
  node["natural"="tree"]({bb});
);
out geom tags;"""
data = urllib.parse.urlencode({"data": q}).encode()
raw, last = None, None
for url in URLS:
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": "osm-world-builder/1.0"})
            with urllib.request.urlopen(req, timeout=240) as r:
                raw = json.loads(r.read().decode("utf-8"))
            break
        except Exception as e:
            last = e
            print("重試", url, e, flush=True)
            time.sleep(8)
    if raw:
        break
if not raw:
    raise SystemExit(f"Overpass 抓不到：{last}")
raw["query_center"] = [LAT, LON]
raw["query_radius_m"] = R
out = os.path.join(ROOT, "osm", f"{NAME}_area_raw.json")
with open(out, "w", encoding="utf-8") as f:
    json.dump(raw, f, ensure_ascii=False)
els = raw["elements"]
cnt = {}
for e in els:
    t = e.get("tags", {})
    k = "building" if "building" in t or "building:part" in t else next((x for x in ("highway", "natural", "landuse", "leisure", "waterway", "railway", "amenity") if x in t), "other")
    cnt[(e["type"], k)] = cnt.get((e["type"], k), 0) + 1
lines = [f"存檔 {out}，元素 {len(els)}"] + [f"  {a} {b}: {n}" for (a, b), n in sorted(cnt.items())]
bh = [e for e in els if e["type"] == "way" and "building" in e.get("tags", {})]
withh = sum(1 for e in bh if "height" in e["tags"] or "building:levels" in e["tags"])
lines.append(f"建築 {len(bh)} 棟，有高度或樓層資料的 {withh} 棟")
hw = {}
for e in els:
    if e["type"] == "way" and "highway" in e.get("tags", {}):
        t = e["tags"]
        k = (t.get("name", "(無名)"), t["highway"], t.get("lanes", "?"), t.get("layer", "0"), "橋" if t.get("bridge") else "")
        hw[k] = hw.get(k, 0) + 1
for k, n in sorted(hw.items(), key=lambda kv: -kv[1])[:40]:
    lines.append(f"  路 {n:2d} 段 {k}")
open(os.path.join(ROOT, "osm", f"{NAME}_area_summary.txt"), "w", encoding="utf-8").write("\n".join(lines))
print("\n".join(lines[:3]))
