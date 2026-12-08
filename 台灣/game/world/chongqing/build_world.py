"""台2乙 重慶北路三段（379 號前，街景 spot01）— 基本世界（新路段規則第 1 步：OSM ＋基本形狀）。

資料：osm/chongqing_area_raw.json（tools/fetch_osm_area.py chongqing 25.075779 121.5139075 400）
  - 道路：OSM 每條路做路面；重慶北路（primary）照 lanes 畫車道線（左黃實線、右白實線、白虛線 4/6 m）
  - 中央分隔島：北向車道左側的低矮水泥島（街景 spot01）
  - 房子：OSM 建築輪廓拉高，高度 = 樓層 × 3.3 m（沒樓層資料的當 2 樓）；近處幾棟照街景配顏色
  - 橋：bridge＋layer≥1 的路做箱梁＋橋墩（慶昌橋、台北交流道匝道、中山高）
  - 門架標誌：spot01 頭頂的「士林北投 / 桃園基隆」門架（粗模）
共用圓山的柏油、標線漆、天空、街景相機（game/world/yuanshan/build_world.py）。

座標：x = 東、y = 北，公尺，原點 = spot01 街景點（TWD97 TM2），1 Blender 單位 = 1 m。
執行：powershell -File tools\\blender_run.ps1 game\\world\\chongqing\\build_world.py [norender]
輸出：chongqing_world.blend、renders/c1_*.png
"""
import json
import math
import os
import random
import sys

import bmesh
import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from osm_extract_yuanshan import to_tm2  # noqa: E402

OSM = os.path.join(ROOT, "osm", "chongqing_area_raw.json")
RENDERS = os.path.join(HERE, "renders")
os.makedirs(RENDERS, exist_ok=True)

# 圓山建造程式裡的共用函式（柏油、標線、天空、相機）；不跑它的 main()
_yp = os.path.join(ROOT, "game", "world", "yuanshan", "build_world.py")
Y = {"__file__": _yp, "__name__": "yuanshan_shared"}
exec(compile(open(_yp, encoding="utf-8").read().rsplit("\nmain()", 1)[0], _yp, "exec"), Y)
Y["RENDERS"] = RENDERS                # 算圖存到重慶的 renders/

# ===================== 參數 =====================
SPOT1 = (25.075779, 121.5139075)     # 街景 spot01（北向車道，379 號前）
SPOT2 = (25.0758138, 121.5137518)    # 街景 spot02（對面南向車道旁）
CAM_H = 2.5
RADIUS = 400.0
LANE_W = 3.3                          # 市區車道寬
LEVEL_H = 3.3
DEFAULT_LEVELS = 2
BRIDGE_LAYER_H = 6.5                  # 每層 layer 高
PIER_STEP = 30.0
VER = "c1"
WIDTH = {"primary": None, "secondary": None, "tertiary": None, "motorway": None, "motorway_link": 7.0,
         "trunk": None, "residential": 6.0, "service": 4.5, "unclassified": 6.0, "living_street": 5.0,
         "tertiary_link": 4.0, "primary_link": 4.0}
# 路面重疊時誰在上面（主要道路最上面，避免交叉口閃爍）
ROAD_Z = {"primary": 0.0, "secondary": -0.003, "tertiary": -0.005, "motorway": -0.004,
          "motorway_link": -0.007, "tertiary_link": -0.008, "primary_link": -0.008}
LANE_DEFAULT = {"primary": 3, "secondary": 2, "tertiary": 2, "motorway": 3, "trunk": 2}
# 近處房子顏色（照 spot01 / spot02 街景）
BUILD_COLOR = {
    949711635: (0.42, 0.27, 0.24),   # 東側 8 樓公寓：磚紅拱廊（spot01 h95）
    949711637: (0.40, 0.26, 0.24),   # 西側 7 樓：粉紅磁磚（大展當鋪）
    949711636: (0.30, 0.38, 0.44),   # 震欣大樓 10 樓：藍灰玻璃帷幕
    949711639: (0.62, 0.62, 0.60),   # 西側 2 樓：灰白（龍駿汽車）
    949711638: (0.60, 0.56, 0.48),   # 西側 2 樓：米黃（Shih Hsin）
    949711634: (0.58, 0.55, 0.50),   # 東側 4 樓
}


