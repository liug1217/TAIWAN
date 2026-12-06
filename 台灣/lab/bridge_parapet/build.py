"""圓山大橋 橋外側護牆＋鋼管欄杆 — 精細建模（上：鋼管、鑄鐵支架、螺栓；下：混凝土護牆、排水格柵、圓形蓋板、橋面版外緣與滴水槽）。

參考：refs/user_*.png|webp（使用者截圖）、refs/sv_p*.jpg（街景，同一個全景點，網址的 y = 垂直視角）。
尺寸由街景量測（見 SPEC.md），相機用跟街景一樣的位置、方位、俯角、垂直視角，可以直接並排比對。

執行：powershell -File tools\\blender_run.ps1 lab\\bridge_parapet\\build.py -- <材質層 0|1> [quick]
  0 = 灰色素模，1 = 材質
輸出：bridge_parapet.blend（物件 PP_Segment / PP_Bracket / PP_Pipe / PP_Drain…）、renders/*.png
座標：x 沿道路（行車方向），y = 0 是護牆路側面底部，+y 是路面那側，z = 0 是柏油面。
"""
import math
import os
import sys

import bmesh
import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
RENDERS = os.path.join(HERE, "renders")
os.makedirs(RENDERS, exist_ok=True)
CONC_TEX_DIR = os.path.join(ROOT, "game", "assets", "roadside", "nj_barrier", "textures")
ASPH_TEX_DIR = os.path.join(ROOT, "game", "assets", "roads", "asphalt", "textures")

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MAT_LAYER = int(ARGS[0]) if ARGS else 1
QUICK = "quick" in ARGS
PAINTCAND = "paintcand" in ARGS      # 只算支架特寫，三種漆各一組
VERSION = f"p{MAT_LAYER}e"   # b = 改用中央護欄材質、拿掉排水與壓頂

# ===================== 尺寸（公尺，街景量測） =====================
FACE_H = 0.68          # 路側面高（柏油面到頂）
TOE_H = 0.05           # 底部立邊
BREAK_Z, BREAK_O = 0.22, 0.05   # 下段斜坡轉折
FACE_TOP_O = 0.075     # 上段微後傾，到頂往外 7.5 cm
CHAMFER = 0.02         # 頂部前緣倒角
COPING_H, COPING_OUT = 0.10, 0.0    # 頂部壓頂：使用者要求先拿掉（原本凸出 2.5 cm）
PAR_T = 0.45           # 護牆厚（路側面底到外側面）
TOP_FALL = 0.02        # 頂面往外側低 2 cm
DECK_TIP = -0.42       # 外側面往下到橋面版外緣底
DECK_ROOT = -0.60      # 橋面版底，往內 0.8 m 處（懸臂變厚）
DECK_IN = 0.80         # 往路面下延伸多少（再往內是梁，不在這個元件）
DRIP_O, DRIP_W, DRIP_D = 0.32, 0.02, 0.02   # 滴水槽
SEG_LEN = 5.55         # 施工縫間距（街景 p0 正面量：346、357 px）
JOINT = 0.012          # 縫寬
SEG_JITTER = 0.012     # 每段前後錯位（街景接縫處看得到小台階）
BEVEL = 0.010

PIPE_D = 0.1398        # 5" 鋼管外徑
RAIL_O = 0.27          # 管中心離路側面底
PIPE_GAP = 0.23        # 護牆頂到管底（使用者正面照：180 px × 1.27 mm）
BRACKET_STEP = 2.78    # 支架間距（每段兩支）
BRACKET_X0 = 0.52      # 每段第一支支架離段起點（p0：接縫後 36 px）
BR_BASE_L, BR_TOP_L = 0.185, 0.17  # 支架沿路長：底 / 頂（正面照 165 / 150 px，管徑 110 px = 14 cm）
BR_TOP_HALF = 0.05     # 頂面橫向半寬（托管凹弧，路側面在管中心路側 5 cm）
BR_OUT_BASE = 0.12     # 外側斜面底部離管中心（底寬上窄，斜看照片的梯形）
ARCH_TOP_W, ARCH_BOT_W = 0.058, 0.085   # 路側面鐘形孔：上半圓直徑、底寬（正面照 45 / 65 px）
ARCH_H, ARCH_Z = 0.090, 0.030          # 孔高、下緣離底
RIM_W, RIM_OUT = 0.011, 0.006          # 孔口凸框：寬、凸出
ARCH_DEPTH = 0.03      # 孔挖到管中心再往外 3 cm
BOLT_O = RAIL_O - 0.012   # 錨栓位置（孔裡偏前，正面照整顆螺帽看得到）
MORTAR_H = 0.012       # 底下砂漿墊
BR_BEVEL = 0.007       # 鑄件圓邊
BR_W = 0.13            # 支架寬（橫向）
PLATE = (0.28, 0.17, 0.015)
SLOT_W, SLOT_H, SLOT_Z = 0.085, 0.14, 0.012   # 支架中間貫通孔（端面一圈「耳朵」，看得到裡面的錨栓）
SADDLE_T, SADDLE_L = 0.012, 0.15
JOINT_OFF, PIPE_JOINT = 0.055, 0.003   # 管接頭是縫（不是環）：在支架 +x 側約 5.5 cm，縫寬 6 mm（正面照）

DISC_D, DISC_Z, DISC_T = 0.42, 0.445, 0.02    # 牆面圓形蓋板
DISC_X = 4.15          # 段起點後（p0：蓋板後 1.4 m 就是接縫）
DISC_EVERY = 2         # 每兩段一個
DRAINS = False         # 排水格柵＋圓形蓋板：使用者要求先拿掉
GRATE = (0.46, 0.20)   # 牆腳排水孔格柵（寬 × 高），街景 p2/p3
GRATE_BARS = 10

N_SEG = 7
SEG_START = 0.59 - 3 * SEG_LEN   # 讓蓋板、接縫落在街景 p0 量到的位置
DISC_SEGS = (1, 3, 5)            # 第 1、3、5 段有蓋板（街景兩個蓋板在 x ≈ -6.8、+4.8）

