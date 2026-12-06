"""台灣國道常見車輛（lab）：一般轎車、小貨車（3.5 噸箱型車）、大卡車（三軸貨箱車）。

外型是「台灣路上常見的通用車款」，不照抄任何品牌車型、不放商標與真實車牌號碼。
參考：refs/（圓山大橋街景裡的轎車、休旅車；使用者空拍圖裡的車流）。
規格（業界常見值，見 SPEC.md）：
  轎車   長 4.63 寬 1.78 高 1.45，軸距 2.70，輪胎 205/55R16（直徑 0.632）
  小貨車 長 6.20 寬 2.00 高 3.00（箱頂），軸距 3.40，輪胎 7.00R16（直徑 0.78），後輪雙胎
  大卡車 長 10.8 寬 2.50 高 3.80（箱頂），前軸→後雙軸中心 5.80、雙軸間距 1.30，輪胎 11R22.5（直徑 1.05）

座標：原點 = 車子正下方地面中心；x = 車頭方向，y = 左，z = 上。
用法：blender -b --factory-startup -P build.py -- shape sedan|light_truck|heavy_truck|all
"""
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
VER = "s1"

# ---------------- 規格（公尺）----------------
SEDAN = dict(L=4.63, W=1.78, H=1.45, wb=2.70, f_oh=0.93, tire_d=0.632, tire_w=0.205, rim_d=0.406, track=1.54)
LIGHT = dict(L=6.20, W=2.00, H=3.00, wb=3.40, f_oh=1.10, tire_d=0.78, tire_w=0.20, rim_d=0.406, track=1.62,
             cab_l=1.70, cab_w=1.90, cab_h=2.28, frame_z=0.62, box_floor=1.00, box_w=2.02, rear_oh=1.70)
HEAVY = dict(L=10.80, W=2.50, H=3.80, wb=5.80, f_oh=1.45, tire_d=1.05, tire_w=0.28, rim_d=0.572, track=2.04,
             cab_l=2.25, cab_w=2.45, cab_h=3.15, frame_z=1.00, box_floor=1.32, box_w=2.50, rear_oh=2.30, tandem=1.30)

PARTS = []      # (名字, mesh, 材質名)


# ---------------- 小工具 ----------------
def add_part(name, bm, mat, smooth=False):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    PARTS.append((name, me, mat))
    return me


def box(name, cx, cy, cz, sx, sy, sz, mat, bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((cx + v.co.x * sx, cy + v.co.y * sy, cz + v.co.z * sz))
    if bevel > 0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=min(bevel, min(sx, sy, sz) * 0.45), segments=3, affect="EDGES", profile=0.5)
    return add_part(name, bm, mat, smooth=bevel > 0)


def cyl(name, c, r, length, axis, mat, seg=24):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r, radius2=r, depth=length)
    rot = {"x": (0, math.pi / 2, 0), "y": (math.pi / 2, 0, 0), "z": (0, 0, 0)}[axis]
    from mathutils import Euler
    m = Euler(rot).to_matrix()
    for v in bm.verts:
        v.co = m @ v.co + Vector(c)
    return add_part(name, bm, mat, smooth=True)


def extrude_side(name, prof_xz, width, mat, bevel=0.0, y0=0.0):
    """側面輪廓（x, z）沿 y 擠出寬 width（置中於 y0），可倒角。"""
    bm = bmesh.new()
    a = [bm.verts.new((x, y0 - width / 2, z)) for x, z in prof_xz]
    b = [bm.verts.new((x, y0 + width / 2, z)) for x, z in prof_xz]
    bm.faces.new(a[::-1])
    bm.faces.new(b)
    n = len(a)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((a[i], a[j], b[j], b[i]))
    if bevel > 0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=4, affect="EDGES", profile=0.5)
    return add_part(name, bm, mat, smooth=bevel > 0)


def lathe(name, prof_ry, c, mat, seg=40, side=1):
    """(半徑, y) 輪廓繞 y 軸轉一圈（輪胎、輪圈）；c = 中心；side = −1 時 y 反向（右側車輪外面朝 −y）。"""
    bm = bmesh.new()
    rings = []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        rings.append([bm.verts.new((c[0] + r * math.cos(a), c[1] + side * y, c[2] + r * math.sin(a))) for r, y in prof_ry])
    n = len(prof_ry)
    for i in range(seg):
        j = (i + 1) % seg
        for k in range(n - 1):
            bm.faces.new((rings[i][k], rings[j][k], rings[j][k + 1], rings[i][k + 1]))
    return add_part(name, bm, mat, smooth=True)


