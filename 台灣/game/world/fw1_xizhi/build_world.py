"""國道1號 圓山 → 汐止（約 17.6 km）— 基本世界（新路段規則第 1 步：OSM ＋基本形狀）。

資料：osm/fw1_xizhi_raw.json（165 way）、osm/fw1_xizhi_dirs.json（tools/osm_freeway_dirs.py：南下 W、北上 E 各一串）
  - 兩個行車方向各自一條路面：寬 = 車道數 × 3.75 + 左路肩 0.75 + 右路肩 3.0（車道數照每段 OSM lanes）
  - 標線：左黃實線、右白實線、車道白虛線 4/6 m
  - 中央：每個方向左側一道 NJ 型混凝土護欄（街景：上有綠色防眩板 / 樹籬，之後精細）
  - 外側：W 字護欄（舊專案基隆段 S02_build.py 的斷面＋C 型鋼立柱每 2 m）或混凝土護牆，照街景分段（WBEAM_S，各方向里程）
  - 高架段（OSM layer ≥ 1）：路面抬高＋箱梁＋橋墩，高度沿線平滑過渡
  - 汐止五股高架：上方另一條高架（箱梁＋橋墩，粗模）
房子、隔音牆、門架、交流道匝道：還沒做（見 README 待精細清單）。

座標：x = 東、y = 北（TWD97 TM2 減 ORIGIN），1 Blender 單位 = 1 m。
執行：powershell -File tools\\blender_run.ps1 game\\world\\fw1_xizhi\\build_world.py [norender]
輸出：fw1_xizhi_world.blend、renders/x1_*.png
"""
import json
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import kdtree

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from osm_extract_yuanshan import to_tm2  # noqa: E402

RAW = os.path.join(ROOT, "osm", "fw1_xizhi_raw.json")
DIRS = os.path.join(ROOT, "osm", "fw1_xizhi_dirs.json")
RENDERS = os.path.join(HERE, "renders")
os.makedirs(RENDERS, exist_ok=True)

_yp = os.path.join(ROOT, "game", "world", "yuanshan", "build_world.py")
Y = {"__file__": _yp, "__name__": "yuanshan_shared"}
exec(compile(open(_yp, encoding="utf-8").read().rsplit("\nmain()", 1)[0], _yp, "exec"), Y)
Y["RENDERS"] = RENDERS

# ===================== 參數 =====================
ORIGIN_LL = (25.0730, 121.6150)        # 本段原點（中間附近，避免 17 km 長的浮點誤差）
LANE_W = 3.75
SH_L, SH_R = 0.75, 3.0                 # 左（內）路肩、右（外）路肩
LAYER_H = 7.0                          # OSM 每層 layer 的高度
RAMP = 120.0                           # 高度過渡長度（m）
PIER_STEP = 30.0
CAM_H = 2.5
VER = "x1"
# 外側用 W 字護欄的里程範圍（各方向自己的 s；街景每 200 m 補抓 refs/wbeam200/，起訖取前後兩張的中點），其他用混凝土護牆
WBEAM_S = {"W": [(0, 700), (1300, 1700), (2100, 2300), (2700, 3700)],
           "E": [(13300, 14700), (14900, 15100), (15300, 15500), (16900, 99999)]}
CPU = "cpu" in sys.argv                # 算圖用 CPU（GPU 在忙 bake 時）

# 舊專案（國道1號基隆段_街景版 S02_build.py）的 W 板斷面：(橫向往外, 高)，原點 = W 板背面中心
W_P = [(0.000, -0.155), (0.020, -0.150), (0.075, -0.105), (0.083, -0.080), (0.075, -0.055), (0.030, -0.020),
       (0.022, 0.0), (0.030, 0.020), (0.075, 0.055), (0.083, 0.080), (0.075, 0.105), (0.020, 0.150), (0.000, 0.155)]
CURB_H = 0.20
WBEAM_Z = CURB_H + 0.55                # W 板中心離路面
POST_STEP = 2.0
CURB_MAT = [None]                       # 護欄緣石材質（main 裡設定）


# ===================== 讀資料 =====================
ORIGIN_XY = None                        # 接到別的世界時（圓山）用它的 TM2 原點
KEEP_MID = None                         # 接到別的世界時：它的中線（交界處高度要對上）
XW_KEEP = None                          # 接圓山時：原版精細汐五的中線（xy），那段不重做
YS_INNER = 1.40                         # 圓山內路肩（中線到黃線）
XW_Z = 11.0                            # 原版汐五頂面高（yuanshan/viaduct.py Z_TOP）


def loader():
    ox, oy = ORIGIN_XY or to_tm2(*ORIGIN_LL)

    def loc(lat, lon):
        x, y = to_tm2(lat, lon)
        return (x - ox, y - oy)
    return loc, (ox, oy)