# 街景相機（同一個全景點）
SV_FACE_DIST = 10.1    # 相機到護牆路側面的水平距離（由車道線透視反推）
SV_CAM_H = 2.60
ROAD_BEARING = 110.8   # OSM：這一側行車方位
SHOTS = [  # (檔名, 參考, heading, t, 垂直視角)
    ("sv_p0", "sv_p0_wide_h200_t75_f40.jpg", 200, 75, 40),
    ("sv_p1", "sv_p1_face_h215_t80_f15.jpg", 215, 80, 15),
    ("sv_p2", "sv_p2_along_h165_t84_f20.jpg", 165, 84, 20),
    ("sv_p3", "sv_p3_disc_h240_t84_f20.jpg", 240, 84, 20),
]
EXPOSURE = 1.5

# ===================== 材質參數 =====================
CONC_TEX = ("concrete_wall_006_noholes", 2.0)
CONC_ALBEDO = (0.150, 0.140, 0.112)   # 護牆底色（之後跟街景量測校正）
BIOFILM = (0.52, 0.58, 0.47)          # 青苔/黑垢乘上去的顏色（偏綠黑）
BIOFILM_AMT = 0.85
SPALL_ALBEDO = (0.30, 0.29, 0.26)     # 剝落露出的新鮮水泥（偏亮）
PAINT = (0.22, 0.24, 0.265)           # 鋼管、支架灰漆（照片量：帶藍淺灰；原本 0.42 太白）
PAINT_VARIANT = "B"                   # 漆：三種候選比對使用者照片後選 B（粉化舊漆：霧面、頂面泛白、小黑點）
GRATE_COL = (0.035, 0.032, 0.03)
DISC_ALBEDO = (0.26, 0.25, 0.22)


# ===================== 小工具 =====================
def link(ob, coll=None):
    (coll or bpy.context.scene.collection).objects.link(ob)
    return ob