def wheel(name, x, y, side, P, dual=False, truck=False):
    """輪胎＋輪圈。side = +1 左側（外面朝 +y）、−1 右側。dual：後輪雙胎（兩顆並排）。"""
    R, W, Rr = P["tire_d"] / 2, P["tire_w"], P["rim_d"] / 2
    z = R
    offs = [0.0] if not dual else [-W * 0.55, W * 0.55]
    for k, o in enumerate(offs):
        cy = y + side * o
        e = min(0.035, W * 0.18)
        tire = [(Rr, -W / 2 + 0.01), (R - e, -W / 2), (R, -W / 2 + e), (R, W / 2 - e), (R - e, W / 2), (Rr, W / 2 - 0.01)]
        lathe(f"{name}_tire{k}", tire, (x, cy, z), "Tire", side=side)
        if truck:   # 鋼圈：碗狀圓盤（外側那顆才看得到）
            rim = [(Rr, W / 2 - 0.02), (Rr * 0.82, W / 2 - 0.04), (Rr * 0.45, W / 2 - 0.07), (0.11, W / 2 - 0.05), (0.0, W / 2 - 0.05)]
        else:       # 鋁圈：外緣、凹進去的面、中心蓋
            rim = [(Rr, W / 2 - 0.01), (Rr * 0.93, W / 2 - 0.035), (Rr * 0.35, W / 2 - 0.06), (0.06, W / 2 - 0.045), (0.0, W / 2 - 0.045)]
        if not dual or k == 1:
            lathe(f"{name}_rim{k}", rim, (x, cy, z), "Rim", side=side)
        if not truck and (not dual):
            for s in range(5):   # 五根輪輻
                rr = (Rr * 0.30 + Rr * 0.92) / 2
                ob = box(f"{name}_spoke{s}", x, cy + side * (W / 2 - 0.04), z + rr, 0.05, 0.025, Rr * 0.62, "Rim", bevel=0.01)
                rotate_mesh(ob, (x, cy, z), 2 * math.pi * s / 5, "y")    # 正上方那根轉到五個位置


def rotate_mesh(me, center, ang, axis):
    from mathutils import Matrix
    M = Matrix.Translation(center) @ Matrix.Rotation(ang, 4, axis.upper()) @ Matrix.Translation(-Vector(center))
    me.transform(M)


# ---------------- 轎車：斷面放樣 ----------------
SEG_N = dict(bottom=3, rocker=4, side=5, belt=2, glass=5, roof_arc=3, roof=4)


def sedan_half_loop(w, zb, zbelt, ztop, wr):
    """半邊斷面（y ≥ 0），從底部中心逆時針到車頂中心。每段固定點數，好分材質。回傳點、各段起始索引。"""
    rb, rr = 0.11, 0.09
    gh = max(ztop - zbelt, 0.0)
    wr_eff = (w - 0.04) + (wr - (w - 0.04)) * min(1.0, gh / 0.28)
    pts, idx = [], {}

    def line(p, q, n, key):
        idx[key] = len(pts)
        for i in range(n):
            t = i / n
            pts.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))

    def arc(c, r, a0, a1, n, key):
        idx[key] = len(pts)
        for i in range(n):
            a = a0 + (a1 - a0) * i / n
            pts.append((c[0] + r * math.cos(a), c[1] + r * math.sin(a)))

    line((0, zb), (w - rb, zb), SEG_N["bottom"], "bottom")
    arc((w - rb, zb + rb), rb, -math.pi / 2, 0, SEG_N["rocker"], "rocker")
    zs = zbelt - 0.07
    # 側面微微外鼓（車門中段最寬）
    idx["side"] = len(pts)
    for i in range(SEG_N["side"]):
        t = i / SEG_N["side"]
        z = (zb + rb) + (zs - zb - rb) * t
        pts.append((w + 0.012 * math.sin(math.pi * t), z))
    line((w, zs), (w - 0.025, zbelt), SEG_N["belt"], "belt")
    line((w - 0.025, zbelt), (wr_eff, ztop - rr), SEG_N["glass"], "glass")
    # 車頂邊圓角
    idx["roof_arc"] = len(pts)
    p0 = np.array((wr_eff, ztop - rr))
    for i in range(SEG_N["roof_arc"]):
        t = i / SEG_N["roof_arc"]
        a = t * math.pi / 2
        pts.append((wr_eff - rr * (1 - math.cos(a)) * 0.9, ztop - rr + rr * math.sin(a)))
    line((wr_eff - rr * 0.9, ztop), (0, ztop), SEG_N["roof"], "roof")
    pts.append((0, ztop))
    return pts, idx


