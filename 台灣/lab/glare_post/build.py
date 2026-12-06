"""中央護欄上的綠色防眩板（lab）。

參考：refs/sv_g0_wide…、sv_g1_face…、sv_g2_oblique…（圓山大橋街景 2025-02）＋使用者街景照片。
尺寸：官方標準圖沒查到 → 使用者說「總高大約等於中央護欄高度」= 0.81 m，
其他尺寸用照片按比例換算（使用者正面照：總高 400 px = 0.81 m → 1 px ≈ 2.0 mm）。

座標（單件）：原點 = 底板底面中心（放在護欄頂上），
  y = 沿路方向（板面朝 ±y，擋對向車燈），x = 橫越道路，z = 往上。

用法：blender -b --factory-startup -P build.py -- [shape]
  shape：只建形狀（灰色素模），算 4 張到 renders/s1_*.png
"""
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
VER = "s3"     # s1：初版；s2：下段立柱跟板子同寬（照片量）；s3：底板寬 = 護欄頂寬、修正中間黑點

# ---------------- 參數（公尺）----------------
TOTAL_H = 0.81          # 底板底 → 板頂（≈ 中央護欄高）
PLATE = (0.20, 0.34, 0.012)      # 底板：橫寬 x（使用者 2026-12-06：跟上面板子一樣寬 = PANEL_W）、沿路長 y、厚
PLATE_R = 0.015                   # 底板圓角
BOLT_D, BOLT_H = 0.022, 0.012     # 四顆螺栓（六角頭，簡化成六角柱）
BOLT_XY = (0.060, 0.135)          # 螺栓離中心（底板加寬後往外移）
POST_W, POST_T = 0.19, 0.008      # 下段立柱：橫寬（照片跟板子差不多寬）、板厚（主板，面朝 y）
POST_WEB = 0.040                  # 立柱中間的肋（沿 y 方向的深度）
POST_H = 0.31                     # 下段立柱高（板子從這裡開始；三角板頂幾乎碰到板子底）
GUSSET_L, GUSSET_H = 0.15, 0.30   # 三角加勁板：每邊沿路長、高（兩片，前後各一）
GUSSET_T = 0.030                  # 厚度：使用者放大照片，斜邊露出的厚約 15 px × 2 mm（塑膠一體成型，不是薄鐵片）
GUSSET_R_TIP = 0.004              # 頂尖只磨一點點（使用者：圓角不是這裡）
GUSSET_R_TOE = 0.004              # 外側底角只磨一點點
GUSSET_FILLET_R = 0.022           # （m5 用，m6 起不用）
GUSSET_W_TOP, GUSSET_W_BOT = 0.012, 0.080  # m6：楔形加勁板頂寬／底寬，斜邊整條圓背（使用者圈起的弧度）
PANEL_W = 0.20                    # 上段板子：橫寬
PANEL_R = 0.025                  # 板子圓角
PANEL_WEB_T = 0.004               # 板面厚
RIM_W, RIM_D = 0.014, 0.024       # 外框寬、外框深（板面兩側凸出的總厚）
BAR_Z = (0.57, 0.62)              # 中間橫條（距底），使用者照片 y≈490 px
RIB_W = 0.010                     # 中間直條寬
# ---- m7（2026-12-06 大更新，逐區放大照片列清單後補的）----
PLATE_END_R = 0.050               # 底板四角圓角（m7 第一版用整個半圓 0.10，使用者說太大）
PLATE_EDGE_R = 0.005             # 底板上緣倒圓（照片邊緣是圓的）；底板厚改 12 mm（sv_g1 側看比 8 mm 厚）
GUSSET_CONCAVE = 1.25             # 加勁板斜邊微內凹（sv_g1 正側看兩邊往下攤開）：伸出長 = L·(1−z/H)^1.25
RIB_X = 0.030                     # 板面兩條直肋離中心（分成三欄）
PANEL_BOLT_X = 0.050              # 板面螺栓離中心
PANEL_BOLT_DZ = (0.020, 0.022)    # 板面螺栓：橫條上緣往上、板子內框下緣往上
POST_BOLT_X = 0.065              # 立柱面螺栓離中心
POST_BOLT_Z = (0.14, 0.23)        # 立柱面螺栓高度（sv_g2 兩排）
PANEL_YAW = 20.0                 # 立柱＋板子相對道路轉的角度（度）：街景 sv_g1 板面露出 32 px ≈ sin 20°×0.2 m；底板、三角板仍順著護欄


