"""圓山段精細元件（w9）：路燈（照街景鵝頸臂）、樹與草（照舊專案基隆端做法）、河水。

路燈（街景 refs/spot01/10_中央路燈仰視、6_北高架放大）：
  - 中央分隔帶：圓錐鋼管立在中央護欄頂，頂端分岔成兩支鵝頸臂（Y 形），臂端扁平燈頭略上仰。
  - 高架外側：同款單臂，臂彎向橋面。
樹、草（只參考舊專案 web/render.js、web/world.js 基隆端）：
  - 葉叢貼圖：透明底幾千片橢圓葉，三層暗→中→亮橄欖綠；樹冠 = 橢球內一堆葉叢卡片，
    法向從樹冠中心往外（整團光影柔和像體積）。
  - 灌木 shrub：同一張葉子貼圖、14 片卡片。
  - 棕櫚：粗幹（底最粗）+ 16 片下垂羽狀葉（羽狀葉貼圖）。
  - 草地：基隆端草色 (0.30, 0.47, 0.15) 為基準，加深淺、枯黃斑。
水：Cycles 程序式河水（IOR 1.33 反射、沿流向拉長的多層波紋法線、混濁深綠褐底色）。
"""
import math
import os
import random

import bpy
import numpy as np
from mathutils import Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
TEX_DIR = os.path.join(HERE, "textures")
SEED = 11


# ====================================================================== 共用
def _mesh(name, v, f, mats, uv=None, normals=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(map(float, p)) for p in v], [], f)
    for m in mats:
        me.materials.append(m)
    if uv is not None:
        lay = me.uv_layers.new(name="UVMap")
        for poly in me.polygons:
            for li, vi in zip(poly.loop_indices, poly.vertices):
                lay.data[li].uv = uv[vi]
    if normals is not None:
        if hasattr(me, "use_auto_smooth"):
            me.use_auto_smooth = True
        loops = [normals[me.loops[i].vertex_index] for i in range(len(me.loops))]
        me.normals_split_custom_set(loops)
    me.update()
    return me


def _tube(v, f, path, radii, sides=12, ref=(1.0, 0.0, 0.0), cap=True):
    """沿折線掃圓管；ref 要跟所有切線垂直（燈臂都在 y-z 平面 → ref = x）。"""
    path = np.asarray(path, float)
    n = len(path)
    radii = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(radii)), radii)
    ref = np.asarray(ref, float)
    b0 = len(v)
    for i in range(n):
        t = path[min(i + 1, n - 1)] - path[max(i - 1, 0)]
        t /= np.linalg.norm(t)
        n1 = ref - np.dot(ref, t) * t
        if np.linalg.norm(n1) < 1e-6:
            n1 = np.array([0.0, 1.0, 0.0]) - t[1] * t
        n1 /= np.linalg.norm(n1)
        n2 = np.cross(t, n1)
        for k in range(sides):
            a = 2 * math.pi * k / sides
            v.append(path[i] + radii[i] * (math.cos(a) * n1 + math.sin(a) * n2))
    for i in range(n - 1):
        for k in range(sides):
            k2 = (k + 1) % sides
            a, b = b0 + i * sides, b0 + (i + 1) * sides
            f.append((a + k, a + k2, b + k2, b + k))
    if cap:
        f.append(tuple(b0 + k for k in range(sides))[::-1])
        f.append(tuple(b0 + (n - 1) * sides + k for k in range(sides)))


def _bezier(p0, p1, p2, p3, n=16):
    t = np.linspace(0, 1, n)[:, None]
    p0, p1, p2, p3 = map(np.asarray, (p0, p1, p2, p3))
    return (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3


def _ellipsoid(v, f, c, ax, ay, az, tilt, rings=6, segs=14):
    """扁平燈頭：長軸沿 y，繞 x 軸上仰 tilt（rad）。回傳底面那半的面索引起點。"""
    b0 = len(v)
    ct, st = math.cos(tilt), math.sin(tilt)
    pts = [(0, 0, -1)]
    for r in range(1, rings):
        th = math.pi * r / rings
        for s in range(segs):
            ph = 2 * math.pi * s / segs
            pts.append((math.sin(th) * math.cos(ph), math.sin(th) * math.sin(ph), -math.cos(th)))
    pts.append((0, 0, 1))
    for x, y, z in pts:
        x, y, z = x * ax, y * ay, z * az
        y, z = y * ct - z * st, y * st + z * ct
        v.append((c[0] + x, c[1] + y, c[2] + z))
    bottom = len(f)
    for s in range(segs):
        f.append((b0, b0 + 1 + (s + 1) % segs, b0 + 1 + s))
    for r in range(rings - 2):
        for s in range(segs):
            a = b0 + 1 + r * segs
            f.append((a + s, a + (s + 1) % segs, a + segs + (s + 1) % segs, a + segs + s))
    top = b0 + 1 + (rings - 1) * segs
    for s in range(segs):
        a = b0 + 1 + (rings - 2) * segs
        f.append((a + s, a + (s + 1) % segs, top))
    return bottom, bottom + segs          # 底部扇形 = 燈罩（透鏡）


# ====================================================================== 路燈
LAMPS = {
    #          底高   分岔高  臂端高  臂伸出  桿底半徑 桿頂半徑 臂半徑
    "median": (0.81, 10.6, 12.0, 2.5, 0.120, 0.075, 0.055),   # 中央護欄頂（街景仰視圖）
    "edge":   (0.55, 9.3, 10.5, 2.2, 0.110, 0.070, 0.050),    # 主線外側
    "viaduct": (0.0, 8.9, 10.0, 2.2, 0.100, 0.065, 0.048),    # 高架外側護欄頂（物件放在護欄頂；高度沿用 m2 比對過的 10 m）
}


def lamp_materials():
    M = bpy.data.materials
    if "Lamp_Pole_Galv" in M:
        return M["Lamp_Pole_Galv"], M["Lamp_Head_Shell"], M["Lamp_Lens"]
    pole = M.new("Lamp_Pole_Galv")              # 街景：淺灰鍍鋅、霧面
    pole.use_nodes = True
    p = pole.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (0.42, 0.43, 0.43, 1)
    p.inputs["Metallic"].default_value = 0.55
    p.inputs["Roughness"].default_value = 0.45
    shell = M.new("Lamp_Head_Shell")
    shell.use_nodes = True
    p = shell.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (0.36, 0.37, 0.38, 1)
    p.inputs["Metallic"].default_value = 0.3
    p.inputs["Roughness"].default_value = 0.4
    lens = M.new("Lamp_Lens")                   # 白天不亮：霧白壓克力
    lens.use_nodes = True
    p = lens.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (0.75, 0.75, 0.72, 1)
    p.inputs["Roughness"].default_value = 0.25
    return pole, shell, lens


def lamp_mesh(kind):
    """本地座標：x 沿路、臂往 +y（median 往 ±y）、z 上。"""
    name = f"Lamp_{kind}_swan"
    if name in bpy.data.meshes:
        return bpy.data.meshes[name]
    z0, zs, zt, reach, r0, r1, ra = LAMPS[kind]
    pole, shell, lens = lamp_materials()
    v, f = [], []
    # 底座法蘭 + 錐形桿
    _tube(v, f, [(0, 0, z0), (0, 0, z0 + 0.03)], [0.22, 0.22], 16)
    _tube(v, f, np.linspace((0, 0, z0), (0, 0, zs), 8), [r0, r1], 16)
    n_pole = len(f)
    heads = []
    for sg in ((+1, -1) if kind == "median" else (+1,)):
        arm = _bezier((0, 0, zs - 0.3), (0, 0, zs + 0.75), (0, sg * reach * 0.38, zt + 0.02),
                      (0, sg * reach, zt + 0.10), 18)
        _tube(v, f, arm, [r1 * 0.95, ra], 12)
        heads.append((arm[-1], sg))
    n_arm = len(f)
    lens_faces = []
    for (end, sg) in heads:
        c = (end[0], end[1] + sg * 0.32, end[2] + 0.01)
        a, b = _ellipsoid(v, f, c, 0.17, 0.42, 0.075, sg * math.radians(6))
        lens_faces += list(range(a, b))
    me = _mesh(name, v, f, [pole, shell, lens])
    for i, poly in enumerate(me.polygons):
        poly.material_index = 0 if i < n_arm else (2 if i in lens_faces else 1)
        poly.use_smooth = True
    return me


# ====================================================================== 貼圖（照舊專案程式畫的葉叢、羽狀葉、樹皮）
def _rng(seed):
    s = [seed & 0xFFFFFFFF]

    def R():
        s[0] = (s[0] * 1664525 + 1013904223) & 0xFFFFFFFF
        return s[0] / 4294967296
    return R


def _hsl(h, s, l):
    import colorsys
    return colorsys.hls_to_rgb(h / 360, l / 100, s / 100)


def _ellipse(img, x, y, a, b, ang, col, alpha=1.0):
    H, W = img.shape[:2]
    r = int(max(a, b)) + 1
    x0, x1, y0, y1 = max(int(x) - r, 0), min(int(x) + r + 1, W), max(int(y) - r, 0), min(int(y) + r + 1, H)
    if x0 >= x1 or y0 >= y1:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1]
    dx, dy = xx - x, yy - y
    c, s = math.cos(ang), math.sin(ang)
    u, w = dx * c + dy * s, -dx * s + dy * c
    m = np.clip(   # 邊緣 1/3 柔和
(1 - np.sqrt((u / a) ** 2 + (w / b) ** 2)) * 3, 0, 1) * alpha
    reg = img[y0:y1, x0:x1]
    for ch in range(3):
        reg[..., ch] = reg[..., ch] * (1 - m) + col[ch] * m
    reg[..., 3] = np.maximum(reg[..., 3], m)


