"""從 OpenStreetMap（Overpass API）抓一條路線（用 ref 編號，例如 台2乙）的所有路段，存成 osm/<名稱>_raw.json。

用法："<blender>/5.3/python/bin/python.exe" -I tools/fetch_osm_route.py 台2乙 tai2b [南 西 北 東]
  第一個參數：OSM 的 ref 值；第二個：檔名用的英文名；後四個：搜尋範圍（預設北台灣）。
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REF, NAME = sys.argv[1], sys.argv[2]
BBOX = tuple(float(v) for v in sys.argv[3:7]) if len(sys.argv) >= 7 else (24.90, 121.30, 25.30, 121.70)
URLS = ["https://overpass.private.coffee/api/interpreter", "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]

q = f"""[out:json][timeout:180];
(
  way["ref"~"(^|;)\\s*{REF}\\s*($|;)"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});
  relation["ref"="{REF}"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});
);
out geom tags;"""

data = urllib.parse.urlencode({"data": q}).encode()
last = None
for url in URLS:
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": "osm-world-builder/1.0"})
            with urllib.request.urlopen(req, timeout=240) as r:
                raw = json.loads(r.read().decode("utf-8"))
            break
        except Exception as e:                      # 伺服器忙就等一下再試
            last = e
            print("重試", url, e, flush=True)
            time.sleep(10 * (attempt + 1))
    else:
        continue
    break
else:
    raise SystemExit(f"Overpass 抓不到：{last}")

out = os.path.join(ROOT, "osm", f"{NAME}_raw.json")
with open(out, "w", encoding="utf-8") as f:
    json.dump(raw, f, ensure_ascii=False)
ways = [e for e in raw["elements"] if e["type"] == "way"]
rels = [e for e in raw["elements"] if e["type"] == "relation"]
print("存檔", out, "路段", len(ways), "relation", len(rels))
lats = [p["lat"] for w in ways for p in w["geometry"]]
lons = [p["lon"] for w in ways for p in w["geometry"]]
if lats:
    print("範圍 緯度", round(min(lats), 4), "~", round(max(lats), 4), " 經度", round(min(lons), 4), "~", round(max(lons), 4))
names = {}
for w in ways:
    t = w.get("tags", {})
    k = (t.get("name", "(無名)"), t.get("highway", "?"), t.get("lanes", "?"), t.get("oneway", "no"))
    names[k] = names.get(k, 0) + 1
for k, v in sorted(names.items(), key=lambda kv: -kv[1]):
    print(f"  {v:3d} 段  名稱={k[0]}  等級={k[1]}  車道={k[2]}  單行={k[3]}")