# ===================== OSM =====================
def load_osm():
    raw = json.load(open(OSM, encoding="utf-8"))
    ox, oy = to_tm2(*SPOT1)

    def loc(p):
        x, y = to_tm2(p["lat"], p["lon"])
        return (x - ox, y - oy)

    ways = []
    for e in raw["elements"]:
        if e["type"] == "way" and "geometry" in e:
            pts = np.array([loc(p) for p in e["geometry"]], float)
            if np.min(np.linalg.norm(pts, axis=1)) < RADIUS:
                ways.append((e["id"], e.get("tags", {}), pts))
    return ways, np.array(loc({"lat": SPOT2[0], "lon": SPOT2[1]}))


def frames(pts, step=1.0, ext=0.0):
    """折線 → 每 step 公尺一點＋切線、左法線、弧長；ext = 兩端各延長（遮接縫）。"""
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    keep = np.concatenate([[True], seg > 1e-6])
    pts = pts[keep]
    if len(pts) < 2:
        return None
    d0 = (pts[1] - pts[0]) / np.linalg.norm(pts[1] - pts[0])
    d1 = (pts[-1] - pts[-2]) / np.linalg.norm(pts[-1] - pts[-2])
    pts = np.vstack([pts[0] - d0 * ext, pts[1:-1], pts[-1] + d1 * ext]) if len(pts) > 2 else \
        np.vstack([pts[0] - d0 * ext, pts[-1] + d1 * ext])
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)])
    t = np.append(np.arange(0, s[-1], step), s[-1])
    mid = np.stack([np.interp(t, s, pts[:, 0]), np.interp(t, s, pts[:, 1])], 1)
    if len(mid) > 4:
        mid = Y["smooth"](mid, 2)
    tan = np.gradient(mid, axis=0)
    tan /= np.maximum(np.linalg.norm(tan, axis=1, keepdims=True), 1e-9)
    left = np.stack([-tan[:, 1], tan[:, 0]], 1)
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(mid, axis=0), axis=1))])
    return mid, tan, left, s


def road_width(t):
    hw = t["highway"]
    if hw not in WIDTH:
        return None, 0
    if WIDTH[hw] is not None:
        return WIDTH[hw], 0
    try:
        n = int(t.get("lanes", LANE_DEFAULT.get(hw, 2)))
    except ValueError:
        n = LANE_DEFAULT.get(hw, 2)
    if t.get("oneway") != "yes" and "lanes" not in t:
        n *= 2
    return n * LANE_W, n


# ===================== 小工具 =====================
def coll(name):
    c = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(c)
    return c


def mat(name, rgb, rough=0.85, metal=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = tuple(rgb) + (1,)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    return m


def move_to(ob, c):
    for u in list(ob.users_collection):
        u.objects.unlink(ob)
    c.objects.link(ob)


def sweep_box(name, mid, left, off0, off1, z0, z1, m, c):
    """沿中線、橫向 off0..off1、高 z0..z1 的長條方塊（分隔島、箱梁、護欄）。"""
    v, f = [], []
    n = len(mid)
    prof = [(off0, z0), (off1, z0), (off1, z1), (off0, z1)]
    for i in range(n):
        for o, z in prof:
            p = mid[i] + left[i] * o
            v.append((p[0], p[1], z))
    for i in range(n - 1):
        for k in range(4):
            k2 = (k + 1) % 4
            f.append((i * 4 + k, i * 4 + k2, (i + 1) * 4 + k2, (i + 1) * 4 + k))
    f += [(3, 2, 1, 0), tuple((n - 1) * 4 + k for k in range(4))]
    me = bpy.data.meshes.new(name)
    me.from_pydata(v, [], f)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])   # 封閉方塊：法線一律朝外
    bm.to_mesh(me)
    bm.free()
    me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    c.objects.link(ob)
    return ob