def _save(name, img):
    os.makedirs(TEX_DIR, exist_ok=True)
    path = os.path.join(TEX_DIR, name)
    H, W = img.shape[:2]
    im = bpy.data.images.new(name, W, H, alpha=True)
    lin = img.copy()
    lin[..., :3] = np.where(lin[..., :3] <= 0.04045, lin[..., :3] / 12.92, ((lin[..., :3] + 0.055) / 1.055) ** 2.4)
    im.pixels = lin[::-1].ravel()                # Blender 原點在左下；像素以線性存
    im.filepath_raw = path
    im.file_format = "PNG"
    im.save()
    bpy.data.images.remove(im)
    return path


def leaf_texture():
    """render.js LEAF_TEX：512²，14 個葉團，三層 1500/1200/650 片葉（暗→亮橄欖綠）。"""
    S = 512
    img = np.zeros((S, S, 4), np.float32)
    R = _rng(12345)
    CL = [(S / 2, S / 2, S * 0.3)]
    for _ in range(13):
        a, r = R() * 6.28, math.sqrt(R()) * S * 0.26
        CL.append((S / 2 + math.cos(a) * r, S / 2 + math.sin(a) * r, S * (0.14 + R() * 0.1)))
    for n, l0, l1, sat in ((1500, 9, 17, 38), (1200, 14, 24, 42), (650, 21, 32, 46)):
        for _ in range(n):
            cl = CL[int(R() * len(CL))]
            a, r = R() * 6.28, R() ** 0.7 * cl[2]
            x, y = cl[0] + math.cos(a) * r, cl[1] + math.sin(a) * r
            if math.hypot(x - S / 2, y - S / 2) > S * 0.47:
                continue
            hue, lt = 74 + R() * 30, l0 + R() * (l1 - l0)
            _ellipse(img, x, y, 9 + R() * 9, 4 + R() * 3.5, R() * 6.28, _hsl(hue, sat + R() * 12, lt))
    return _save("leaf_cluster.png", img)


def palm_texture():
    """world.js matPalm：128x512 羽狀葉（中肋 + 兩側細長小葉），透明底。"""
    W, H = 128, 512
    img = np.zeros((H, W, 4), np.float32)
    R = _rng(4242)

    def stroke(pts, wdt, col):
        pts = np.asarray(pts)
        for i in range(len(pts) - 1):
            d = np.linalg.norm(pts[i + 1] - pts[i])
            for t in np.linspace(0, 1, max(int(d / 1.5), 2)):
                p = pts[i] * (1 - t) + pts[i + 1] * t
                _ellipse(img, p[0], p[1], wdt / 2 + 0.5, wdt / 2 + 0.5, 0, col)

    def quad(p0, c, p1, n=10):
        t = np.linspace(0, 1, n)[:, None]
        return (1 - t) ** 2 * np.array(p0) + 2 * (1 - t) * t * np.array(c) + t ** 2 * np.array(p1)
    for y in range(16, 504, 5):
        L = 60 * math.sin(math.pi * y / 512) + 8
        g = 60 + R() * 45
        col = (g * 0.6 / 255, (g + 35) / 255, g * 0.3 / 255)
        for sd in (-1, 1):
            stroke(quad((64, y), (64 + sd * L * 0.6, y - 6), (64 + sd * L, y + 16)), 4, col)
    stroke(quad((64, 512), (66, 250), (64, 0), 30), 5, (0x5b / 255, 0x6b / 255, 0x2a / 255))
    return _save("palm_frond.png", img)


def bark_texture():
    W, H = 64, 256
    img = np.zeros((H, W, 4), np.float32)
    img[..., :3] = (0x4a / 255, 0x3d / 255, 0x31 / 255)
    img[..., 3] = 1
    R = _rng(777)
    for _ in range(160):
        g = (40 + R() * 50) / 255
        x, y, w, h = int(R() * W), int(R() * H), 1 + int(R() * 3), 10 + int(R() * 50)
        img[y:y + h, x:x + w, :3] = img[y:y + h, x:x + w, :3] * 0.45 + np.array([g + 20 / 255, g + 10 / 255, g]) * 0.55
    return _save("bark.png", img)


