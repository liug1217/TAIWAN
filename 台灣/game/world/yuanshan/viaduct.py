"""汐五高架（變斷面箱型梁）參數化模型。

照街景（2025-02，圓山大橋）：
  - 橋面頂是水平的，梁底是弧形：跨中淺、靠橋墩深（拋物線變斷面）。
  - 跨距很長：南線約 138 m；北線（跨基隆河）約 350 m。
  - 外側：混凝土護欄 + 上方鋼管扶手；翼板端面（淺色帶）→ 翼板底 → 斜腹板 → 底板。
橋墩位置由 pier_solve.py 用街景方向交會算出（s = 沿貝茲中心線的里程）。

build(name, r, left, s, spec, mats, coll) → 箱梁、護欄、扶手、橋墩物件
  r: (N,2) 中心線點（每 1 m）；left: (N,2) 左法線；s: (N,) 里程
"""
import math

import bmesh
import bpy
import numpy as np

# 每條高架的參數（lat 正 = 中心線左側）
SPEC = {
    "Bezier_Xiwu_49074700": dict(   # 北線
        piers=[332.0, 520.0, 681.0], span=175.0,
        z_top=11.0, d_mid=3.6, d_pier=7.5, haunch=0.5, outer=-1,      # s 往西增加 → 北（外側）在右
        pier_d={332.0: 10.0, 520.0: 10.0, 681.0: 5.0},              # N1–D 跨河主跨深；A 側跨淺
    ),
    "Bezier_Xiwu_49164245": dict(   # 南線
        piers=[352.4, 489.5, 629.3], span=138.5,
        z_top=11.0, d_mid=4.2, d_pier=7.5, haunch=0.5, outer=-1,      # s 往東增加 → 南（外側）在右
    ),
}
HALF_W = 6.0          # 橋面半寬
FASCIA = 0.45         # 翼板端面高
CANT_ROOT = (4.2, 0.75)   # 翼板根部（離中心、離橋面）
WEB_SLOPE = 0.12      # 腹板斜率（每往下 1 m 往內 0.12 m）
CHAMFER = 0.25
PARAPET_H = 1.0
PARAPET_W = (0.45, 0.25)  # 底寬、頂寬
RAIL_H = 0.18         # 護欄頂上扶手高
RAIL_STEP = 2.0
PIER_T = 3.0          # 橋墩沿路方向厚
PIER_CAP_H = 0.6      # 墩頂支承墊塊高
PIER_CH = 0.15        # 墩身四角倒角
LAMP_STEP = 40.0
LAMP_H = 10.0         # 護欄頂以上
LAMP_ARM = 2.2
UNDER_STEP = 10.0
GROUND_Z = -12.0


def all_piers(sp, smax):
    p = sorted(sp["piers"])
    L = sp["span"]
    out = list(p)
    t = p[0] - L
    while t > -L:
        out.insert(0, t)
        t -= L
    t = p[-1] + L
    while t < smax + L:
        out.append(t)
        t += L
    return out


def depth_at(sv, piers, sp):
    """拋物線變斷面：u = 0 在墩、1 在跨中。"""
    i = np.searchsorted(piers, sv)
    i = np.clip(i, 1, len(piers) - 1)
    P = np.array(piers)
    a, b = P[i - 1], P[i]
    u = (sv - a) / (b - a)
    t = np.abs(2 * u - 1)           # 跨中 0、墩 1
    hf = sp.get("haunch", 0.5)      # 每側變斷面佔跨長比例（0.5 = 整跨拋物線）
    t = np.clip((t - (1 - 2 * hf)) / (2 * hf), 0, 1)
    dp = np.array([pier_depth(p, sp) for p in P])
    d_end = np.where(u < 0.5, dp[i - 1], dp[i])     # 靠哪個墩就用那個墩的梁深
    return sp["d_mid"] + (d_end - sp["d_mid"]) * t ** 2


def pier_depth(p, sp):
    """每座墩的梁深可以不同（主跨的墩比較深）；沒指定的用 d_pier。"""
    for q, d in sp.get("pier_d", {}).items():
        if abs(q - p) < 1.0:
            return d
    return sp["d_pier"]