def clear():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)


def rounded_rect(w, h, r, n=6):
    """xz 平面圓角矩形輪廓（中心在原點），逆時針。"""
    pts = []
    for cx, cz, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            pts.append((cx + r * math.cos(a), cz + r * math.sin(a)))
    return pts


def rounded_poly(pts, radii, n=8):
    """多邊形每個角各自倒圓角（半徑 0 = 尖角）。pts 逆時針或順時針都可。"""
    P = [np.array(p, float) for p in pts]
    out = []
    m = len(P)
    for i in range(m):
        p, a, b = P[i], P[i - 1], P[(i + 1) % m]
        r = radii[i]
        if r <= 0:
            out.append(tuple(p))
            continue
        da, db = (a - p) / np.linalg.norm(a - p), (b - p) / np.linalg.norm(b - p)
        ang = math.acos(np.clip(np.dot(da, db), -1, 1))
        t = r / math.tan(ang / 2)                     # 切點離角的距離
        pa, pb = p + da * t, p + db * t
        c = p + (da + db) / np.linalg.norm(da + db) * (r / math.sin(ang / 2))
        a0 = math.atan2(*(pa - c)[::-1])
        a1 = math.atan2(*(pb - c)[::-1])
        d = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
        for k in range(n + 1):
            aa = a0 + d * k / n
            out.append((c[0] + r * math.cos(aa), c[1] + r * math.sin(aa)))
    return out


PARTS = []      # 每個零件各自一個網格（各自算法線，重疊處才不會翻面變黑），最後合併