def carriageways(loc):
    """每個方向：串好的點（x, y）＋每點的車道數、layer、經度。"""
    raw = {e["id"]: e for e in json.load(open(RAW, encoding="utf-8"))["elements"] if e["type"] == "way"}
    dirs = json.load(open(DIRS, encoding="utf-8"))["dirs"]
    out = {}
    for d, info in dirs.items():
        P, lanes, layer, lon = [], [], [], []
        for wid in info["ways"]:
            e = raw[wid]
            t = e.get("tags", {})
            n = int(str(t.get("lanes", "3")).split(";")[0] or 3)
            ly = int(t.get("layer", "0") or 0) if t.get("bridge") else 0
            g = e["geometry"] if not P else e["geometry"][1:]
            for p in g:
                P.append(loc(p["lat"], p["lon"]))
                lanes.append(n)
                layer.append(max(ly, 0))
                lon.append(p["lon"])
        out[d] = (np.array(P), np.array(lanes, float), np.array(layer, float), np.array(lon))
    return out, raw


def resample(P, attrs, step=1.0):
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    keep = np.concatenate([[True], seg > 1e-6])
    P = P[keep]
    attrs = [a[keep] for a in attrs]
    s0 = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    t = np.append(np.arange(0, s0[-1], step), s0[-1])
    mid = np.stack([np.interp(t, s0, P[:, 0]), np.interp(t, s0, P[:, 1])], 1)
    mid = Y["smooth"](mid, 3)
    # 屬性取最近的原始點（階梯），之後另外平滑
    idx = np.clip(np.searchsorted(s0, t, side="right") - 1, 0, len(P) - 1)
    out = [a[idx] for a in attrs]
    tan = np.gradient(mid, axis=0)
    tan /= np.maximum(np.linalg.norm(tan, axis=1, keepdims=True), 1e-9)
    left = np.stack([-tan[:, 1], tan[:, 0]], 1)
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(mid, axis=0), axis=1))])
    return mid, tan, left, s, out


def ease(v, s, length):
    """階梯值沿弧長平滑（滑動平均，長度 length m）。"""
    k = max(int(length), 1)
    pad = np.concatenate([np.full(k, v[0]), v, np.full(k, v[-1])])
    c = np.convolve(pad, np.ones(2 * k + 1) / (2 * k + 1), mode="same")
    return c[k:-k]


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


def galv_mat():
    """W 字護欄鍍鋅鋼：沿用舊基隆端遊戲的貼圖（Desktop\\台灣\\web\\static.glb 的「鍍鋅鋼」，tex/keelung_galv_*.png），
    世界座標方塊投影（立面用 V 圖、平面用 H 圖的作法 → 這裡統一用 V 圖方塊投影，每 1 m 一格）。"""
    m = bpy.data.materials.new("WBeam_Galv_Keelung")
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0, 1.0, 1.0 / 3.0)    # V 圖 512×1536 = 1 m 寬 × 3 m 高
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    im = nt.nodes.new("ShaderNodeTexImage")
    im.image = bpy.data.images.load(os.path.join(HERE, "tex", "keelung_galv_V.png"), check_existing=True)
    im.projection = "BOX"
    im.projection_blend = 0.3
    nt.links.new(mp.outputs["Vector"], im.inputs["Vector"])
    nt.links.new(im.outputs["Color"], p.inputs["Base Color"])
    p.inputs["Metallic"].default_value = 0.6
    p.inputs["Roughness"].default_value = 0.45
    return m


def mesh_obj(name, v, f, m, c, uv=None, closed=False):
    me = bpy.data.meshes.new(name)
    me.from_pydata(v, [], f)
    if uv is not None:
        lay = me.uv_layers.new(name="UVMap")
        for poly in me.polygons:
            for li, vi in zip(poly.loop_indices, poly.vertices):
                lay.data[li].uv = uv[vi]
    bm = bmesh.new()
    bm.from_mesh(me)
    if closed:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    else:
        bmesh.ops.reverse_faces(bm, faces=[fc for fc in bm.faces if fc.normal.z < 0])
    bm.to_mesh(me)
    bm.free()
    me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    c.objects.link(ob)
    return ob


def strip(name, mid, left, s, o0, o1, z, m, c):
    """沿線帶狀面，o0/o1/z 可以是每點陣列；UV 公尺。"""
    n = len(mid)
    o0, o1, z = (np.broadcast_to(a, n) for a in (o0, o1, z))
    v, f, uv = [], [], []
    for i in range(n):
        a = mid[i] + left[i] * o0[i]
        b = mid[i] + left[i] * o1[i]
        v += [(a[0], a[1], z[i]), (b[0], b[1], z[i])]
        uv += [(s[i], o0[i]), (s[i], o1[i])]
    f = [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(n - 1)]
    return mesh_obj(name, v, f, m, c, uv)