def section(D, z0):
    """箱梁斷面（lat, z），從左橋面邊逆時針。"""
    cy, cz = CANT_ROOT
    bot = cy - WEB_SLOPE * (D - cz)
    pts = [(HALF_W, z0), (HALF_W, z0 - FASCIA), (cy, z0 - cz),
           (bot, z0 - D + CHAMFER), (bot - CHAMFER, z0 - D)]
    right = [(-y, z) for y, z in reversed(pts)]
    return pts + right


def loft(name, rings, mat, coll, closed=True, svals=None, swap_uv=False):
    """rings: list of (M,3)。svals 給了就加 UV：u = 沿斷面周長 m、v = 里程 m（雨痕、施工縫用）。
    swap_uv：u = 里程、v = 周長（主線 NJ_Concrete 的 UV 慣例）。"""
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    vs = [[bm.verts.new(p) for p in ring] for ring in rings]
    M = len(rings[0])
    uvl = bm.loops.layers.uv.new("UVMap") if svals is not None else None
    if uvl is not None:
        r0 = np.array(rings[0])
        per = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(np.vstack([r0, r0[:1]]), axis=0), axis=1))])
    for i, (a, b) in enumerate(zip(vs[:-1], vs[1:])):
        for j in range(M if closed else M - 1):
            j2 = (j + 1) % M
            f = bm.faces.new((a[j], a[j2], b[j2], b[j]))
            if uvl is not None:
                for lp, (uu, vv) in zip(f.loops, ((per[j], svals[i]), (per[j + 1], svals[i]),
                                                  (per[j + 1], svals[i + 1]), (per[j], svals[i + 1]))):
                    lp[uvl].uv = (vv, uu) if swap_uv else (uu, vv)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    return ob


def world(r, left, lat, z):
    return (r[0] + left[0] * lat, r[1] + left[1] * lat, z)