def _img_mat(name, path, alpha=True, rough=0.82, translucent=0.0, uv_scale=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = bpy.data.images.load(path, check_existing=True)
    t.interpolation = "Smart" if hasattr(t, "interpolation") else t.interpolation
    if uv_scale:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = uv_scale
        nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
        nt.links.new(mp.outputs[0], t.inputs["Vector"])
    col_out = t.outputs["Color"]
    if alpha:                                   # 舊專案是即時算圖的直射光；Cycles 陰天要提亮才對到街景樹林 (~60,75,45 sRGB)
        hsv = nt.nodes.new("ShaderNodeHueSaturation")
        hsv.inputs["Value"].default_value = 1.9
        hsv.inputs["Saturation"].default_value = 0.9
        nt.links.new(t.outputs["Color"], hsv.inputs["Color"])
        col_out = hsv.outputs["Color"]
    nt.links.new(col_out, p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = rough
    if alpha:
        nt.links.new(t.outputs["Alpha"], p.inputs["Alpha"])
        if hasattr(m, "blend_method"):
            m.blend_method = "CLIP"
        if hasattr(m, "surface_render_method"):
            m.surface_render_method = "DITHERED"
    if translucent:                             # 陰天背光的葉子透一點光
        out = nt.nodes["Material Output"]
        tr = nt.nodes.new("ShaderNodeBsdfTranslucent")
        nt.links.new(col_out, tr.inputs["Color"])
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.inputs["Fac"].default_value = translucent
        nt.links.new(p.outputs[0], mix.inputs[1])
        nt.links.new(tr.outputs[0], mix.inputs[2])
        tp = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix2 = nt.nodes.new("ShaderNodeMixShader")      # 透明部分還是要透明
        nt.links.new(t.outputs["Alpha"], mix2.inputs["Fac"])
        nt.links.new(tp.outputs[0], mix2.inputs[1])
        nt.links.new(mix.outputs[0], mix2.inputs[2])
        nt.links.new(mix2.outputs[0], out.inputs["Surface"])
    return m


def veg_materials():
    M = bpy.data.materials
    if "Veg_Leaf" in M:
        return dict(leaf=M["Veg_Leaf"], palm=M["Veg_Palm"], bark=M["Veg_Bark"], palmT=M["Veg_PalmTrunk"])
    leaf = _img_mat("Veg_Leaf", leaf_texture(), True, 0.82, translucent=0.25)
    palm = _img_mat("Veg_Palm", palm_texture(), True, 0.8, translucent=0.2)
    bark = _img_mat("Veg_Bark", bark_texture(), False, 0.95, uv_scale=(1, 3, 1))
    pt = M.new("Veg_PalmTrunk")                 # world.js matPalmTrunk 灰褐色
    pt.use_nodes = True
    p = pt.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (0.42, 0.38, 0.31, 1)
    p.inputs["Roughness"].default_value = 0.95
    return dict(leaf=leaf, palm=palm, bark=bark, palmT=pt)


# ====================================================================== 樹、灌木、棕櫚（網格）
def _cards(v, f, uv, nrm, R, cx, cy, cz, rh, rv, n, size_k):
    """world.js shrub 的做法：橢球內 n 片葉叢卡片，法向 = 從中心往外（+0.3 上）。"""
    for _ in range(n):
        d = np.array([R() * 2 - 1, R() * 2 - 1, R() * 1.6 - 0.6])
        d /= (np.linalg.norm(d) or 1)
        rr = 0.25 + 0.5 * math.sqrt(R())
        pc = np.array([cx + d[0] * rh * rr, cy + d[1] * rh * rr, cz + d[2] * rv * rr])
        sz = (0.9 + R() * 0.4) * (rh + rv) * size_k
        nm = d + np.array([R() - 0.5, R() - 0.5, R() - 0.5])
        nm /= (np.linalg.norm(nm) or 1)
        ref = np.array([1.0, 0, 0]) if abs(nm[2]) > 0.9 else np.array([0, 0, 1.0])
        t1 = np.cross(nm, ref)
        t1 /= np.linalg.norm(t1)
        t2 = np.cross(nm, t1)
        b0 = len(v)
        for cu, cv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            p = pc + (t1 * cu + t2 * cv) * sz / 2
            v.append(p)
            uv.append(((cu + 1) / 2, (cv + 1) / 2))
            r = np.array([(p[0] - cx) / rh, (p[1] - cy) / rh, (p[2] - cz) / rv + 0.3])
            nrm.append(tuple(r / (np.linalg.norm(r) or 1)))
        f.append((b0, b0 + 1, b0 + 2, b0 + 3))


def tree_mesh(k, H):
    """闊葉樹：樹幹 + 3 支主枝 + 樹冠（約 90 片葉叢卡片，分 3 團讓輪廓不規則）。"""
    name = f"Veg_Tree_{k}"
    if name in bpy.data.meshes:
        return bpy.data.meshes[name]
    mt = veg_materials()
    R = _rng(1000 + k * 77)
    tv, tf = [], []
    zc = H * 0.58
    _tube(tv, tf, [(0, 0, -0.3), (0, 0, H * 0.25), (0.1, 0, H * 0.45)], [0.022 * H, 0.016 * H, 0.012 * H], 8,
          ref=(0, 1, 0))
    for j in range(3):
        a = j * 2.1 + R()
        _tube(tv, tf, [(0.1, 0, H * 0.42), (math.cos(a) * H * 0.12, math.sin(a) * H * 0.12, H * 0.6),
                       (math.cos(a) * H * 0.2, math.sin(a) * H * 0.2, H * 0.72)],
              [0.01 * H, 0.006 * H, 0.003 * H], 6, ref=(-math.sin(a), math.cos(a), 0))
    lv, lf, luv, ln = [], [], [], []
    rh, rv = H * 0.40, H * 0.36                 # 街景：台北河岸闊葉樹冠寬、壓低，幾乎看不到樹幹
    _cards(lv, lf, luv, ln, R, 0, 0, zc, rh, rv, 80, 0.48)
    for j in range(5):                          # 旁邊幾團（不規則外形）
        a = j * 1.26 + R()
        _cards(lv, lf, luv, ln, R, math.cos(a) * rh * 0.6, math.sin(a) * rh * 0.6, zc - rv * 0.25 + R() * rv * 0.4,
               rh * 0.55, rv * 0.55, 18, 0.5)
    v = tv + lv
    f = tf + [tuple(i + len(tv) for i in q) for q in lf]
    uv = [(0.0, 0.0)] * len(tv) + luv
    # 樹幹法向：網格自己的（用水平往外近似）；葉子：從樹冠中心往外
    nrm = []
    for p in tv:
        q = np.array([p[0], p[1], 0.0])
        nrm.append(tuple(q / (np.linalg.norm(q) or 1)) if np.linalg.norm(q) > 1e-4 else (0, 0, 1))
    nrm += ln
    me = _mesh(name, v, f, [mt["bark"], mt["leaf"]], uv=uv, normals=nrm)
    for i, poly in enumerate(me.polygons):
        poly.material_index = 0 if i < len(tf) else 1
    return me


def shrub_mesh(k, rh, rv):
    name = f"Veg_Shrub_{k}"
    if name in bpy.data.meshes:
        return bpy.data.meshes[name]
    mt = veg_materials()
    R = _rng(500 + k * 31)
    v, f, uv, nrm = [], [], [], []
    _cards(v, f, uv, nrm, R, 0, 0, rv * 0.95, rh, rv, 14, 0.48)
    return _mesh(name, v, f, [mt["leaf"]], uv=uv, normals=nrm)


def palm_mesh(k):
    """world.js 棕櫚：H 2.8–3.7 m（基隆端分隔島）；這裡圓山公園的大王椰子類放大 ×2.4。"""
    name = f"Veg_Palm_{k}"
    if name in bpy.data.meshes:
        return bpy.data.meshes[name]
    mt = veg_materials()
    R = _rng(900 + k * 13)
    S = 2.4
    H = (2.8 + R() * 0.9) * S
    tv, tf = [], []
    _tube(tv, tf, [(0, 0, -0.3), (0, 0, H * 0.25), (0, 0, H)], [0.24 * S * 0.6, 0.17 * S * 0.6, 0.11 * S * 0.6], 10,
          ref=(0, 1, 0))
    fv, ff, fuv = [], [], []
    for j in range(16):                         # 16 片下垂羽狀葉，每片 3 段彎下去
        a = j / 16 * math.pi * 2 + R() * 0.3
        L = (1.4 + R() * 0.5) * S
        dx, dy = math.cos(a), math.sin(a)
        droop = 0.2 + R() * 0.7
        px, py = -dy * 0.24 * S, dx * 0.24 * S
        b0 = len(fv)
        for q in range(4):
            t = q / 3
            hx, hy = dx * L * 0.9 * t, dy * L * 0.9 * t
            hz = H + 0.3 * S * math.sin(t * math.pi * 0.6) - droop * L * 0.7 * t * t
            w = 0.3 + 0.7 * math.sin(math.pi * min(t + 0.15, 1.0))
            fv += [(hx + px * w, hy + py * w, hz), (hx - px * w, hy - py * w, hz)]
            fuv += [(0, 1 - t), (1, 1 - t)]
        for q in range(3):
            a0 = b0 + q * 2
            ff.append((a0, a0 + 1, a0 + 3, a0 + 2))
    v = tv + fv
    f = tf + [tuple(i + len(tv) for i in q) for q in ff]
    uv = [(0.0, 0.0)] * len(tv) + fuv
    me = _mesh(name, v, f, [mt["palmT"], mt["palm"]], uv=uv)
    for i, poly in enumerate(me.polygons):
        poly.material_index = 0 if i < len(tf) else 1
        poly.use_smooth = i < len(tf)
    return me


# ====================================================================== 草地、河水
def grass_material(m):
    """基隆端草色 (0.30, 0.47, 0.15) 為基準；陰天壓暗，加深淺斑塊與枯黃斑（大尺度）＋細碎變化。"""
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(p.outputs[0], out.inputs["Surface"])
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    n1 = nt.nodes.new("ShaderNodeTexNoise")
    n1.inputs["Scale"].default_value = 0.02
    n1.inputs["Detail"].default_value = 6
    n2 = nt.nodes.new("ShaderNodeTexNoise")
    n2.inputs["Scale"].default_value = 0.004
    n2.inputs["Detail"].default_value = 3
    n3 = nt.nodes.new("ShaderNodeTexNoise")
    n3.inputs["Scale"].default_value = 3.0
    n3.inputs["Detail"].default_value = 8
    for n in (n1, n2, n3):
        nt.links.new(geo.outputs["Position"], n.inputs["Vector"])
    base = (0.30, 0.47, 0.15)
    dark = tuple(c * 0.30 for c in base)
    lite = tuple(c * 0.50 for c in base)
    dry = (0.20, 0.18, 0.09)
    r1 = nt.nodes.new("ShaderNodeValToRGB")
    r1.color_ramp.elements[0].color = dark + (1,)
    r1.color_ramp.elements[1].color = lite + (1,)
    r1.color_ramp.elements[0].position, r1.color_ramp.elements[1].position = 0.35, 0.65
    nt.links.new(n1.outputs["Fac"], r1.inputs["Fac"])
    r2 = nt.nodes.new("ShaderNodeMapRange")
    r2.inputs["From Min"].default_value, r2.inputs["From Max"].default_value = 0.55, 0.7
    nt.links.new(n2.outputs["Fac"], r2.inputs["Value"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(r2.outputs["Result"], mix.inputs["Factor"])
    nt.links.new(r1.outputs["Color"], mix.inputs[6])
    mix.inputs[7].default_value = dry + (1,)
    fine = nt.nodes.new("ShaderNodeMapRange")
    fine.inputs["To Min"].default_value, fine.inputs["To Max"].default_value = 0.8, 1.15
    nt.links.new(n3.outputs["Fac"], fine.inputs["Value"])
    mul = nt.nodes.new("ShaderNodeVectorMath")
    mul.operation = "SCALE"
    nt.links.new(mix.outputs[2], mul.inputs[0])
    nt.links.new(fine.outputs["Result"], mul.inputs["Scale"])
    nt.links.new(mul.outputs[0], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = 0.97
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.4
    nt.links.new(n3.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs[0], p.inputs["Normal"])


def water_material(m, flow_ang):
    """河水：IOR 1.33 菲涅耳反射（天空倒影）、混濁深綠褐（基隆河）、沿流向拉長的三層波紋。"""
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(p.outputs[0], out.inputs["Surface"])
    p.inputs["Base Color"].default_value = (0.030, 0.042, 0.036, 1)
    p.inputs["Roughness"].default_value = 0.035
    p.inputs["IOR"].default_value = 1.33
    for nm in ("Specular IOR Level", "Specular"):
        if nm in p.inputs:
            p.inputs[nm].default_value = 0.5
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    rot = nt.nodes.new("ShaderNodeMapping")          # 世界座標轉到「沿流向」座標，流向拉長
    rot.inputs["Rotation"].default_value = (0, 0, -flow_ang)
    nt.links.new(geo.outputs["Position"], rot.inputs["Vector"])
    st = nt.nodes.new("ShaderNodeMapping")
    st.inputs["Scale"].default_value = (0.35, 1.0, 1.0)   # 本地 x = 流向 → 波紋沿流向拉長
    nt.links.new(rot.outputs[0], st.inputs["Vector"])
    hsum = None
    for sc, w, det in ((0.08, 0.55, 4), (0.6, 0.3, 6), (4.0, 0.15, 3)):
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = sc
        n.inputs["Detail"].default_value = det
        n.inputs["Roughness"].default_value = 0.6
        nt.links.new(st.outputs[0], n.inputs["Vector"])
        mm = nt.nodes.new("ShaderNodeMath")
        mm.operation = "MULTIPLY"
        mm.inputs[1].default_value = w
        nt.links.new(n.outputs["Fac"], mm.inputs[0])
        if hsum is None:
            hsum = mm
        else:
            ad = nt.nodes.new("ShaderNodeMath")
            ad.operation = "ADD"
            nt.links.new(hsum.outputs[0], ad.inputs[0])
            nt.links.new(mm.outputs[0], ad.inputs[1])
            hsum = ad
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    bump.inputs["Distance"].default_value = 0.08
    nt.links.new(hsum.outputs[0], bump.inputs["Height"])
    nt.links.new(bump.outputs[0], p.inputs["Normal"])


# ====================================================================== 基隆河（OSM relation 3298928 水域多邊形）
RIVER_REL = 3298928
_WATER = {}


def _clip_box(poly, c, R):
    """Sutherland–Hodgman：多邊形裁到以 c 為中心、半邊長 R 的正方形（整條河太長，只留附近）。"""
    pts = [tuple(p) for p in poly]
    if pts and pts[0] == pts[-1]:
        pts = pts[:-1]
    for ax, sgn in ((0, 1), (0, -1), (1, 1), (1, -1)):
        lim = c[ax] + sgn * R
        inside = lambda p: sgn * (p[ax] - lim) <= 0
        out = []
        for i, p in enumerate(pts):
            q = pts[i - 1]
            if inside(p):
                if not inside(q):
                    t = (lim - q[ax]) / (p[ax] - q[ax])
                    out.append((q[0] + t * (p[0] - q[0]), q[1] + t * (p[1] - q[1])))
                out.append(p)
            elif inside(q):
                t = (lim - q[ax]) / (p[ax] - q[ax])
                out.append((q[0] + t * (p[0] - q[0]), q[1] + t * (p[1] - q[1])))
        pts = out
        if not pts:
            break
    return np.array(pts, float)


def water_rings(pano, radius=1800.0):
    """osm/yuanshan_water_raw.json（Overpass out geom）→ 本地座標外環（只留街景點附近）。"""
    if "rings" in _WATER:
        return _WATER["rings"]
    import json
    import sys
    root = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
    sys.path.insert(0, os.path.join(root, "tools"))
    from osm_extract_yuanshan import to_tm2
    sec = json.load(open(os.path.join(root, "osm", "yuanshan_section_twd97.json"), encoding="utf-8"))
    ox, oy = sec["origin_tm2"]
    raw = json.load(open(os.path.join(root, "osm", "yuanshan_water_raw.json"), encoding="utf-8-sig"))
    rel = next(e for e in raw["elements"] if e["type"] == "relation" and e["id"] == RIVER_REL)
    segs = []
    for m in rel["members"]:
        if m.get("role") == "outer" and m.get("geometry"):
            segs.append([to_tm2(g["lat"], g["lon"]) for g in m["geometry"]])
    rings = []                                  # 把外環的 way 首尾接起來
    while segs:
        ring = segs.pop(0)
        changed = True
        while changed and ring[0] != ring[-1]:
            changed = False
            for i, sg in enumerate(segs):
                if sg[0] == ring[-1]:
                    ring += sg[1:]
                elif sg[-1] == ring[-1]:
                    ring += sg[::-1][1:]
                elif sg[-1] == ring[0]:
                    ring = sg[:-1] + ring
                elif sg[0] == ring[0]:
                    ring = sg[::-1][:-1] + ring
                else:
                    continue
                segs.pop(i)
                changed = True
                break
        r = _clip_box(np.array(ring, float) - (ox, oy), pano, radius)
        if len(r) >= 3:
            rings.append(np.vstack([r, r[:1]]))
    _WATER["rings"] = rings
    print(f"基隆河外環 {len(rings)} 個，點數 {[len(r) for r in rings]}")
    return rings


def in_water(pano, pts):
    """pts (N,2) → bool (N,)：射線法，任一外環內就算水。"""
    pts = np.atleast_2d(pts)
    inside = np.zeros(len(pts), bool)
    for r in water_rings(pano):
        x0, y0 = r[:-1, 0], r[:-1, 1]
        x1, y1 = r[1:, 0], r[1:, 1]
        for k in range(0, len(pts), 4096):
            px, py = pts[k:k + 4096, 0:1], pts[k:k + 4096, 1:2]
            c = ((y0 > py) != (y1 > py)) & (px < (x1 - x0) * (py - y0) / (y1 - y0 + 1e-12) + x0)
            inside[k:k + 4096] ^= (np.sum(c, axis=1) % 2 == 1)
    return inside


def dist_to_shore(pano, pts):
    pts = np.atleast_2d(pts)
    best = np.full(len(pts), 1e9)
    for r in water_rings(pano):
        a, b = r[:-1], r[1:]
        ab = b - a
        L2 = np.maximum(np.sum(ab * ab, 1), 1e-9)
        for k in range(0, len(pts), 256):
            p = pts[k:k + 256, None, :]
            t = np.clip(np.sum((p - a) * ab, 2) / L2, 0, 1)
            d = np.linalg.norm(p - (a + t[..., None] * ab), axis=2)
            best[k:k + 256] = np.minimum(best[k:k + 256], d.min(1))
    return best


def river_mesh(riv, pano, z):
    """把 background 的長方形河面換成 OSM 水域多邊形（物件變換歸零，頂點直接是本地座標）。"""
    v, f = [], []
    for r in water_rings(pano):
        r = r[:-1] if np.allclose(r[0], r[-1]) else r
        b = len(v)
        v += [(p[0], p[1], z) for p in r]
        f.append(tuple(range(b, b + len(r))))
    me = bpy.data.meshes.new("River_Keelung_OSM")
    me.from_pydata(v, [], f)
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.triangulate(bm, faces=bm.faces[:], ngon_method="EAR_CLIP")
    for fc in bm.faces:                         # 法線朝上
        if fc.normal.z < 0:
            fc.normal_flip()
    bm.to_mesh(me)
    bm.free()
    for m in riv.data.materials:
        me.materials.append(m)
    riv.data = me
    riv.location = (0, 0, 0)
    riv.rotation_euler = (0, 0, 0)
    riv.scale = (1, 1, 1)


# ====================================================================== Poly Haven 植物（舊基隆端／圓山場景用的同一批）
PH_BLEND = os.path.join(os.path.dirname(os.path.dirname(HERE)), "assets", "vegetation", "polyhaven_veg.blend")
TREE_SCALE = (1.3, 2.0)     # tree_small_02 原本 7.8 m → 10–15 m（街景河岸闊葉樹）
SHRUB_SCALE = (0.7, 1.2)
GRASS_R = 160.0             # 起點附近撒草叢的半徑
GRASS_COUNT = 250000
GRASS_SCALE = (1.6, 2.6)


# 第二批（island_tree_01~03、shrub_01/03/04、fern_02）：tools/fetch_polyhaven.ps1 下載、
# tools/extract_polyhaven_veg2.py 轉成 blend，放本機快取（太大不進 git）；沒有就只用第一批
PH2_BLEND = os.path.join(os.path.expanduser("~"), "Documents", "polyhaven_cache", "polyhaven_veg2.blend")
# 樹種：(網格名前綴, 權重, 樹高範圍 m)。圓山河岸、小丘是亞熱帶闊葉林，混種不同樹形
TREE_SPECIES = [("PH_tree_small_02", 0.40, (10.0, 15.6)),
                ("PH_island_tree_01", 0.25, (6.0, 10.0)),     # 原 5.0 m，放大不超過 2 倍（葉子不會變巨大）
                ("PH_island_tree_02", 0.17, (5.0, 8.0)),      # 原 3.4 m
                ("PH_island_tree_03", 0.18, (4.0, 7.0))]      # 原 2.6 m
# 灌木：(前綴, 高度範圍 m)。shrub_01／04 一個檔是一排好幾株（沒法單株擺），不用
SHRUB_SPECIES = [("PH_shrub_02", None), ("PH_shrub_03", (0.4, 0.9)), ("PH_fern_02", (0.5, 1.0))]


def ph_meshes():
    """polyhaven_veg.blend（＋第二批 polyhaven_veg2.blend）→ {名稱: 網格}。沒有檔案就回傳空 dict。"""
    if not os.path.exists(PH_BLEND):
        return {}
    have = {m.name: m for m in bpy.data.meshes if m.name.startswith("PH_")}
    if have:
        return have
    out = {}
    for path in (PH_BLEND, PH2_BLEND):
        if not os.path.exists(path):
            print("沒有", path)
            continue
        with bpy.data.libraries.load(path, link=False) as (src, dst):
            dst.meshes = [n for n in src.meshes if n.startswith("PH_")]
        out.update({m.name: m for m in dst.meshes})
    print(f"Poly Haven 植物 {len(out)} 種")
    return out


def _height(me):
    return max(v.co.z for v in me.vertices) if len(me.vertices) else 1.0


def grass_field(ctx, c, clear_of_roads, ground_z, ph):
    """起點附近岸上（不在水裡、不壓路）的地面片 + 粒子系統撒 Poly Haven 草叢。"""
    pano = ctx["pano"]
    g = 4.0
    gx, gy = np.meshgrid(np.arange(-GRASS_R, GRASS_R, g), np.arange(-GRASS_R, GRASS_R, g))
    C = np.c_[gx.ravel(), gy.ravel()] + pano + g / 2
    ok = (np.linalg.norm(C - pano, axis=1) < GRASS_R) & ~in_water(pano, C) & (dist_to_shore(pano, C) > 1.5)
    ok &= np.array([clear_of_roads(ctx["ways"], p, 2.0) for p in C])
    v, f = [], []
    for p in C[ok]:
        b = len(v)
        v += [(p[0] - g / 2, p[1] - g / 2, ground_z + 0.02), (p[0] + g / 2, p[1] - g / 2, ground_z + 0.02),
              (p[0] + g / 2, p[1] + g / 2, ground_z + 0.02), (p[0] - g / 2, p[1] + g / 2, ground_z + 0.02)]
        f.append((b, b + 1, b + 2, b + 3))
    if not f:
        return
    me = bpy.data.meshes.new("Grass_Field")
    me.from_pydata(v, [], f)
    me.materials.append(bpy.data.materials["Ground_Grass"])
    ob = bpy.data.objects.new("Grass_Field", me)
    c.objects.link(ob)
    src = bpy.data.collections.new("PH_Grass_Src")          # 不連到場景：只給粒子當實例來源
    for name, m in ph.items():
        if name.startswith("PH_grass_"):
            # 毛髮粒子的實例：物件的 +Y 對齊毛髮方向（朝上）。草叢網格是 Z 朝上 → 先轉成 Y 朝上，
            # 否則草叢會整叢躺平（舊版就是躺的）
            if not m.get("y_up"):
                m.transform(Matrix.Rotation(-math.pi / 2, 4, "X"))
                m["y_up"] = 1
            src.objects.link(bpy.data.objects.new(name, m))
    mod = ob.modifiers.new("Grass", "PARTICLE_SYSTEM")
    ps = mod.particle_system.settings
    ps.type = "HAIR"
    ps.count = GRASS_COUNT
    ps.hair_length = 1.0
    ps.render_type = "COLLECTION"
    ps.instance_collection = src
    ps.use_collection_pick_random = True
    ps.particle_size = sum(GRASS_SCALE) / 2
    ps.size_random = 0.4
    ps.use_rotations = True
    ps.rotation_mode = "OB_Z"
    ps.phase_factor_random = 2.0
    ps.use_advanced_hair = True
    mod.particle_system.seed = SEED
    print(f"草地片 {len(f)} 格（{len(f) * g * g / 1e4:.1f} 公頃），草叢 {GRASS_COUNT}")


# ====================================================================== 擺放
def vegetation(ctx, c, clear_of_roads, ground_z):
    """圓山綠地小丘 → 樹林；基隆河兩岸 → 樹帶＋灌木；少量棕櫚（街景 h200 對岸看得到）。
    有 Poly Haven 素材就用真模型（tree_small_02、shrub_02），沒有才用程式畫的葉叢卡片。"""
    rnd = random.Random(SEED)
    pano = ctx["pano"]
    ph = ph_meshes()
    if ph:
        # 樹：每個樹種的變體 + 權重 + 樹高（不同樹種、不同大小，不會整片一樣）
        species = []
        for pre, w, hr in TREE_SPECIES:
            vs = [m for k, m in sorted(ph.items()) if k.startswith(pre)]
            if vs:
                species.append((vs, w, hr))
        trees = None
        shrubs = [m for k, m in sorted(ph.items()) if k.startswith(tuple(p for p, _ in SHRUB_SPECIES))]
        shrub_h = {m.name: next(h for p, h in SHRUB_SPECIES if m.name.startswith(p)) for m in shrubs}
        tsc, ssc = TREE_SCALE, SHRUB_SCALE
        hcache = {}

        def pick_tree():
            vs, _, hr = rnd.choices(species, weights=[s[1] for s in species])[0]
            me = rnd.choice(vs)
            if me.name not in hcache:
                hcache[me.name] = _height(me)
            return me, rnd.uniform(*hr) / hcache[me.name]

        def pick_shrub():
            me = rnd.choice(shrubs)
            if me.name not in hcache:
                hcache[me.name] = _height(me)
            hr = shrub_h[me.name]
            if hr is None:                       # shrub_02：跟之前一樣的縮放
                return me, rnd.uniform(*ssc)
            return me, rnd.uniform(*hr) / hcache[me.name]
    else:
        trees = [tree_mesh(k, H) for k, H in enumerate((7.0, 9.0, 11.0, 13.0, 15.0))]
        shrubs = [shrub_mesh(k, rh, rv) for k, (rh, rv) in enumerate(((0.8, 0.7), (1.2, 0.9), (1.6, 1.2)))]
        tsc, ssc = (0.8, 1.2), (0.8, 1.3)

        def pick_tree():
            return rnd.choice(trees), rnd.uniform(*tsc)

        def pick_shrub():
            return rnd.choice(shrubs), rnd.uniform(*ssc)
    palms = [palm_mesh(k) for k in range(2)]
    n = [0, 0, 0]

    def put(me, p, z, kind, s=1.0):
        ob = bpy.data.objects.new(f"Veg_{kind}.{sum(n):05d}", me)
        ob.location = (p[0], p[1], z)
        ob.rotation_euler = (0, 0, rnd.uniform(0, 2 * math.pi))
        ob.scale = (s, s, s * rnd.uniform(0.9, 1.1))
        c.objects.link(ob)

    keep_out = carousel_pos(pano)

    def tree_at(p, z):
        if np.linalg.norm(p - keep_out) < CAROUSEL_R + 7:     # 旋轉木馬亭周圍是空地
            return
        if rnd.random() < 0.05:
            put(rnd.choice(palms), p, z, "Palm", rnd.uniform(0.85, 1.15))
            n[1] += 1
        else:
            me, s = pick_tree()
            put(me, p, z, "Tree", s)
            n[0] += 1
    # 1) 小丘樹林（抖動格點，間距 9 m）
    for h in [o for o in bpy.data.objects if o.name.startswith("Hill_Trees")]:
        cx, cy = h.location[0], h.location[1]
        rad = max(h.dimensions[0], h.dimensions[1]) / 2
        hz = h.dimensions[2] / 2               # 球心在地面 → 露出來的只有上半
        g = 6.5
        for gx in np.arange(-rad, rad, g):
            for gy in np.arange(-rad, rad, g):
                p = np.array([cx + gx + rnd.uniform(-3.5, 3.5), cy + gy + rnd.uniform(-3.5, 3.5)])
                d = math.hypot(p[0] - cx, p[1] - cy)
                if d > rad * 0.97 or not clear_of_roads(ctx["ways"], p, 4.0):
                    continue
                z = ground_z + hz * math.sqrt(max(1 - (d / rad) ** 2, 0)) - 0.3
                tree_at(p, z)
        h.data.materials.clear()                # 樹下的地：草
        h.data.materials.append(bpy.data.materials["Ground_Grass"])
    # 2) 河岸樹帶：河邊 4–70 m，沿河 ±700 m；河邊 0–6 m 一排灌木
    #    照 OSM 實際岸線：街景點 ±700 m 內抖動格點，離岸 4–70 m 種樹、0.5–6 m 種灌木
    g = 7.0
    gx, gy = np.meshgrid(np.arange(-700, 700, g), np.arange(-700, 700, g))
    P = np.c_[gx.ravel(), gy.ravel()] + pano + np.array([[rnd.uniform(-3, 3), rnd.uniform(-3, 3)] for _ in range(gx.size)])
    wet = in_water(pano, P)
    dd = dist_to_shore(pano, P)
    for p, w, d in zip(P, wet, dd):
        if w or d < 4 or d > 70 or rnd.random() < 0.12:     # 留空地（草地、步道）
            continue
        if not clear_of_roads(ctx["ways"], p, 5.0) or np.linalg.norm(p - pano) < 40:
            continue
        tree_at(p, ground_z - 0.2)
    S = P + np.array([[rnd.uniform(-2, 2), rnd.uniform(-2, 2)] for _ in range(len(P))])
    for p, w, d in zip(S, in_water(pano, S), dist_to_shore(pano, S)):
        if w or d < 0.5 or d > 6 or rnd.random() < 0.3:
            continue
        if not clear_of_roads(ctx["ways"], p, 2.0) or np.linalg.norm(p - keep_out) < CAROUSEL_R + 3:
            continue
        me, s = pick_shrub()
        put(me, p, ground_z, "Shrub", s)
        n[2] += 1
    print(f"植栽：闊葉樹 {n[0]}、棕櫚 {n[1]}、灌木 {n[2]}（{'Poly Haven' if ph else '程式葉叢'}）")
    by = {}
    for o in c.objects:
        if o.name.startswith("Veg_"):
            by[o.data.name] = by.get(o.data.name, 0) + 1
    print("各網格棵數", dict(sorted(by.items())))
    if ph:
        grass_field(ctx, c, clear_of_roads, ground_z, ph)


# ====================================================================== 對岸旋轉木馬亭（街景 refs/spot01/11）
CAROUSEL_BEARING = 190.5    # 從起點街景 P1 看的方位角
CAROUSEL_DIST = 99.0        # h200 圖：底部在地平線下 8.4° → 99 m
CAROUSEL_R = 7.1            # 頂環直徑 330 px @ y15 → 14.3 m
CAROUSEL_COL_H = 5.0        # 柱高（到頂環底）
CAROUSEL_RING_H = 1.1       # 頂環（淺藍＋下方深色帶）
CAROUSEL_ROOF_H = 2.3       # 八角錐屋頂高


def _simple(name, rgb, rough=0.6, metal=0.0):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = tuple(rgb) + (1,)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    return m


def carousel_pos(pano):
    a = math.radians(CAROUSEL_BEARING)
    return np.array([pano[0] + math.sin(a) * CAROUSEL_DIST, pano[1] + math.cos(a) * CAROUSEL_DIST])


def carousel(ctx, c, ground_z):
    """圓形頂環（淺藍、下緣深色帶）＋ 八角錐屋頂（褪色紅褐，有脊）＋ 8 根細灰柱 ＋ 底下旋轉木馬（平台、銅桿、白馬）。"""
    roof = _simple("Carousel_Roof", (0.42, 0.24, 0.20), 0.55, 0.2)
    ring = _simple("Carousel_Ring", (0.30, 0.42, 0.50), 0.5)
    band = _simple("Carousel_Band", (0.10, 0.10, 0.09), 0.7)
    col = _simple("Carousel_Col", (0.40, 0.41, 0.42), 0.45, 0.5)
    brass = _simple("Carousel_Brass", (0.55, 0.42, 0.18), 0.3, 0.9)
    horse = _simple("Carousel_Horse", (0.62, 0.58, 0.50), 0.5)
    deck = _simple("Carousel_Deck", (0.20, 0.17, 0.14), 0.8)
    cp = carousel_pos(ctx["pano"])
    z = ground_z
    R, H, RH, RF = CAROUSEL_R, CAROUSEL_COL_H, CAROUSEL_RING_H, CAROUSEL_ROOF_H
    v, f, mi = [], [], []

    def add(mat, nf0):
        mi.extend([mat] * (len(f) - nf0))
    # 頂環：外圈圓筒（上 0.7 淺藍、下 0.4 深色帶）＋ 底面環
    N = 48
    for (za, zb, rr, m) in ((z + H, z + H + 0.4, R * 0.97, 1), (z + H + 0.4, z + H + RH, R, 0)):
        nf = len(f)
        _tube(v, f, [(0, 0, za), (0, 0, zb)], [rr, rr], N, cap=False)
        add(m + 1, nf)              # 1 = ring, 2 = band
    nf = len(f)                     # 底面
    b0 = len(v)
    for k in range(N):
        a = 2 * math.pi * k / N
        v += [(R * 0.97 * math.cos(a), R * 0.97 * math.sin(a), z + H), (R * 0.75 * math.cos(a), R * 0.75 * math.sin(a), z + H)]
    for k in range(N):
        k2 = (k + 1) % N
        f.append((b0 + 2 * k, b0 + 2 * k + 1, b0 + 2 * k2 + 1, b0 + 2 * k2))
    add(2, nf)
    # 八角錐屋頂（有脊：每面中間微凹）
    nf = len(f)
    apex = len(v)
    v.append((0, 0, z + H + RH + RF))
    b0 = len(v)
    for k in range(16):
        a = 2 * math.pi * k / 16 + math.pi / 8
        rr = R * 1.0 if k % 2 == 0 else R * 0.95
        v.append((rr * math.cos(a), rr * math.sin(a), z + H + RH - 0.05 - (0.08 if k % 2 else 0)))
    for k in range(16):
        f.append((apex, b0 + k, b0 + (k + 1) % 16))
    add(0, nf)
    # 柱
    for k in range(8):
        a = 2 * math.pi * k / 8
        nf = len(f)
        _tube(v, f, [(R * 0.9 * math.cos(a), R * 0.9 * math.sin(a), z), (R * 0.9 * math.cos(a), R * 0.9 * math.sin(a), z + H)],
              [0.09, 0.09], 10)
        add(3, nf)
    # 旋轉木馬：平台、中心柱、外圈 16 支銅桿 + 白馬（方塊組成）
    nf = len(f)
    _tube(v, f, [(0, 0, z), (0, 0, z + 0.45)], [R * 0.8, R * 0.8], 40)
    add(6, nf)
    nf = len(f)
    _tube(v, f, [(0, 0, z + 0.45), (0, 0, z + H)], [0.9, 0.9], 16)
    add(2, nf)
    for ring_r, cnt in ((R * 0.7, 16), (R * 0.45, 10)):
        for k in range(cnt):
            a = 2 * math.pi * (k + 0.5 * (ring_r < R * 0.6)) / cnt
            px, py = ring_r * math.cos(a), ring_r * math.sin(a)
            hz = z + 0.45 + 0.9 + 0.25 * math.sin(k * 1.7)
            nf = len(f)
            _tube(v, f, [(px, py, z + 0.45), (px, py, z + H)], [0.025, 0.025], 6)
            add(4, nf)
            tx, ty = -math.sin(a), math.cos(a)            # 馬頭朝行進方向（切線）
            nf = len(f)
            for (dl, dz, L, Wd, Hh) in ((0.0, 0.0, 1.3, 0.35, 0.45), (0.65, 0.35, 0.3, 0.25, 0.7),
                                         (0.85, 0.65, 0.5, 0.22, 0.22)):          # 身體、脖子、頭
                cx, cy, cz = px + tx * dl, py + ty * dl, hz + dz
                bb = len(v)
                for zz in (cz - Hh / 2, cz + Hh / 2):
                    for (u, w) in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                        v.append((cx + tx * u * L / 2 + math.cos(a) * w * Wd / 2,
                                  cy + ty * u * L / 2 + math.sin(a) * w * Wd / 2, zz))
                f += [(bb, bb + 3, bb + 2, bb + 1), (bb + 4, bb + 5, bb + 6, bb + 7)]
                for q in range(4):
                    q2 = (q + 1) % 4
                    f.append((bb + q, bb + q2, bb + 4 + q2, bb + 4 + q))
            for (dl, dw) in ((-0.5, -1), (-0.5, 1), (0.5, -1), (0.5, 1)):           # 四條腿
                lx, ly = px + tx * dl + math.cos(a) * dw * 0.1, py + ty * dl + math.sin(a) * dw * 0.1
                _tube(v, f, [(lx, ly, hz - 0.22), (lx + tx * dl * 0.3, ly + ty * dl * 0.3, hz - 0.8)], [0.04, 0.03], 5)
            add(5, nf)
    me = _mesh("Carousel", v, f, [roof, ring, band, col, brass, horse, deck])
    for i, poly in enumerate(me.polygons):
        poly.material_index = mi[i]
    ob = bpy.data.objects.new("Carousel", me)
    ob.location = (cp[0], cp[1], 0)
    c.objects.link(ob)
    print(f"旋轉木馬亭：{cp.round(1)}")
    return cp


def apply_ground_and_water():
    m = bpy.data.materials.get("Ground_Grass")
    if m:
        grass_material(m)
    riv = bpy.data.objects.get("River_Keelung")
    if riv:
        # 河的長邊沿 plane 本地 y → 流向角 = rotation_z + 90°（換成 OSM 河面之前先算）
        water_material(riv.active_material, riv.rotation_euler.z + math.pi / 2)


def osm_river(ctx, ground_z):
    riv = bpy.data.objects.get("River_Keelung")
    if riv:
        river_mesh(riv, ctx["pano"], ground_z + 0.05)
        pts = np.vstack(water_rings(ctx["pano"]))           # 起點 600 m 內岸線點主軸 = 流向
        pts = pts[np.linalg.norm(pts - ctx["pano"], axis=1) < 600]
        ev, evec = np.linalg.eigh(np.cov((pts - pts.mean(0)).T))
        ax = evec[:, -1]
        water_material(riv.active_material, math.atan2(ax[1], ax[0]))
        print(f"河流向 {math.degrees(math.atan2(ax[1], ax[0])):.0f}°（數學角）")
        cp = carousel_pos(ctx["pano"])
        print(f"旋轉木馬亭在水裡？{bool(in_water(ctx['pano'], cp[None])[0])}，離岸 {dist_to_shore(ctx['pano'], cp[None])[0]:.1f} m")