def sedan_profile(P):
    """沿車長的各項高度、寬度（x 從車尾 −L/2 到車頭 +L/2）。"""
    L = P["L"]
    # 現代轎車：車頭高而圓、擋風玻璃斜、車頂弧、短行李廂、車尾高
    xs = np.array([0.00, 0.05, 0.20, 0.50, 1.35, 1.95, 2.25, 3.15, 3.55, 3.95, 4.40, 4.56, 4.63])   # 從車頭量
    ztop = np.array([0.62, 0.74, 0.82, 0.87, 0.97, 1.33, 1.44, 1.45, 1.34, 1.09, 1.07, 1.02, 0.70])
    zbelt = np.array([0.62, 0.72, 0.80, 0.85, 0.95, 0.97, 0.98, 1.00, 1.02, 1.04, 1.05, 1.00, 0.68])
    zb = np.array([0.34, 0.27, 0.22, 0.19, 0.16, 0.16, 0.16, 0.16, 0.16, 0.17, 0.22, 0.30, 0.40])
    w = np.array([0.62, 0.76, 0.84, 0.875, 0.89, 0.89, 0.89, 0.89, 0.89, 0.885, 0.87, 0.82, 0.70])
    wr = np.full_like(w, 0.64)
    # 取樣：兩端密一點
    u = np.linspace(0, 1, 70)
    xq = L * (0.5 - 0.5 * np.cos(np.pi * u))
    f = lambda arr: np.interp(xq, xs, arr)
    return [(L / 2 - x, f(w)[i], f(zb)[i], f(zbelt)[i], max(f(ztop)[i], f(zbelt)[i] + 0.03), f(wr)[i]) for i, x in enumerate(xq)]


def build_sedan():
    P = SEDAN
    st = sedan_profile(P)
    bm = bmesh.new()
    loops, idx = [], None
    for x, w, zb, zbelt, ztop, wr in st:
        half, idx = sedan_half_loop(w, zb, zbelt, ztop, wr)
        full = half + [(-y, z) for y, z in half[-2:0:-1]]
        loops.append([bm.verts.new((x, y, z)) for y, z in full])
    n = len(loops[0])
    nh = len(half)
    mats = {}
    x_of = [s[0] for s in st]
    L = P["L"]
    for k in range(len(loops) - 1):
        xm = (x_of[k] + x_of[k + 1]) / 2
        xf = L / 2 - xm                                    # 離車頭
        for i in range(n):
            j = (i + 1) % n
            f = bm.faces.new((loops[k][i], loops[k][j], loops[k + 1][j], loops[k + 1][i]))
            ii = i if i < nh else n - i                   # 映射回半邊索引
            m = 0
            in_glass = idx["glass"] <= ii < idx["roof_arc"]
            in_roof = ii >= idx["roof_arc"]
            if in_glass and (1.50 < xf < 3.92) and not (2.62 < xf < 2.78) and not (1.50 < xf < 1.62) and not (3.55 < xf < 3.92 and False):
                m = 1                                      # 側窗（B 柱在 2.62–2.78）
            if in_glass and 3.45 < xf < 3.92:
                m = 0                                      # C 柱
            if in_roof and 1.52 < xf < 2.12:
                m = 1                                      # 前擋
            if in_roof and 3.32 < xf < 3.92:
                m = 1                                      # 後擋
            f.material_index = m
    # 車頭、車尾封口
    for lp in (loops[0], loops[-1]):
        bm.faces.new(lp)                               # 一整面封口（扇形三角形會讓布林破洞）
    me = add_part("Sedan_Body", bm, "Body", smooth=True)
    me.materials.append(mat("Body"))
    me.materials.append(mat("Glass"))
    PARTS[-1] = ("Sedan_Body", me, None)
    # 輪子
    xa, xr = L / 2 - P["f_oh"], L / 2 - P["f_oh"] - P["wb"]
    arches = []
    for x in (xa, xr):
        for side in (1, -1):
            wheel(f"Sedan_W{'F' if x == xa else 'R'}{'L' if side > 0 else 'R'}", x, side * (P["track"] / 2), side, P)
            arches.append((x, side))
    # 燈、水箱罩、車牌、後照鏡、門把
    for s in (1, -1):
        box(f"Sedan_Head{s}", L / 2 - 0.08, s * 0.56, 0.66, 0.20, 0.36, 0.09, "Lamp", bevel=0.03)     # 嵌在車頭圓角裡
        box(f"Sedan_Tail{s}", -L / 2 + 0.10, s * 0.62, 0.92, 0.16, 0.30, 0.09, "LampRed", bevel=0.02)
        box(f"Sedan_Mirror{s}", L / 2 - 1.50, s * 0.96, 1.02, 0.20, 0.12, 0.11, "Body", bevel=0.03)
        for xh in (L / 2 - 2.30, L / 2 - 3.25):
            box(f"Sedan_Handle{s}{xh:.1f}", xh, s * 0.895, 0.92, 0.16, 0.02, 0.03, "Body", bevel=0.008)
    box("Sedan_Grille", L / 2 - 0.03, 0, 0.50, 0.08, 0.80, 0.16, "Dark", bevel=0.02)
    box("Sedan_PlateF", L / 2 + 0.005, 0, 0.47, 0.02, 0.32, 0.15, "Plate")
    box("Sedan_PlateR", -L / 2 - 0.005, 0, 0.58, 0.02, 0.32, 0.15, "Plate")
    return arches, P