def mesh_ob(name, verts, faces, mat=None, coll=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.validate()
    if mat:
        me.materials.append(mat)
    return link(bpy.data.objects.new(name, me), coll)


def bake(ob, name):
    """套用所有修改器，回傳新網格（給實例化用）。"""
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    me.name = name
    return me


def add_bevel(ob, w, seg=2, angle=30):
    b = ob.modifiers.new("Bevel", "BEVEL")
    b.width, b.segments = w, seg
    b.limit_method = "ANGLE"
    b.angle_limit = math.radians(angle)
    b.harden_normals = True
    ob.modifiers.new("WN", "WEIGHTED_NORMAL").keep_sharp = True
    return b


def cylinder(name, r, length, axis, center, n=32, mat=None, arc=None):
    """沿 axis（'x' 或 'y' 或 'z'）的圓柱；arc=(a0,a1) 弧度時做成弧形板（無蓋）。"""
    bm = bmesh.new()
    if arc is None:
        bmesh.ops.create_cone(bm, cap_ends=True, segments=n, radius1=r, radius2=r, depth=length)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = link(bpy.data.objects.new(name, me))
    if axis == "x":
        ob.rotation_euler = (0, math.pi / 2, 0)
    elif axis == "y":
        ob.rotation_euler = (math.pi / 2, 0, 0)
    ob.location = center
    if mat:
        me.materials.append(mat)
    bpy.context.view_layer.update()
    return ob


def apply_all(ob):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for m in list(ob.modifiers):
        bpy.ops.object.modifier_apply(modifier=m.name)


def join(obs, name):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    bpy.ops.object.join()
    obs[0].name = name
    return obs[0]


# ===================== 護牆斷面 =====================
def top_z(o):
    """頂面高度（前緣倒角後到外側面線性下降）。"""
    a = FACE_TOP_O - COPING_OUT + CHAMFER
    return FACE_H - TOP_FALL * (o - a) / (PAR_T - a)


def profile():
    """封閉斷面 (o, z)，o = 從路側面底往外的距離。"""
    return [
        (-DECK_IN, -0.03), (0.0, -0.03), (0.0, TOE_H), (BREAK_O, BREAK_Z),
        (FACE_TOP_O, FACE_H - COPING_H - 0.012), (FACE_TOP_O - COPING_OUT, FACE_H - COPING_H),
        (FACE_TOP_O - COPING_OUT, FACE_H - CHAMFER), (FACE_TOP_O - COPING_OUT + CHAMFER, FACE_H),
        (PAR_T - 0.012, top_z(PAR_T - 0.012)), (PAR_T, top_z(PAR_T) - 0.012),
        (PAR_T, DECK_TIP),
        (DRIP_O + DRIP_W, DECK_TIP + (DECK_ROOT - DECK_TIP) * (PAR_T - DRIP_O - DRIP_W) / (PAR_T + DECK_IN)),
        (DRIP_O + DRIP_W, DECK_TIP + DRIP_D),
        (DRIP_O, DECK_TIP + DRIP_D),
        (DRIP_O, DECK_TIP + (DECK_ROOT - DECK_TIP) * (PAR_T - DRIP_O) / (PAR_T + DECK_IN)),
        (-DECK_IN, DECK_ROOT),
    ]


def face_o(z):
    """路側面在高度 z 的外移量。"""
    if z <= TOE_H:
        return 0.0
    if z <= BREAK_Z:
        return BREAK_O * (z - TOE_H) / (BREAK_Z - TOE_H)
    if z >= FACE_H - COPING_H:
        return FACE_TOP_O - COPING_OUT
    return BREAK_O + (FACE_TOP_O - BREAK_O) * (z - BREAK_Z) / (FACE_H - COPING_H - 0.012 - BREAK_Z)


def segment_mesh():
    prof = profile()
    n = len(prof)
    L = SEG_LEN - JOINT
    bm = bmesh.new()
    r0 = [bm.verts.new((0.0, -o, z)) for o, z in prof]
    r1 = [bm.verts.new((L, -o, z)) for o, z in prof]
    arc = [0.0]
    for i in range(n):
        (a, b), (c, d) = prof[i], prof[(i + 1) % n]
        arc.append(arc[-1] + math.hypot(c - a, d - b))
    uv = bm.loops.layers.uv.new("UVMap")
    for i in range(n):
        j = (i + 1) % n
        f = bm.faces.new((r0[i], r1[i], r1[j], r0[j]))
        for lp, co in zip(f.loops, ((0, arc[i]), (L, arc[i]), (L, arc[i + 1]), (0, arc[i + 1]))):
            lp[uv].uv = co
    for ring in (r0, list(reversed(r1))):
        f = bm.faces.new(ring)
        for lp in f.loops:
            lp[uv].uv = (lp.vert.co.y, lp.vert.co.z)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("PP_Segment")
    bm.to_mesh(me)
    bm.free()
    return me


# ===================== 支架（鑄件） =====================
def bracket_mesh(paint, steel_dark, mortar):
    """照使用者照片 user_bracket_front / oblique 重做的鑄鐵支架（v2）：
    - 路側面垂直，底部中間一個圓拱孔，孔裡看得到墊片＋六角螺帽（都上同樣的灰漆）
    - 外側面斜（底寬上窄），頂面凹弧托住鋼管
    - 沿路方向底稍寬、頂稍窄；底下一層砂漿墊"""
    zb = top_z(RAIL_O)
    R = PIPE_D / 2
    zp = zb + PIPE_GAP + R
    z0 = zb + MORTAR_H                     # 鑄件底
    of = RAIL_O - BR_TOP_HALF              # 路側面 o
    ot = RAIL_O + BR_TOP_HALF              # 頂面外緣 o
    obb = RAIL_O + BR_OUT_BASE             # 底部外緣 o（斜面）
    # 斷面 (o, z)：路側面往上 → 凹弧 → 斜面往下
    sec = [(obb, z0), (of, z0)]
    narc = 12
    for k in range(narc + 1):
        o = of + (ot - of) * k / narc
        sec.append((o, zp - math.sqrt(R * R - (o - RAIL_O) ** 2)))
    sec = sec[:1] + sec[1:]
    n = len(sec)

    def hl(z):                             # 沿路半長，底寬頂窄
        f = (z - z0) / (zp - R - z0)
        return BR_BASE_L / 2 + (BR_TOP_L / 2 - BR_BASE_L / 2) * min(max(f, 0), 1.2)
    bm = bmesh.new()
    r0 = [bm.verts.new((-hl(z), -o, z)) for o, z in sec]
    r1 = [bm.verts.new((hl(z), -o, z)) for o, z in sec]
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((r0[i], r0[j], r1[j], r1[i]))
    bm.faces.new(r0)
    bm.faces.new(list(reversed(r1)))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("BR_body")
    bm.to_mesh(me)
    bm.free()
    body = link(bpy.data.objects.new("BR_body", me))
    # 圓拱孔（鐘形：上面半圓、兩側往下張開）＋孔口一圈凸起的框（照片的「耳朵」）
    def arch_outline(grow):
        r = ARCH_TOP_W / 2 + grow
        bw = ARCH_BOT_W / 2 + grow
        zb_ = z0 + ARCH_Z - 0.01 - (grow if grow > 0 else 0) * 0.3
        zc = z0 + ARCH_Z + ARCH_H - ARCH_TOP_W / 2
        pts = [(-bw, zb_), (bw, zb_)]
        for k in range(17):
            a = math.pi * k / 16
            pts.append((r * math.cos(a), zc + r * math.sin(a)))
        return pts

    def prism(name, pts, ya, yb):
        bm = bmesh.new()
        ra = [bm.verts.new((x, ya, z)) for x, z in pts]
        rb = [bm.verts.new((x, yb, z)) for x, z in pts]
        for i in range(len(pts)):
            j = (i + 1) % len(pts)
            bm.faces.new((ra[i], ra[j], rb[j], rb[i]))
        bm.faces.new(ra)
        bm.faces.new(list(reversed(rb)))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me_ = bpy.data.meshes.new(name)
        bm.to_mesh(me_)
        bm.free()
        return link(bpy.data.objects.new(name, me_))
    cut = prism("BR_cut", arch_outline(0.0), -(of - 0.03), -(RAIL_O + ARCH_DEPTH))
    bo = body.modifiers.new("Arch", "BOOLEAN")
    bo.operation, bo.object, bo.solver = "DIFFERENCE", cut, "EXACT"
    apply_all(body)
    bpy.data.objects.remove(cut)
    add_bevel(body, BR_BEVEL, 4, 25)       # 鑄件圓邊
    apply_all(body)
    # 孔口凸框：外輪廓與內輪廓之間的一圈（獨立網格，不用布林）
    outer, inner = arch_outline(RIM_W), arch_outline(0.0)
    bm = bmesh.new()
    yf_, yb_ = -(of - RIM_OUT), -(of + 0.002)
    rings = [[bm.verts.new((x, y_, z)) for x, z in pts_] for pts_, y_ in
             ((outer, yf_), (inner, yf_), (inner, yb_), (outer, yb_))]
    nn = len(outer)
    for a_, b_ in ((0, 1), (1, 2), (2, 3), (3, 0)):
        for i in range(nn):
            j = (i + 1) % nn
            bm.faces.new((rings[a_][i], rings[a_][j], rings[b_][j], rings[b_][i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    rme = bpy.data.meshes.new("BR_rim")
    bm.to_mesh(rme)
    bm.free()
    rim = link(bpy.data.objects.new("BR_rim", rme))
    add_bevel(rim, 0.003, 2, 30)
    apply_all(rim)
    # 底緣小凸邊
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, -(of + obb) / 2, z0 + 0.004))
    fl = bpy.context.active_object
    fl.scale = (BR_BASE_L + 0.012, obb - of + 0.012, 0.008)
    add_bevel(fl, 0.003, 2, 40)
    apply_all(fl)
    parts = [body, fl, rim]
    # 墊片＋六角螺帽＋螺桿（螺帽也被漆成灰色）
    zf = z0 + ARCH_Z - 0.01
    w_ = cylinder("BR_washer", 0.030, 0.005, "z", (0, -BOLT_O, zf + 0.0025), 32)
    nut = cylinder("BR_nut", 0.0266, 0.026, "z", (0, -BOLT_O, zf + 0.005 + 0.013), 6)
    nut.rotation_euler = (0, 0, math.radians(15))
    add_bevel(nut, 0.0025, 2, 30)
    rod = cylinder("BR_rod", 0.012, 0.022, "z", (0, -BOLT_O, zf + 0.031 + 0.011), 16)
    add_bevel(rod, 0.002, 1, 40)
    for o in (w_, nut, rod):
        apply_all(o)
    parts += [w_, nut, rod]
    for p in parts:
        p.data.materials.clear()
        p.data.materials.append(paint)
    # 砂漿墊（混凝土材質）
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, -(of + obb) / 2, zb + MORTAR_H / 2 - 0.002))
    mo = bpy.context.active_object
    mo.scale = (BR_BASE_L + 0.016, obb - of + 0.016, MORTAR_H + 0.004)
    add_bevel(mo, 0.004, 2, 40)
    apply_all(mo)
    mo.data.materials.append(mortar)
    parts.append(mo)
    ob = join(parts, "PP_Bracket")
    ob.data.name = "PP_Bracket"
    return ob, zp


