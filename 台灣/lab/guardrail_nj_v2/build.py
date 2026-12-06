"""紐澤西混凝土護欄 v2 — 重做版，只建護欄本體（沒有道路、沒有場景）。

參考：refs/ 裡的使用者照片與 Google 街景截圖 sv01-sv05。
步驟 1（目前）：只有形狀，灰色素模。材質之後再上。

規格：國道中央分隔標準段高 81 cm（高公局），紐澤西斷面：
  底寬 61 cm、頂寬 15 cm、下段 55 度斜坡到 33 cm 高、上段 84 度到頂。
  柏油加鋪後底部立邊只露出約 5 cm（街景 sv03 / sv05）。
每段 4 m，段與段留縫，方便沿道路一段段接下去。

執行：powershell -File tools\\blender_run.ps1 lab\\guardrail_nj_v2\\build.py
輸出：nj_barrier_v2.blend、nj_segment_v2.glb、renders/*.png
"""
import math
import os

import bmesh
import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
RENDERS = os.path.join(HERE, "renders")
os.makedirs(RENDERS, exist_ok=True)

# ===================== 參數（公尺） =====================
HEIGHT = 0.81          # 總高（路面起算）
BASE_HALF = 0.305      # 底寬一半
CURB_H = 0.05          # 底部垂直立邊露出高度（加鋪後）
BREAK_H = 0.33         # 斜坡轉折高度
TOP_HALF = 0.076       # 頂寬一半
BREAK_INSET = 0.178    # 轉折點往內縮的水平距離（55 度坡）
SEG_LEN = 4.00         # 每段長度（縫到縫）
JOINT_GAP = 0.015      # 段與段的縫
EDGE_BEVEL = 0.010     # 邊角圓角
N_SEGMENTS = 5         # 測試排幾段
UPPER = "vertical"     # 使用者選定 A：上段垂直（另有 lean / straight 可切換）

# ===================== 材質（一層一層加，見 SOP） =====================
# 0 = 灰色素模；1 = 真實混凝土底色；之後每確認一層 +1
import sys
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MAT_LAYER = int(ARGS[0]) if ARGS else 1
TEX_DIR = os.path.join(HERE, "textures")
CONCRETE_TEX = ("concrete_wall_006_noholes", 2.00, "png")   # 使用者選 B（Poly Haven CC0，2 m），已用 tools/remove_holes.py 去掉 4 個模板螺栓孔
# 底色反照率（線性）：舊版從使用者照片量測校正得到的值，帶一點暖灰
# m1b：用 measure.py 量街景 sv03 上段正面 sRGB (77,70,57)，算圖對齊它（柏油 (101,99,94) 近中性，
# 表示相機白平衡沒偏，護欄本身就是帶黃褐的髒灰）
CONCRETE_ALBEDO = (0.194, 0.177, 0.130)
CONCRETE_SAT = 1.0     # 貼圖飽和度；量過街景後不需要去飽和
VERSION = f"m{MAT_LAYER}c" if MAT_LAYER else "s3"   # s = 形狀、m = 材質層；b = 底色 B + 陰天；c = 去螺栓孔、加對比、修補塊銳利
LIGHT = "overcast"     # 戶外陰天（街景拍攝時是陰天）；"studio" = 舊的棚拍燈
# 挑底色模式：build.py 1 cand <貼圖id> <實際尺寸m> → 只算一張類似街景 sv03 的圖
EXPOSURE = 1.5         # 挑底色圖的曝光（讓護欄正面亮度接近街景）
CAND = len(ARGS) > 3 and ARGS[1] == "cand"
if CAND:
    CONCRETE_TEX = (ARGS[2], float(ARGS[3]), ARGS[4] if len(ARGS) > 4 else "jpg")
    VERSION = f"m{MAT_LAYER}cand_{ARGS[2]}"