# ---------------- 貨車（平頭車＋貨箱）----------------
def build_cabover(P, tag):
    L, W = P["L"], P["W"]
    xf = L / 2                                  # 車頭
    xb = xf - P["cab_l"]                        # 駕駛室後緣
    cw, ch, fz = P["cab_w"], P["cab_h"], P["frame_z"]
    big = tag == "Heavy"
    # 駕駛室側面輪廓（前面往後微斜、擋風玻璃再斜一點、車頂前緣圓）
    z_bot = fz - 0.05
    prof = [(xb, z_bot), (xf - 0.02, z_bot), (xf, z_bot + 0.25), (xf, ch * 0.50), (xf - 0.04, ch * 0.56),
            (xf - 0.16, ch * 0.95), (xf - 0.30, ch), (xb, ch)]
    extrude_side(f"{tag}_Cab", prof, cw, "Body", bevel=0.09 if big else 0.08)
    # 擋風玻璃（貼在斜面上，略浮出）
    gz0, gz1 = ch * 0.585, ch * 0.92
    gx0 = xf - 0.04 - (0.12 * (gz0 - ch * 0.56) / (ch * 0.39))
    gx1 = xf - 0.04 - (0.12 * (gz1 - ch * 0.56) / (ch * 0.39))
    bm = bmesh.new()
    vs = [bm.verts.new((gx0 + 0.012, -cw / 2 + 0.10, gz0)), bm.verts.new((gx0 + 0.012, cw / 2 - 0.10, gz0)),
          bm.verts.new((gx1 + 0.012, cw / 2 - 0.14, gz1)), bm.verts.new((gx1 + 0.012, -cw / 2 + 0.14, gz1))]
    bm.faces.new(vs)
    add_part(f"{tag}_Windshield", bm, "Glass")
    # 側窗（門上半）
    for s in (1, -1):
        box(f"{tag}_SideWin{s}", xf - P["cab_l"] * 0.45, s * (cw / 2 + 0.004), ch * 0.76, P["cab_l"] * 0.55, 0.01, ch * 0.30, "Glass")
        # 門縫、門把、踏板
        box(f"{tag}_Handle{s}", xb + 0.25, s * (cw / 2 + 0.01), ch * 0.56, 0.18, 0.02, 0.04, "Dark")
        xs_ = xf - P["f_oh"] + P["tire_d"] / 2 + 0.17               # 踏板在前輪前面、保險桿後面
        box(f"{tag}_Step{s}", xs_, s * (cw / 2 - 0.10), fz - 0.20, 0.26, 0.24, 0.04, "Dark")
        # 後照鏡：支架＋鏡子（平頭車鏡子在車頭兩角外面）
        box(f"{tag}_MirArm{s}", xf - 0.20, s * (cw / 2 + 0.12), ch * 0.72, 0.04, 0.24, 0.04, "Dark")
        box(f"{tag}_Mirror{s}", xf - 0.20, s * (cw / 2 + 0.25), ch * 0.68, 0.06, 0.20, 0.36 if big else 0.30, "Dark", bevel=0.02)
        # 大燈、方向燈
        box(f"{tag}_Head{s}", xf + 0.005, s * (cw / 2 - 0.28), fz + 0.18, 0.04, 0.34, 0.16, "Lamp", bevel=0.015)
    # 保險桿、水箱罩
    box(f"{tag}_Bumper", xf + 0.02, 0, fz - 0.02, 0.18, cw + 0.02, 0.30, "Dark", bevel=0.03)
    box(f"{tag}_Grille", xf + 0.006, 0, fz + 0.45, 0.02, cw * 0.62, 0.32, "Dark")
    box(f"{tag}_PlateF", xf + 0.12, 0, fz - 0.05, 0.02, 0.34, 0.16, "Plate")
    # 大樑（兩根）＋橫樑
    rear = -L / 2
    for s in (1, -1):
        box(f"{tag}_Rail{s}", (xb + 0.5 + rear) / 2, s * 0.43, fz - 0.10, xb + 0.5 - rear, 0.08, 0.22 if big else 0.18, "Dark")
    # 貨箱
    bx0 = xb - 0.10
    bh = P["H"] - P["box_floor"]
    box(f"{tag}_Box", (bx0 + rear) / 2, 0, P["box_floor"] + bh / 2, bx0 - rear, P["box_w"], bh, "Box", bevel=0.02)
    box(f"{tag}_BoxFloor", (bx0 + rear) / 2, 0, P["box_floor"] - 0.06, bx0 - rear, P["box_w"] - 0.04, 0.12, "Dark")
    # 貨箱後門：中縫、兩根鎖桿、鉸鍊
    box(f"{tag}_DoorSeam", rear - 0.004, 0, P["box_floor"] + bh / 2, 0.01, 0.015, bh - 0.08, "Dark")
    for yy in (-0.55, -0.12, 0.12, 0.55):
        box(f"{tag}_LockBar{yy}", rear - 0.02, yy * P["box_w"] / 2 / 0.55 * 0.55, P["box_floor"] + bh / 2, 0.03, 0.03, bh - 0.12, "Dark")
    # 側面擋泥／防捲入護欄（前後輪之間兩根橫桿）
    xa = xf - P["f_oh"]
    xr = xa - P["wb"]
    x_front_r = xr + (P.get("tandem", 0) / 2) if big else xr
    R = P["tire_d"] / 2
    for s in (1, -1):
        for zz in (0.42, 0.72) if not big else (0.50, 0.85):
            box(f"{tag}_SideGuard{s}{zz}", (xa - R - 0.15 + x_front_r + R + 0.15) / 2, s * (P["box_w"] / 2 - 0.03), zz,
                (xa - R - 0.15) - (x_front_r + R + 0.15), 0.04, 0.10, "Dark")
    # 油箱（右側）
    cyl(f"{tag}_Fuel", ((xb + x_front_r) / 2 + 0.2, -(P["box_w"] / 2 - 0.40), fz - 0.30), 0.26 if big else 0.18, 1.0 if big else 0.6, "x", "Rim")
    # 後保險桿（防鑽撞）、尾燈、後車牌
    zbar = 0.55 if big else 0.50
    box(f"{tag}_RearBar", rear + 0.08, 0, zbar, 0.10, P["box_w"] - 0.20, 0.12, "Dark")
    for s in (1, -1):                                   # 防鑽撞桿的支架（接到大樑）
        box(f"{tag}_BarBracket{s}", rear + 0.14, s * 0.43, (zbar + fz - 0.2) / 2, 0.08, 0.06, fz - 0.2 - zbar + 0.06, "Dark")
    for s in (1, -1):
        box(f"{tag}_Tail{s}", rear + 0.06, s * (P["box_w"] / 2 - 0.25), (0.55 if big else 0.50) + 0.14, 0.04, 0.30, 0.10, "LampRed")
    box(f"{tag}_PlateR", rear + 0.02, 0, 0.82 if big else 0.75, 0.02, 0.34, 0.16, "Plate")
    # 輪子：前輪單胎、後輪雙胎（大卡車兩根後軸）
    for side in (1, -1):
        wheel(f"{tag}_WF{side}", xa, side * P["track"] / 2, side, P, truck=True)
        rears = [xr] if not big else [xr + P["tandem"] / 2, xr - P["tandem"] / 2]
        for k, x in enumerate(rears):
            wheel(f"{tag}_WR{k}{side}", x, side * (P["track"] / 2 - 0.05), side, P, dual=True, truck=True)
            # 擋泥板（後輪上方）
            box(f"{tag}_Mud{k}{side}", x, side * (P["track"] / 2 - 0.05), 2 * R + 0.06, 2 * R + 0.25, P["tire_w"] * 2.4, 0.03, "Dark")
    # 前輪拱：駕駛室前輪處挖洞（用布林）
    return [(xa, 1), (xa, -1)], P