def extrude_profile(_bm, pts2d, depth, axis, offset=(0, 0, 0)):
    """把 2D 輪廓沿 axis 擠出 depth（置中）成一個獨立零件。pts2d 在另外兩軸。"""
    bm = bmesh.new()
    def to3(u, v, d):
        if axis == "y":
            c = (u, d, v)
        elif axis == "x":
            c = (d, u, v)
        else:
            c = (u, v, d)
        return Vector(c) + Vector(offset)
    a = [bm.verts.new(to3(u, v, -depth / 2)) for u, v in pts2d]
    b = [bm.verts.new(to3(u, v, depth / 2)) for u, v in pts2d]
    bm.faces.new(a[::-1])
    bm.faces.new(b)
    n = len(a)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((a[i], a[j], b[j], b[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("part")
    bm.to_mesh(me)
    bm.free()
    PARTS.append(me)


def gusset_wedge(y0, sy, z0, nz=24, nr=10):
    """三角加勁板＝一片斜邊是圓弧的楔形（使用者圈起來的地方）：
    每個高度的水平斷面＝從立柱面伸出的長條，外端是半圓（斜邊整條是圓背，沒有尖角）；
    寬度上窄下寬（GUSSET_W_TOP→GUSSET_W_BOT），像裙擺一樣攤到底板。"""
    bm = bmesh.new()
    rings = []
    for k in range(nz + 1):
        f = k / nz                                   # 0＝底，1＝頂
        z = z0 + f * (GUSSET_H - GUSSET_W_TOP / 2)
        w = GUSSET_W_BOT + (GUSSET_W_TOP - GUSSET_W_BOT) * f
        r = w / 2
        reach = max(GUSSET_L * (1 - (z - z0) / GUSSET_H) ** GUSSET_CONCAVE, r + 0.001)   # 斜邊到立柱面的距離（含圓頭）
        # 斷面＝半橢圓（寬 w、伸出 reach）：整片沒有平面，像半個圓錐貼在立柱上（照片斜看的樣子）
        pts = [(-r, 0.0)]
        for i in range(1, nr):
            a = math.pi * i / nr
            pts.append((-r * math.cos(a), reach * math.sin(a)))
        pts.append((r, 0.0))
        rings.append([bm.verts.new((x, y0 + sy * yy, z)) for x, yy in pts])
    n = len(rings[0])
    for k in range(nz):
        a, b = rings[k], rings[k + 1]
        for i in range(n):
            j = (i + 1) % n
            f = bm.faces.new((a[i], a[j], b[j], b[i]))
            f.smooth = i < n - 1             # 整個橢圓背平滑；貼柱面、上下蓋保持平的
    bm.faces.new(rings[0])
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("part")
    bm.to_mesh(me)
    bm.free()
    PARTS.append(me)


def ring_extrude(outer, inner, depth, axis, offset=(0, 0, 0)):
    """兩條點數相同的輪廓（外、內）之間的環，沿 axis 擠出：圓角外框用（角落跟照片一樣是圓的）。"""
    bm = bmesh.new()
    def to3(u, v, d):
        c = {"y": (u, d, v), "x": (d, u, v), "z": (u, v, d)}[axis]
        return Vector(c) + Vector(offset)
    oa = [bm.verts.new(to3(u, v, -depth / 2)) for u, v in outer]
    ob = [bm.verts.new(to3(u, v, depth / 2)) for u, v in outer]
    ia = [bm.verts.new(to3(u, v, -depth / 2)) for u, v in inner]
    ib = [bm.verts.new(to3(u, v, depth / 2)) for u, v in inner]
    n = len(outer)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((oa[i], oa[j], ob[j], ob[i]))      # 外側
        bm.faces.new((ia[j], ia[i], ib[i], ib[j]))      # 內側
        bm.faces.new((ob[i], ob[j], ib[j], ib[i]))      # 正面
        bm.faces.new((oa[j], oa[i], ia[i], ia[j]))      # 背面
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("part")
    bm.to_mesh(me)
    bm.free()
    PARTS.append(me)


def rounded_slab(w, l, r, h, edge_r, z0=0.0, m=5):
    """xy 平面圓角板（r = w/2 就是兩端半圓的長圓形），上緣倒圓 edge_r（底座照片：邊緣是圓的）。"""
    bm = bmesh.new()
    rings = []
    levels = [(0.0, 0.0)] + [(h - edge_r + edge_r * math.sin(math.radians(90 * k / m)), edge_r * (1 - math.cos(math.radians(90 * k / m)))) for k in range(m + 1)]
    for z, ins in levels:
        pts = rounded_rect(w - 2 * ins, l - 2 * ins, max(r - ins, 0.002), n=16)
        rings.append([bm.verts.new((u, v, z0 + z)) for u, v in pts])
    n = len(rings[0])
    for k in range(len(rings) - 1):
        a, b = rings[k], rings[k + 1]
        for i in range(n):
            j = (i + 1) % n
            f = bm.faces.new((a[i], a[j], b[j], b[i]))
            f.smooth = True
    bm.faces.new(rings[0][::-1])
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("part")
    bm.to_mesh(me)
    bm.free()
    PARTS.append(me)


def bolt_y(x, z, yface, sy, d=0.013, h=0.004, seg=12):
    """板面上的圓頭螺栓（軸沿 y），yface = 所在板面的 y，sy = 朝哪邊凸出。"""
    circ = [(x + d / 2 * math.cos(2 * math.pi * i / seg), z + d / 2 * math.sin(2 * math.pi * i / seg)) for i in range(seg)]
    extrude_profile(None, circ, h, "y", (0, yface + sy * h / 2, 0))
    small = [(x + d / 3 * math.cos(2 * math.pi * i / seg), z + d / 3 * math.sin(2 * math.pi * i / seg)) for i in range(seg)]
    extrude_profile(None, small, h * 0.5, "y", (0, yface + sy * h * 1.25, 0))   # 圓頭往上收一圈


def box(bm, cx, cy, cz, sx, sy, sz):
    pts = [(-sx / 2, -sz / 2), (sx / 2, -sz / 2), (sx / 2, sz / 2), (-sx / 2, sz / 2)]
    # （box 用 y 軸擠出：pts 是 x、z）
    extrude_profile(bm, pts, sy, "y", (cx, cy, cz))


def build():
    bm = bmesh.new()
    pt = PLATE[2]
    # 底板：兩端半圓的長圓形，上緣倒圓（照片 sv_g1 側看兩端是圓頭、user 照片斜看兩端收圓）
    rounded_slab(PLATE[0], PLATE[1], PLATE_END_R, pt, PLATE_EDGE_R)   # 使用者：弧度沒有整個半圓那麼大
    # 螺栓
    for sx in (-1, 1):
        for sy in (-1, 1):
            hexa = [(BOLT_D / 2 * math.cos(math.radians(60 * i + 30)), BOLT_D / 2 * math.sin(math.radians(60 * i + 30))) for i in range(6)]
            extrude_profile(bm, hexa, BOLT_H, "z", (sx * BOLT_XY[0], sy * BOLT_XY[1], pt + BOLT_H / 2))
    # 下段立柱：主板（面朝 y）＋ 中間肋（沿 y）
    z0 = pt
    yawed = []                                   # 要轉 PANEL_YAW 的零件（立柱、板子）
    k = len(PARTS)
    box(bm, 0, 0, z0 + POST_H / 2, POST_W, POST_T, POST_H)
    box(bm, 0, 0, z0 + POST_H / 2, POST_T, POST_WEB, POST_H)
    for sy in (-1, 1):                           # 立柱面上的螺栓（sv_g2：兩排，各兩顆）
        for bz in POST_BOLT_Z:
            for sx in (-1, 1):
                bolt_y(sx * POST_BOLT_X, z0 + bz, sy * POST_T / 2, sy)
    yawed += PARTS[k:]
    # 三角加勁板：在 yz 平面，立柱前後各一片
    for sy in (-1, 1):
        y0 = sy * POST_T / 2
        y1 = sy * (POST_T / 2 + GUSSET_L)
        gusset_wedge(y0, sy, z0)
    # 上段板子：板面（圓角矩形，面朝 y）＋外框＋中間橫條＋中間直條
    ph = TOTAL_H - pt - POST_H
    pz = z0 + POST_H + ph / 2
    k = len(PARTS)
    outer = rounded_rect(PANEL_W, ph, PANEL_R)
    extrude_profile(bm, outer, PANEL_WEB_T, "y", (0, 0, pz))
    inner_w, inner_h = PANEL_W - 2 * RIM_W, ph - 2 * RIM_W
    # 外框：圓角環（外圓角 PANEL_R、內圓角 PANEL_R − RIM_W），四個角跟照片一樣是圓的，不是斜切
    ring_extrude(rounded_rect(PANEL_W, ph, PANEL_R, n=10),
                 rounded_rect(inner_w, inner_h, max(PANEL_R - RIM_W, 0.004), n=10),
                 RIM_D, "y", (0, 0, pz))
    bz = z0 + (sum(BAR_Z) / 2)
    box(bm, 0, 0, bz, inner_w, RIM_D * 0.8, BAR_Z[1] - BAR_Z[0])
    # 兩條直肋（照片 sv_g2、user 照片：板面分成三欄，肋在 1/3、2/3），分上下兩段不跟橫條重疊
    top_in, bot_in = pz + inner_h / 2, pz - inner_h / 2
    b0, b1 = z0 + BAR_Z[0], z0 + BAR_Z[1]
    for sx in (-1, 1):
        box(bm, sx * RIB_X, 0, (top_in + b1) / 2, RIB_W, RIM_D * 0.65, top_in - b1)
        box(bm, sx * RIB_X, 0, (b0 + bot_in) / 2, RIB_W, RIM_D * 0.65, b0 - bot_in)
    # 板面螺栓：橫條上方一對、板子下緣一對（照片四個黑點）
    for sy in (-1, 1):
        for bzz in (z0 + BAR_Z[1] + PANEL_BOLT_DZ[0], bot_in + PANEL_BOLT_DZ[1]):
            for sx in (-1, 1):
                bolt_y(sx * PANEL_BOLT_X, bzz, sy * PANEL_WEB_T / 2, sy)
    yawed += PARTS[k:]
    rot = Matrix.Rotation(math.radians(PANEL_YAW), 4, "Z")
    for pm in yawed:
        pm.transform(rot)
    bm.free()
    out = bmesh.new()
    for pm in PARTS:
        out.from_mesh(pm)          # 合併（已各自算好法線）
        bpy.data.meshes.remove(pm)
    me = bpy.data.meshes.new("Glare_Post")
    out.to_mesh(me)
    out.free()
    ob = bpy.data.objects.new("Glare_Post", me)
    bpy.context.scene.collection.objects.link(ob)
    bev = ob.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.0015
    bev.segments = 2
    bev.limit_method = "ANGLE"
    return ob                      # 平滑旗標沿用各零件（只有加勁板圓背是平滑的）


# ---------------- 材質（一層一層）----------------
# 街景 sv_g1 量：板面 sRGB (70,102,72)，同張照片護欄 (88,82,72) → 板子比護欄亮約 1.3 倍、偏綠
GREEN = (0.18, 0.39, 0.19)        # 第 1 層底色（線性反照率）
GREEN_ROUGH = 0.55                # 塑膠半霧面
GRIME_LOW = 0.55                  # 第 2 層：底部（底板、三角板下緣）變暗倍數
DUST = (0.30, 0.28, 0.24)         # 第 2 層：水平面積灰的顏色
DUST_AMT = 0.55


def green_mat(layer):
    m = bpy.data.materials.new(f"Glare_Green_m{layer}")
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes.new, nt.links.new
    b = nt.nodes["Principled BSDF"]
    b.inputs["Roughness"].default_value = GREEN_ROUGH
    if layer < 2:
        b.inputs["Base Color"].default_value = GREEN + (1,)
        return m
    tc, geo = N("ShaderNodeTexCoord"), N("ShaderNodeNewGeometry")

    def noise(scale, detail=4.0, rough=0.6, stretch=(1, 1, 1)):
        mp = N("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = stretch
        L(tc.outputs["Object"], mp.inputs["Vector"])
        n = N("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = rough
        L(mp.outputs["Vector"], n.inputs["Vector"])
        return n.outputs["Fac"]

    def mapr(v, a, b_, c=0.0, d=1.0):
        r = N("ShaderNodeMapRange")
        r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = a, b_
        r.inputs["To Min"].default_value, r.inputs["To Max"].default_value = c, d
        L(v, r.inputs["Value"])
        return r.outputs["Result"]

    def mix(fac, a, b_, blend="MIX"):
        x = N("ShaderNodeMix")
        x.data_type = "RGBA"
        x.blend_type = blend
        for sock, v in ((x.inputs[0], fac), (x.inputs[6], a), (x.inputs[7], b_)):
            if isinstance(v, tuple):
                sock.default_value = v + (1,) if len(v) == 3 else v
            elif isinstance(v, (int, float)):
                sock.default_value = v
            else:
                L(v, sock)
        return x.outputs[2]

    sep = N("ShaderNodeSeparateXYZ")
    L(tc.outputs["Object"], sep.inputs[0])
    sn = N("ShaderNodeSeparateXYZ")
    L(geo.outputs["Normal"], sn.inputs[0])
    # 底色帶一點褪色斑駁（塑膠曬久不均勻）
    blot = mapr(noise(6.0), 0.3, 0.7, 0.85, 1.1)
    col = N("ShaderNodeMix")
    col.data_type = "RGBA"
    col.blend_type = "MULTIPLY"
    col.inputs[0].default_value = 1.0
    col.inputs[6].default_value = GREEN + (1,)
    cr = N("ShaderNodeCombineColor")
    L(blot, cr.inputs[0]); L(blot, cr.inputs[1]); L(blot, cr.inputs[2])
    L(cr.outputs[0], col.inputs[7])
    col = col.outputs[2]
    # 底部變暗：輪胎濺起的泥水、雨水從護欄頂往上噴（離底 0~15 cm）
    low = mapr(sep.outputs[2], 0.02, 0.16, 1.0, 0.0)
    lown = N("ShaderNodeMath"); lown.operation = "MULTIPLY"
    L(low, lown.inputs[0]); L(mapr(noise(14.0, 3.0), 0.35, 0.65, 0.6, 1.0), lown.inputs[1])
    dark = mix(lown.outputs[0], (1, 1, 1), (GRIME_LOW,) * 3)
    col = mix(1.0, col, dark, "MULTIPLY")
    # 水平面積灰（底板頂、外框頂、三角板斜邊）
    up = mapr(sn.outputs[2], 0.35, 0.9)
    dust = N("ShaderNodeMath"); dust.operation = "MULTIPLY"
    L(up, dust.inputs[0]); L(mapr(noise(20.0, 3.0), 0.3, 0.7, DUST_AMT * 0.5, DUST_AMT), dust.inputs[1])
    col = mix(dust.outputs[0], col, DUST)
    L(col, b.inputs["Base Color"])
    rr = N("ShaderNodeMath"); rr.operation = "ADD"
    rr.inputs[1].default_value = GREEN_ROUGH
    L(mapr(dust.outputs[0], 0.0, 1.0, 0.0, 0.35), rr.inputs[0])
    L(rr.outputs[0], b.inputs["Roughness"])
    return m


def clay(ob):
    m = bpy.data.materials.new("Clay")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (0.55, 0.55, 0.55, 1)
    b.inputs["Roughness"].default_value = 0.6
    ob.data.materials.append(m)


def setup_scene():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"           # GPU 正在烘網頁貼圖，這裡用 CPU
    sc.cycles.samples = 48
    sc.cycles.use_denoising = True
    sc.view_settings.view_transform = "AgX"
    w = bpy.data.worlds.new("W")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs["Color"].default_value = (0.8, 0.82, 0.85, 1)
    w.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
    sun.data.energy = 3.0
    sun.rotation_euler = (math.radians(50), math.radians(10), math.radians(140))
    sc.collection.objects.link(sun)
    # 地面（淺灰），給陰影看比例
    me = bpy.data.meshes.new("Ground")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=2.0)
    bm.to_mesh(me)
    bm.free()
    g = bpy.data.objects.new("Ground", me)
    sc.collection.objects.link(g)
    gm = bpy.data.materials.new("G")
    gm.use_nodes = True
    gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.35, 0.35, 0.35, 1)
    me.materials.append(gm)


def camera(name, loc, target, lens=50, ortho=None):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    if ortho:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho
    ob = bpy.data.objects.new(name, cd)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = loc
    d = Vector(target) - Vector(loc)
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    return ob


def render(cam, path, res=(900, 900)):
    sc = bpy.context.scene
    sc.camera = cam
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print("rendered", path)


def sheet(paths, out):
    ims = [bpy.data.images.load(p) for p in paths]
    w, h = ims[0].size
    arr = [np.array(i.pixels[:], np.float32).reshape(h, w, 4) for i in ims]
    top = np.concatenate([arr[2], arr[3]], 1)       # 圖片由下往上：下排放後兩張
    bot = np.concatenate([arr[0], arr[1]], 1)
    full = np.concatenate([top, bot], 0)
    o = bpy.data.images.new("sheet", w * 2, h * 2)
    o.pixels = full.ravel()
    o.filepath_raw = out
    o.file_format = "PNG"
    o.save()
    print("sheet", out)


def compare(ob, layer):
    """第 5 步：放在正式區中央護欄頂上，用跟街景 sv_g1 一樣的鏡頭（橫越道路看、離 6 m、垂直視角 15°、俯 10°）。"""
    root = os.path.dirname(os.path.dirname(HERE))
    path = os.path.join(root, "game", "assets", "roadside", "nj_barrier", "nj_barrier.blend")
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.objects = [n for n in src.objects if n.startswith("NJ_Segment_v2.00")][:3]
    segs = [o for o in dst.objects if o]
    for o in segs:
        bpy.context.scene.collection.objects.link(o)
    bpy.context.view_layer.update()
    pts = np.array([o.matrix_world @ Vector(c) for o in segs for c in o.bound_box])
    lo, hi = pts.min(0), pts.max(0)
    print("barrier bbox", lo.round(3), hi.round(3))
    along_x = (hi[0] - lo[0]) > (hi[1] - lo[1])
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    ob.location = (cx, cy, hi[2])
    ob.rotation_euler = (0, 0, math.pi / 2 if along_x else 0)    # 板面朝沿路方向
    sc = bpy.context.scene
    for o in list(sc.objects):                 # 換成陰天：不要太陽
        if o.type == "LIGHT":
            bpy.data.objects.remove(o)
    w = sc.world.node_tree.nodes["Background"]
    w.inputs["Color"].default_value = (0.75, 0.78, 0.82, 1)
    w.inputs["Strength"].default_value = 1.0
    g = bpy.data.objects["Ground"]
    g.scale = (20, 20, 1)
    g.location = (cx, cy, lo[2])
    g.data.materials[0].node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.09, 0.095, 0.1, 1)
    side = Vector((0, -1, 0)) if along_x else Vector((-1, 0, 0))
    target = Vector((cx, cy, hi[2] + 0.35))
    eye = target + side * 6.03
    eye.z = lo[2] + 2.5                        # 街景車相機高約 2.5 m
    cam = camera("Cam_sv_g1", tuple(eye), tuple(target), 50)
    cam.data.sensor_fit = "VERTICAL"
    cam.data.sensor_height = 24
    cam.data.lens = 12 / math.tan(math.radians(15 / 2))
    rd = os.path.join(HERE, "renders")
    out = os.path.join(rd, f"m{layer}_cmp_sv_g1.png")
    render(cam, out, (800, 600))
    ref = os.path.join(HERE, "refs", "sv_g1_face_h25_t80_f15.jpg")
    a = bpy.data.images.load(ref)
    b = bpy.data.images.load(out)
    A = np.array(a.pixels[:], np.float32).reshape(a.size[1], a.size[0], 4)
    B = np.array(b.pixels[:], np.float32).reshape(b.size[1], b.size[0], 4)
    full = np.concatenate([B, A], 0)            # 由下往上：上 = 街景、下 = 算圖
    o = bpy.data.images.new("cmp", 800, 1200)
    o.pixels = full.ravel()
    o.filepath_raw = os.path.join(rd, f"m{layer}_cmp_sheet.png")
    o.file_format = "PNG"
    o.save()
    print("cmp", o.filepath_raw)


def main():
    global VER
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ["shape"]
    mode = args[0] if args else "shape"
    clear()
    ob = build()
    if mode == "asset":                   # 搬到正式區（使用者 2026-12-06 通過 m7）：只存元件本體
        bpy.ops.wm.read_factory_settings(use_empty=True)
        PARTS.clear()
        ob = build()
        ob.data.materials.append(green_mat(7))
        ob["source"] = "lab/glare_post/build.py m7"
        out = os.path.join(os.path.dirname(os.path.dirname(HERE)), "game", "assets", "roadside", "glare_post")
        os.makedirs(out, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "glare_post.blend"))
        print("ASSET", out)
        return
    if mode.startswith("m"):             # m1 = 第 1 層底色、m2 = 加第 2 層髒污
        VER = mode
        ob.data.materials.append(green_mat(int(mode[1:])))
    else:
        clay(ob)
    setup_scene()
    rd = os.path.join(HERE, "renders")
    os.makedirs(rd, exist_ok=True)
    if "cmp" in args:
        compare(ob, int(mode[1:]))
        return
    c = (0, 0, TOTAL_H * 0.5)
    shots = [
        ("oblique", camera("Cam_oblique", (1.5, -1.9, 1.05), c, 50)),
        ("front", camera("Cam_front", (0, -2.6, 0.45), (0, 0, 0.42), 50)),              # 沿路看：正對板面
        ("detail", camera("Cam_detail", (0.45, -0.55, 0.32), (0, 0, 0.08), 50)),          # 底板、螺栓、三角板
        ("section", camera("Cam_section", (3, 0, TOTAL_H / 2), (0, 0, TOTAL_H / 2), ortho=1.0)),   # 橫越道路方向的側面（正交）
    ]
    paths = []
    for name, cam in shots:
        p = os.path.join(rd, f"{VER}_{name}.png")
        render(cam, p)
        paths.append(p)
    sheet(paths, os.path.join(rd, f"{VER}_sheet.png"))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "glare_post.blend"))
    print("DONE")


main()