def profile():
    """斷面 (y, z)，從路面沿一側往上、越過頂面、沿另一側下來。
    UPPER 決定上段：
      "lean"     原本：轉折後往內斜 84 度到頂（頂寬 15 cm）
      "vertical" 上段筆直垂直（頂寬 = 轉折處寬度 25 cm）
      "straight" 不轉折：從底部一條直線斜到頂"""
    b, c, bh, bi, t, h = BASE_HALF, CURB_H, BREAK_H, BREAK_INSET, TOP_HALF, HEIGHT
    if UPPER == "vertical":
        k = b - bi
        side = [(b, c), (k, bh), (k, h)]
    elif UPPER == "straight":
        side = [(b, c), (t, h)]
    else:
        side = [(b, c), (b - bi, bh), (t, h)]
    other = [(-y, z) for y, z in reversed(side)]
    return [(-b, 0.0), (b, 0.0)] + side + other


def build_segment_mesh():
    length = SEG_LEN - JOINT_GAP
    prof = profile()
    n = len(prof)
    bm = bmesh.new()
    r0 = [bm.verts.new((0.0, y, z)) for y, z in prof]
    r1 = [bm.verts.new((length, y, z)) for y, z in prof]
    # 斷面周長，給 UV 用（u = 沿道路公尺，v = 沿斷面公尺，斜面不會拉長）
    s = [0.0]
    for i in range(n):
        (y0, z0), (y1, z1) = prof[i], prof[(i + 1) % n]
        s.append(s[-1] + math.hypot(y1 - y0, z1 - z0))
    uv = bm.loops.layers.uv.new("UVMap")
    for i in range(n):
        j = (i + 1) % n
        f = bm.faces.new((r0[i], r0[j], r1[j], r1[i]))
        for loop, co in zip(f.loops, ((0, s[i]), (0, s[i + 1]), (length, s[i + 1]), (length, s[i]))):
            loop[uv].uv = co
    for ring in (list(reversed(r0)), r1):
        f = bm.faces.new(ring)
        for loop in f.loops:
            loop[uv].uv = (loop.vert.co.y, loop.vert.co.z)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("NJ_Segment_v2")
    bm.to_mesh(me)
    bm.free()
    return me   # 原點：段起點、路面、中心線


def add_segment(me, name, x):
    ob = bpy.data.objects.new(name, me)
    ob.location = (x, 0, 0)
    bpy.context.collection.objects.link(ob)
    bev = ob.modifiers.new("Bevel", "BEVEL")
    bev.width = EDGE_BEVEL
    bev.segments = 3
    bev.limit_method = "ANGLE"
    bev.angle_limit = math.radians(20)
    bev.harden_normals = True
    wn = ob.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
    wn.keep_sharp = True
    return ob


def clay():
    m = bpy.data.materials.new("Clay")
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (0.35, 0.35, 0.35, 1)
    p.inputs["Roughness"].default_value = 0.8
    return m