# ---------------- 材質（灰色素模）----------------
MATS = {}


LAYER = 0          # 0 = 灰色素模；1 = 第 1 層底色；2 = 加第 2 層髒污
KIND = "sedan"

# 第 1 層底色：(顏色, 金屬度, 粗糙度, 透明漆)
BASE = {
    "Body_sedan": ((0.58, 0.59, 0.60), 0.75, 0.32, 1.0),     # 銀色金屬漆（台灣路上最多的顏色之一）
    "Body_truck": ((0.80, 0.80, 0.78), 0.0, 0.35, 0.6),      # 貨車駕駛室：白色烤漆
    "Box": ((0.72, 0.73, 0.74), 0.30, 0.45, 0.0),            # 貨箱：鋁板，側面有直條壓紋
    "Glass": ((0.010, 0.012, 0.014), 0.0, 0.03, 0.0),
    "Tire": ((0.028, 0.028, 0.030), 0.0, 0.90, 0.0),
    "Rim_sedan": ((0.80, 0.81, 0.82), 1.0, 0.25, 0.0),        # 鋁圈
    "Rim_truck": ((0.62, 0.63, 0.64), 0.6, 0.40, 0.0),        # 鋼圈銀漆
    "Lamp": ((0.90, 0.90, 0.92), 1.0, 0.08, 1.0),             # 透明燈殼後面的反射杯
    "LampRed": ((0.45, 0.010, 0.010), 0.0, 0.12, 1.0),
    "Dark": ((0.035, 0.035, 0.037), 0.0, 0.65, 0.0),          # 黑色塑膠、底盤
    "Plate": ((0.88, 0.88, 0.86), 0.0, 0.40, 0.0),
}
DIRT = (0.20, 0.18, 0.15)          # 第 2 層：路面泥灰
STREAK = (0.36, 0.34, 0.31)        # 第 2 層：貨箱雨痕


