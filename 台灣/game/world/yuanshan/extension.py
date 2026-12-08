"""圓山大橋兩端的延伸段（西 ~0.6 km＋東到汐止 ~16 km）。build_world.main() 呼叫 build(G, ...)，G = build_world 的 globals()。

  - 主線：圓山同一個斷面（中央 NJ＋防眩板、兩向各 4 車道、同標線），交界跟圓山同高（z=0）直接接。
    中線 = osm/fw1_xizhi 的南下/北上兩向中點；交界先沿圓山端點切線出去，EXT_BLEND 內併回 OSM。
  - 主線高架段：OSM layer ≥ 1 而且連續 ≥ MIN_BRIDGE 的段落抬高 BRIDGE_Z，前後各 RAMP 坡道；下面箱梁＋橋墩。
  - 汐五高架：從圓山原版精細汐五（blockouts.xiwu_v2）的兩端接著往外，用同一個 viaduct.build（同斷面、護欄、扶手、路燈），
    頂面 = max(11 m, 下面主線高 + 11 m)；交界梁深從原版端點漸變。墩不能站在主線車道上（移到中央分隔變細，或不放）。
  - 延伸段 NJ 共用一張貼圖（derandom_mesh），烘焙量不會因為 16 km 暴增。
"""
import math
import os

import bpy
import numpy as np
from mathutils import kdtree

ORIGIN_XY = (304450.0, 2774020.0)
EXT_BLEND = 250.0       # 交界：沿圓山端點切線直線出去，這段內 S 形併回 OSM 中線
JUNC_FLAT = 300.0       # 交界這段內主線一律 z=0（跟圓山同高）
BRIDGE_Z = 7.0          # 主線高架段路面高
MIN_BRIDGE = 100.0      # OSM layer≥1 連續短於這個（小涵洞、跨小路）當平面
RAMP = 300.0            # 坡道長（平滑窗；7 m / 300 m ≈ 2.3%）
DECK_D = 1.8            # 主線高架箱梁深
PIER_STEP = 30.0
WALL_H, WALL_T = 1.0, 0.45
XW_GAP = 12.0           # 汐五：離原版中線這麼近的點 = 原版已經有
XW_MIN_Z = 11.0         # 原版汐五頂面
XW_CLEAR = 11.0         # 汐五頂面離下面主線路面
XW_SPAN = 45.0
XW_D = (2.6, 3.2)       # 延伸段汐五 跨中、墩頂 梁深
MIN_LANE_RUN = 300.0   # OSM 車道數連續短於這個的碎段不算
LANE_TAPER = 150.0      # 車道增減的漸變長度


def kd_of(P):
    kd = kdtree.KDTree(len(P))
    for i, p in enumerate(P):
        kd.insert((float(p[0]), float(p[1]), 0.0), i)
    kd.balance()
    return kd


def smooth_s(v, s, win):
    """沿弧長滑動平均（窗長 win m）。"""
    step = max(float(np.median(np.diff(s))), 1e-6)
    k = max(int(win / step / 2), 1)
    pad = np.concatenate([np.full(k, v[0]), v, np.full(k, v[-1])])
    return np.convolve(pad, np.ones(2 * k + 1) / (2 * k + 1), mode="same")[k:-k]


def xizhi_lib():
    here = os.path.dirname(os.path.abspath(__file__))
    xp = os.path.join(os.path.dirname(here), "fw1_xizhi", "build_world.py")
    X = {"__file__": xp, "__name__": "fw1_xizhi_lib"}
    exec(compile(open(xp, encoding="utf-8").read(), xp, "exec"), X)
    X["ORIGIN_XY"] = ORIGIN_XY
    global XLIB
    XLIB = X                                    # W 字護欄（build_wbeam、WBEAM_S）沿用 fw1_xizhi 的
    loc, _ = X["loader"]()
    cw, raw = X["carriageways"](loc)
    return cw, raw, loc