# ===================== 排水：格柵＋牆面蓋板 =====================
def drain_objects(x, grate_m, void_m, disc_m):
    obs = []
    gl, gh = GRATE
    # 牆腳排水孔（穿過護牆底部）：後面一片黑洞，前面直立格柵，跟著下段斜坡傾斜
    k = BREAK_O / (BREAK_Z - TOE_H)            # 斜坡每公尺高往外幾公尺
    def fy(z, d):                              # 牆面在高度 z 往路面再凸 d 的 y
        return -max(0.0, (z - TOE_H) * k) + d
    v = [(x - gl / 2, fy(0.0, 0.003), 0.0), (x + gl / 2, fy(0.0, 0.003), 0.0),
         (x + gl / 2, fy(gh, 0.003), gh), (x - gl / 2, fy(gh, 0.003), gh)]
    obs.append(mesh_ob("DR_void", v, [(0, 1, 2, 3)], void_m))
    lean = math.atan(k)
    fr = []
    t = 0.022
    zc = gh / 2
    for (cx, cz, sx, sz) in ((x, t / 2, gl + t, t), (x, gh - t / 2, gl + t, t),
                             (x - gl / 2, zc, t, gh), (x + gl / 2, zc, t, gh)):
        bpy.ops.mesh.primitive_cube_add(size=1, location=(cx, fy(cz, 0.018), cz))
        o = bpy.context.active_object
        o.scale = (sx, 0.03, sz)
        o.rotation_euler = (-lean, 0, 0)
        fr.append(o)
    for j in range(GRATE_BARS):
        bx = x - gl / 2 + gl * (j + 0.5) / GRATE_BARS
        bpy.ops.mesh.primitive_cube_add(size=1, location=(bx, fy(zc, 0.022), zc))
        o = bpy.context.active_object
        o.scale = (0.012, 0.02, gh - t)
        o.rotation_euler = (-lean, 0, 0)
        fr.append(o)
    for o in fr:
        apply_all(o)
    obs.append(join(fr, "DR_grate"))
    # 牆面圓形蓋板：跟著牆面後傾
    zc = DISC_Z
    lean = math.atan2(FACE_TOP_O - BREAK_O, FACE_H - COPING_H - BREAK_Z)
    yf = -(FACE_TOP_O - COPING_OUT) + DISC_T / 2 + 0.002     # 垂直貼在壓頂前緣與下段牆面上
    d = cylinder("DR_disc", DISC_D / 2, DISC_T, "y", (x, yf, zc), 48, disc_m)
    add_bevel(d, 0.005, 2, 40)
    apply_all(d)
    obs.append(d)
    # 蓋板上的小銘牌
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x, yf + DISC_T / 2, zc + 0.13))
    o = bpy.context.active_object
    o.scale = (0.07, 0.004, 0.045)
    apply_all(o)
    o.data.materials.append(grate_m)
    obs.append(o)
    return obs


# ===================== 材質 =====================
def clay(name, c=0.35):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (c, c, c, 1)
    p.inputs["Roughness"].default_value = 0.8
    return m


class NB:
    """節點小幫手。"""
    def __init__(self, nt):
        self.nt, self.N, self.L = nt, nt.nodes.new, nt.links.new

    def math(self, op, a, b=None, clamp=False):
        n = self.N("ShaderNodeMath")
        n.operation, n.use_clamp = op, clamp
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                self.L(v, n.inputs[i])
        return n.outputs[0]

    def mapr(self, v, a, b, lo=0.0, hi=1.0):
        n = self.N("ShaderNodeMapRange")
        n.interpolation_type = "SMOOTHSTEP"
        self.L(v, n.inputs["Value"])
        n.inputs["From Min"].default_value, n.inputs["From Max"].default_value = a, b
        n.inputs["To Min"].default_value, n.inputs["To Max"].default_value = lo, hi
        return n.outputs["Result"]

    def noise(self, v, scale, detail=4.0, rough=0.6, sv=None):
        n = self.N("ShaderNodeTexNoise")
        if sv is not None:
            self.L(self.vmul(v, sv), n.inputs["Vector"])
        else:
            self.L(v, n.inputs["Vector"])
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = rough
        return n.outputs["Fac"]

    def vmul(self, v, s):
        n = self.N("ShaderNodeVectorMath")
        n.operation = "MULTIPLY"
        self.L(v, n.inputs[0])
        n.inputs[1].default_value = s
        return n.outputs[0]

    def scale(self, c, f):
        n = self.N("ShaderNodeVectorMath")
        n.operation = "SCALE"
        self.L(c, n.inputs[0])
        if isinstance(f, (int, float)):
            n.inputs["Scale"].default_value = f
        else:
            self.L(f, n.inputs["Scale"])
        return n.outputs[0]

    def mix(self, fac, a, b, blend="MIX"):
        n = self.N("ShaderNodeMix")
        n.data_type = "RGBA"
        n.blend_type = blend
        for idx, v in ((0, fac), (6, a), (7, b)):
            if isinstance(v, (int, float)):
                n.inputs[idx].default_value = v
            elif isinstance(v, tuple):
                n.inputs[idx].default_value = v + (1.0,) if len(v) == 3 else v
            else:
                self.L(v, n.inputs[idx])
        return n.outputs[2]


def new_mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return m, nt, bsdf, NB(nt)


def tex_set(nt, nb, folder, tid, size, vec, kinds=("diff", "rough", "nor_gl")):
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1 / size, 1 / size, 1)
    nt.links.new(vec, mp.inputs["Vector"])
    out = {}
    for k in kinds:
        n = nt.nodes.new("ShaderNodeTexImage")
        fn = [f for f in os.listdir(folder) if f.startswith(f"{tid}_{k}_2k")][0]
        n.image = bpy.data.images.load(os.path.join(folder, fn), check_existing=True)
        if k != "diff":
            n.image.colorspace_settings.name = "Non-Color"
        n.interpolation = "Cubic"
        nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
        out[k] = n
    return out