def sweep(name, mid, left, s, prof, zbase, m, c, step=1):
    """沿線掃斷面 prof = [(橫向偏移陣列或常數, 高)]；zbase = 每點基準高。封閉長條。"""
    idx = list(range(0, len(mid), step))
    if idx[-1] != len(mid) - 1:
        idx.append(len(mid) - 1)
    k = len(prof)
    v, f = [], []
    for i in idx:
        for o, h in prof:
            oo = o[i] if np.ndim(o) else o
            p = mid[i] + left[i] * oo
            v.append((p[0], p[1], zbase[i] + h))
    n = len(idx)
    for j in range(n - 1):
        for q in range(k):
            q2 = (q + 1) % k
            f.append((j * k + q, j * k + q2, (j + 1) * k + q2, (j + 1) * k + q))
    f += [tuple(range(k))[::-1], tuple((n - 1) * k + q for q in range(k))]
    return mesh_obj(name, v, f, m, c, closed=True)


# ===================== W 字護欄（舊基隆段斷面） =====================
def wbeam_post_mesh(steel):
    """C 型鋼 150x75 立柱＋墊塊＋底板（舊專案 S02 a 段），原點 = 緣石頂、W 板背面；本地 +X 沿路、+Y 往路內。"""
    bm = bmesh.new()

    def bx(cx, cy, cz, sx, sy, sz):
        r = bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=r["verts"])
        bmesh.ops.translate(bm, vec=(cx, cy, cz), verts=r["verts"])
    bx(0, -0.16, 0.31, 0.15, 0.012, 0.62)
    bx(-0.07, -0.12, 0.31, 0.01, 0.075, 0.62)
    bx(0.07, -0.12, 0.31, 0.01, 0.075, 0.62)
    bx(0, -0.12, 0.006, 0.22, 0.2, 0.012)
    bx(0, -0.07, 0.55, 0.15, 0.16, 0.36)

    def cyl(cx, cy, cz, r, h, seg, axis="Z"):
        res = bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r, radius2=r, depth=h)
        for v in res["verts"]:
            x, y, z = v.co.x, v.co.y, v.co.z + h / 2
            if axis == "Y":
                x, y, z = x, z, y
            v.co = (cx + x, cy + y, cz + z)
    for dx in (-0.07, 0.07):                      # 底板錨栓
        cyl(dx, -0.05, 0.0, 0.012, 0.045, 6)
    for dz in (0.47, 0.63):                       # W 板螺栓（往路內凸出）
        cyl(0, 0.02, dz, 0.014, 0.03, 8, "Y")
    me = bpy.data.meshes.new("WBeam_Post")
    bm.to_mesh(me)
    bm.free()
    me.materials.append(steel)
    return me


def build_wbeam(tag, mid, left, s, edge, zb, mask, steel, c):
    """edge = 每點外側路緣橫向偏移（負 = 右側）；mask = 這點用 W 護欄。W 板 + 立柱（實體化成一個網格）。"""
    runs, i, n = [], 0, len(mid)
    while i < n:
        if mask[i]:
            j = i
            while j + 1 < n and mask[j + 1]:
                j += 1
            if j - i > 10:
                runs.append((i, j))
            i = j + 1
        else:
            i += 1
    post = wbeam_post_mesh(steel)
    pv = [v.co.copy() for v in post.vertices]
    pf = [tuple(p.vertices) for p in post.polygons]
    for r, (i0, i1) in enumerate(runs):
        sl = slice(i0, i1 + 1)
        m2, l2, s2, e2, z2 = mid[sl], left[sl], s[sl], edge[sl], zb[sl]
        # W 板：斷面往外（右側 = −left 方向）
        # W 板在立柱靠路的那一面（立柱、墊塊在 W 板後面）：背面 = 路緣外 0.40 m，波峰往路內凸 0.083 m
        prof = [(e2 - 0.40 + 0.010 + x, WBEAM_Z + y) for x, y in W_P]
        prof = [(o, h) for o, h in prof] + [(e2 - 0.40 + 0.007, WBEAM_Z + 0.155),
                                             (e2 - 0.40 + 0.007, WBEAM_Z - 0.155)]
        sweep(f"WBeam_Rail_{tag}_{r}", m2, l2, s2, prof, z2, steel, c, step=2)
        # 護欄緣石（舊 S02：寬 0.5 m、中心在路緣外 0.45 m、頂 = CURB_H、埋入 0.15 m）
        curb = [(e2 - 0.20, -0.15), (e2 - 0.20, CURB_H), (e2 - 0.70, CURB_H), (e2 - 0.70, -0.15)]
        sweep(f"WBeam_Curb_{tag}_{r}", m2, l2, s2, curb, z2, CURB_MAT[0], c, step=2)
        # 立柱：每 POST_STEP m 一支，位置 = 路緣往外 0.40 m
        v, f = [], []
        for k in range(0, len(m2), int(POST_STEP)):
            fwd = np.array([l2[k][1], -l2[k][0]])          # 行車方向
            base = m2[k] + l2[k] * (e2[k] - 0.40)
            for co in pv:
                # 本地 +Y = 往路內 = +left（右側護欄）
                p = base + fwd * co.x + l2[k] * co.y
                v.append((p[0], p[1], z2[k] + CURB_H + co.z))
            off = len(v) - len(pv)
            f += [tuple(off + q for q in poly) for poly in pf]
        me = bpy.data.meshes.new(f"WBeam_Posts_{tag}_{r}")
        me.from_pydata(v, [], f)
        me.materials.append(steel)
        c.objects.link(bpy.data.objects.new(me.name, me))
    bpy.data.meshes.remove(post)
    return len(runs)