def centerlines(G, mid, tan, cw):
    """兩向中點 → 兩端延伸的中線；回傳 [(k, 點列, 每點 layer)]，第一點 = 圓山端點。"""
    Wraw, Eraw = cw["W"][0], cw["E"][0]
    Wp, Ep = G["resample"](Wraw, 2.0), G["resample"](Eraw, 1.0)
    kE, kWr, kEr = kd_of(Ep), kd_of(Wraw), kd_of(Eraw)
    C = np.array([(p + Ep[kE.find((p[0], p[1], 0.0))[1]]) / 2 for p in Wp])
    lay = np.array([max(cw["W"][2][kWr.find((p[0], p[1], 0.0))[1]],
                        cw["E"][2][kEr.find((p[0], p[1], 0.0))[1]]) for p in Wp])
    out = []
    for k in (0, -1):
        e = mid[k]
        t = tan[k] if k == -1 else -tan[k]
        j = int(np.argmin(np.linalg.norm(C - e, axis=1)))
        fwd = C[min(j + 50, len(C) - 1)] - C[j]
        if np.dot(fwd, t) > 0:
            P, L = C[j:], lay[j:]
        else:
            P, L = C[:j + 1][::-1], lay[:j + 1][::-1]
        a = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        w = 0.5 - 0.5 * np.cos(np.pi * np.clip(a / EXT_BLEND, 0, 1))
        P = (e + t[None, :] * a[:, None]) * (1 - w)[:, None] + P * w[:, None]
        out.append((k, P, L))
    return out


def height_profile(lay_s, es):
    """OSM layer（沿弧長）→ 路面高：短高架當平面、坡道平滑、交界 JUNC_FLAT 內 0。"""
    up = lay_s >= 2         # 街景：layer 1 的 bridge 都是跨水溝／小路的短橋，路面還是平面；真正的高架是 layer 3 那兩段
    i = 0
    while i < len(up):
        if up[i]:
            j = i
            while j + 1 < len(up) and up[j + 1]:
                j += 1
            if es[j] - es[i] < MIN_BRIDGE:
                up[i:j + 1] = False
            i = j + 1
        else:
            i += 1
    z = smooth_s(up * BRIDGE_Z, es, RAMP)
    f = np.clip((es - JUNC_FLAT) / RAMP, 0, 1)
    return z * (0.5 - 0.5 * np.cos(np.pi * f)), up


def derandom_mesh(me, suffix="_Ext"):
    """複製網格＋材質，「物件隨機值」換成固定值 → 匯出時共用一張貼圖。"""
    def fix(nt):
        for n in list(nt.nodes):
            if n.type == "OBJECT_INFO":
                for l in list(n.outputs["Random"].links):
                    v = nt.nodes.new("ShaderNodeValue")
                    v.outputs[0].default_value = 0.37
                    nt.links.new(v.outputs[0], l.to_socket)     # 接到同一個輸入 → 舊連線自動被取代
            elif n.type == "GROUP" and n.node_tree:
                n.node_tree = n.node_tree.copy()
                fix(n.node_tree)
    m2 = me.copy()
    m2.name = me.name + suffix
    for i, mt in enumerate(m2.materials):
        if mt and mt.node_tree:
            mc = mt.copy()
            mc.name = mt.name + suffix
            fix(mc.node_tree)
            m2.materials[i] = mc
    return m2


def plain(name, rgb, rough):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = tuple(rgb) + (1,)
    p.inputs["Roughness"].default_value = rough
    return m


