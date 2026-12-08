"""國道一號 圓山段 — 正式建造區（不是 lab）。

用 osm/yuanshan_section_twd97.json 的車道中心線，把 game/assets 裡做好的物件放上去：
  - 路面：每向 4 車道 × 3.75 m，柏油材質 = game/assets/roads/asphalt（舊版很真實那款，已去裂縫）
  - 標線：車道線白色虛線 劃 4 m / 空 6 m；內側黃色實線、外側白色實線，寬 15 cm
  - 中央分隔：game/assets/roadside/nj_barrier 的紐澤西護欄，每 4 m 一段沿中線排
目前範圍：圓山大橋主線（OSM way 49134093 西向、49164288 東向，各 4 車道）。
先不看街景：路肩寬、高程都用基本值（全部 z = 0），之後對街景再修。

座標：x = 東、y = 北，公尺，原點 = TWD97 (304450, 2774020)，1 Blender 單位 = 1 m。
執行：powershell -File tools\\blender_run.ps1 game\\world\\yuanshan\\build_world.py
輸出：yuanshan_world.blend、renders/*.png
"""
import json
import math
import os

import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import bezier_road  # noqa: E402  道路曲線（貝茲）
ASSETS = os.path.join(ROOT, "game", "assets")
OSM = os.path.join(ROOT, "osm", "yuanshan_section_twd97.json")
RENDERS = os.path.join(HERE, "renders")
os.makedirs(RENDERS, exist_ok=True)

# ===================== 參數 =====================
WAY_A, WAY_B = 49134093, 49164288   # 圓山大橋主線兩個方向（OSM）
LANES = 4
LANE_W = 3.75           # 車道寬
INNER_SH = 1.40         # 中線到黃線中心（護欄半寬 0.305 + 內路肩 1.1 m，街景 w_sv03 用車道寬比例量）
OUTER_SH = 0.85         # 外側白線中心到護牆內面（街景 w_sv01 量：外路肩很窄）
PARAPET_W = 0.45        # 橋外側護牆厚（game/assets/roadside/bridge_parapet，lab p1e）
PARAPET_JITTER = 0.012  # 每段前後錯位（街景接縫處看得到小台階，跟 lab 一樣）
PANO = (25.075561, 121.5242358)   # 街景比對點（圓山大橋上）
SV_CAM_H = 2.57         # 街景車相機高（用車道寬反推）
BLOCKOUTS = True        # 加上周邊粗模（blockouts.py）
EXTEND = True           # 接上西段＋東段到汐止（build_extension：圓山同斷面、同高度；中線取 osm/fw1_xizhi 兩向中點）
VER = "w9"              # 算圖版本號（w9：精細汐五高架＋OSM 頂面道路、鵝頸路燈、基隆端做法的樹與草、程序式河水、刪穿模房子；w8：刪除車流粗模；w4：橋外側精細護牆；w5：所有道路曲線改貝茲；w6：刪除不存在的路面字；w7：精細防眩板＋護牆尾端彎管）
LINE_W = 0.15           # 標線寬
DASH, GAP = 4.0, 6.0    # 車道虛線：劃 4 m、空 6 m
STEP = 2.0              # OSM 中點取樣間距（擬合前）
CURVE_STEP = 1.0        # 貝茲曲線沿弧長取樣間距（路面、標線、護欄都照這個）
BEZIER_KNOT = 20.0      # 貝茲每段長（m）：測過 20 m 時離 OSM 最大 0.2 m、最小半徑約 2000 m
BEZIER_SMOOTH = 1.0     # 平滑權重
SEG_LEN = 4.00          # 護欄每段長（跟 asset 一致）
ASPHALT_TEX = ("asphalt_02_nocrack", 3.00)
ASPHALT_ALBEDO = 0.095  # 對街景 w_sv03 量：路面 sRGB (86,90,91)
ASPHALT_HUE = (0.093, 0.102, 0.105)   # 街景圓山大橋路面偏冷灰
ASPHALT_CONTRAST = 0.0    # 街景顆粒對比較弱（標準差 13.5）
EXPOSURE = 1.5
ASPHALT_ROUGH = (0.82, 1.0)   # 粗糙度範圍
ASPHALT_SPEC = 0.25           # 鏡面反射強度（預設 0.5）