# ===================== 一個行車方向 =====================
def build_dir(d, data, M):
    P, lanes, layer, lon = data
    mid, tan, left, s, (ln, ly, lo) = resample(P, [lanes, layer, lon], 1.0)
    c = coll(f"FW1_{'南下' if d == 'W' else '北上'}")
    z = ease(ly * LAYER_H, s, RAMP)
    if KEEP_MID is not None:
        # 接圓山：交界 300 m 內 ① 高度降到圓山路面 z=0 ② 4 車道 ③ 行車道中心拉到圓山同一側車道的位置（黃線、車道線對齊）
        kd = kdtree.KDTree(len(KEEP_MID))
        for i, p in enumerate(KEEP_MID):
            kd.insert((p[0], p[1], 0.0), i)
        kd.balance()
        yt = np.gradient(KEEP_MID, axis=0)
        yt /= np.maximum(np.linalg.norm(yt, axis=1, keepdims=True), 1e-9)
        yl = np.stack([-yt[:, 1], yt[:, 0]], 1)
        f = np.ones(len(mid))
        tgt = mid.copy()
        for i, p in enumerate(mid):
            _, k, dist = kd.find((p[0], p[1], 0.0))
            f[i] = np.clip((dist - 40.0) / 300.0, 0.0, 1.0)
            if f[i] < 1.0:
                rel = p - KEEP_MID[k]
                side = 1.0 if np.dot(rel, yl[k]) > 0 else -1.0
                along = np.dot(rel, yt[k]) if k in (0, len(KEEP_MID) - 1) else 0.0
                tgt[i] = KEEP_MID[k] + yt[k] * along + yl[k] * side * (YS_INNER + 4 * LANE_W / 2)
        fs = 0.5 - 0.5 * np.cos(np.pi * f)                       # 平順的 S 形
        mid = tgt * (1 - fs)[:, None] + mid * fs[:, None]
        mid = Y["smooth"](mid, 3)
        tan = np.gradient(mid, axis=0)
        tan /= np.maximum(np.linalg.norm(tan, axis=1, keepdims=True), 1e-9)
        left = np.stack([-tan[:, 1], tan[:, 0]], 1)
        z = z * fs
        ln = np.where(f < 1.0, 4.0, ln)
    w = ln * LANE_W
    oL = w / 2 + SH_L                    # 左緣（中央側）
    oR = -(w / 2 + SH_R)                 # 右緣（外側）
    # 行車線中心 = OSM 中線；路面含路肩
    strip(f"Road_{d}", mid, left, s, oR, oL, z, M["asphalt"], c)
    # 標線：依車道數分段（同車道數一段），用圓山的 dashed
    seg_start = 0
    for i in range(1, len(ln) + 1):
        if i == len(ln) or ln[i] != ln[seg_start]:
            sl = slice(seg_start, i)
            if i - seg_start > 5:
                m2, l2, s2 = mid[sl], left[sl], s[sl] - s[seg_start]
                n = int(ln[seg_start])
                hw = n * LANE_W / 2
                zz = float(np.mean(z[sl]))     # 高架段標線另外貼（下面用 shrinkwrap 不划算；直接逐點拉高）
                obs = [Y["dashed"](f"Line_Y_{d}_{seg_start}", m2, l2, s2, hw, 0.006, M["yellow"]),
                       Y["dashed"](f"Line_E_{d}_{seg_start}", m2, l2, s2, -hw, 0.006, M["white"])]
                for k in range(1, n):
                    obs.append(Y["dashed"](f"Line_L{k}_{d}_{seg_start}", m2, l2, s2, hw - k * LANE_W, 0.006,
                                           M["white"], Y["DASH"], Y["GAP"]))
                for ob in obs:
                    for u in list(ob.users_collection):
                        u.objects.unlink(ob)
                    c.objects.link(ob)
                    if zz > 0.01:              # 逐點：每個頂點找最近的中線點的高度
                        zs = z[sl]
                        for vtx in ob.data.vertices:
                            j = int(np.argmin(np.sum((m2 - np.array(vtx.co.xy)) ** 2, axis=1)))
                            vtx.co.z += zs[j]
            seg_start = i
    # 中央護欄：另外在 build_median() 用 game/assets 的 nj_barrier / glare_post 擺
    # 外側：W 護欄 or 混凝土護牆（高架段一律護牆）
    wmask = np.zeros(len(mid), bool)
    for a, b in WBEAM_S[d]:
        wmask |= (s >= a) & (s <= b)
    wmask &= z < 0.5
    nw = build_wbeam(d, mid, left, s, oR, z, wmask, M["steel"], c)
    wall = ~wmask
    i = 0
    nwall = 0
    while i < len(mid):
        if wall[i]:
            j = i
            while j + 1 < len(mid) and wall[j + 1]:
                j += 1
            if j - i > 3:
                sl = slice(i, j + 1)
                prof = [(oR[sl] - a, h) for a, h in [(0.0, 0.0), (0.0, 1.0), (-0.25, 1.0), (-0.40, 0.0)]]
                sweep(f"Parapet_{d}_{i}", mid[sl], left[sl], s[sl], prof, z[sl], M["concrete"], c, step=2)
                nwall += 1
            i = j + 1
        else:
            i += 1
    # 高架：箱梁＋橋墩
    up = z > 1.0
    deck = 0
    i = 0
    while i < len(mid):
        if up[i]:
            j = i
            while j + 1 < len(mid) and up[j + 1]:
                j += 1
            sl = slice(i, j + 1)
            prof = [(oR[sl] - 0.4, -0.02), (oL[sl] + 0.6, -0.02), (oL[sl] + 0.6, -1.8), (oR[sl] - 0.4, -1.8)]
            sweep(f"Deck_{d}_{i}", mid[sl], left[sl], s[sl], prof, z[sl], M["deck"], c, step=2)
            for k in range(i, j + 1, int(PIER_STEP)):
                if z[k] > 3.0:
                    p = mid[k] + left[k] * (oR[k] + oL[k]) / 2
                    bpy.ops.mesh.primitive_cube_add(size=1, location=(p[0], p[1], (z[k] - 1.8) / 2),
                                                    rotation=(0, 0, math.atan2(tan[k][1], tan[k][0])))
                    pr = bpy.context.active_object
                    pr.name = f"Pier_{d}_{k}"
                    pr.scale = (1.8, 2.4, z[k] - 1.8)
                    pr.data.materials.append(M["deck"])
                    for u in list(pr.users_collection):
                        u.objects.unlink(pr)
                    c.objects.link(pr)
            deck += 1
            i = j + 1
        else:
            i += 1
    print(f"{d}: {s[-1] / 1000:.2f} km、車道 {sorted(set(ln.astype(int)))}、W 護欄 {nw} 段、護牆 {nwall} 段、高架 {deck} 段")
    return {"mid": mid, "left": left, "tan": tan, "s": s, "z": z, "oL": oL}