def mesh(name, v, f, mat, coll=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(v, [], f)
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    (coll or bpy.context.collection).objects.link(ob)
    return ob


def sweep(name, m, l, z, prof, mat, step=2, coll=None):
    """沿線掃斷面 prof=[(lat, dz)]（相對每點路面高 z），兩端封口。lat 可以是常數或每點陣列（車道數會變）。"""
    idx = list(range(0, len(m), step)) + ([len(m) - 1] if (len(m) - 1) % step else [])
    k = len(prof)
    v, f = [], []
    for i in idx:
        for o, h in prof:
            p = m[i] + l[i] * (o[i] if np.ndim(o) else o)
            v.append((p[0], p[1], z[i] + h))
    n = len(idx)
    for j in range(n - 1):
        for q in range(k):
            q2 = (q + 1) % k
            f.append((j * k + q, j * k + q2, (j + 1) * k + q2, (j + 1) * k + q))
    f += [tuple(range(k))[::-1], tuple((n - 1) * k + q for q in range(k))]
    return mesh(name, v, f, mat, coll)


def lane_counts(G, cw, m, l, es):
    """每點兩側車道數（照 OSM 各段 lanes）。回傳 (左側, 右側)，各是 (整數車道數, 漸變後的連續車道數)。
    左／右 = 沿 l 正向／反向那一側；哪一側是南下（W）由幾何判斷。"""
    got = {}
    for d in ("W", "E"):
        P, ln = cw[d][0], cw[d][1]
        kd = kd_of(P)
        idx = [kd.find((float(p[0]), float(p[1]), 0.0))[1] for p in m]
        lat = np.array([np.dot(P[j] - m[i], l[i]) for i, j in enumerate(idx)])
        got[d] = (ln[idx].astype(int), float(np.median(lat)))
    (nW, latW), (nE, latE) = got["W"], got["E"]
    sides = (nW, nE) if latW > latE else (nE, nW)
    global W_SIDE
    W_SIDE = "L" if latW > latE else "R"            # 南下（W）在哪一側；outer_barriers 用
    out = []
    for n in sides:
        n = np.clip(n, 2, 5)
        n[es < JUNC_FLAT] = G["LANES"]              # 交界跟圓山同斷面
        changed = True
        while changed:                              # OSM 很短的一小段（匝道口切開的碎段）不算：併進前一段
            changed = False
            i = 0
            while i < len(n):
                j = i
                while j + 1 < len(n) and n[j + 1] == n[i]:
                    j += 1
                if i > 0 and es[j] - es[i] < MIN_LANE_RUN:
                    n[i:j + 1] = n[i - 1]
                    changed = True
                i = j + 1
        out.append((n, smooth_s(n.astype(float), es, LANE_TAPER)))
    return out


def dashed_var(name, m, l, s, off, z, mat, dash=None, gap=None, mask=None):
    """標線，橫向偏移 off 每點不同；mask = 哪些點有這條線（車道變少的地方沒有）。"""
    h = 0.075
    zz = np.broadcast_to(np.asarray(z, float), (len(s),))
    off = np.broadcast_to(np.asarray(off, float), (len(s),))
    keep = np.ones(len(s), bool) if mask is None else mask
    verts, faces = [], []

    def at(t):
        i = int(np.clip(np.searchsorted(s, t) - 1, 0, len(s) - 2))
        f = (t - s[i]) / max(s[i + 1] - s[i], 1e-9)
        lv = l[i] * (1 - f) + l[i + 1] * f
        return (m[i] * (1 - f) + m[i + 1] * f, lv / np.linalg.norm(lv), zz[i] * (1 - f) + zz[i + 1] * f,
                off[i] * (1 - f) + off[i + 1] * f, keep[i] and keep[min(i + 1, len(s) - 1)])
    pieces = [(0.0, s[-1])] if dash is None else [(t, min(t + dash, s[-1])) for t in np.arange(0, s[-1], dash + gap)]
    for t0, t1 in pieces:
        run = []
        for t in np.append(np.arange(t0, t1, 1.0), t1):
            p, lv, zt, o, ok = at(t)
            if ok:
                run.append((p, lv, zt, o))
            if (not ok or t == t1) and len(run) > 1:
                base = len(verts)
                for p2, l2, z2, o2 in run:
                    for oo in (o2 - h, o2 + h):
                        q = p2 + l2 * oo
                        verts.append((q[0], q[1], z2))
                for q in range(len(run) - 1):
                    j = base + 2 * q
                    faces.append((j, j + 1, j + 3, j + 2))
            if not ok:
                run = []
    return mesh(name, verts, faces, mat)


def ribbon_var(name, m, l, s, off0, off1, z, mat):
    """路面帶：兩邊橫向偏移每點不同；UV 用公尺。"""
    n = len(m)
    zz = np.broadcast_to(np.asarray(z, float), (n,))
    o0 = np.broadcast_to(np.asarray(off0, float), (n,))
    o1 = np.broadcast_to(np.asarray(off1, float), (n,))
    v = []
    for i in range(n):
        for o in (o0[i], o1[i]):
            p = m[i] + l[i] * o
            v.append((p[0], p[1], zz[i]))
    f = [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(n - 1)]
    ob = mesh(name, v, f, mat)
    uv = ob.data.uv_layers.new(name="UVMap")
    for poly in ob.data.polygons:
        for li in poly.loop_indices:
            vi = ob.data.loops[li].vertex_index
            uv.data[li].uv = (s[vi // 2], o0[vi // 2] if vi % 2 == 0 else o1[vi // 2])
    return ob


def offset_line(m, l, off):
    """中線往旁邊偏 off（每點）的折線＋它自己的弧長。"""
    P = m + l * np.asarray(off)[:, None]
    return P, np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])


def runs_of(mask, s, min_len):
    out, i = [], 0
    while i < len(mask):
        if mask[i]:
            j = i
            while j + 1 < len(mask) and mask[j + 1]:
                j += 1
            if s[j] - s[i] >= min_len:
                out.append((i, j))
            i = j + 1
        else:
            i += 1
    return out


def place_bp(me, seg_len, P, ps, z, sgn, coll, name):
    """橋外側護牆單元沿 P 排（單元 +y 朝路、x 沿路；跟 build_world.bridge_edges 同擺法）。"""
    n = 0
    for t in np.arange(0, ps[-1] - seg_len, seg_len):
        a = np.array([np.interp(t, ps, P[:, 0]), np.interp(t, ps, P[:, 1])])
        b = np.array([np.interp(t + seg_len, ps, P[:, 0]), np.interp(t + seg_len, ps, P[:, 1])])
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        za, zb = float(np.interp(t, ps, z)), float(np.interp(t + seg_len, ps, z))
        if sgn > 0:
            a, ang, za, zb = b, ang + math.pi, zb, za
        ob = bpy.data.objects.new(f"{name}.{n:04d}", me)
        ob.location = (a[0], a[1], za)
        ob.rotation_euler = (0, -math.atan2(zb - za, seg_len), ang)
        coll.objects.link(ob)
        n += 1
    return n


def outer_barriers(G, m, l, es, z, eL, eR, nj, bp, conc, tag, is_A):
    """外側護欄，照街景分段：
       高架段（路面 > 1 m）→ 橋外側護牆單元（圓山同一個精細元件）；
       WBEAM_S 範圍（fw1_xizhi 街景每 200 m 調查，各方向自己的里程）→ W 字護欄（fw1_xizhi 的 build_wbeam）；
       其他 → 混凝土護欄（先用中央 NJ 精細元件代替，之後照街景精細）。"""
    X = XLIB
    col = bpy.data.collections.new(f"Ext_Outer_{tag}")
    bpy.context.scene.collection.children.link(col)
    if X["CURB_MAT"][0] is None:
        X["CURB_MAT"][0] = conc
    galv = X["galv_mat"]()
    road_s = es[-1] - es                            # 全線里程（0 = 汐止端）；只對 A（往汐止）有意義
    lens = {d: X["json"].load(open(X["DIRS"], encoding="utf-8"))["dirs"][d]["length_m"] for d in ("W", "E")}
    bridge = z > 1.0
    stat = {}
    for sd, sgn, e in (("L", +1, eL), ("R", -1, eR)):
        d = "W" if sd == W_SIDE else "E"
        cs = road_s if d == "W" else lens["E"] - road_s
        wb = np.zeros(len(es), bool)
        if is_A:
            for a, b in X["WBEAM_S"][d]:
                wb |= (cs >= a) & (cs <= b)
        wb &= ~bridge & (es > JUNC_FLAT)
        nj_m = ~wb & ~bridge
        # 橋段：精細護牆單元，牆腳在路緣
        nb = 0
        for i, j in runs_of(bridge, es, 20.0):
            P, ps = offset_line(m[i:j + 1], l[i:j + 1], sgn * e[i:j + 1])
            nb += place_bp(bp[0], bp[1], P, ps, z[i:j + 1], sgn, col, f"BP_Ext_{tag}{sd}")
        # 平面：NJ 混凝土護欄，底中心在路緣外 0.305 m
        nn = 0
        for i, j in runs_of(nj_m, es, 8.0):
            P, ps = offset_line(m[i:j + 1], l[i:j + 1], sgn * (e[i:j + 1] + 0.305))
            T = np.gradient(P, axis=0)
            G["place_barriers"](nj, P, T, ps, z[i:j + 1])
            nn += 1
        # W 字護欄：build_wbeam 是照右側寫的（edge 負、往 −left 是外）→ 左側把 left 反過來
        lw = l if sgn < 0 else -l
        nw = X["build_wbeam"](f"Ext{tag}{sd}", m, lw, es, -e, z, wb, galv, col)
        stat[sd] = (d, nb, nn, nw, float(wb.sum() * np.median(np.diff(es))))
    for sd, (d, nb, nn, nw, wl) in stat.items():
        print(f"  外側 {tag}{sd}（{d}）：橋護牆 {nb} 段、NJ {nn} 串、W 護欄 {nw} 串（{wl / 1000:.1f} km）", flush=True)


def box(v, f, c, tdir, ldir, ht, hl, z0, z1):
    n = len(v)
    for zz in (z0, z1):
        for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            p = c + tdir * a * ht + ldir * b * hl
            v.append((p[0], p[1], zz))
    f += [(n, n + 3, n + 2, n + 1), (n + 4, n + 5, n + 6, n + 7), (n, n + 1, n + 5, n + 4),
          (n + 1, n + 2, n + 6, n + 5), (n + 2, n + 3, n + 7, n + 6), (n + 3, n, n + 4, n + 7)]


def build_mainline(G, mid, tan, cw, bme, asphalt, white, yellow):
    """兩端主線延伸；回傳 {k: (點, 切線, 左法線, 弧長, 路面高, 左側護牆偏移, 右側護牆偏移)}。"""
    nj = derandom_mesh(bme)
    bp_me, bp_len = G["parapet_module"]()
    bp = (derandom_mesh(bp_me), bp_len)             # 橋外側護牆單元（圓山同一個），隨機值固定 → 不用每段烘
    conc = plain("Ext_Wall_Concrete", (0.40, 0.40, 0.38), 0.9)
    deckm = plain("Ext_Deck_Concrete", (0.45, 0.45, 0.43), 0.9)
    grass = plain("Ext_Ground", (0.16, 0.20, 0.10), 0.95)
    col = bpy.data.collections.new("Ext_Mainline")
    bpy.context.scene.collection.children.link(col)
    out = {}
    for k, P, L in centerlines(G, mid, tan, cw):
        tag = "A" if k == 0 else "B"
        bz = G["bezier_road"].fit(P, G["BEZIER_KNOT"], G["BEZIER_SMOOTH"])
        m, t, l, es = bz.sample(G["CURVE_STEP"])
        m = m + (P[0] - m[0])[None, :] * np.clip(1 - es / 100.0, 0, 1)[:, None]   # 起點貼齊圓山端點
        kp = kd_of(P)
        lay_s = np.array([L[kp.find((p[0], p[1], 0.0))[1]] for p in m])
        z, up = height_profile(lay_s, es)
        (nLi, nLf), (nRi, nRf) = lane_counts(G, cw, m, l, es)
        edges = {}
        zl = z + 0.004
        for sgn, ni, nf in ((+1, nLi, nLf), (-1, nRi, nRf)):
            sd = "L" if sgn > 0 else "R"
            edges[sd] = G["INNER_SH"] + nf * G["LANE_W"] + G["OUTER_SH"]
            G["dashed"](f"Line_Yellow_{sd}_Ext{tag}", m, l, es, sgn * G["INNER_SH"], zl, yellow)
            for q in range(1, int(ni.max())):
                dashed_var(f"Line_Lane{q}_{sd}_Ext{tag}", m, l, es, sgn * (G["INNER_SH"] + q * G["LANE_W"]), zl,
                           white, G["DASH"], G["GAP"], mask=nf >= q + 1 - 1e-3)
            dashed_var(f"Line_Edge_{sd}_Ext{tag}", m, l, es, sgn * (G["INNER_SH"] + nf * G["LANE_W"]), zl, white)
            print(f"  {tag}{sd} 車道數沿線：" + " ".join(f"{es[i] / 1000:.1f}k:{ni[i]}" for i in
                  [0] + [i for i in range(1, len(ni)) if ni[i] != ni[i - 1]]), flush=True)
        eL, eR = edges["L"], edges["R"]
        ribbon_var(f"Road_Surface_Ext{tag}", m, l, es, -(eR + G["PARAPET_W"]), eL + G["PARAPET_W"], z, asphalt)
        G["place_barriers"](nj, m, t, es, z)
        G["place_glare_posts"](bme, m, l, es, z)
        outer_barriers(G, m, l, es, z, eL, eR, nj, bp, conc, tag, k == 0)
        # 高架段：箱梁＋橋墩（兩支，避開車道 → 站在路面兩側護牆下方內縮處）
        hi = z > 1.0
        i, nd = 0, 0
        while i < len(m):
            if hi[i]:
                j = i
                while j + 1 < len(m) and hi[j + 1]:
                    j += 1
                sl = slice(i, j + 1)
                wL, wR = eL[sl] + G["PARAPET_W"], eR[sl] + G["PARAPET_W"]
                sweep(f"Ext_Deck_{tag}_{i}", m[sl], l[sl], z[sl],
                      [(-wR, -0.05), (wL, -0.05), (wL - 1.0, -DECK_D), (-wR + 1.0, -DECK_D)], deckm, coll=col)
                v, f = [], []
                for q in range(i + int(PIER_STEP / 2), j, int(PIER_STEP)):
                    for lat in (-(eR[q] - 4.0), 0.0, eL[q] - 4.0):
                        c = m[q] + l[q] * lat
                        box(v, f, c, t[q], l[q], 0.8, 0.8, -0.1, z[q] - DECK_D)
                if v:
                    mesh(f"Ext_Piers_{tag}_{i}", v, f, deckm, col)
                nd += 1
                i = j + 1
            else:
                i += 1
        g = slice(None, None, 10)
        far = es[g] > JUNC_FLAT
        if far.sum() > 2:
            G["ribbon"](f"Ground_Ext{tag}", m[g][far], l[g][far], es[g][far], -250.0, 250.0, -0.08, grass)
        out[k] = (m, t, l, es, z, eL, eR)
        print(f"延伸段 {tag}：{es[-1] / 1000:.2f} km，高架 {nd} 段（最高 {z.max():.1f} m）", flush=True)
    return out


def xiwu_paths(raw, loc, G):
    """fw1_xizhi OSM 裡的汐止五股高架 way → 串成連續的幾條（每向一條）。"""
    segs = []
    for wid, e in raw.items():
        t = e.get("tags", {})
        if t.get("highway") != "motorway" or "汐止五股" not in t.get("name", "") or "geometry" not in e:
            continue
        P = np.array([loc(p["lat"], p["lon"]) for p in e["geometry"]])
        if len(P) >= 2:
            segs.append(P)
    chains = []
    while segs:
        c = segs.pop(0)
        grown = True
        while grown:
            grown = False
            for qi in range(len(segs)):
                q = segs[qi]
                if np.linalg.norm(q[0] - c[-1]) < 1.0:
                    c = np.vstack([c, q[1:]])
                elif np.linalg.norm(q[-1] - c[0]) < 1.0:
                    c = np.vstack([q[:-1], c])
                else:
                    continue
                segs.pop(qi)
                grown = True
                break
        chains.append(c)
    return [c for c in chains if np.sum(np.linalg.norm(np.diff(c, axis=0), axis=1)) > 200]


def build_xiwu(G, raw, loc, main_pts, main_z, main_left, main_wl, main_wr, steel, asphalt, white, yellow):
    """汐五延伸：原版沒有的部分照原版做法接上去，交界對齊原版端點。"""
    import viaduct
    import details
    orig = []                                   # (r, left, s, 梁深陣列, spec)
    for name, spv in viaduct.SPEC.items():
        ob = bpy.data.objects.get(name)
        if ob:
            r, lf, s = viaduct.path_from_curve(ob)
            orig.append((r, lf, s, viaduct.depth_at(s, viaduct.all_piers(spv, s[-1]), spv)))
    if not orig:
        print("找不到原版汐五，跳過")
        return
    allp = np.vstack([o[0] for o in orig])
    k_orig = kd_of(allp)
    k_main = kd_of(main_pts)
    mats = dict(concrete=viaduct.make_concrete(2), pier=viaduct.make_concrete(2, uv=False), steel=steel,
                lamp_mesh=details.lamp_mesh("viaduct"), parapet=bpy.data.materials.get("NJ_Concrete"),
                asphalt=asphalt, white=white, yellow=yellow)
    col = bpy.data.collections.new("Xiwu_Viaduct_Ext")
    bpy.context.scene.collection.children.link(col)

    def pier_ok(p, lf, hw):
        _, j, d = k_main.find((p[0], p[1], 0.0))
        lat = float(np.dot(p - main_pts[j], main_left[j]))
        edge = main_wl[j] if lat > 0 else main_wr[j]   # 這一點這一側的路寬（車道數會變）
        if abs(lat) > edge + WALL_T + hw + 0.5:
            return 0.0, hw                          # 主線外面：正常墩
        if abs(lat) < viaduct.HALF_W - 1.0:          # 橋面跨過中央分隔 → 細柱站在分隔帶
            return float(np.dot(main_pts[j] - p, lf)), 0.55
        return None                                 # 會站在車道上：不放
    n = 0
    for ci, C in enumerate(xiwu_paths(raw, loc, G)):
        R = G["resample"](C, 1.0)
        dist = np.array([k_orig.find((p[0], p[1], 0.0))[2] for p in R])
        keep = dist > XW_GAP
        i = 0
        while i < len(R):
            if not keep[i]:
                i += 1
                continue
            j = i
            while j + 1 < len(R) and keep[j + 1]:
                j += 1
            seg = R[i:j + 1]
            i = j + 1
            if len(seg) < 60:
                continue
            # 哪一頭接原版：離原版近的那頭當起點
            d0 = k_orig.find((seg[0][0], seg[0][1], 0.0))
            d1 = k_orig.find((seg[-1][0], seg[-1][1], 0.0))
            if d1[2] < d0[2]:
                seg = seg[::-1]
                d0 = d1
            De = None
            if d0[2] < 40.0:                        # 接原版：起點貼齊原版端點、方向沿原版切線，梁深從原版端點漸變
                gi = d0[1]
                for r, lf, s, D in orig:
                    if gi < len(r):
                        end = 0 if gi < len(r) / 2 else len(r) - 1
                        e = r[end]
                        tt = (r[0] - r[5]) if end == 0 else (r[-1] - r[-6])
                        tt = tt / np.linalg.norm(tt)
                        De = float(D[end])
                        break
                    gi -= len(r)
                a = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(seg, axis=0), axis=1))])
                w = 0.5 - 0.5 * np.cos(np.pi * np.clip(a / 150.0, 0, 1))
                seg = (e + tt[None, :] * a[:, None]) * (1 - w)[:, None] + seg * w[:, None]
            bz = G["bezier_road"].fit(seg, G["BEZIER_KNOT"], G["BEZIER_SMOOTH"])
            r, tn, lf, s = bz.sample(1.0)
            if De is not None:
                r = r + (seg[0] - r[0])[None, :] * np.clip(1 - s / 60.0, 0, 1)[:, None]
            zm = np.array([main_z[k_main.find((p[0], p[1], 0.0))[1]] if k_main.find((p[0], p[1], 0.0))[2] < 40 else 0.0
                           for p in r])
            zt = np.maximum(smooth_s(np.maximum(XW_MIN_Z, zm + XW_CLEAR), s, 200.0), XW_MIN_Z)
            sp = dict(piers=[XW_SPAN / 2], span=XW_SPAN, z_top=zt, d_mid=XW_D[0], d_pier=XW_D[1], haunch=0.5,
                      outer=-1, ground_z=-0.1, pier_ok=pier_ok)
            D = viaduct.depth_at(s, viaduct.all_piers(sp, s[-1]), sp)
            if De is not None:
                wd = np.clip(s / 80.0, 0, 1)
                D = De * (1 - wd) + D * wd
            sp["D"] = D
            viaduct.build(f"Xiwu_Ext_{ci}_{n}", r, lf, s, sp, mats, col)
            n += 1
    print(f"汐五延伸 {n} 段", flush=True)