# ===================== OSM → 中線 =====================
def load_ways():
    d = json.load(open(OSM, encoding="utf-8"))
    return {w["osm_id"]: np.array([p["local"] for p in w["points"]], float) for w in d["ways"]}


def resample(pts, step):
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)])
    t = np.arange(0, s[-1], step)
    return np.stack([np.interp(t, s, pts[:, 0]), np.interp(t, s, pts[:, 1])], 1)


def nearest_on(poly, p):
    best, bd = None, 1e18
    for a, b in zip(poly[:-1], poly[1:]):
        ab = b - a
        t = np.clip(np.dot(p - a, ab) / max(np.dot(ab, ab), 1e-9), 0, 1)
        q = a + t * ab
        dd = np.sum((q - p) ** 2)
        if dd < bd:
            best, bd = q, dd
    return best


def smooth(pts, n=3):
    out = pts.copy()
    for _ in range(n):
        out[1:-1] = 0.25 * out[:-2] + 0.5 * out[1:-1] + 0.25 * out[2:]
    return out


def median_line(ways):
    """中央分隔線 = 兩向中心線的中點；回傳沿 A 行車方向的點、切線、左法線、弧長。"""
    a = resample(ways[WAY_A], STEP)
    b = ways[WAY_B]
    mid = np.array([(p + nearest_on(b, p)) / 2 for p in a])
    gap = np.array([np.linalg.norm(p - nearest_on(b, p)) for p in a])
    # 中線用貝茲曲線（tools/bezier_road.py）：曲率連續，轉彎不會一段一段折；切線/法線是解析導數
    bz = bezier_road.fit(mid, BEZIER_KNOT, BEZIER_SMOOTH)
    bz.to_blender("Bezier_Mainline")
    mid, tan, left, s = bz.sample(CURVE_STEP)
    print(f"貝茲中線：{len(bz.segs)} 段，離 OSM 平均 {bz.fit_error[0]:.2f} m／最大 {bz.fit_error[1]:.2f} m，"
          f"最小轉彎半徑 {bz.radius_min():.0f} m")
    # A 方向在中線的哪一側（+1 = 左）
    side_a = np.sign(np.mean([np.dot(nearest_on(ways[WAY_A], mid[i]) - mid[i], left[i])
                              for i in range(0, len(mid), 10)]))
    print(f"中線 {s[-1]:.0f} m，OSM 兩向中心線間距 {gap.min():.1f}–{gap.max():.1f} m，A 在 {'左' if side_a > 0 else '右'}側")
    return mid, tan, left, s, side_a