# ===================== 中央分隔（game/assets 重用） =====================
ASSETS = os.path.join(ROOT, "game", "assets")
SEG_LEN = 4.0             # nj_barrier 一段長（跟圓山一樣）
SINGLE_GAP = 1.2          # 兩向左緣間距 < 這個 → 中間只有一道 NJ（＋防眩板，台北段）
HEDGE_GAP = 8.0           # 間距在 SINGLE_GAP~這個 → 兩道 NJ 夾樹籬（汐止、東湖段，粗模樹籬待精細）


def asset_mesh(rel, obj):
    path = os.path.join(ASSETS, *rel)
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.objects = [obj]
    ob = dst.objects[0]
    bpy.context.collection.objects.link(ob)
    bpy.context.view_layer.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    me.name = obj
    bpy.data.objects.remove(ob)
    return me


def gap_to_other(a, b):
    """a 每點左緣到 b 左緣的淨距（兩條中線距離 − 兩邊左緣偏移）。"""
    bm_ = b["mid"][::2]
    boL = b["oL"][::2]
    gap = np.empty(len(a["mid"]))
    for i0 in range(0, len(a["mid"]), 1500):
        blk = a["mid"][i0:i0 + 1500]
        d2 = ((blk[:, None, :] - bm_[None, :, :]) ** 2).sum(-1)
        j = d2.argmin(1)
        gap[i0:i0 + 1500] = np.sqrt(d2[np.arange(len(blk)), j]) - a["oL"][i0:i0 + 1500] - boL[j]
    return gap