def concrete_layer1():
    """第 1 層：真實掃描混凝土（底色、粗糙度、法線），顏色調到量測的反照率。
    每段護欄的貼圖位置隨機錯開，避免看起來一模一樣。"""
    import numpy as np
    m = bpy.data.materials.new("NJ_Concrete")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    off = nt.nodes.new("ShaderNodeVectorMath")
    off.operation = "MULTIPLY"
    nt.links.new(oi.outputs["Random"], off.inputs[0])
    off.inputs[1].default_value = (9.73, 5.31, 0)
    uv = nt.nodes.new("ShaderNodeVectorMath")
    uv.operation = "ADD"
    nt.links.new(tc.outputs["UV"], uv.inputs[0])
    nt.links.new(off.outputs["Vector"], uv.inputs[1])
    mp = nt.nodes.new("ShaderNodeMapping")
    s = 1.0 / CONCRETE_TEX[1]
    mp.inputs["Scale"].default_value = (s, s, 1)
    nt.links.new(uv.outputs["Vector"], mp.inputs["Vector"])

    def img(kind, non_color=False):
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = bpy.data.images.load(os.path.join(TEX_DIR, f"{CONCRETE_TEX[0]}_{kind}_2k.{CONCRETE_TEX[2] if len(CONCRETE_TEX) > 2 else 'jpg'}"),
                                       check_existing=True)
        if non_color:
            n.image.colorspace_settings.name = "Non-Color"
        n.interpolation = "Cubic"
        nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
        return n

    diff, rough, nor = img("diff"), img("rough", True), img("nor_gl", True)
    # 把掃描圖的中位數顏色調成目標反照率
    a = np.array(diff.image.pixels[:]).reshape(-1, 4)[::97, :3]
    lum = (a @ np.array([0.2126, 0.7152, 0.0722]))[:, None]
    a = lum + CONCRETE_SAT * (a - lum)            # 跟 Hue/Saturation 節點同樣的去飽和
    med = np.median(a, 0)
    gain = nt.nodes.new("ShaderNodeMix")
    gain.data_type = "RGBA"
    gain.blend_type = "MULTIPLY"
    gain.inputs[0].default_value = 1.0
    hsv = nt.nodes.new("ShaderNodeHueSaturation")
    hsv.inputs["Saturation"].default_value = CONCRETE_SAT
    nt.links.new(diff.outputs["Color"], hsv.inputs["Color"])
    nt.links.new(hsv.outputs["Color"], gain.inputs[6])
    gain.inputs[7].default_value = tuple(float(CONCRETE_ALBEDO[i] / med[i]) for i in range(3)) + (1.0,)
    nt.links.new(gain.outputs[2], bsdf.inputs["Base Color"])

    rr = nt.nodes.new("ShaderNodeMapRange")       # 戶外混凝土：霧面
    rr.inputs["To Min"].default_value = 0.75
    rr.inputs["To Max"].default_value = 0.98
    nt.links.new(rough.outputs["Color"], rr.inputs["Value"])
    nt.links.new(rr.outputs["Result"], bsdf.inputs["Roughness"])
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.uv_map = "UVMap"
    nt.links.new(nor.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    if MAT_LAYER >= 2:
        weather_layers(nt, gain.outputs[2], rr.outputs["Result"], nm.outputs["Normal"], bsdf)
    return m


# ===================== 第 2-4 層參數 =====================
# 第 2 層：大範圍髒污、雨痕（街景：上段有從頂往下的深色雨痕，下段斜坡整片較黑）
STREAK_DARK = 0.45      # 雨痕最深變暗比例
BLOTCH_AMP = 0.32       # 大塊明暗斑幅度
LOWER_DARK = 0.32       # 下段（車輛濺起的路塵）變暗比例
LOWER_TOP = 0.42        # 下段髒污往上淡出到的高度（m）
# 第 3 層：麻點、骨材顆粒
PIT_SCALE = 140         # 每公尺幾格（約 7 mm 一個）
PIT_DARK = 0.45
AGG_SCALE = 260         # 下段露出骨材的顆粒密度
AGG_AMP = 0.28
# 第 4 層：接縫積塵、修補塊、頂面髒污
JOINT_DIRT = 0.40
JOINT_W = 0.06          # 接縫兩側變黑寬度（m）
PATCH_ALBEDO = (0.092, 0.080, 0.058)  # 接縫旁補過的水泥（街景量到 (119,107,87)，偏暖、比底色亮）（底色實際反照率約 0.07，因為中位數是用 sRGB 值算的）
TOP_DIRT = 0.18


def weather_layers(nt, col, rough, normal, bsdf):
    """第 2-4 層：全部用程序節點疊在底色上，座標用物件座標（x 沿路、z = 離路面高度）。"""
    N, L = nt.nodes.new, nt.links.new

    def math(op, a, b=None, clamp=False):
        n = N("ShaderNodeMath")
        n.operation = op
        n.use_clamp = clamp
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                L(v, n.inputs[i])
        return n.outputs[0]

    def mapr(v, a, b, lo=0.0, hi=1.0):
        n = N("ShaderNodeMapRange")
        n.interpolation_type = "SMOOTHSTEP"
        L(v, n.inputs["Value"])
        n.inputs["From Min"].default_value, n.inputs["From Max"].default_value = a, b
        n.inputs["To Min"].default_value, n.inputs["To Max"].default_value = lo, hi
        return n.outputs["Result"]

    def vmul(v, s):
        n = N("ShaderNodeVectorMath")
        n.operation = "MULTIPLY"
        L(v, n.inputs[0])
        n.inputs[1].default_value = s
        return n.outputs[0]

    def noise(v, scale, detail=4.0, rough_=0.6):
        n = N("ShaderNodeTexNoise")
        L(v, n.inputs["Vector"])
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = rough_
        return n.outputs["Fac"]

    def scale_col(c, f):
        n = N("ShaderNodeVectorMath")
        n.operation = "SCALE"
        L(c, n.inputs[0])
        L(f, n.inputs["Scale"])
        return n.outputs[0]

    tc = N("ShaderNodeTexCoord")
    oi = N("ShaderNodeObjectInfo")
    sep = N("ShaderNodeSeparateXYZ")
    L(tc.outputs["Object"], sep.inputs[0])
    x, z = sep.outputs["X"], sep.outputs["Z"]
    off = N("ShaderNodeVectorMath")
    off.operation = "MULTIPLY"
    L(oi.outputs["Random"], off.inputs[0])
    off.inputs[1].default_value = (37.1, 11.3, 0.0)
    pos = N("ShaderNodeVectorMath")          # 每段錯開的物件座標
    pos.operation = "ADD"
    L(tc.outputs["Object"], pos.inputs[0])
    L(off.outputs[0], pos.inputs[1])
    pos = pos.outputs[0]

    # ---------- 第 2 層 ----------
    streak = mapr(noise(vmul(pos, (7.0, 7.0, 0.35)), 1.0, 5.0, 0.55), 0.42, 0.62)
    from_top = mapr(z, 0.15, HEIGHT, 0.25, 1.0)              # 雨水從頂往下，越上面越明顯
    f_streak = math("SUBTRACT", 1.0, math("MULTIPLY", math("MULTIPLY", streak, from_top), STREAK_DARK))
    blot = mapr(noise(pos, 1.3, 6.0, 0.55), 0.38, 0.62, 1.0 - BLOTCH_AMP, 1.0 + BLOTCH_AMP)
    lower = math("MULTIPLY", mapr(z, 0.04, LOWER_TOP, 1.0, 0.0),
                 mapr(noise(pos, 3.0, 4.0, 0.6), 0.3, 0.7, 0.55, 1.0))
    f_lower = math("SUBTRACT", 1.0, math("MULTIPLY", lower, LOWER_DARK))
    f = math("MULTIPLY", math("MULTIPLY", f_streak, blot), f_lower)
    col = scale_col(col, f)
    bump_h = None

    # ---------- 第 3 層 ----------
    if MAT_LAYER >= 3:
        uv = N("ShaderNodeVectorMath")
        uv.operation = "ADD"
        L(tc.outputs["UV"], uv.inputs[0])
        L(off.outputs[0], uv.inputs[1])
        vo = N("ShaderNodeTexVoronoi")
        vo.voronoi_dimensions = "2D"
        L(uv.outputs[0], vo.inputs["Vector"])
        vo.inputs["Scale"].default_value = PIT_SCALE
        pit = math("MULTIPLY", mapr(vo.outputs["Distance"], 0.05, 0.17, 1.0, 0.0),
                   mapr(vo.outputs["Color"], 0.45, 0.55))       # 只有約一半的格子有洞
        col = scale_col(col, math("SUBTRACT", 1.0, math("MULTIPLY", pit, PIT_DARK)))
        va = N("ShaderNodeTexVoronoi")
        va.voronoi_dimensions = "2D"
        L(uv.outputs[0], va.inputs["Vector"])
        va.inputs["Scale"].default_value = AGG_SCALE
        sepc = N("ShaderNodeSeparateColor")
        L(va.outputs["Color"], sepc.inputs["Color"])
        r = sepc.outputs[0]
        speck = math("SUBTRACT", mapr(r, 0.78, 0.86), mapr(r, 0.14, 0.22, 1.0, 0.0))   # 亮骨材 / 暗孔
        low3 = mapr(z, 0.30, 0.40, 1.0, 0.25)                    # 下段斜坡粗、上段較細
        col = scale_col(col, math("ADD", 1.0, math("MULTIPLY", math("MULTIPLY", speck, low3), AGG_AMP)))
        bump_h = math("SUBTRACT", math("MULTIPLY", math("MULTIPLY", speck, low3), 0.5), pit)
        L(math("ADD", rough, math("MULTIPLY", pit, 0.15), clamp=True), bsdf.inputs["Roughness"])

    # ---------- 第 4 層 ----------
    if MAT_LAYER >= 4:
        seg = SEG_LEN - JOINT_GAP
        d = math("MINIMUM", x, math("SUBTRACT", seg, x))
        jd = math("MULTIPLY", mapr(d, 0.0, JOINT_W, 1.0, 0.0), mapr(noise(pos, 6.0), 0.3, 0.7, 0.5, 1.0))
        jd = math("MULTIPLY", jd, mapr(z, 0.1, HEIGHT, 1.0, 0.45))     # 下面積比較多
        col = scale_col(col, math("SUBTRACT", 1.0, math("MULTIPLY", jd, JOINT_DIRT)))
        # 修補塊：接縫旁 30 cm 內、不規則形狀，只有部分段有
        near = mapr(d, 0.08, 0.25, 1.0, 0.0)
        shape = mapr(noise(pos, 2.2, 8.0, 0.65), 0.597, 0.603)   # 邊緣銳利、不規則
        has = mapr(oi.outputs["Random"], 0.35, 0.40)
        patch = math("MULTIPLY", math("MULTIPLY", near, shape), has)
        pmix = N("ShaderNodeMix")
        pmix.data_type = "RGBA"
        L(patch, pmix.inputs[0])
        L(col, pmix.inputs[6])
        pc = N("ShaderNodeMix")                                  # 修補水泥也有點斑駁
        pc.data_type = "RGBA"
        L(mapr(noise(pos, 9.0), 0.3, 0.7), pc.inputs[0])
        pc.inputs[6].default_value = tuple(v * 0.85 for v in PATCH_ALBEDO) + (1,)
        pc.inputs[7].default_value = tuple(v * 1.1 for v in PATCH_ALBEDO) + (1,)
        L(pc.outputs[2], pmix.inputs[7])
        col = pmix.outputs[2]
        top = math("MULTIPLY", mapr(z, HEIGHT - 0.02, HEIGHT - 0.005), mapr(noise(pos, 4.0), 0.35, 0.65, 0.5, 1.0))
        col = scale_col(col, math("SUBTRACT", 1.0, math("MULTIPLY", top, TOP_DIRT)))

    L(col, bsdf.inputs["Base Color"])
    if bump_h is not None:
        bp = N("ShaderNodeBump")
        bp.inputs["Distance"].default_value = 0.0015
        bp.inputs["Strength"].default_value = 1.0
        L(bump_h, bp.inputs["Height"])
        L(normal, bp.inputs["Normal"])
        L(bp.outputs["Normal"], bsdf.inputs["Normal"])


def camera(name, loc, rot_deg, lens=35, ortho=None):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    if ortho:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho
    ob = bpy.data.objects.new(name, cd)
    ob.location = loc
    ob.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    bpy.context.collection.objects.link(ob)
    return ob


def render(cam, fname, res):
    sc = bpy.context.scene
    sc.camera = cam
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.filepath = os.path.join(RENDERS, fname)
    bpy.ops.render.render(write_still=True)
    print("rendered", sc.render.filepath)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 48
    sc.cycles.use_denoising = True
    sc.view_settings.view_transform = "AgX"

    w = bpy.data.worlds.new("Studio")
    sc.world = w
    try:
        w.use_nodes = True
    except Exception:
        pass
    bg = w.node_tree.nodes.get("Background") or w.node_tree.nodes.new("ShaderNodeBackground")
    out = w.node_tree.nodes.get("World Output") or w.node_tree.nodes.new("ShaderNodeOutputWorld")
    w.node_tree.links.new(bg.outputs["Background"], out.inputs["Surface"])
    if LIGHT == "overcast":
        # 陰天：天頂最亮、地平線較暗，地面（柏油）反射很暗；沒有太陽直射
        wn = w.node_tree.nodes
        tc = wn.new("ShaderNodeTexCoord")
        sep = wn.new("ShaderNodeSeparateXYZ")
        w.node_tree.links.new(tc.outputs["Generated"], sep.inputs[0])
        ma = wn.new("ShaderNodeMath")      # 方向 z（-1..1）→ 0..1
        ma.operation = "MULTIPLY_ADD"
        ma.inputs[1].default_value = 0.5
        ma.inputs[2].default_value = 0.5
        w.node_tree.links.new(sep.outputs["Z"], ma.inputs[0])
        ramp = wn.new("ShaderNodeValToRGB")
        w.node_tree.links.new(ma.outputs["Value"], ramp.inputs["Fac"])
        cr = ramp.color_ramp
        cr.elements[0].position, cr.elements[0].color = 0.0, (0.05, 0.05, 0.05, 1)   # 柏油地面
        cr.elements[1].position, cr.elements[1].color = 1.0, (1.0, 1.0, 1.02, 1)     # 天頂
        e = cr.elements.new(0.499); e.color = (0.05, 0.05, 0.05, 1)
        e = cr.elements.new(0.501); e.color = (0.55, 0.56, 0.58, 1)                # 地平線
        w.node_tree.links.new(ramp.outputs["Color"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 1.0
        sc.view_settings.exposure = EXPOSURE
    else:
        bg.inputs["Color"].default_value = (0.8, 0.8, 0.8, 1)
        bg.inputs["Strength"].default_value = 1.0
        sun_d = bpy.data.lights.new("Key", "SUN")
        sun_d.energy = 2.5
        sun_d.angle = math.radians(10)
        sun = bpy.data.objects.new("Key", sun_d)
        sun.rotation_euler = (math.radians(50), 0, math.radians(-35))
        bpy.context.collection.objects.link(sun)

    me = build_segment_mesh()
    me.materials.append(concrete_layer1() if MAT_LAYER >= 1 else clay())
    x0 = -SEG_LEN * N_SEGMENTS / 2
    for i in range(N_SEGMENTS):
        add_segment(me, f"NJ_Segment_v2.{i:03d}", x0 + i * SEG_LEN + JOINT_GAP / 2)

    jx = x0 + 2 * SEG_LEN   # 中間那條縫
    views = [
        # 類似街景 sv05：斜看接縫
        (camera("Cam_Oblique", (jx + 2.6, -3.2, 1.6), (72, 0, 38), 30), "oblique", (1400, 800)),
        # 類似街景 sv03：正面看一整段
        (camera("Cam_Front", (jx, -5.0, 1.2), (82, 0, 0), 24), "front", (1600, 600)),
        # 接縫特寫
        (camera("Cam_Joint", (jx + 0.6, -1.1, 0.75), (85, 0, 30), 35), "joint", (1000, 800)),
        # 斷面正視（正交）
        (camera("Cam_Profile", (x0 - 2, 0, 0.42), (90, 0, -90), ortho=1.1), "profile", (800, 800)),
    ]
    if CAND:
        # 類似街景 sv03：車頂相機約 2.2 m 高、隔一個路肩看過去、往下看
        cam = camera("Cam_SV03", (jx - 1.4, -3.4, 2.2), (50, 0, 0), 26)
        render(cam, f"{VERSION}_sv03.png", (800, 485))
        return
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "nj_barrier_v2.blend"))
    if len(ARGS) > 1 and ARGS[1] == "quick":
        views = [v for v in views if v[1] in ("oblique", "profile")]
    for cam, name, res in views:
        render(cam, f"{VERSION}_{name}.png", res)

    first = bpy.data.objects["NJ_Segment_v2.000"]
    for ob in bpy.context.view_layer.objects:
        ob.select_set(ob == first)
    bpy.context.view_layer.objects.active = first
    keep = first.location.copy()
    first.location = (0, 0, 0)
    bpy.ops.export_scene.gltf(filepath=os.path.join(HERE, "nj_segment_v2.glb"),
                              use_selection=True, export_apply=True)
    first.location = keep
    print("exported glb")


main()