def _nodes(m):
    nt = m.node_tree
    return nt, nt.nodes.new, nt.links.new


def _noise(nt, scale, stretch=(1, 1, 1), detail=4.0):
    N, Lk = nt.nodes.new, nt.links.new
    tc = N("ShaderNodeTexCoord")
    mp = N("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = stretch
    Lk(tc.outputs["Object"], mp.inputs["Vector"])
    n = N("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = detail
    Lk(mp.outputs["Vector"], n.inputs["Vector"])
    return n.outputs["Fac"]


def _maprange(nt, v, a, b, c=0.0, d=1.0):
    r = nt.nodes.new("ShaderNodeMapRange")
    r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = a, b
    r.inputs["To Min"].default_value, r.inputs["To Max"].default_value = c, d
    nt.links.new(v, r.inputs["Value"])
    return r.outputs["Result"]


def _mul(nt, a, b):
    m = nt.nodes.new("ShaderNodeMath")
    m.operation = "MULTIPLY"
    for s, v in ((m.inputs[0], a), (m.inputs[1], b)):
        if isinstance(v, float):
            s.default_value = v
        else:
            nt.links.new(v, s)
    return m.outputs[0]


def _mixcol(nt, fac, a, b):
    x = nt.nodes.new("ShaderNodeMix")
    x.data_type = "RGBA"
    for s, v in ((x.inputs[0], fac), (x.inputs[6], a), (x.inputs[7], b)):
        if isinstance(v, tuple):
            s.default_value = v + (1,)
        elif isinstance(v, float):
            s.default_value = v
        else:
            nt.links.new(v, s)
    return x.outputs[2]


def mat(name):
    if name in MATS:
        return MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    MATS[name] = m
    if LAYER == 0:
        col = {"Body": (0.55, 0.55, 0.55), "Box": (0.55, 0.55, 0.55), "Glass": (0.03, 0.035, 0.04), "Tire": (0.025, 0.025, 0.025),
               "Rim": (0.45, 0.45, 0.45), "Lamp": (0.80, 0.80, 0.78), "LampRed": (0.80, 0.80, 0.78),
               "Dark": (0.06, 0.06, 0.06), "Plate": (0.85, 0.85, 0.85)}[name]
        b.inputs["Base Color"].default_value = col + (1,)
        b.inputs["Roughness"].default_value = {"Glass": 0.05, "Tire": 0.85, "Rim": 0.35, "Lamp": 0.15}.get(name, 0.5)
        return m
    truck = KIND != "sedan"
    key = {"Body": "Body_truck" if truck else "Body_sedan", "Rim": "Rim_truck" if truck else "Rim_sedan"}.get(name, name)
    col, metal, rough, coat = BASE[key]
    b.inputs["Base Color"].default_value = col + (1,)
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Coat Roughness"].default_value = 0.03
    color_out, rough_out = None, None
    if name == "Box":
        # 鋁板直條壓紋：每 0.30 m 一條凹槽（沿車長 x），用凹凸
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["Object"], sep.inputs[0])
        s = nt.nodes.new("ShaderNodeMath"); s.operation = "SINE"
        nt.links.new(_mul(nt, sep.outputs[0], 2 * math.pi / 0.30), s.inputs[0])
        groove = _maprange(nt, s.outputs[0], 0.85, 1.0, 0.0, 1.0)
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.35
        bump.inputs["Distance"].default_value = 0.004
        nt.links.new(groove, bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    if name == "Dark" or name == "Tire":
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.15
        nt.links.new(_noise(nt, 300.0, detail=2.0), bump.inputs["Height"])      # 塑膠／橡膠細紋
        nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    if LAYER >= 2 and name in ("Body", "Box", "Tire", "Rim", "Dark", "Plate"):
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["Object"], sep.inputs[0])
        z = sep.outputs[2]
        # 下緣泥灰：離地 0.15 m 最濃、0.55 m（大車 0.9 m）以上沒有；邊緣用雜訊打散
        top = 0.9 if truck else 0.55
        low = _mul(nt, _maprange(nt, z, 0.15, top, 1.0, 0.0), _maprange(nt, _noise(nt, 6.0), 0.3, 0.7, 0.45, 1.0))
        amt = {"Tire": 0.55, "Rim": 0.65, "Dark": 0.5}.get(name, 0.42)
        fac = _mul(nt, low, amt)
        color_out = _mixcol(nt, fac, col, DIRT)
        if name == "Box":
            # 雨痕：從箱頂往下的直條（雜訊沿 z 拉長），上半部比較明顯
            streak = _maprange(nt, _noise(nt, 4.0, stretch=(14.0, 14.0, 0.6), detail=3.0), 0.48, 0.75, 0.0, 0.30)
            fade = _maprange(nt, z, 1.4, 3.8, 0.2, 1.0)
            color_out = _mixcol(nt, _mul(nt, streak, fade), color_out, STREAK)
        if name == "Tire":
            color_out = _mixcol(nt, 0.35, color_out, (0.09, 0.085, 0.08))      # 胎壁灰白的塵
        r = nt.nodes.new("ShaderNodeMath"); r.operation = "ADD"
        r.inputs[1].default_value = rough
        nt.links.new(_mul(nt, fac, 0.5), r.inputs[0])
        rough_out = r.outputs[0]
    if color_out is not None:
        nt.links.new(color_out, b.inputs["Base Color"])
    if rough_out is not None:
        nt.links.new(rough_out, b.inputs["Roughness"])
    return m


def assemble(name, arches, P, body_part):
    """所有零件合成一個物件；車身用布林挖輪拱。"""
    objs = []
    for pname, me, mname in PARTS:
        if mname:
            me.materials.append(mat(mname))
        ob = bpy.data.objects.new(pname, me)
        bpy.context.scene.collection.objects.link(ob)
        objs.append(ob)
    body = next(o for o in objs if o.name.startswith(body_part))
    R = P["tire_d"] / 2
    cutters = []
    for x, side in arches:
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=48, radius1=R + 0.045, radius2=R + 0.045, depth=0.6)
        me = bpy.data.meshes.new("cut")
        bm.to_mesh(me)
        bm.free()
        c = bpy.data.objects.new("cut", me)
        c.rotation_euler = (math.pi / 2, 0, 0)
        c.location = (x, side * (P["W"] / 2), R)
        bpy.context.scene.collection.objects.link(c)
        cutters.append(c)
    if body_part == "Sedan_Body":                      # 放樣車身先細分一次，曲面才順
        sd = body.modifiers.new("sub", "SUBSURF")
        sd.levels = sd.render_levels = 1
    for c in cutters:
        md = body.modifiers.new("arch", "BOOLEAN")
        md.operation = "DIFFERENCE"
        md.object = c
        md.solver = "EXACT"
    bpy.context.view_layer.objects.active = body
    for md in list(body.modifiers):
        bpy.ops.object.modifier_apply(modifier=md.name)
    for c in cutters:
        bpy.data.objects.remove(c)
    # 輪拱內襯（黑色半圓筒，擋住看進車身裡面）
    for x, side in arches:
        bm = bmesh.new()
        seg = 24
        r = R + 0.045
        yi, yo = side * (P["W"] / 2 - 0.30), side * (P["W"] / 2 + 0.02)
        ring_i = [bm.verts.new((x + r * math.cos(a), yi, R + r * math.sin(a))) for a in np.linspace(0, math.pi, seg)]
        ring_o = [bm.verts.new((x + r * math.cos(a), yo, R + r * math.sin(a))) for a in np.linspace(0, math.pi, seg)]
        for i in range(seg - 1):
            bm.faces.new((ring_i[i], ring_i[i + 1], ring_o[i + 1], ring_o[i]))
        bm.faces.new(ring_i[::-1] + [])
        me = add_part("liner", bm, "Dark")
        me.materials.append(mat("Dark"))
        o = bpy.data.objects.new("liner", me)
        bpy.context.scene.collection.objects.link(o)
        objs.append(o)
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    body.name = name
    body.data.name = name
    return body