def build(name, r, left, s, sp, mats, coll):
    """sp["z_top"] 可以是常數或每點陣列（延伸段跟著下面主線升降）；sp["D"] 給了就用它當梁深（交界漸變）；
    sp["ground_z"] 橋墩底高；sp["pier_ok"](i) 回傳 None（不放）或 (lat 偏移, 半寬)。"""
    con, steel = mats["concrete"], mats["steel"]
    piers = all_piers(sp, s[-1])
    D = sp["D"] if "D" in sp else depth_at(s, piers, sp)
    Z = np.broadcast_to(np.asarray(sp["z_top"], float), (len(s),))
    rings = [[world(r[i], left[i], y, z) for y, z in section(D[i], Z[i])] for i in range(len(s))]
    loft(f"{name}_Girder", rings, con, coll, svals=s)
    # 混凝土護欄（兩側）
    b, t = PARAPET_W
    for sg in (+1, -1):
        prof = [(HALF_W, 0.0), (HALF_W, PARAPET_H), (HALF_W - t, PARAPET_H), (HALF_W - b, 0.0)]
        prof = [(sg * y, z) for y, z in prof]
        rings = [[world(r[i], left[i], y, Z[i] + z) for y, z in prof] for i in range(len(s))]
        # 街景：高架兩側護欄跟主線中央紐澤西護欄同一種髒污混凝土 → 直接套主線 NJ_Concrete
        pmat = mats.get("parapet")
        loft(f"{name}_Parapet_{'L' if sg > 0 else 'R'}", rings, pmat or con, coll, svals=s, swap_uv=pmat is not None)
        # 扶手：方管 + 每 2 m 一支短柱
        ry = sg * (HALF_W - 0.15)
        rz = PARAPET_H + RAIL_H
        tube = [(ry - 0.04, rz - 0.04), (ry + 0.04, rz - 0.04), (ry + 0.04, rz + 0.04), (ry - 0.04, rz + 0.04)]
        rings = [[world(r[i], left[i], y, Z[i] + z) for y, z in tube] for i in range(len(s))]
        loft(f"{name}_Rail_{'L' if sg > 0 else 'R'}", rings, steel, coll)
        v, f = [], []
        for k in range(0, len(s), int(RAIL_STEP)):
            c = world(r[k], left[k], ry, Z[k] + PARAPET_H)
            n = len(v)
            for zz in (0, RAIL_H):
                for dx, dy in ((-0.03, -0.03), (0.03, -0.03), (0.03, 0.03), (-0.03, 0.03)):
                    v.append((c[0] + dx, c[1] + dy, c[2] + zz))
            f += [(n, n + 1, n + 5, n + 4), (n + 1, n + 2, n + 6, n + 5), (n + 2, n + 3, n + 7, n + 6), (n + 3, n, n + 4, n + 7)]
        me = bpy.data.meshes.new(f"{name}_RailPosts_{sg}")
        me.from_pydata(v, [], f)
        me.materials.append(steel)
        ob = bpy.data.objects.new(me.name, me)
        coll.objects.link(ob)
    # 橋墩（街景 西 100 m 北墩 A 特寫）：矩形墩身（四角小倒角）+ 上方較窄的支承墊塊
    for j, ps in enumerate(piers):
        if ps < 0 or ps > s[-1]:
            continue
        i = int(np.argmin(np.abs(s - ps)))
        Dp = float(D[i]) if "D" in sp else pier_depth(ps, sp)
        bw = CANT_ROOT[0] - WEB_SLOPE * (Dp - CANT_ROOT[1]) - CHAMFER
        tdir = np.array([-left[i][1], left[i][0]])
        top = Z[i] - Dp
        lat0, hw = 0.0, bw * 0.92
        if "pier_ok" in sp:                       # 延伸段：墩不能站在主線車道上 → 移到中央分隔、變細，或不放
            got = sp["pier_ok"](r[i], left[i], hw)
            if got is None:
                continue
            lat0, hw = got
        gz = sp.get("ground_z", GROUND_Z)
        v, f = [], []
        for z_a, z_b, half_w, half_t in ((gz, top - PIER_CAP_H, hw, PIER_T / 2),
                                         (top - PIER_CAP_H, top, max(hw - 0.35, 0.3), PIER_T / 2 - 0.35)):
            n = len(v)
            c = PIER_CH
            ring = [(half_t - c, -half_w), (half_t, -half_w + c), (half_t, half_w - c), (half_t - c, half_w),
                    (-half_t + c, half_w), (-half_t, half_w - c), (-half_t, -half_w + c), (-half_t + c, -half_w)]
            for zz in (z_a, z_b):
                for a, l in ring:
                    p = r[i] + tdir * a + left[i] * (l + lat0)
                    v.append((p[0], p[1], zz))
            m = len(ring)
            f.append(tuple(range(n + m - 1, n - 1, -1)))
            f.append(tuple(range(n + m, n + 2 * m)))
            for k in range(m):
                k2 = (k + 1) % m
                f.append((n + k, n + k2, n + m + k2, n + m + k))
        me = bpy.data.meshes.new(f"{name}_Pier{j}")
        me.from_pydata(v, [], f)
        me.materials.append(mats.get("pier", con))
        ob = bpy.data.objects.new(me.name, me)
        coll.objects.link(ob)
    # 外側單臂路燈（街景：燈桿從遠側護欄後面升起 → 在外側；每 LAMP_STEP）
    sg_out = sp.get("outer", +1)
    lm = mats.get("lamp_mesh")                  # 精細鵝頸單臂燈（details.lamp_mesh("viaduct")）
    if lm is not None:
        for j, k in enumerate(range(int(LAMP_STEP / 2), len(s), int(LAMP_STEP))):
            base = world(r[k], left[k], sg_out * (HALF_W - 0.25), Z[k] + PARAPET_H)
            arm_dir = -sg_out * np.array(left[k])
            ob = bpy.data.objects.new(f"{name}_Lamp.{j:03d}", lm)
            ob.location = tuple(base)
            ob.rotation_euler = (0, 0, math.atan2(arm_dir[1], arm_dir[0]) - math.pi / 2)
            coll.objects.link(ob)
    v, f = [], []
    for k in (range(int(LAMP_STEP / 2), len(s), int(LAMP_STEP)) if lm is None else ()):
        base = np.array(world(r[k], left[k], sg_out * (HALF_W - 0.25), Z[k] + PARAPET_H))
        arm_dir = -sg_out * np.array([left[k][0], left[k][1], 0.0])
        tdir = np.array([-left[k][1], left[k][0], 0.0])
        def bx(c, ext_t, ext_l, ext_z):
            n = len(v)
            for zz in (0, ext_z):
                for a, l in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    v.append(tuple(c + tdir * a * ext_t + arm_dir * l * ext_l + np.array([0, 0, zz])))
            f.extend([(n, n + 3, n + 2, n + 1), (n + 4, n + 5, n + 6, n + 7), (n, n + 1, n + 5, n + 4),
                      (n + 1, n + 2, n + 6, n + 5), (n + 2, n + 3, n + 7, n + 6), (n + 3, n, n + 4, n + 7)])
        bx(base, 0.09, 0.09, LAMP_H)                                       # 桿
        bx(base + arm_dir * LAMP_ARM / 2 + np.array([0, 0, LAMP_H - 0.08]), 0.05, LAMP_ARM / 2, 0.08)  # 臂
        bx(base + arm_dir * LAMP_ARM + np.array([0, 0, LAMP_H - 0.18]), 0.18, 0.35, 0.16)              # 燈頭
    me = bpy.data.meshes.new(f"{name}_Lamps")
    me.from_pydata(v, [], f)
    me.materials.append(mats.get("lamp", steel))
    ob = bpy.data.objects.new(me.name, me)
    coll.objects.link(ob)
    # 翼板底的小燈／排水口（特寫：翼板底一排小點，約每 UNDER_STEP）
    v, f = [], []
    for k in range(0, len(s), int(UNDER_STEP)):
        for sg in (+1, -1):
            c = np.array(world(r[k], left[k], sg * (HALF_W - 0.6), Z[k] - FASCIA - 0.06))
            n = len(v)
            for zz in (0, 0.06):
                for dx, dy in ((-0.12, -0.12), (0.12, -0.12), (0.12, 0.12), (-0.12, 0.12)):
                    v.append((c[0] + dx, c[1] + dy, c[2] + zz))
            f.extend([(n, n + 3, n + 2, n + 1), (n + 4, n + 5, n + 6, n + 7), (n, n + 1, n + 5, n + 4),
                      (n + 1, n + 2, n + 6, n + 5), (n + 2, n + 3, n + 7, n + 6), (n + 3, n, n + 4, n + 7)])
    me = bpy.data.meshes.new(f"{name}_UnderLights")
    me.from_pydata(v, [], f)
    me.materials.append(steel)
    ob = bpy.data.objects.new(me.name, me)
    coll.objects.link(ob)
    if "asphalt" in mats:
        deck_road(name, r, left, s, sp, mats, coll)
    print(f"{name}: 長 {s[-1]:.0f} m，橋墩 s ={[round(p) for p in piers if 0 <= p <= s[-1]]}，"
          f"梁深 {D.min():.1f}–{D.max():.1f} m")