def box(name, cx, cy, z0, sx, sy, sz, ang, m, c):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(cx, cy, z0 + sz / 2), rotation=(0, 0, ang))
    ob = bpy.context.active_object
    ob.name = name
    ob.scale = (sx, sy, sz)
    ob.data.materials.append(m)
    move_to(ob, c)
    return ob


# ===================== 道路 =====================
def build_roads(ways, asphalt, white, yellow):
    c = coll("Roads")
    concrete = mat("Median_Concrete", (0.36, 0.36, 0.34), 0.9)
    n_road = n_line = 0
    medians = []
    for wid, t, pts in ways:
        if "highway" not in t or int(t.get("layer", "0") or 0) != 0 or t.get("tunnel"):
            continue
        w, lanes = road_width(t)
        if w is None:
            continue
        fr = frames(pts, 1.0, ext=0.6)
        if fr is None:
            continue
        mid, tan, left, s = fr
        ob = Y["ribbon"](f"Road_{wid}", mid, left, s, -w / 2, w / 2, ROAD_Z.get(t["highway"], -0.012), asphalt)
        bm = bmesh.new()                      # 路面每一面都朝上（朝下的面法線貼圖會變黑；急彎處會有翻面）
        bm.from_mesh(ob.data)
        bmesh.ops.reverse_faces(bm, faces=[f for f in bm.faces if f.normal.z < 0])
        bm.to_mesh(ob.data)
        bm.free()
        move_to(ob, c)
        n_road += 1
        if t["highway"] == "primary" and t.get("oneway") == "yes":
            fr2 = frames(pts, 1.0)
            mid2, _, left2, s2 = fr2
            z = 0.006
            for o in (-w / 2 + 0.25,):
                move_to(Y["dashed"](f"Line_Edge_{wid}", mid2, left2, s2, o, z, white), c)
            move_to(Y["dashed"](f"Line_Yellow_{wid}", mid2, left2, s2, w / 2 - 0.25, z, yellow), c)
            for k in range(1, lanes):
                move_to(Y["dashed"](f"Line_Lane{k}_{wid}", mid2, left2, s2, w / 2 - k * LANE_W, z,
                                    white, Y["DASH"], Y["GAP"]), c)
            n_line += lanes + 1
            # 中央分隔島：每向車道左側（台灣靠右）外貼 0.45 m 寬的低矮水泥島（兩向各半，中間接起來）
            medians.append(sweep_box(f"Median_{wid}", mid2, left2, w / 2, w / 2 + 0.45, 0.0, 0.42, concrete, c))
    print(f"路面 {n_road} 條、primary 標線 {n_line} 條、分隔島 {len(medians)} 段")


def build_bridges(ways, deck_mat, rail_mat):
    c = coll("Bridges")
    n = 0
    for wid, t, pts in ways:
        if "highway" not in t or not t.get("bridge"):
            continue
        layer = int(t.get("layer", "1") or 1)
        if layer < 1:
            continue
        w, _ = road_width(t)
        if w is None:
            continue
        fr = frames(pts, 1.0, ext=0.3)
        if fr is None:
            continue
        mid, tan, left, s = fr
        top = layer * BRIDGE_LAYER_H
        sweep_box(f"Deck_{wid}", mid, left, -w / 2 - 0.5, w / 2 + 0.5, top - 1.6, top, deck_mat, c)
        for sgn in (-1, 1):
            o = sgn * (w / 2 + 0.25)
            sweep_box(f"Parapet_{wid}_{sgn}", mid, left, o - 0.25, o + 0.25, top, top + 1.0, rail_mat, c)
        for k in range(0, len(s), int(PIER_STEP)):
            p = mid[k]
            box(f"Pier_{wid}_{k}", p[0], p[1], -0.5, 1.6, 2.2, top - 1.1, math.atan2(tan[k][1], tan[k][0]), deck_mat, c)
        n += 1
    print(f"橋 {n} 條")