def albedo_gain(nb, diff_node, albedo):
    a = np.array(diff_node.image.pixels[:]).reshape(-1, 4)[::97, :3]
    med = np.median(a, 0)
    return nb.mix(1.0, diff_node.outputs["Color"], tuple(float(albedo[i] / med[i]) for i in range(3)), "MULTIPLY")


def nj_concrete_mat():
    """使用者決定：護牆用跟中央紐澤西護欄一樣的材質（game/assets 的 NJ_Concrete，已對街景校正）。
    那個材質的接縫髒污、頂面髒污是照護欄尺寸（每段 4 m、高 81 cm）寫死的數字，這裡換成護牆的尺寸。"""
    path = os.path.join(ROOT, "game", "assets", "roadside", "nj_barrier", "nj_barrier.blend")
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.materials = ["NJ_Concrete"]
    m = dst.materials[0]
    m.name = "PP_Concrete_NJ"
    for im in bpy.data.images:                       # 貼圖路徑是 //textures/，改成絕對路徑
        if im.filepath.startswith("//textures/"):
            im.filepath = os.path.join(CONC_TEX_DIR, os.path.basename(im.filepath))
    swap = {4.0 - 0.015: SEG_LEN - JOINT, 0.81: FACE_H, 0.81 - 0.02: FACE_H - 0.02, 0.81 - 0.005: FACE_H - 0.005}
    n_fix = 0
    for nd in m.node_tree.nodes:
        for sock in nd.inputs:
            if sock.type == "VALUE" and not sock.is_linked:
                for a, b in swap.items():
                    if abs(sock.default_value - a) < 1e-4:
                        sock.default_value = b
                        n_fix += 1
    print("NJ_Concrete 改尺寸參數", n_fix, "處")
    outer_grime(m)
    return m


# 外側護牆多一層青苔黑垢（街景 p1 量：上半 sRGB (59,53,42)、下半 (42,41,33)；
# 中央護欄同材質是 (77,70,57)，所以外側本來就暗很多、下半偏綠）
GRIME_TOP, GRIME_LOW = 0.55, 0.36     # 上半／下半反照率乘數
GRIME_TINT = (0.86, 1.0, 0.82)        # 下半偏綠（相對 G）
GRIME_VAR = 0.45                      # 斑駁幅度（街景 std 是算圖的 2.5 倍）


def outer_grime(m):
    nt = m.node_tree
    nb = NB(nt)
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    src = bsdf.inputs["Base Color"].links[0].from_socket
    tc, oi = nb.N("ShaderNodeTexCoord"), nb.N("ShaderNodeObjectInfo")
    pos = nb.N("ShaderNodeVectorMath")
    pos.operation = "ADD"
    nb.L(tc.outputs["Object"], pos.inputs[0])
    nb.L(nb.vmul(oi.outputs["Random"], (23.7, 7.1, 0.0)), pos.inputs[1])
    pos = pos.outputs[0]
    sep = nb.N("ShaderNodeSeparateXYZ")
    nb.L(tc.outputs["Object"], sep.inputs[0])
    z = sep.outputs[2]
    low = nb.mapr(z, 0.50, 0.28)                                   # 1 = 下半
    base = nb.math("ADD", GRIME_TOP, nb.math("MULTIPLY", low, GRIME_LOW - GRIME_TOP))
    var = nb.mapr(nb.noise(pos, 1.4, 6.0, 0.62, (3.0, 3.0, 1.2)), 0.30, 0.70, 1.0 - GRIME_VAR, 1.0 + GRIME_VAR)
    streak = nb.mapr(nb.noise(pos, 1.0, 5.0, 0.55, (9.0, 9.0, 0.5)), 0.45, 0.65, 1.0, 0.7)   # 垂直雨痕
    f = nb.math("MULTIPLY", nb.math("MULTIPLY", base, var), streak)
    tint = nb.mix(low, (1.0, 1.0, 1.0), GRIME_TINT)
    col = nb.mix(1.0, nb.scale(src, f), tint, "MULTIPLY")
    nb.L(col, bsdf.inputs["Base Color"])