# ---------------- 高架頂面道路（OSM：每向 2 車道、單行） ----------------
LANES = 2             # OSM lanes=2
LANE_W = 3.5
INNER_SH = 1.0        # 內側（靠主線、行車方向左側 = lat 正）路肩；剩下給外側路肩
DASH, GAP = 4.0, 6.0  # 跟主線同規格
LINE_W = 0.15


def ribbon(name, r, left, s, lat0, lat1, z, mat, coll, keep=None):
    """沿中心線的帶狀面（含 UV：u = 橫向 m、v = 里程 m）；keep(s) 決定哪幾段要（虛線用）。"""
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    prev = None
    zz = np.broadcast_to(np.asarray(z, float), (len(s),))
    for i in range(len(s)):
        a = bm.verts.new(world(r[i], left[i], lat0, zz[i]))
        b = bm.verts.new(world(r[i], left[i], lat1, zz[i]))
        if prev is not None and (keep is None or keep(0.5 * (s[i] + s[i - 1]))):
            f = bm.faces.new((prev[0], a, b, prev[1]) if lat1 > lat0 else (prev[1], b, a, prev[0]))
            for lp in f.loops:
                lat = lat0 if lp.vert in (prev[0], a) else lat1
                lp[uv].uv = (lat, s[i] if lp.vert in (a, b) else s[i - 1])
        prev = (a, b)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    return ob