# ---------------- 算圖 ----------------
def setup_scene():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 40
    sc.cycles.use_denoising = True
    sc.view_settings.view_transform = "AgX"
    w = bpy.data.worlds.new("W")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    if LAYER == 0:
        bg.inputs["Color"].default_value = (0.8, 0.82, 0.85, 1)
    else:
        # 看材質要有東西可反射：上方藍天、地平線亮、下方暗地面
        nt = w.node_tree
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["Generated"], sep.inputs[0])
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        cr = ramp.color_ramp
        cr.elements[0].position, cr.elements[0].color = 0.47, (0.06, 0.06, 0.06, 1)
        cr.elements[1].position, cr.elements[1].color = 1.0, (0.25, 0.42, 0.85, 1)
        e = cr.elements.new(0.50); e.color = (0.95, 0.95, 0.92, 1)
        e = cr.elements.new(0.62); e.color = (0.55, 0.68, 0.92, 1)
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = -1.0, 1.0
        nt.links.new(sep.outputs[2], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.7 if LAYER == 0 else 1.0
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
    sun.data.energy = 3.0
    sun.rotation_euler = (math.radians(45), math.radians(10), math.radians(135))
    sc.collection.objects.link(sun)
    bpy.ops.mesh.primitive_plane_add(size=60)
    g = bpy.context.active_object
    gm = bpy.data.materials.new("G")
    gm.use_nodes = True
    gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.32, 0.32, 0.32, 1) if LAYER == 0 else (0.10, 0.10, 0.10, 1)
    g.data.materials.append(gm)