def build_median(res, M):
    bme = asset_mesh(("roadside", "nj_barrier", "nj_barrier.blend"), "NJ_Segment_v2.000")
    gme = asset_mesh(("roadside", "glare_post", "glare_post.blend"), "Glare_Post")
    co = np.array([v.co for v in bme.vertices])
    top = float(co[:, 2].max())
    ymin, ymax = float(co[:, 1].min()), float(co[:, 1].max())
    yc, half = (ymin + ymax) / 2, (ymax - ymin) / 2
    c = coll("Median")
    hedge = mat("Hedge_Blockout", (0.10, 0.20, 0.06), 0.9)
    soil = mat("Planter_Soil", (0.20, 0.17, 0.12), 0.95)
    gaps = {"W": gap_to_other(res["W"], res["E"]), "E": gap_to_other(res["E"], res["W"])}
    n_nj = n_gl = 0
    for d in ("W", "E"):
        r, gap = res[d], gaps[d]
        mid, left, s, z, oL = r["mid"], r["left"], r["s"], r["z"], r["oL"]
        for t in np.arange(0, s[-1] - SEG_LEN, SEG_LEN):
            i = int(np.searchsorted(s, t))
            k = min(int(np.searchsorted(s, t + SEG_LEN)), len(s) - 1)
            g = float(np.median(gap[i:k + 1]))
            if g < SINGLE_GAP:
                if d == "E":
                    continue                      # 單道護欄只從南下那邊擺一次
                off = oL[i] + max(g, 0) / 2       # 兩緣中間
            elif g < HEDGE_GAP:
                off = oL[i] + half                # 貼著自己這邊的左緣
            else:
                continue                          # 分得很開（交流道、兩邊分離）：不擺
            # 護欄本地 y 中心對到 off；本地 x 沿路
            p0 = mid[i] + left[i] * off
            p1 = mid[k] + left[k] * oL[k] + left[k] * (off - oL[i])
            ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
            # 護欄本地 y 往左；中心修正
            ob = bpy.data.objects.new(f"NJ_{d}.{n_nj:05d}", bme)
            cy = -yc
            ob.location = (p0[0] + (-math.sin(ang)) * cy, p0[1] + math.cos(ang) * cy, z[i])
            ob.rotation_euler = (0, 0, ang)
            c.objects.link(ob)
            n_nj += 1
            if g < SINGLE_GAP:                    # 台北段：防眩板在護欄頂中間
                pm = mid[i] + left[i] * off
                lm = left[i]
                pg = (p0 + p1) / 2
                o = bpy.data.objects.new(f"Glare_{n_gl:05d}", gme)
                o.location = (pg[0], pg[1], z[i] + top)
                o.rotation_euler = (0, 0, math.atan2(lm[1], lm[0]) + math.pi)
                c.objects.link(o)
                n_gl += 1
        # 樹籬粗模（兩道 NJ 中間的植栽槽）：只從南下那邊做一次，填滿兩緣之間
        if d == "W":
            m = (gap >= SINGLE_GAP) & (gap < HEDGE_GAP)
            i = 0
            while i < len(mid):
                if m[i]:
                    j = i
                    while j + 1 < len(mid) and m[j + 1]:
                        j += 1
                    if j - i > 8:
                        sl = slice(i, j + 1)
                        a0, a1 = oL[sl] + 2 * half, oL[sl] + gap[sl] - 2 * half
                        sweep(f"Planter_{i}", mid[sl], left[sl], s[sl], [(a0, 0), (a1, 0), (a1, 0.45), (a0, 0.45)],
                              z[sl], soil, c, step=2)
                        sweep(f"Hedge_{i}", mid[sl], left[sl], s[sl],
                              [(a0 + 0.1, 0.45), (a1 - 0.1, 0.45), (a1 - 0.1, 1.25), (a0 + 0.1, 1.25)],
                              z[sl], hedge, c, step=2)
                    i = j + 1
                else:
                    i += 1
    print(f"中央 NJ {n_nj} 段、防眩板 {n_gl} 支")