def deck_road(name, r, left, s, sp, mats, coll):
    z0 = np.broadcast_to(np.asarray(sp["z_top"], float), (len(s),))
    clear = HALF_W - PARAPET_W[0]                 # 護欄內面
    ribbon(f"{name}_Asphalt", r, left, s, -clear, clear, z0 + 0.01, mats["asphalt"], coll)
    zl = z0 + 0.014
    inner = clear - INNER_SH                      # 內側邊線（黃）在 lat 正
    ribbon(f"{name}_Line_Yellow", r, left, s, inner - LINE_W / 2, inner + LINE_W / 2, zl, mats["yellow"], coll)
    for k in range(1, LANES):
        y = inner - k * LANE_W
        ribbon(f"{name}_Line_Lane{k}", r, left, s, y - LINE_W / 2, y + LINE_W / 2, zl, mats["white"], coll,
               keep=lambda t: (t % (DASH + GAP)) < DASH)
    y = inner - LANES * LANE_W                    # 外側邊線（白）
    ribbon(f"{name}_Line_Edge", r, left, s, y - LINE_W / 2, y + LINE_W / 2, zl, mats["white"], coll)
    print(f"{name} 頂面：{LANES} 車道 × {LANE_W} m，內路肩 {INNER_SH} m，外路肩 {y + clear:.2f} m")


# ---------------- 材質 ----------------
TEX = r"C:\Users\liug1\Documents\GitHub\TAIWAN\台灣\game\assets\roadside\nj_barrier\textures\concrete_wall_006_noholes_{}_2k.png"
# 第 1 層底色：照街景（陰天）高架混凝土偏淺灰帶一點米色；之後用 measure 比對再調
CON_TINT = (0.27, 0.255, 0.215)  # m1 量測：街景腹板 sRGB 約 (73–116, 71–110, 60–94)，偏暖、偏黃
CON_TEX_M = 2.0       # 貼圖一張 = 2 m


STREAK_DARK = 0.22    # 雨痕最深處變暗比例
MOTTLE = (0.80, 1.12) # 大片深淺（不同批灌漿）
JOINT_STEP = 10.0     # 施工縫間距（特寫：腹板上一條條淡淡的直線）
JOINT_DARK = 0.18
Z_TOP = 11.0