def concrete_mat():
    """護牆混凝土：掃描底色 → 青苔黑垢（牆面中下段、雨痕從頂往下）→ 剝落亮塊（上緣）→ 接縫髒污 → 頂面較亮。
    座標：物件座標（每段原點在段起點，x 沿路、y 橫向、z 高）。"""
    m, nt, bsdf, nb = new_mat("PP_Concrete")
    N, L = nb.N, nb.L
    tc, oi, geo = N("ShaderNodeTexCoord"), N("ShaderNodeObjectInfo"), N("ShaderNodeNewGeometry")
    off = nb.vmul(oi.outputs["Random"], (9.73, 5.31, 3.1))
    uvo = N("ShaderNodeVectorMath")
    uvo.operation = "ADD"
    L(tc.outputs["UV"], uvo.inputs[0])
    L(off, uvo.inputs[1])
    t = tex_set(nt, nb, CONC_TEX_DIR, CONC_TEX[0], CONC_TEX[1], uvo.outputs[0])
    col = albedo_gain(nb, t["diff"], CONC_ALBEDO)
    pos = N("ShaderNodeVectorMath")
    pos.operation = "ADD"
    L(tc.outputs["Object"], pos.inputs[0])
    L(nb.vmul(oi.outputs["Random"], (37.1, 11.3, 0.0)), pos.inputs[1])
    pos = pos.outputs[0]
    sep = N("ShaderNodeSeparateXYZ")
    L(tc.outputs["Object"], sep.inputs[0])
    x, y, z = sep.outputs[0], sep.outputs[1], sep.outputs[2]
    sn = N("ShaderNodeSeparateXYZ")
    L(geo.outputs["Normal"], sn.inputs[0])
    nz, ny = sn.outputs[2], sn.outputs[1]
    face = nb.mapr(ny, 0.5, 0.8)                      # 路側面（法線朝 +y）
    outer = nb.mapr(ny, -0.5, -0.8)                   # 外側面
    top = nb.mapr(nz, 0.6, 0.9)
    # 青苔/黑垢：雨痕（垂直拉長的雜訊）＋大斑塊；牆面中下段最重，頂面輕
    streak = nb.mapr(nb.noise(pos, 1.0, 5.0, 0.55, (6.0, 6.0, 0.4)), 0.40, 0.62)
    blot = nb.mapr(nb.noise(pos, 1.6, 6.0, 0.6), 0.35, 0.65)
    band = nb.mapr(z, FACE_H - 0.02, 0.25, 0.35, 1.0)
    bio = nb.math("MAXIMUM", nb.math("MULTIPLY", streak, 0.9), blot)
    bio = nb.math("MULTIPLY", bio, band)
    bio = nb.math("MULTIPLY", bio, nb.math("ADD", nb.math("MULTIPLY", top, -0.6), 1.0))
    bio = nb.math("MULTIPLY", bio, BIOFILM_AMT, clamp=True)
    col = nb.mix(bio, col, nb.mix(1.0, col, BIOFILM, "MULTIPLY"))
    col = nb.scale(col, nb.math("SUBTRACT", 1.0, nb.math("MULTIPLY", bio, 0.35)))
    # 剝落：牆面上緣 15 cm 與頂部前緣，不規則亮塊、邊緣銳利
    sp_shape = nb.mapr(nb.noise(pos, 3.0, 8.0, 0.7, (1.0, 1.0, 2.2)), 0.58, 0.60)
    sp_zone = nb.math("MULTIPLY", nb.mapr(z, FACE_H - 0.20, FACE_H - 0.06), face)
    sp_zone = nb.math("MAXIMUM", sp_zone, nb.math("MULTIPLY", nb.mapr(z, FACE_H - 0.03, FACE_H - 0.005), nb.mapr(y, -0.25, -0.10, 0.0, 1.0)))
    spall = nb.math("MULTIPLY", sp_shape, sp_zone)
    sp_col = nb.mix(nb.mapr(nb.noise(pos, 12.0), 0.3, 0.7), tuple(v * 0.8 for v in SPALL_ALBEDO), SPALL_ALBEDO)
    col = nb.mix(spall, col, sp_col)
    # 接縫兩側髒
    seg = SEG_LEN - JOINT
    d = nb.math("MINIMUM", x, nb.math("SUBTRACT", seg, x))
    jd = nb.math("MULTIPLY", nb.mapr(d, 0.0, 0.07, 1.0, 0.0), 0.45)
    col = nb.scale(col, nb.math("SUBTRACT", 1.0, jd))
    # 頂面：灰塵較亮、外側面雨痕
    col = nb.scale(col, nb.math("ADD", 1.0, nb.math("MULTIPLY", top, 0.25)))
    col = nb.scale(col, nb.math("SUBTRACT", 1.0, nb.math("MULTIPLY", outer, nb.math("MULTIPLY", streak, 0.35))))
    # 底部柏油接觸處、輪胎濺污
    col = nb.scale(col, nb.math("SUBTRACT", 1.0, nb.math("MULTIPLY", nb.mapr(z, 0.0, 0.12, 1.0, 0.0), 0.30)))
    L(col, bsdf.inputs["Base Color"])
    rr = nb.mapr(t["rough"].outputs["Color"], 0.0, 1.0, 0.78, 0.98)
    L(nb.math("ADD", rr, nb.math("MULTIPLY", spall, -0.08), clamp=True), bsdf.inputs["Roughness"])
    nm = N("ShaderNodeNormalMap")
    nm.uv_map = "UVMap"
    L(t["nor_gl"].outputs["Color"], nm.inputs["Color"])
    bp = N("ShaderNodeBump")                      # 剝落處凹下去一點
    bp.inputs["Distance"].default_value = 0.004
    L(nb.math("SUBTRACT", 1.0, spall), bp.inputs["Height"])
    L(nm.outputs["Normal"], bp.inputs["Normal"])
    L(bp.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def paint_mat(variant=None):
    """鋼管與支架的灰漆（使用者照片量：管頂 sRGB (178,185,191)、支架正面 (104~120,114~130,121~139)，帶藍的淺灰）。
    三種候選：
      A 緞面：乾淨、半光澤
      B 粉化舊漆：霧面、斑駁、頂面粉白、下側與凹處積垢、小黑點
      C 橘皮漆：半光澤＋漆面橘皮凹凸"""
    v = variant or PAINT_VARIANT
    m, nt, bsdf, nb = new_mat(f"PP_Paint_{v}")
    N, L = nb.N, nb.L
    tc, geo = N("ShaderNodeTexCoord"), N("ShaderNodeNewGeometry")
    pos = tc.outputs["Object"]
    sn = N("ShaderNodeSeparateXYZ")
    L(geo.outputs["Normal"], sn.inputs[0])
    under = nb.mapr(sn.outputs[2], 0.1, -0.7)
    up = nb.mapr(sn.outputs[2], 0.3, 0.9)
    ao = N("ShaderNodeAmbientOcclusion")
    ao.inputs["Distance"].default_value = 0.03
    cav = nb.mapr(ao.outputs["AO"], 0.9, 0.4)
    col = PAINT_SOCK(nb)
    if v == "A":
        dirt = nb.math("MULTIPLY", cav, 0.3)
        rough = nb.math("ADD", 0.32, nb.math("MULTIPLY", dirt, 0.3))
    elif v == "B":
        blot = nb.mapr(nb.noise(pos, 5.0, 6.0, 0.6), 0.3, 0.7, 0.88, 1.08)
        col = nb.scale(col, blot)
        col = nb.mix(nb.math("MULTIPLY", up, 0.35), col, (0.36, 0.37, 0.38))           # 頂面粉化變白
        dirt = nb.math("MAXIMUM", nb.math("MULTIPLY", under, 0.40), nb.math("MULTIPLY", cav, 0.65))
        speck = nb.mapr(nb.noise(pos, 140.0, 2.0, 0.5), 0.70, 0.74)                 # 小黑點
        dirt = nb.math("MAXIMUM", dirt, nb.math("MULTIPLY", speck, 0.6))
        rough = nb.math("ADD", 0.62, nb.math("MULTIPLY", dirt, 0.25))
    else:
        dirt = nb.math("MAXIMUM", nb.math("MULTIPLY", under, 0.3), nb.math("MULTIPLY", cav, 0.45))
        rough = nb.math("ADD", 0.30, nb.math("MULTIPLY", dirt, 0.3))
        bp = N("ShaderNodeBump")
        bp.inputs["Strength"].default_value = 0.12
        bp.inputs["Distance"].default_value = 0.0004
        L(nb.noise(pos, 700.0, 2.0, 0.5), bp.inputs["Height"])
        L(bp.outputs["Normal"], bsdf.inputs["Normal"])
    col = nb.mix(dirt, col, (0.07, 0.075, 0.075))
    L(col, bsdf.inputs["Base Color"])
    L(rough, bsdf.inputs["Roughness"])
    return m

def PAINT_SOCK(nb):
    n = nb.N("ShaderNodeRGB")
    n.outputs[0].default_value = PAINT + (1.0,)
    return n.outputs[0]


def grate_mat():
    m, nt, bsdf, nb = new_mat("PP_GrateSteel")
    tc = nb.N("ShaderNodeTexCoord")
    rust = nb.mapr(nb.noise(tc.outputs["Object"], 25.0, 6.0, 0.7), 0.45, 0.7)
    col = nb.mix(rust, GRATE_COL, (0.09, 0.05, 0.03))
    nb.L(col, bsdf.inputs["Base Color"])
    bsdf.inputs["Metallic"].default_value = 0.5
    bsdf.inputs["Roughness"].default_value = 0.75
    return m


def void_mat():
    m, nt, bsdf, nb = new_mat("PP_Void")
    bsdf.inputs["Base Color"].default_value = (0.004, 0.004, 0.004, 1)
    bsdf.inputs["Roughness"].default_value = 1.0
    return m


def disc_mat():
    """圓形蓋板：較新的預鑄混凝土，邊緣一圈黑垢。"""
    m, nt, bsdf, nb = new_mat("PP_Disc")
    tc = nb.N("ShaderNodeTexCoord")
    t = tex_set(nt, nb, CONC_TEX_DIR, CONC_TEX[0], 1.2, tc.outputs["UV"], ("diff", "nor_gl"))
    col = albedo_gain(nb, t["diff"], DISC_ALBEDO)
    sep = nb.N("ShaderNodeSeparateXYZ")
    nb.L(tc.outputs["Object"], sep.inputs[0])
    r = nb.math("SQRT", nb.math("ADD", nb.math("POWER", sep.outputs[0], 2.0), nb.math("POWER", sep.outputs[1], 2.0)))
    edge = nb.mapr(r, DISC_D / 2 - 0.06, DISC_D / 2, 0.0, 0.55)
    streak = nb.mapr(nb.noise(tc.outputs["Object"], 1.0, 5.0, 0.6, (8.0, 0.5, 8.0)), 0.4, 0.65, 0.0, 0.4)
    col = nb.scale(col, nb.math("SUBTRACT", 1.0, nb.math("MAXIMUM", edge, streak)))
    nb.L(col, bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.85
    nm = nb.N("ShaderNodeNormalMap")
    nb.L(t["nor_gl"].outputs["Color"], nm.inputs["Color"])
    nb.L(nm.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def asphalt_mat():
    """跟建造場景同一組柏油參數（反照率 0.095、粗糙 0.82–1.0、高光 0.25）。"""
    m, nt, bsdf, nb = new_mat("PP_Asphalt")
    tc = nb.N("ShaderNodeTexCoord")
    t = tex_set(nt, nb, ASPH_TEX_DIR, "asphalt_02_nocrack", 2.0, tc.outputs["Object"])
    col = albedo_gain(nb, t["diff"], (0.093 * 0.095 / 0.1, 0.102 * 0.095 / 0.1, 0.105 * 0.095 / 0.1))
    nb.L(col, bsdf.inputs["Base Color"])
    nb.L(nb.mapr(t["rough"].outputs["Color"], 0.0, 1.0, 0.82, 1.0), bsdf.inputs["Roughness"])
    bsdf.inputs["Specular IOR Level"].default_value = 0.25
    nm = nb.N("ShaderNodeNormalMap")
    nb.L(t["nor_gl"].outputs["Color"], nm.inputs["Color"])
    nb.L(nm.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def flat_mat(name, c, rough=0.9):
    m, nt, bsdf, nb = new_mat(name)
    bsdf.inputs["Base Color"].default_value = c + (1,)
    bsdf.inputs["Roughness"].default_value = rough
    return m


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


def sv_cam(name, heading, t, vfov):
    cd = bpy.data.cameras.new(name)
    cd.sensor_fit = "VERTICAL"
    cd.sensor_height = 24.0
    cd.lens = 12.0 / math.tan(math.radians(vfov / 2))
    cd.clip_end = 2000
    ob = bpy.data.objects.new(name, cd)
    ob.location = (0.0, SV_FACE_DIST, SV_CAM_H)
    rel = heading - ROAD_BEARING
    ob.rotation_euler = (math.radians(t), 0, math.radians(-rel - 90))
    return link(ob)


def cam(name, loc, target, lens=35, ortho=None):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    cd.clip_start = 0.02
    if ortho:
        cd.type, cd.ortho_scale = "ORTHO", ortho
    ob = bpy.data.objects.new(name, cd)
    ob.location = loc
    d = np.array(target, float) - np.array(loc, float)
    ob.rotation_euler = (math.atan2(math.hypot(d[0], d[1]), -d[2]), 0, math.atan2(d[1], d[0]) - math.pi / 2)
    return link(ob)


def render(c, fname, res=(800, 485), samples=96):
    sc = bpy.context.scene
    sc.camera = c
    c["res"] = list(res)          # 給網頁匯出用：這台相機對應的算圖解析度與檔名
    c["ref_render"] = fname
    sc.cycles.samples = samples
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.filepath = os.path.join(RENDERS, fname)
    bpy.ops.render.render(write_still=True)
    print("rendered", sc.render.filepath)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.use_denoising = True
    sc.view_settings.view_transform = "AgX"
    world_overcast()

    if MAT_LAYER >= 1:
        conc, paint, grate, void, disc = nj_concrete_mat(), paint_mat(), grate_mat(), void_mat(), disc_mat()
        asph, line = asphalt_mat(), flat_mat("PP_Line", (0.62, 0.62, 0.60), 0.7)
        ground = flat_mat("PP_Trees", (0.035, 0.055, 0.03), 1.0)
    else:
        conc, paint, grate, void, disc = clay("C1"), clay("C2", 0.5), clay("C3", 0.1), clay("C4", 0.01), clay("C5", 0.4)
        asph, line, ground = clay("C6", 0.1), clay("C7", 0.6), clay("C8", 0.05)

    # 護牆段
    seg_me = segment_mesh()
    seg_me.materials.append(conc)
    coll = bpy.data.collections.new("Parapet")
    sc.collection.children.link(coll)
    rng = np.random.default_rng(3)
    for k in range(N_SEG):
        ob = bpy.data.objects.new(f"PP_Segment.{k:03d}", seg_me)
        ob.location = (SEG_START + k * SEG_LEN + JOINT / 2, rng.uniform(-SEG_JITTER, SEG_JITTER), 0)
        add_bevel(ob, BEVEL, 3, 20)
        link(ob, coll)

    # 支架、鋼管
    br, zp = bracket_mesh(paint, None, conc)
    br_me = br.data
    bpy.data.objects.remove(br)
    xs = [SEG_START + k * SEG_LEN + BRACKET_X0 + j * BRACKET_STEP for k in range(N_SEG) for j in range(2)]
    for i, x in enumerate(xs):
        o = bpy.data.objects.new(f"PP_Bracket.{i:03d}", br_me)
        o.location = (x, 0, 0)
        link(o, coll)
    x0, x1 = SEG_START, SEG_START + N_SEG * SEG_LEN
    # 鋼管：每支支架旁一條縫，縫與縫之間一節；管端面給深色（看進縫裡是暗的）
    cuts = [x0] + [x + JOINT_OFF for x in xs] + [x1]
    for i in range(len(cuts) - 1):
        a, b = cuts[i] + (PIPE_JOINT / 2 if i else 0), cuts[i + 1] - (PIPE_JOINT / 2 if i < len(cuts) - 2 else 0)
        if b - a < 0.05:
            continue
        p = cylinder(f"PP_Pipe.{i:03d}", PIPE_D / 2, b - a, "x", ((a + b) / 2, -RAIL_O, zp), 48, paint)
        for poly in p.data.polygons:
            poly.use_smooth = abs(poly.normal.z) < 0.9
        add_bevel(p, 0.004, 3, 40)     # 管端圓角，縫看起來是 V 形細線
        link(p, coll)
        bpy.context.scene.collection.objects.unlink(p)
    # 排水
    for k in (DISC_SEGS if DRAINS else ()):
        drain_objects(SEG_START + k * SEG_LEN + DISC_X, grate, void, disc)

    # 路面、標線、背景
    asp = mesh_ob("Road", [(-60, 0, 0), (60, 0, 0), (60, 25, 0), (-60, 25, 0)], [(0, 1, 2, 3)], asph)
    mesh_ob("EdgeLine", [(-60, 0.85, 0.002), (60, 0.85, 0.002), (60, 1.0, 0.002), (-60, 1.0, 0.002)], [(0, 1, 2, 3)], line)
    for xd in np.arange(-60, 60, 10.0):
        y0 = 1.0 + 3.75 - 0.075
        mesh_ob("Dash", [(xd, y0, 0.002), (xd + 4, y0, 0.002), (xd + 4, y0 + 0.15, 0.002), (xd, y0 + 0.15, 0.002)], [(0, 1, 2, 3)], line)
    mesh_ob("Below", [(-400, -2, -14), (400, -2, -14), (400, -600, -14), (-400, -600, -14)], [(0, 1, 2, 3)], ground)

    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "bridge_parapet.blend"))

    # ---------- 算圖 ----------
    bx = xs[N_SEG]
    cam_front = cam("Cam_front", (bx - 0.03, 0.95, 1.15), (bx - 0.03, -0.27, 0.835), 50)        # 使用者正面照
    cam_obl = cam("Cam_oblique", (bx - 1.5, 0.08, 1.05), (bx, -0.27, 0.82), 70)               # 使用者斜看照
    if PAINTCAND:
        for v in ("A", "B", "C"):
            pm = paint_mat(v)
            for o in bpy.data.objects:
                if o.type == "MESH":
                    for slot in o.material_slots:
                        if slot.material and slot.material.name.startswith("PP_Paint"):
                            slot.material = pm
            for o in bpy.data.meshes:
                for i, mt in enumerate(o.materials):
                    if mt and mt.name.startswith("PP_Paint"):
                        o.materials[i] = pm
            render(cam_front, f"{VERSION}_paint{v}_front.png", (658, 532))
            render(cam_obl, f"{VERSION}_paint{v}_oblique.png", (648, 351))
        return
    render(cam_front, f"{VERSION}_front.png", (658, 532))
    render(cam_obl, f"{VERSION}_oblique.png", (648, 351))
    shots = SHOTS if not QUICK else SHOTS[1:3]
    for name, ref, h, t, f in shots:
        render(sv_cam(f"Cam_{name}", h, t, f), f"{VERSION}_{name}.png")
    bx = xs[N_SEG]                    # 中間那支支架
    extra = [
        # 類似使用者特寫：斜看護牆與兩支支架
        (cam("Cam_close", (bx - 2.6, 1.6, 1.55), (bx + 0.5, -0.2, 0.75), 30), "close"),
        # 支架特寫（使用者 3.png 角度：沿路斜看孔口）
        (cam("Cam_bracket", (bx - 0.75, 0.25, 1.15), (bx, -RAIL_O, 0.82), 50), "bracket"),
        # 下：從橋外下方往上看外側面、橋面版底與滴水槽
        (cam("Cam_under", (bx + 3.0, -4.5, -2.2), (bx, -0.3, -0.3), 28), "under"),
        # 斷面
        (cam("Cam_profile", (x0 - 3, -0.1, 0.2), (x0, -0.1, 0.2), ortho=1.9), "profile"),
    ]
    for c, n in (extra if not QUICK else extra[:2]):
        render(c, f"{VERSION}_{n}.png", (800, 485) if n != "profile" else (700, 700))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "bridge_parapet.blend"))   # 再存一次，含所有相機


main()