# ===================== 網格 =====================
def ribbon(name, mid, left, s, off0, off1, z, mat, u_by_s=True):
    """沿中線、在橫向偏移 off0..off1 之間的帶狀面；UV 用公尺（u = 沿路、v = 橫向）。z 可以是常數或每點陣列。"""
    verts, faces, uvs = [], [], []
    n = len(mid)
    zz = np.broadcast_to(np.asarray(z, float), (n,))
    for i in range(n):
        for off in (off0, off1):
            p = mid[i] + left[i] * off
            verts.append((p[0], p[1], zz[i]))
    for i in range(n - 1):
        faces.append((2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    uv = me.uv_layers.new(name="UVMap")
    for f in me.polygons:
        for li in f.loop_indices:
            vi = me.loops[li].vertex_index
            uv.data[li].uv = (s[vi // 2], off0 if vi % 2 == 0 else off1)
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    return ob


def dashed(name, mid, left, s, off, z, mat, dash=None, gap=None):
    """標線：實線（dash=None）或虛線，寬 LINE_W，沿弧長切段，彎道也貼齊。"""
    verts, faces = [], []
    h = LINE_W / 2
    zz = np.broadcast_to(np.asarray(z, float), (len(s),))      # 常數或每點陣列（延伸段高架）

    def at(t):
        i = int(np.clip(np.searchsorted(s, t) - 1, 0, len(s) - 2))
        f = (t - s[i]) / max(s[i + 1] - s[i], 1e-9)
        p = mid[i] * (1 - f) + mid[i + 1] * f
        l = left[i] * (1 - f) + left[i + 1] * f
        return p, l / np.linalg.norm(l), zz[i] * (1 - f) + zz[i + 1] * f

    pieces = [(0.0, s[-1])] if dash is None else \
        [(t, min(t + dash, s[-1])) for t in np.arange(0, s[-1], dash + gap)]
    for t0, t1 in pieces:
        ts = np.append(np.arange(t0, t1, 1.0), t1)
        base = len(verts)
        for t in ts:
            p, l, zt = at(t)
            for o in (off - h, off + h):
                q = p + l * o
                verts.append((q[0], q[1], zt))
        for k in range(len(ts) - 1):
            j = base + 2 * k
            faces.append((j, j + 1, j + 3, j + 2))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    return ob


# ===================== 材質 =====================
def tex(name):
    return os.path.join(ASSETS, "roads", "asphalt", "textures", f"{ASPHALT_TEX[0]}_{name}_2k.png")


def make_asphalt():
    """舊版那款很真實的柏油：去裂縫掃描圖 + 防重複（第二次取樣旋轉混合）+ 大範圍明暗。"""
    m = bpy.data.materials.new("Asphalt_Freeway")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    N, L = nt.nodes.new, nt.links.new
    out = N("ShaderNodeOutputMaterial")
    bsdf = N("ShaderNodeBsdfPrincipled")
    L(bsdf.outputs["BSDF"], out.inputs["Surface"])
    tc = N("ShaderNodeTexCoord")

    def sample(rot, loc):
        mp = N("ShaderNodeMapping")
        L(tc.outputs["UV"], mp.inputs["Vector"])
        s = 1.0 / ASPHALT_TEX[1]
        mp.inputs["Scale"].default_value = (s, s, 1)
        mp.inputs["Rotation"].default_value = (0, 0, math.radians(rot))
        mp.inputs["Location"].default_value = (loc[0], loc[1], 0)
        imgs = []
        for kind, nc in (("diff", False), ("rough", True), ("nor_gl", True)):
            n = N("ShaderNodeTexImage")
            n.image = bpy.data.images.load(tex(kind), check_existing=True)
            if nc:
                n.image.colorspace_settings.name = "Non-Color"
            n.interpolation = "Cubic"
            L(mp.outputs["Vector"], n.inputs["Vector"])
            imgs.append(n.outputs["Color"])
        return imgs

    da, ra, na = sample(0, (0, 0))
    db, rb, _ = sample(37, (0.46, 0.24))
    nz = N("ShaderNodeTexNoise")
    L(tc.outputs["Object"], nz.inputs["Vector"])
    nz.inputs["Scale"].default_value = 0.25
    mr = N("ShaderNodeMapRange")
    mr.interpolation_type = "SMOOTHSTEP"
    L(nz.outputs["Fac"], mr.inputs["Value"])
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.4, 0.6

    def mix(a, b, fac, blend="MIX"):
        n = N("ShaderNodeMix")
        n.data_type = "RGBA"
        n.blend_type = blend
        if isinstance(fac, float):
            n.inputs[0].default_value = fac
        else:
            L(fac, n.inputs[0])
        for idx, v in ((6, a), (7, b)):
            if isinstance(v, tuple):
                n.inputs[idx].default_value = v
            else:
                L(v, n.inputs[idx])
        return n.outputs[2]

    diff = mix(da, db, mr.outputs["Result"])
    bc = N("ShaderNodeBrightContrast")
    bc.inputs["Contrast"].default_value = ASPHALT_CONTRAST
    L(diff, bc.inputs["Color"])
    tone_n = N("ShaderNodeTexNoise")
    L(tc.outputs["Object"], tone_n.inputs["Vector"])
    tone_n.inputs["Scale"].default_value = 0.12
    tone = N("ShaderNodeMapRange")
    L(tone_n.outputs["Fac"], tone.inputs["Value"])
    tone.inputs["From Min"].default_value, tone.inputs["From Max"].default_value = 0.3, 0.7
    tone.inputs["To Min"].default_value, tone.inputs["To Max"].default_value = 0.88, 1.08
    diff = mix(bc.outputs["Color"], (1, 1, 1, 1), 1.0, "MULTIPLY")
    tn = N("ShaderNodeCombineColor")
    for i in range(3):
        L(tone.outputs["Result"], tn.inputs[i])
    diff = mix(diff, tn.outputs["Color"], 1.0, "MULTIPLY")
    im = bpy.data.images.load(tex("diff"), check_existing=True)
    med = np.median(np.array(im.pixels[:]).reshape(-1, 4)[::97, :3], 0)
    hue = np.array(ASPHALT_HUE) / np.mean(ASPHALT_HUE)
    g = tuple(float(ASPHALT_ALBEDO * hue[i] / med[i]) for i in range(3)) + (1.0,)
    L(mix(diff, g, 1.0, "MULTIPLY"), bsdf.inputs["Base Color"])
    rough = mix(ra, rb, mr.outputs["Result"])
    rr = N("ShaderNodeRGBToBW")
    L(rough, rr.inputs["Color"])
    rm = N("ShaderNodeMapRange")                 # 老柏油幾乎不反光：粗糙度拉高、鏡面反射調低
    L(rr.outputs["Val"], rm.inputs["Value"])
    rm.inputs["To Min"].default_value, rm.inputs["To Max"].default_value = ASPHALT_ROUGH
    L(rm.outputs["Result"], bsdf.inputs["Roughness"])
    bsdf.inputs["Specular IOR Level"].default_value = ASPHALT_SPEC
    nm = N("ShaderNodeNormalMap")
    nm.uv_map = "UVMap"
    L(na, nm.inputs["Color"])
    L(nm.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def make_paint(name, rgb):
    """標線漆：有點磨損（雜訊讓部分露出柏油色）。"""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 40.0
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    nt.links.new(nz.outputs["Fac"], mr.inputs["Value"])
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.3, 0.6
    mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 0.6, 1.0
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    nt.links.new(mr.outputs["Result"], mx.inputs[0])
    mx.inputs[6].default_value = (0.09, 0.09, 0.085, 1)
    mx.inputs[7].default_value = rgb + (1,)
    nt.links.new(mx.outputs[2], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = 0.6
    return m


# ===================== 護欄 =====================
def barrier_mesh():
    """從 game/assets 的 nj_barrier.blend 拿第一段護欄，套用倒角後變成一個共用網格。"""
    path = os.path.join(ASSETS, "roadside", "nj_barrier", "nj_barrier.blend")
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.objects = ["NJ_Segment_v2.000"]
    ob = dst.objects[0]
    bpy.context.collection.objects.link(ob)
    bpy.context.view_layer.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    me.name = "NJ_Barrier"
    bpy.data.objects.remove(ob)
    return me


def place_barriers(me, mid, tan, s, z=None):
    col = bpy.data.collections.new("NJ_Barriers")
    bpy.context.scene.collection.children.link(col)
    n = 0
    zf = (lambda t: 0.0) if z is None else (lambda t: float(np.interp(t, s, z)))
    for t in np.arange(0, s[-1] - SEG_LEN, SEG_LEN):
        i = int(np.clip(np.searchsorted(s, t) - 1, 0, len(s) - 2))
        f = (t - s[i]) / (s[i + 1] - s[i])
        p = mid[i] * (1 - f) + mid[i + 1] * f
        # 用整段起點到終點的方向擺正，彎道時每段都貼著中線
        j = int(np.clip(np.searchsorted(s, t + SEG_LEN) - 1, 0, len(s) - 2))
        q = mid[j] + (mid[j + 1] - mid[j]) * ((t + SEG_LEN - s[j]) / (s[j + 1] - s[j]))
        ang = math.atan2(q[1] - p[1], q[0] - p[0])
        ob = bpy.data.objects.new(f"NJ_Barrier.{n:04d}", me)
        ob.location = (p[0], p[1], zf(t))
        pitch = math.atan2(zf(t + SEG_LEN) - zf(t), SEG_LEN)     # 坡道：順著坡度傾斜
        ob.rotation_euler = (0, -pitch, ang)
        col.objects.link(ob)
        n += 1
    print(f"護欄 {n} 段")


# ===================== 場景 =====================
def world_overcast():
    sc = bpy.context.scene
    w = bpy.data.worlds.new("Overcast")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = nt.nodes.get("Background") or nt.nodes.new("ShaderNodeBackground")
    out = nt.nodes.get("World Output") or nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    ma = nt.nodes.new("ShaderNodeMath")
    ma.operation = "MULTIPLY_ADD"
    ma.inputs[1].default_value = ma.inputs[2].default_value = 0.5
    nt.links.new(sep.outputs["Z"], ma.inputs[0])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    nt.links.new(ma.outputs["Value"], ramp.inputs["Fac"])
    cr = ramp.color_ramp
    cr.elements[0].position, cr.elements[0].color = 0.0, (0.05, 0.05, 0.05, 1)
    cr.elements[1].position, cr.elements[1].color = 1.0, (1.0, 1.0, 1.02, 1)
    e = cr.elements.new(0.499); e.color = (0.05, 0.05, 0.05, 1)
    e = cr.elements.new(0.501); e.color = (0.55, 0.56, 0.58, 1)
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    sc.view_settings.exposure = EXPOSURE


def look_at_cam(name, loc, target, lens):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    cd.clip_end = 3000
    ob = bpy.data.objects.new(name, cd)
    ob.location = loc
    d = np.array(target, float) - np.array(loc, float)
    ob.rotation_euler = (math.atan2(math.hypot(d[0], d[1]), -d[2]), 0, math.atan2(d[1], d[0]) - math.pi / 2)
    bpy.context.collection.objects.link(ob)
    return ob


def render(cam, fname, res, samples=64):
    sc = bpy.context.scene
    sc.camera = cam
    sc.cycles.samples = samples
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.filepath = os.path.join(RENDERS, fname)
    bpy.ops.render.render(write_still=True)
    print("rendered", sc.render.filepath)


def osm_overlay(ways, mat):
    """OSM 原始中心線（紅線，略高於路面）— 用來檢查路面有沒有對齊 OSM。"""
    for wid in (WAY_A, WAY_B):
        pts = ways[wid]
        cu = bpy.data.curves.new(f"OSM_{wid}", "CURVE")
        cu.dimensions = "3D"
        cu.bevel_depth = 0.25
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        for k, p in enumerate(pts):
            sp.points[k].co = (p[0], p[1], 0.05, 1)
        cu.materials.append(mat)
        ob = bpy.data.objects.new(f"OSM_{wid}", cu)
        bpy.context.collection.objects.link(ob)
        ob.hide_render = True
        yield ob


def frame_at(mid, left, s, t):
    i = int(np.clip(np.searchsorted(s, t) - 1, 0, len(s) - 2))
    f = (t - s[i]) / max(s[i + 1] - s[i], 1e-9)
    l = left[i] * (1 - f) + left[i + 1] * f
    return mid[i] * (1 - f) + mid[i + 1] * f, l / np.linalg.norm(l)


def sweep_segments(name, mid, left, s, prof, seg_len, mat, coll, step=1.0):
    """沿中線掃出斷面 prof=[(橫向偏移, z), ...]（封閉多邊形），每 seg_len 公尺一個物件，
    物件原點在段起點、本地 x 沿路，所以護欄材質的接縫髒污會落在施工縫上。UV：u = 沿路、v = 斷面周長。"""
    arc = [0.0]
    for k in range(len(prof)):
        a, b = prof[k], prof[(k + 1) % len(prof)]
        arc.append(arc[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    n = 0
    for t0 in np.arange(0, s[-1] - 0.5, seg_len):
        t1 = min(t0 + seg_len - 0.01, s[-1])
        ts = np.append(np.arange(t0, t1, step), t1)
        p0, _ = frame_at(mid, left, s, t0)
        p1, _ = frame_at(mid, left, s, t1)
        ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
        c, sn = math.cos(-ang), math.sin(-ang)
        verts, faces, uvs = [], [], []
        m = len(prof)
        for t in ts:
            p, l = frame_at(mid, left, s, t)
            for off, z in prof:
                q = p + l * off - p0
                verts.append((c * q[0] - sn * q[1], sn * q[0] + c * q[1], z))
        for r in range(len(ts) - 1):
            for k in range(m):
                k2 = (k + 1) % m
                faces.append((r * m + k, r * m + k2, (r + 1) * m + k2, (r + 1) * m + k))
                uvs.append([(ts[r] - t0, arc[k]), (ts[r] - t0, arc[k + 1]),
                            (ts[r + 1] - t0, arc[k + 1]), (ts[r + 1] - t0, arc[k])])
        last = (len(ts) - 1) * m
        faces.append(tuple(range(m))[::-1])
        faces.append(tuple(last + k for k in range(m)))
        me = bpy.data.meshes.new(f"{name}.{n:04d}")
        me.from_pydata(verts, [], faces)
        uv = me.uv_layers.new(name="UVMap")
        for fi, poly in enumerate(me.polygons):
            for j, li in enumerate(poly.loop_indices):
                if fi < len(uvs):
                    uv.data[li].uv = uvs[fi][j]
                else:
                    v = me.vertices[me.loops[li].vertex_index].co
                    uv.data[li].uv = (v.y, v.z)
        me.materials.append(mat)
        ob = bpy.data.objects.new(f"{name}.{n:04d}", me)
        ob.location = (p0[0], p0[1], 0)
        ob.rotation_euler = (0, 0, ang)
        coll.objects.link(ob)
        n += 1
    return n


def make_steel():
    m = bpy.data.materials.new("Steel_Galvanized")
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (0.42, 0.43, 0.42, 1)
    p.inputs["Metallic"].default_value = 0.85
    p.inputs["Roughness"].default_value = 0.55
    return m


def parapet_module():
    """game/assets 的橋外側護牆單元（護牆一段＋兩支支架＋兩節鋼管，5.55 m）。"""
    path = os.path.join(ASSETS, "roadside", "bridge_parapet", "bridge_parapet.blend")
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.objects = ["BP_Module"]
    ob = dst.objects[0]
    me, seg_len = ob.data, float(ob["seg_len"])
    bpy.data.objects.remove(ob)
    return me, seg_len


def bridge_edges(mid, left, s):
    """橋外側：精細護牆單元沿兩側排（單元 +y 朝路面、x 沿路；每段用起點到終點的弦擺正）。"""
    me, seg_len = parapet_module()
    col = bpy.data.collections.new("Bridge_Edges")
    bpy.context.scene.collection.children.link(col)
    e = INNER_SH + LANES * LANE_W + OUTER_SH          # 路側面牆腳離中線
    rng = np.random.default_rng(3)
    ends = parapet_ends()
    n = 0
    for sgn in (+1, -1):
        ts = np.arange(0, s[-1] - seg_len, seg_len)
        for t in ts:
            # 護牆頭尾兩段換成尾端單元（鋼管往下彎進護牆頂）。
            # 右側（sgn<0）順著擺：單元 −x 在起點、+x 在終點；左側反著擺：+x 在起點、−x 在終點。
            m = me
            if t == ts[0]:
                m = ends["BP_Module_Start" if sgn < 0 else "BP_Module_EndX"]
            elif t == ts[-1]:
                m = ends["BP_Module_EndX" if sgn < 0 else "BP_Module_Start"]
            p0, l0 = frame_at(mid, left, s, t)
            p1, l1 = frame_at(mid, left, s, t + seg_len)
            a, b = p0 + l0 * sgn * e, p1 + l1 * sgn * e
            d = b - a
            ang = math.atan2(d[1], d[0])
            if sgn > 0:                                 # 左側：單元 +y 要朝路（-left），所以反過來從終點往回擺
                a, ang = b, ang + math.pi
            j = rng.uniform(-PARAPET_JITTER, PARAPET_JITTER)
            ob = bpy.data.objects.new(f"BP_Module.{n:04d}", m)
            ob.location = (a[0] - math.sin(ang) * j, a[1] + math.cos(ang) * j, 0.0)
            ob.rotation_euler = (0, 0, ang)
            col.objects.link(ob)
            n += 1
    print(f"橋外側護牆 {n} 段")


def parapet_ends():
    """game/assets 的護牆尾端單元（鋼管尾端往下彎進護牆頂，lab/pipe_rail_end）。"""
    path = os.path.join(ASSETS, "roadside", "bridge_parapet", "bridge_parapet_end.blend")
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.objects = ["BP_Module_EndX", "BP_Module_Start"]
    out = {}
    for ob in dst.objects:
        out[ob.name] = ob.data
        bpy.data.objects.remove(ob)
    return out


# ===================== 防眩板 =====================
GLARE_STEP = 4.0        # 防眩板間距（每段護欄一支，沿用粗模間距）
GLARE_T0 = 2.0          # 第一支在第一段護欄中間


def place_glare_posts(bme, mid, left, s, z=None):
    """game/assets 的精細防眩板（lab/glare_post m7），放在中央護欄頂、中線上；元件 y 軸沿路。"""
    path = os.path.join(ASSETS, "roadside", "glare_post", "glare_post.blend")
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.objects = ["Glare_Post"]
    ob = dst.objects[0]
    bpy.context.collection.objects.link(ob)
    bpy.context.view_layer.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    me.name = "Glare_Post"
    bpy.data.objects.remove(ob)
    co = np.array([v.co for v in bme.vertices])
    top = float(co[:, 2].max())                       # 護欄頂
    yc = float((co[:, 1].min() + co[:, 1].max()) / 2)  # 護欄橫向中心（護欄本地 y = 中線左側）
    col = bpy.data.collections.new("Glare_Posts")
    bpy.context.scene.collection.children.link(col)
    n = 0
    for t in np.arange(GLARE_T0, s[-1] - 1, GLARE_STEP):
        p, l = frame_at(mid, left, s, t)
        p = p + l * yc
        o = bpy.data.objects.new(f"Glare_Post.{n:04d}", me)
        o.location = (p[0], p[1], top + (0.0 if z is None else float(np.interp(t, s, z))))
        o.rotation_euler = (0, 0, math.atan2(l[1], l[0]) + math.pi)   # 元件 +y → 沿路方向
        col.objects.link(o)
        n += 1
    print(f"防眩板 {n} 支（護欄頂 z {top:.3f}）")


def pano_local():
    import sys
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    from osm_extract_yuanshan import to_tm2
    d = json.load(open(OSM, encoding="utf-8"))
    x, y = to_tm2(*PANO)
    return np.array([x - d["origin_tm2"][0], y - d["origin_tm2"][1]])


def sv_cam(name, pos, heading, pitch_t, fov=75.0):
    """跟 Google 街景同樣參數的相機：heading = 方位角（北=0 順時針），pitch_t = 網址的 t（90 = 水平）。"""
    cd = bpy.data.cameras.new(name)
    cd.sensor_fit = "HORIZONTAL"
    cd.lens = 18.0 / math.tan(math.radians(fov / 2))
    cd.clip_end = 3000
    ob = bpy.data.objects.new(name, cd)
    ob.location = (pos[0], pos[1], SV_CAM_H)
    ob.rotation_euler = (math.radians(pitch_t), 0, math.radians(-heading))
    bpy.context.collection.objects.link(ob)
    return ob


def write_road_json(mid, left, s, side_a, pano, k, z=None, wall_l=None, wall_r=None):
    """網頁開車用的道路資料 web/yuanshan/road.json（座標已換成 three.js：x, 高, −y）。
    中線每 2 m 一點＋左法線；橫向尺寸跟路面、護欄、護牆同一組參數。z = 每點路面高（高架段）。
    wall_l / wall_r = 每點左／右側護牆內面偏移（車道數沿線會變；沒給就全線用 wall_off）。"""
    idx = list(range(0, len(s), 2)) + ([len(s) - 1] if (len(s) - 1) % 2 else [])
    zz = np.zeros(len(s)) if z is None else z
    to3 = lambda i: [round(float(mid[i][0]), 3), round(float(zz[i]), 3), round(float(-mid[i][1]), 3)]
    d = {
        "note": "build_world.py 產生：中線（沿 A 方向，含路面高）、左法線；side_a 那一側的車道往 s 增加的方向開（台灣靠右）",
        "mid": [to3(i) for i in idx],
        "left": [[round(float(left[i][0]), 5), 0.0, round(float(-left[i][1]), 5)] for i in idx],
        "s": [round(float(s[i]), 3) for i in idx],
        "side_a": int(side_a),
        "lanes": LANES, "lane_w": LANE_W, "inner_sh": INNER_SH, "outer_sh": OUTER_SH,
        "barrier_half": 0.305,                                   # 中央護欄半寬（底）
        "wall_off": INNER_SH + LANES * LANE_W + OUTER_SH,        # 中線 → 護牆內面
        "start": {"s": round(float(s[k]), 3), "lat": round(float(np.dot(pano - mid[k], left[k])), 3)},
    }
    if wall_l is not None:
        d["wall_l"] = [round(float(wall_l[i]), 2) for i in idx]
        d["wall_r"] = [round(float(wall_r[i]), 2) for i in idx]
    out = os.path.join(ROOT, "web", "yuanshan", "road.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    print("road.json", out, len(idx), "點")


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.use_denoising = True
    sc.view_settings.view_transform = "AgX"
    world_overcast()

    ways = load_ways()
    mid, tan, left, s, side_a = median_line(ways)
    edge = INNER_SH + LANES * LANE_W + OUTER_SH + PARAPET_W   # 路面鋪到護牆外緣
    asphalt = make_asphalt()
    ribbon("Road_Surface", mid, left, s, -edge, edge, 0.0, asphalt)

    white = make_paint("Paint_White", (0.62, 0.62, 0.60))
    yellow = make_paint("Paint_Yellow", (0.58, 0.40, 0.06))
    z = 0.004
    for sgn in (+1, -1):
        dashed(f"Line_Yellow_{'L' if sgn > 0 else 'R'}", mid, left, s, sgn * INNER_SH, z, yellow)
        for k in range(1, LANES):
            dashed(f"Line_Lane{k}_{'L' if sgn > 0 else 'R'}", mid, left, s,
                   sgn * (INNER_SH + k * LANE_W), z, white, DASH, GAP)
        dashed(f"Line_Edge_{'L' if sgn > 0 else 'R'}", mid, left, s,
               sgn * (INNER_SH + LANES * LANE_W), z, white)

    bme = barrier_mesh()
    place_barriers(bme, mid, tan, s)
    steel = make_steel()
    bridge_edges(mid, left, s)
    place_glare_posts(bme, mid, left, s)

    # ---- 粗模（汐五高架、路燈、防眩支柱、路面字、背景、車流）：blockouts.py ----
    import sys
    sys.path.insert(0, HERE)
    import blockouts
    pano = pano_local()
    k = int(np.argmin(np.linalg.norm(mid - pano, axis=1)))
    ctx = dict(ways=ways, pano=pano, pano_k=k, pano_lat=float(np.dot(pano - mid[k], left[k])),
               mid=mid, left=left, s=s, tan=tan, side_a=side_a, resample=resample, smooth=smooth,
               sweep=sweep_segments, frame_at=frame_at, steel=steel, white=white,
               edge_off=INNER_SH + LANES * LANE_W + OUTER_SH + PARAPET_W / 2,
               inner=INNER_SH, lane_w=LANE_W, skip_glare=True,
               asphalt=asphalt, yellow=yellow,
               xiwu_v2=True, swan_lamps=True, details=True,
               edge_lamps=False)    # 街景：主線外側沒有路燈（看到的都是高架上的）
    if BLOCKOUTS:
        blockouts.build_all(ctx)
    if EXTEND:                               # 西 ~0.6 km＋東到汐止（extension.py）：主線、高架段、汐五；road.json 串全線含高度
        import extension
        F, L, S, Z, k0, WL, WR = extension.build(globals(), mid, tan, left, bme, asphalt, white, yellow, steel)
        write_road_json(F, L, S, side_a, pano, k + k0, Z, WL, WR)
    else:
        write_road_json(mid, left, s, side_a, pano, k)
    red = bpy.data.materials.new("OSM_Red")
    red.use_nodes = True
    rp = red.node_tree.nodes["Principled BSDF"]
    rp.inputs["Base Color"].default_value = (1, 0, 0, 1)
    rp.inputs["Emission Color"].default_value = (1, 0, 0, 1)
    rp.inputs["Emission Strength"].default_value = 2.0
    list(osm_overlay(ways, red))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "yuanshan_world.blend"))
    if "norender" in sys.argv:              # 只建世界檔（趕著匯出網頁時）
        return

    # ---- 算圖：跟街景同位置、同方向、同視角 ----
    lat = float(np.dot(pano - mid[k], left[k]))
    lane = (abs(lat) - INNER_SH) / LANE_W + 1
    print(f"街景點離中線 {lat:+.2f} m → 第 {lane:.2f} 車道（從中線數）")
    for name, h, pt in (("w_sv03_driver_east_h110", 110, 88), ("w_sv02_driver_west_h290", 290, 88),
                        ("w_sv01_outer_edge_h200", 200, 80), ("sv01_oblique_west_h320", 320, 90)):
        render(sv_cam("Cam_" + name, pano, h, pt), f"{VER}_{name}.png", (800, 484))
    p, tdir = mid[k], tan[k]
    air = p + left[k] * side_a * 45 - tdir * 60
    av = look_at_cam("Cam_Aerial", (air[0], air[1], 35.0), (*(p + tdir * 40), 0.0), 30)
    render(av, f"{VER}_aerial.png", (1600, 900))

main()