def weathering(nt, color, bsdf, uv):
    """第 2 層：雨痕（從橋面邊往下）、大片深淺、施工縫。uv=False（橋墩）就只做深淺。"""
    N, L = nt.nodes.new, nt.links.new

    def math_op(op, a, b=None):
        n = N("ShaderNodeMath")
        n.operation = op
        for k, x in enumerate((a, b)):
            if x is None:
                continue
            if isinstance(x, (int, float)):
                n.inputs[k].default_value = x
            else:
                L(x, n.inputs[k])
        return n.outputs[0]

    def mrange(x, a, b, c, d, clamp=True):
        n = N("ShaderNodeMapRange")
        n.clamp = clamp
        n.inputs["From Min"].default_value, n.inputs["From Max"].default_value = a, b
        n.inputs["To Min"].default_value, n.inputs["To Max"].default_value = c, d
        L(x, n.inputs["Value"])
        return n.outputs["Result"]

    def noise(vec, scale, detail=3.0):
        n = N("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        L(vec, n.inputs["Vector"])
        return n.outputs["Fac"]

    tc = N("ShaderNodeTexCoord")
    obj = N("ShaderNodeSeparateXYZ")
    L(tc.outputs["Object"], obj.inputs[0])
    fac = mrange(noise(tc.outputs["Object"], 0.12, 5.0), 0.32, 0.68, MOTTLE[0], MOTTLE[1])
    if uv:
        sep = N("ShaderNodeSeparateXYZ")
        L(tc.outputs["UV"], sep.inputs[0])
        U, V = sep.outputs[0], sep.outputs[1]
        # 雨痕：沿里程變化快、沿斷面往下幾乎不變 → 直條；越靠橋面越明顯
        sv = N("ShaderNodeCombineXYZ")
        L(math_op("MULTIPLY", V, 0.35), sv.inputs[0])
        L(math_op("MULTIPLY", U, 0.06), sv.inputs[1])
        streak = mrange(noise(sv.outputs[0], 1.0, 2.0), 0.45, 0.72, 0.0, 1.0)
        top = mrange(obj.outputs[2], Z_TOP - 3.0, Z_TOP - 0.3, 0.0, 1.0)
        dark = math_op("MULTIPLY", math_op("MULTIPLY", streak, top), STREAK_DARK)
        fac = math_op("MULTIPLY", fac, math_op("SUBTRACT", 1.0, dark))
        # 施工縫：里程每 JOINT_STEP 一條
        fr = math_op("FRACT", math_op("DIVIDE", V, JOINT_STEP))
        d = math_op("MULTIPLY", math_op("MINIMUM", fr, math_op("SUBTRACT", 1.0, fr)), JOINT_STEP)
        joint = mrange(d, 0.0, 0.05, JOINT_DARK, 0.0)
        fac = math_op("MULTIPLY", fac, math_op("SUBTRACT", 1.0, joint))
        r = N("ShaderNodeMath")
        r.operation = "ADD"
        L(math_op("MULTIPLY", dark, 0.4), r.inputs[0])
        rough_in = bsdf.inputs["Roughness"].links[0].from_socket if bsdf.inputs["Roughness"].is_linked else None
        if rough_in is not None:
            L(rough_in, r.inputs[1])
            L(r.outputs[0], bsdf.inputs["Roughness"])
    out = N("ShaderNodeVectorMath")
    out.operation = "SCALE"
    L(color, out.inputs[0])
    L(fac, out.inputs["Scale"])
    return out.outputs[0]


def make_concrete(layer=1, uv=True):
    m = bpy.data.materials.new(f"Xiwu_Concrete_m{layer}{'' if uv else '_pier'}")
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes.new, nt.links.new
    b = nt.nodes["Principled BSDF"]
    tc = N("ShaderNodeTexCoord")
    mp = N("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1 / CON_TEX_M,) * 3
    L(tc.outputs["Object"], mp.inputs["Vector"])

    def img(kind, colorspace):
        t = N("ShaderNodeTexImage")
        t.image = bpy.data.images.load(TEX.format(kind), check_existing=True)
        t.image.colorspace_settings.name = colorspace
        t.projection = "BOX"
        t.projection_blend = 0.25
        L(mp.outputs["Vector"], t.inputs["Vector"])
        return t
    diff, rough, nor = img("diff", "sRGB"), img("rough", "Non-Color"), img("nor_gl", "Non-Color")
    # 貼圖只取明暗紋理，顏色由 CON_TINT 決定（跟中央護欄同一張底圖，色調照高架）
    bw = N("ShaderNodeRGBToBW")
    L(diff.outputs["Color"], bw.inputs["Color"])
    rng = N("ShaderNodeMapRange")
    rng.inputs["From Min"].default_value, rng.inputs["From Max"].default_value = 0.25, 0.65
    rng.inputs["To Min"].default_value, rng.inputs["To Max"].default_value = 0.80, 1.15
    L(bw.outputs["Val"], rng.inputs["Value"])
    col = N("ShaderNodeVectorMath")
    col.operation = "SCALE"
    col.inputs[0].default_value = CON_TINT
    L(rng.outputs["Result"], col.inputs["Scale"])
    out = col.outputs[0]
    L(rough.outputs["Color"], b.inputs["Roughness"])
    if layer >= 2:
        out = weathering(nt, out, b, uv)
    L(out, b.inputs["Base Color"])
    nm = N("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = 0.6
    L(nor.outputs["Color"], nm.inputs["Color"])
    L(nm.outputs["Normal"], b.inputs["Normal"])
    return m


def make_simple(name, rgb, rough, metal=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = rgb + (1,)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    return m


def path_from_curve(ob, step=1.0):
    dg = bpy.context.evaluated_depsgraph_get()
    me = ob.evaluated_get(dg).to_mesh()
    p = np.array([(ob.matrix_world @ v.co)[:2] for v in me.vertices])
    ob.evaluated_get(dg).to_mesh_clear()
    seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
    sacc = np.concatenate([[0], np.cumsum(seg)])
    s = np.arange(0, sacc[-1], step)
    r = np.stack([np.interp(s, sacc, p[:, 0]), np.interp(s, sacc, p[:, 1])], 1)
    tan = np.gradient(r, axis=0)
    tan /= np.linalg.norm(tan, axis=1, keepdims=True)
    left = np.stack([-tan[:, 1], tan[:, 0]], 1)
    return r, left, s