def camera(name, loc, target, lens=50, ortho=None):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    if ortho:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho
    ob = bpy.data.objects.new(name, cd)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return ob


def render(cam, path, res=(900, 600)):
    sc = bpy.context.scene
    sc.camera = cam
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)


def sheet(paths, out):
    ims = [bpy.data.images.load(p) for p in paths]
    w, h = ims[0].size
    arr = [np.array(i.pixels[:], np.float32).reshape(h, w, 4) for i in ims]
    full = np.concatenate([np.concatenate([arr[2], arr[3]], 1), np.concatenate([arr[0], arr[1]], 1)], 0)
    o = bpy.data.images.new("sheet", w * 2, h * 2)
    o.pixels = full.ravel()
    o.filepath_raw = out
    o.file_format = "PNG"
    o.save()


def shots(kind, P):
    L, H = P["L"], P["H"]
    d = max(L, 4.5)
    c = (0, 0, H * 0.45)
    return [
        ("oblique", camera("Cam_oblique", (d * 0.95, d * 0.85, H * 0.9 + 0.6), c, 40)),
        ("side", camera("Cam_side", (0, d * 2.0, H * 0.5), (0, 0, H * 0.5), ortho=L * 1.15)),
        ("front", camera("Cam_front", (d * 1.6, -d * 0.25, H * 0.6), (0, 0, H * 0.45), 50)),
        ("rear", camera("Cam_rear", (-d * 1.0, -d * 0.8, H * 0.9 + 0.4), c, 40)),
    ]


def run(kind):
    global KIND
    KIND = kind
    bpy.ops.wm.read_factory_settings(use_empty=True)
    PARTS.clear()
    MATS.clear()
    if kind == "sedan":
        arches, P = build_sedan()
        ob = assemble("Car_Sedan", arches, P, "Sedan_Body")
    elif kind == "light_truck":
        arches, P = build_cabover(LIGHT, "Light")
        ob = assemble("Truck_Light", arches, P, "Light_Cab")
    else:
        arches, P = build_cabover(HEAVY, "Heavy")
        ob = assemble("Truck_Heavy", arches, P, "Heavy_Cab")
    bb = np.array([ob.matrix_world @ Vector(c) for c in ob.bound_box])
    print(f"{kind} 尺寸 長 {np.ptp(bb[:,0]):.2f} 寬 {np.ptp(bb[:,1]):.2f} 高 {bb[:,2].max():.2f}，面數 {len(ob.data.polygons)}")
    setup_scene()
    rd = os.path.join(HERE, "renders")
    os.makedirs(rd, exist_ok=True)
    paths = []
    for name, cam in shots(kind, P):
        p = os.path.join(rd, f"{VER}_{kind}_{name}.png")
        render(cam, p)
        paths.append(p)
    sheet(paths, os.path.join(rd, f"{VER}_{kind}_sheet.png"))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, f"{kind}.blend" if LAYER == 0 else f"{kind}_{VER}.blend"))


def main():
    global LAYER, VER
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ["shape", "all"]
    if args[0].startswith("m") and args[0][1:].isdigit():      # m1 = 第 1 層底色，m2 = 加髒污
        LAYER = int(args[0][1:])
        VER = args[0]
    kinds = ["sedan", "light_truck", "heavy_truck"] if args[-1] == "all" else [args[-1]]
    for k in kinds:
        run(k)
    print("DONE")


main()