def build_xiwu(raw, loc, M):
    """汐止五股高架（上層）：箱梁＋橋墩粗模。"""
    c = coll("XiWu_Viaduct")
    n = 0
    for wid, e in raw.items():
        t = e.get("tags", {})
        if t.get("highway") != "motorway" or "汐止五股" not in t.get("name", "") or "geometry" not in e:
            continue
        P = np.array([loc(p["lat"], p["lon"]) for p in e["geometry"]])
        if len(P) < 2:
            continue
        lanes = int(str(t.get("lanes", "2")).split(";")[0] or 2)
        mid, tan, left, s, _ = resample(P, [], 1.0)
        top = max(int(t.get("layer", "2") or 2), 1) * LAYER_H + 4.0
        w = lanes * LANE_W / 2 + 1.5
        zz = np.full(len(mid), top)
        keep = np.ones(len(mid), bool)
        if XW_KEEP is not None:          # 接圓山：原版精細汐五那段不做，靠近它 300 m 內高度漸變到它的頂面
            kd = kdtree.KDTree(len(XW_KEEP))
            for i, p in enumerate(XW_KEEP):
                kd.insert((p[0], p[1], 0.0), i)
            kd.balance()
            dist = np.array([kd.find((p[0], p[1], 0.0))[2] for p in mid])
            keep = dist > 12.0
            zz = top + (XW_Z - top) * np.clip(1.0 - (dist - 12.0) / 300.0, 0.0, 1.0)
        runs, i = [], 0
        while i < len(mid):
            if keep[i]:
                j = i
                while j + 1 < len(mid) and keep[j + 1]:
                    j += 1
                if j - i > 3:
                    runs.append(slice(i, j + 1))
                i = j + 1
            else:
                i += 1
        for q, sl in enumerate(runs):
            m2, l2, s2, z2 = mid[sl], left[sl], s[sl], zz[sl]
            sweep(f"XW_Deck_{wid}_{q}", m2, l2, s2, [(-w, 0), (w, 0), (w, -2.2), (-w, -2.2)], z2, M["deck"], c, step=3)
            for sg in (-1, 1):
                sweep(f"XW_Rail_{wid}_{q}_{sg}", m2, l2, s2, [(sg * w, 0), (sg * (w - 0.35), 0),
                                                             (sg * (w - 0.35), 1.0), (sg * w, 1.0)], z2,
                      M["concrete"], c, step=3)
        for k in range(0, len(mid), int(PIER_STEP)):
            if not keep[k]:
                continue
            top = zz[k]
            p = mid[k]
            bpy.ops.mesh.primitive_cube_add(size=1, location=(p[0], p[1], (top - 2.2) / 2),
                                            rotation=(0, 0, math.atan2(tan[k][1], tan[k][0])))
            pr = bpy.context.active_object
            pr.name = f"XW_Pier_{wid}_{k}"
            pr.scale = (1.6, 2.2, top - 2.2)
            pr.data.materials.append(M["deck"])
            for u in list(pr.users_collection):
                u.objects.unlink(pr)
            c.objects.link(pr)
        n += 1
    print(f"汐五高架 {n} 段")


def sv_cam(name, pos, z, heading, fov=90.0):
    cd = bpy.data.cameras.new(name)
    cd.sensor_fit = "HORIZONTAL"
    cd.lens = 18.0 / math.tan(math.radians(fov / 2))
    cd.clip_end = 3000
    ob = bpy.data.objects.new(name, cd)
    ob.location = (pos[0], pos[1], z + CAM_H)
    ob.rotation_euler = (math.radians(90), 0, math.radians(-heading))
    bpy.context.scene.collection.objects.link(ob)
    return ob


def cut_overlap(keep_mid, colls):
    """挖掉跟另一個世界（圓山大橋段）重疊的部分：點投影到 keep_mid 內部（不在兩端外）且橫向 < width → 刪。
    大網格逐頂點刪；小物件（橋墩、立柱、NJ、防眩板）看原點。"""
    from mathutils import kdtree
    n = len(keep_mid)
    kd = kdtree.KDTree(n)
    for i, p in enumerate(keep_mid):
        kd.insert((p[0], p[1], 0.0), i)
    kd.balance()

    def inside(x, y):
        co, k, dist = kd.find((x, y, 0.0))
        return 1 <= k <= n - 2 and dist < width
    nd = nv = 0
    for cname, width in colls:
        c = bpy.data.collections.get(cname)
        if not c:
            continue
        for ob in list(c.objects):
            if ob.type != "MESH":
                continue
            mw = ob.matrix_world
            if ob.data.users == 1 and len(ob.data.vertices) > 24:
                bm = bmesh.new()
                bm.from_mesh(ob.data)
                dead = [v for v in bm.verts if inside(*(mw @ v.co).xy)]
                if dead:
                    bmesh.ops.delete(bm, geom=dead, context="VERTS")
                    nv += len(dead)
                    bm.to_mesh(ob.data)
                empty = len(bm.verts) == 0
                bm.free()
                if empty:
                    bpy.data.objects.remove(ob)
                    nd += 1
            elif inside(*mw.translation.xy):
                bpy.data.objects.remove(ob)
                nd += 1
    print(f"挖掉重疊：刪 {nd} 個物件、{nv} 個頂點")


