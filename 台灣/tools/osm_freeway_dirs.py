"""把一段國道的 OSM（fetch_osm_route.py 抓的）分成兩個行車方向，串成連續中心線，並沿線每 STEP 公尺排街景取樣點。

用法："<blender>/5.3/python/bin/python.exe" -I tools/osm_freeway_dirs.py <raw.json> <輸出名> <主線名稱> [STEP=500]
輸出：osm/<輸出名>_dirs.json：
  {"dirs": {"W": {...}, "E": {...}}}，每個方向 = 串好的 way id 清單、點（lat, lon）、長度、取樣點（lat, lon, heading）
  國道 1 號在台北東西向：往西 = 南下（汐止 → 圓山）、往東 = 北上（圓山 → 汐止）。
"""
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW, NAME, MAIN = sys.argv[1], sys.argv[2], sys.argv[3]
STEP = float(sys.argv[4]) if len(sys.argv) > 4 else 500.0
LAT0 = 25.06


def xy(p):
    return ((p[1] - 121.5) * 111320 * math.cos(math.radians(LAT0)), (p[0] - LAT0) * 111320)


raw = json.load(open(RAW, encoding="utf-8"))
ways = {}
for e in raw["elements"]:
    t = e.get("tags", {})
    # 主線名稱，或主線上的橋（例如「圓山大橋」也是國道 1 號主線，OSM 用橋名）；排除平行的汐五高架
    if e["type"] == "way" and t.get("highway") == "motorway" and "geometry" in e and \
            (t.get("name") == MAIN or (t.get("bridge") and "汐止五股" not in t.get("name", "") and "高架" not in t.get("name", ""))):
        ways[e["id"]] = {"tags": t, "pts": [(g["lat"], g["lon"]) for g in e["geometry"]]}


def direction(w):
    a, b = xy(w["pts"][0]), xy(w["pts"][-1])
    return "E" if b[0] > a[0] else "W"


def chain(ids):
    """把同方向的 way 用端點相接串起來；回傳最長的一串。"""
    starts = {}
    for i in ids:
        starts.setdefault(ways[i]["pts"][0], []).append(i)
    ends = {ways[i]["pts"][-1] for i in ids}
    best = []
    for i in ids:
        if ways[i]["pts"][0] in ends:
            continue                          # 不是起點
        seq, cur, seen = [i], i, {i}
        while True:
            nxt = [j for j in starts.get(ways[cur]["pts"][-1], []) if j not in seen]
            if not nxt:
                break
            cur = max(nxt, key=lambda j: int(ways[j]["tags"].get("lanes", "0") or 0))   # 分岔取車道多的（主線）
            seq.append(cur)
            seen.add(cur)
        if sum(seg_len(ways[j]["pts"]) for j in seq) > sum(seg_len(ways[j]["pts"]) for j in best):
            best = seq
    return best


def seg_len(pts):
    return sum(math.dist(xy(a), xy(b)) for a, b in zip(pts, pts[1:]))


out = {"main": MAIN, "step": STEP, "dirs": {}}
for d in ("W", "E"):
    ids = [i for i, w in ways.items() if direction(w) == d]
    seq = chain(ids)
    pts = []
    for i in seq:
        pts += ways[i]["pts"] if not pts else ways[i]["pts"][1:]
    P = [xy(p) for p in pts]
    s = [0.0]
    for a, b in zip(P, P[1:]):
        s.append(s[-1] + math.dist(a, b))
    samples = []
    t = 50.0
    k = 0
    while t < s[-1] - 50:
        while s[k + 1] < t:
            k += 1
        f = (t - s[k]) / max(s[k + 1] - s[k], 1e-9)
        lat = pts[k][0] + (pts[k + 1][0] - pts[k][0]) * f
        lon = pts[k][1] + (pts[k + 1][1] - pts[k][1]) * f
        dx, dy = P[k + 1][0] - P[k][0], P[k + 1][1] - P[k][1]
        samples.append({"s": round(t), "lat": round(lat, 7), "lon": round(lon, 7),
                        "heading": round(math.degrees(math.atan2(dx, dy)) % 360, 1)})
        t += STEP
    lanes = sorted({ways[i]["tags"].get("lanes", "?") for i in seq})
    out["dirs"][d] = {"label": "南下（往西）" if d == "W" else "北上（往東）", "ways": seq, "length_m": round(s[-1]),
                      "lanes": lanes, "points": [[round(a, 7), round(b, 7)] for a, b in pts], "samples": samples}
    print(f"{d} {out['dirs'][d]['label']}: {len(seq)} 段、{s[-1] / 1000:.2f} km、車道 {lanes}、"
          f"經度 {min(p[1] for p in pts):.4f}–{max(p[1] for p in pts):.4f}、取樣點 {len(samples)}")
json.dump(out, open(os.path.join(ROOT, "osm", f"{NAME}_dirs.json"), "w", encoding="utf-8"), ensure_ascii=False)
