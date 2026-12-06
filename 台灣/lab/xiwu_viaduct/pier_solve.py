"""汐五高架橋墩定位：街景照片裡橋墩的方向（方位角）→ 射線跟高架中心線（貝茲）相交 → 橋墩位置與里程 s。

觀測值寫在 OBS：(街景點經緯度, 照片方位角 h, 橋墩在 800 寬截圖的 x, 垂直視角 y)。
用法：tools/blender_run.ps1 lab/xiwu_viaduct/pier_solve.py
"""
import json
import math
import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from osm_extract_yuanshan import to_tm2  # noqa: E402

D = json.load(open(os.path.join(ROOT, "osm", "yuanshan_section_twd97.json"), encoding="utf-8"))

P1 = (25.075561, 121.5242358)     # 起點
P2 = (25.075887, 121.5233025)     # 西 100 m
OBS = [
    ("北墩A", P2, 20, 200, 90),
    ("北墩A", P2, 290, 780, 90),
    ("南墩B", P1, 290, 290, 90),
    ("南墩C", P2, 290, 345, 90),
    ("北墩D", P1, 85, 690, 40),
    ("南墩E", P1, 135, 335, 40),
    ("北墩N1(梁底低於視線處)", P1, 20, 700, 90),
    ("北墩N1(梁底低於視線處)", P1, 20, 760, 90),
]


def local(ll):
    x, y = to_tm2(*ll)
    return np.array([x - D["origin_tm2"][0], y - D["origin_tm2"][1]])


def bearing(h, x, vfov, w=800, hgt=600):
    f = (hgt / 2) / math.tan(math.radians(vfov / 2))
    return h + math.degrees(math.atan((x - w / 2) / f))


def curve_pts(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    me = ob.evaluated_get(dg).to_mesh()
    p = np.array([(ob.matrix_world @ v.co)[:2] for v in me.vertices])
    return p


def order_poly(p):
    # 曲線轉 mesh 的頂點本來就照順序；保險起見用最近鄰串
    return p


def intersect(o, b_deg, poly):
    d = np.array([math.sin(math.radians(b_deg)), math.cos(math.radians(b_deg))])
    best = None
    s_acc = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(poly, axis=0), axis=1))])
    for i in range(len(poly) - 1):
        a, b = poly[i], poly[i + 1]
        e = b - a
        m = np.array([[d[0], -e[0]], [d[1], -e[1]]])
        if abs(np.linalg.det(m)) < 1e-9:
            continue
        t, u = np.linalg.solve(m, a - o)
        if t > 0 and 0 <= u <= 1:
            if best is None or t < best[0]:
                best = (t, a + u * e, s_acc[i] + u * np.linalg.norm(e))
    return best


def main():
    bpy.ops.wm.open_mainfile(filepath=os.path.join(ROOT, "game", "world", "yuanshan", "yuanshan_world.blend"))
    curves = {ob.name: order_poly(curve_pts(ob)) for ob in bpy.data.objects if ob.name.startswith("Bezier_Xiwu")}
    p1 = local(P1)
    for n, poly in curves.items():
        k = int(np.argmin(np.linalg.norm(poly - p1, axis=1)))
        print(f"{n}: {len(poly)} 點，長 {np.sum(np.linalg.norm(np.diff(poly, axis=0), axis=1)):.0f} m，"
              f"離起點最近 {np.linalg.norm(poly[k]-p1):.1f} m，在起點的{'北' if poly[k][1] > p1[1] else '南'}邊")
    for name, ll, h, x, y in OBS:
        o = local(ll)
        b = bearing(h, x, y)
        for n, poly in curves.items():
            r = intersect(o, b, poly)
            if r:
                print(f"{name} 方位 {b:6.1f}° → {n}: 距離 {r[0]:6.1f} m，位置 ({r[1][0]:.1f}, {r[1][1]:.1f})，"
                      f"s = {r[2]:.1f}，離起點 {np.linalg.norm(r[1]-p1):.1f} m")


main()