# ===================== 房子 =====================
def build_buildings(ways):
    c = coll("Buildings")
    rnd = random.Random(11)
    palette = [mat(f"Bldg_{i}", rgb, 0.85) for i, rgb in enumerate(
        ((0.55, 0.53, 0.50), (0.62, 0.60, 0.56), (0.45, 0.42, 0.40), (0.50, 0.46, 0.42), (0.66, 0.64, 0.60)))]
    named = {k: mat(f"Bldg_{k}", v, 0.8 if k != 949711636 else 0.25, 0.0) for k, v in BUILD_COLOR.items()}
    n = 0
    for wid, t, pts in ways:
        if "building" not in t and "building:part" not in t:
            continue
        if t.get("building") in ("roof",) or t.get("layer", "0").startswith("-") or wid in DETAILED:
            continue
        try:
            lv = float(t.get("building:levels", DEFAULT_LEVELS))
        except ValueError:
            lv = DEFAULT_LEVELS
        h = float(str(t.get("height", "0")).split()[0] or 0) or lv * LEVEL_H
        ring = pts[:-1] if np.allclose(pts[0], pts[-1]) else pts
        if len(ring) < 3:
            continue
        area2 = np.sum(ring[:, 0] * np.roll(ring[:, 1], -1) - np.roll(ring[:, 0], -1) * ring[:, 1])
        if area2 < 0:
            ring = ring[::-1]
        bm = bmesh.new()
        vs = [bm.verts.new((p[0], p[1], 0.0)) for p in ring]
        try:
            face = bm.faces.new(vs)
        except ValueError:
            bm.free()
            continue
        r = bmesh.ops.extrude_face_region(bm, geom=[face])
        top = [g for g in r["geom"] if isinstance(g, bmesh.types.BMVert)]
        bmesh.ops.translate(bm, verts=top, vec=(0, 0, h))
        bmesh.ops.reverse_faces(bm, faces=[face])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        me = bpy.data.meshes.new(f"Bldg_{wid}")
        bm.to_mesh(me)
        bm.free()
        me.materials.append(named.get(wid) or rnd.choice(palette))
        ob = bpy.data.objects.new(f"Bldg_{wid}", me)
        ob["levels"] = lv
        c.objects.link(ob)
        n += 1
    print(f"房子 {n} 棟")


# ===================== 精細房子（game/assets/buildings） =====================
# 這些 OSM 建築由精細資產取代，粗模不拉高
DETAILED = {949711639, 949711637}
WEST_ROW_ANCHOR = 949711639     # 精細資產原點 = 這棟輪廓的南端前緣（臨街那條邊的南端）


def place_west_row(ways):
    """西側那排（Shih Hsin、灰屋、龍駿、大展）：從 game/assets 載入，原點對到 OSM 949711639 臨街邊南端，
    本地 x 沿臨街邊往北、本地 y 往屋裡。"""
    ring = next(p for wid, t, p in ways if wid == WEST_ROW_ANCHOR)
    ring = ring[:-1] if np.allclose(ring[0], ring[-1]) else ring
    edges = [(ring[i], ring[(i + 1) % len(ring)]) for i in range(len(ring))]
    a, b = max(edges, key=lambda e: (e[0][0] + e[1][0]) / 2)      # 最東的邊 = 臨重慶北路
    if b[1] < a[1]:
        a, b = b, a                                                  # 由南往北
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    path = os.path.join(ROOT, "game", "assets", "buildings", "cq_west_row", "cq_west_row.blend")
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.collections = ["CQ_West_Row"]
    col = dst.collections[0]
    bpy.context.scene.collection.children.link(col)
    root = bpy.data.objects["CQ_West_Row_Root"]
    root.location = (a[0], a[1], 0.0)
    root.rotation_euler = (0, 0, ang)
    print(f"西側精細房子：原點 ({a[0]:.2f}, {a[1]:.2f})，臨街邊 {np.linalg.norm(b - a):.1f} m、方向 {math.degrees(ang):.1f}°")