def extend(keep_mid, origin_xy):
    """給圓山 build_world 呼叫：用圓山原點建南下/北上全線＋中央＋汐五，再挖掉圓山大橋那段（保留原版）。"""
    global ORIGIN_XY, KEEP_MID, XW_KEEP
    ORIGIN_XY = origin_xy
    KEEP_MID = np.asarray(keep_mid)[:, :2]
    pts = []
    for ob in bpy.data.objects:          # 原版汐五的貝茲中心線（blockouts.xiwu_v2 建的 Bezier_Xiwu_*）
        if ob.name.startswith("Bezier_Xiwu") and ob.type == "CURVE":
            me = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
            pts += [tuple((ob.matrix_world @ v.co).xy) for v in me.vertices]
            ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh_clear()
    XW_KEEP = np.array(pts) if pts else None
    print(f"原版汐五中線 {len(pts)} 點", flush=True)
    loc, _ = loader()
    M = {"asphalt": Y["make_asphalt"](),
         "white": Y["make_paint"]("Paint_White", (0.62, 0.62, 0.60)),
         "yellow": Y["make_paint"]("Paint_Yellow", (0.58, 0.40, 0.06)),
         "concrete": mat("Barrier_Concrete", (0.40, 0.40, 0.38), 0.9),
         "deck": mat("Viaduct_Concrete", (0.45, 0.45, 0.43), 0.9),
         "steel": galv_mat()}
    CURB_MAT[0] = M["concrete"]
    cw, raw = carriageways(loc)
    res = {d: build_dir(d, cw[d], M) for d in ("W", "E")}
    build_median(res, M)
    build_xiwu(raw, loc, M)
    # 延伸段地面（沿南下兩側各 250 m，每 10 m 一站；圓山大橋那段挖掉，保留原版的河、背景）
    r = res["W"]
    sl = slice(None, None, 10)
    strip("Ground_Ext", r["mid"][sl], r["left"][sl], r["s"][sl], -250.0, 250.0, -0.08,
          mat("Ground_Grass", (0.16, 0.20, 0.10), 0.95), coll("FW1_Ground"))
    cut_overlap(keep_mid, [("FW1_南下", 40.0), ("FW1_北上", 40.0), ("Median", 40.0),
                           ("FW1_Ground", 400.0)])
    return res


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.use_denoising = True
    sc.view_settings.view_transform = "AgX"
    Y["world_overcast"]()
    loc, (ox, oy) = loader()
    sc["tm2_origin"] = (ox, oy)
    M = {"asphalt": Y["make_asphalt"](),
         "white": Y["make_paint"]("Paint_White", (0.62, 0.62, 0.60)),
         "yellow": Y["make_paint"]("Paint_Yellow", (0.58, 0.40, 0.06)),
         "concrete": mat("Barrier_Concrete", (0.40, 0.40, 0.38), 0.9),
         "deck": mat("Viaduct_Concrete", (0.45, 0.45, 0.43), 0.9),
         "steel": galv_mat()}                         # 舊基隆端的鍍鋅鋼貼圖
    CURB_MAT[0] = M["concrete"]
    g = coll("Ground")
    bpy.ops.mesh.primitive_plane_add(size=22000, location=(0, 0, -0.05))
    gp = bpy.context.active_object
    gp.name = "Ground"
    gp.data.materials.append(mat("Ground_Grass", (0.16, 0.20, 0.10), 0.95))
    for u in list(gp.users_collection):
        u.objects.unlink(gp)
    g.objects.link(gp)
    cw, raw = carriageways(loc)
    res = {d: build_dir(d, cw[d], M) for d in ("W", "E")}
    build_median(res, M)
    build_xiwu(raw, loc, M)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "fw1_xizhi_world.blend"))
    if "norender" in sys.argv:
        return
    # 對照街景（相機站在第二車道附近，往前看）：南下 W00、W03、W12，北上 E14
    for d, k, tag in (("W", 50, "W00"), ("W", 3050, "W03"), ("W", 12050, "W12"), ("E", 17500, "E14")):
        mid, left, z = res[d]["mid"], res[d]["left"], res[d]["z"]
        k = min(k, len(mid) - 2)
        h = math.degrees(math.atan2(mid[k + 1][0] - mid[k][0], mid[k + 1][1] - mid[k][1])) % 360
        cam = sv_cam(f"Cam_{tag}", mid[k] - left[k] * 1.0, z[k], h)
        if CPU:
            bpy.context.scene.cycles.device = "CPU"
        Y["render"](cam, f"{VER}_{tag}_h{h:.0f}.png", (800, 484), 16)


if __name__ == "__main__":
    main()