def full_route(mid, left, ext):
    """road.json 全線：mid[0] 端延伸（反向）＋圓山＋mid[-1] 端延伸，方向跟圓山一樣；含路面高。"""
    mA, zA = ext[0][0], ext[0][4]
    mB, zB = ext[-1][0], ext[-1][4]
    F = np.vstack([mA[::-1][:-1], mid, mB[1:]])
    Z = np.concatenate([zA[::-1][:-1], np.zeros(len(mid)), zB[1:]])
    T = np.gradient(F, axis=0)
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-9)
    L = np.stack([-T[:, 1], T[:, 0]], 1)
    a = len(mA) - 1
    if np.dot(L[a + len(mid) // 2], left[len(mid) // 2]) < 0:
        L = -L
    L[a:a + len(mid)] = left
    S = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(F, axis=0), axis=1))])
    # 每點兩側護牆內面偏移（全線的左＝L 正向）：延伸段的左右照它自己的 l 跟 L 同向或反向換過來
    w0 = G_EDGE0
    lA, eLA, eRA = ext[0][2][::-1][:-1], ext[0][5][::-1][:-1], ext[0][6][::-1][:-1]
    lB, eLB, eRB = ext[-1][2][1:], ext[-1][5][1:], ext[-1][6][1:]
    lx = np.vstack([lA, np.asarray(left)[:, :2], lB])
    eLx = np.concatenate([eLA, np.full(len(mid), w0), eLB])
    eRx = np.concatenate([eRA, np.full(len(mid), w0), eRB])
    same = np.einsum("ij,ij->i", L[:, :2], lx[:, :2]) >= 0
    WL, WR = np.where(same, eLx, eRx), np.where(same, eRx, eLx)
    return F, L, S, Z, a, WL, WR


def build(G, mid, tan, left, bme, asphalt, white, yellow, steel):
    global G_EDGE0
    G_EDGE0 = G["INNER_SH"] + G["LANES"] * G["LANE_W"] + G["OUTER_SH"]     # 圓山段（固定 4 車道）
    cw, raw, loc = xizhi_lib()
    ext = build_mainline(G, mid, tan, cw, bme, asphalt, white, yellow)
    F, L, S, Z, a, WL, WR = full_route(mid, left, ext)
    build_xiwu(G, raw, loc, F, Z, L, WL, WR, steel, asphalt, white, yellow)
    return F, L, S, Z, a, WL, WR