# ===================== 門架標誌（spot01 頭頂） =====================
def build_gantry():
    """spot01 前方 ~5 m 的門架：分隔島上一支桁架柱（x≈−4.8）、東側人行道一支（x≈+11），
    頂部桁架 6.0–7.4 m，兩面綠色指標（士林北投 ↓、桃園基隆 ↗）。粗模，之後精細建模。"""
    c = coll("Gantry")
    steel = mat("Gantry_Steel", (0.55, 0.56, 0.56), 0.5, 0.8)
    green = mat("Sign_Green", (0.02, 0.22, 0.12), 0.5)
    y = 5.0
    for x in (-4.9, 11.0):
        box(f"Gantry_Post_{x:+.0f}", x, y, 0.0, 0.7, 0.7, 7.4, 0.0, steel, c)
    box("Gantry_Truss", 3.0, y, 6.0, 16.6, 1.0, 1.4, 0.0, steel, c)
    box("Sign_ShilinBeitou", -0.5, y - 0.6, 6.3, 4.4, 0.12, 2.0, 0.0, green, c)
    box("Sign_TaoyuanKeelung", 8.0, y - 0.6, 6.3, 4.8, 0.12, 2.4, 0.0, green, c)


# ===================== 場景 =====================
def ground():
    c = coll("Ground")
    pave = mat("Ground_Pavement", (0.30, 0.29, 0.27), 0.9)
    bpy.ops.mesh.primitive_plane_add(size=2 * RADIUS + 400, location=(0, 0, -0.02))
    g = bpy.context.active_object
    g.name = "Ground"
    g.data.materials.append(pave)
    move_to(g, c)


def sv_cam(name, pos, heading, fov=90.0):
    cd = bpy.data.cameras.new(name)
    cd.sensor_fit = "HORIZONTAL"
    cd.lens = 18.0 / math.tan(math.radians(fov / 2))
    cd.clip_end = 3000
    ob = bpy.data.objects.new(name, cd)
    ob.location = (pos[0], pos[1], CAM_H)
    ob.rotation_euler = (math.radians(90), 0, math.radians(-heading))
    bpy.context.scene.collection.objects.link(ob)
    return ob


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.use_denoising = True
    sc.view_settings.view_transform = "AgX"
    Y["world_overcast"]()
    ways, spot2 = load_osm()
    print(f"OSM {len(ways)} 條 way（半徑 {RADIUS:.0f} m）；spot02 在 ({spot2[0]:.1f}, {spot2[1]:.1f})")
    ground()
    asphalt = Y["make_asphalt"]()
    white = Y["make_paint"]("Paint_White", (0.62, 0.62, 0.60))
    yellow = Y["make_paint"]("Paint_Yellow", (0.58, 0.40, 0.06))
    build_roads(ways, asphalt, white, yellow)
    build_bridges(ways, mat("Bridge_Concrete", (0.42, 0.42, 0.40), 0.9), mat("Bridge_Rail", (0.30, 0.50, 0.40), 0.6))
    build_buildings(ways)
    place_west_row(ways)
    build_gantry()
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "chongqing_world.blend"))
    if "norender" in sys.argv:
        return
    for tag, pos in (("s1", np.zeros(2)), ("s2", spot2)):
        for h, nm in ((5, "N"), (95, "E"), (185, "S"), (275, "W")):
            cam = sv_cam(f"Cam_{tag}_{nm}", pos, h)
            Y["render"](cam, f"{VER}_{tag}_{nm}_h{h}.png", (800, 484), 32)


main()
