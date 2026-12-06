"""植栽 → 網頁（veg.glb + veg_inst.bin/json + veg/*.webp）。

Blender 裡每棵樹是 Poly Haven 原模型（每棵 200–470 萬面），網頁畫不動；這裡做「切片替身」：
  每種網格沿 X、Y、Z 切成幾片厚片，每片用 Cycles 正交相機（相機裁切 = 只看到那一片）
  在同一個陰天天空下算圖（含樹自己的遮蔽、透光）→ 一片貼圖。網頁上每片是一張透明卡片，
  十幾張交叉起來就是那棵樹，顏色、明暗是 Cycles 算的，跟 Blender 一致；每棵只要幾十個三角形。
  擺放：每個 Veg_* 物件（樹、棕櫚、灌木）＋草地粒子系統的每一叢 → 實例清單（位置、方位、縮放）。
  每種網格各自一張貼圖集，不同樹種／變體各自不同，不會全部長一樣。
用法：blender -b yuanshan_world.blend --factory-startup -P tools/export_veg.py -- <web 輸出資料夾>
"""
import json
import math
import os
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix

ARGS = sys.argv[sys.argv.index("--") + 1:]
OUT = os.path.abspath(ARGS[0])
TEXD = os.path.join(OUT, "veg")
TMP = os.path.join(os.environ.get("TEMP", OUT), "veg_slices")     # 每片的暫存算圖（不進網頁資料夾）
os.makedirs(TEXD, exist_ok=True)
os.makedirs(TMP, exist_ok=True)
REUSE = "rebake" not in ARGS

src_scene = bpy.context.scene
world = src_scene.world

# ---------------- 1. 實例清單 ----------------
inst = {}            # 網格名 → [4x4 世界矩陣]
for ob in bpy.data.objects:
    if ob.type == "MESH" and ob.name.startswith("Veg_") and not ob.hide_render:
        inst.setdefault(ob.data.name, []).append(np.array(ob.matrix_world))
dg = bpy.context.evaluated_depsgraph_get()
ng = 0
for di in dg.object_instances:
    if di.is_instance and di.parent and di.parent.original.name == "Grass_Field":
        o = di.object.original
        if o.type == "MESH":
            inst.setdefault(o.data.name, []).append(np.array(di.matrix_world))
            ng += 1
ONLY = next((a[5:].split(",") for a in ARGS if a.startswith("only=")), None)    # 測試用：只做這幾種
if ONLY:
    inst = {k: v for k, v in inst.items() if k in ONLY}
print("實例：", {k: len(v) for k, v in inst.items()}, "草叢", ng, flush=True)


# ---------------- 2. 切片設定 ----------------
def plan(me, hscale=1.0):
    """依「擺在場景裡的實際高度」（網格高 × 實例縮放中位數）決定切片數、每片解析度。"""
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    lo, hi = co.min(0), co.max(0)
    h = (hi[2] - lo[2]) * hscale
    if h > 3.0:                       # 樹、棕櫚
        return lo, hi, (6, 6, 4), 512
    if h > 0.5:                       # 灌木、蕨類
        return lo, hi, (3, 3, 2), 256
    return lo, hi, (1, 1, 0), 128     # 草叢：兩張十字卡


# 算圖場景：只放這一個網格、同一個陰天天空、透明背景、線性存（跟光照貼圖同一套編碼）
rs = bpy.data.scenes.new("VegSlice")
rs.world = world
rs.render.engine = "CYCLES"
rs.cycles.samples = 48
rs.cycles.use_denoising = True
rs.cycles.max_bounces = 6
rs.cycles.transparent_max_bounces = 32
rs.render.film_transparent = True
rs.view_settings.view_transform = "Standard"
rs.view_settings.look = "None"
rs.view_settings.exposure = 0.0
rs.view_settings.gamma = 1.0
rs.render.image_settings.file_format = "PNG"
rs.render.image_settings.color_mode = "RGBA"
rs.render.image_settings.color_depth = "8"
rs.render.resolution_percentage = 100
rs.render.filter_size = 1.0
camd = bpy.data.cameras.new("VegCam")
camd.type = "ORTHO"
cam = bpy.data.objects.new("VegCam", camd)
rs.collection.objects.link(cam)
rs.camera = cam
# 地面：相機看不到，但會擋天光、反彈草地的綠光（樹下半部跟 Blender 場景一樣偏暗）
gme = bpy.data.meshes.new("VegGround")
gme.from_pydata([(-60, -60, -0.03), (60, -60, -0.03), (60, 60, -0.03), (-60, 60, -0.03)], [], [(0, 1, 2, 3)])
gmat = bpy.data.materials.get("Ground_Grass")
if gmat:
    gme.materials.append(gmat)
ground = bpy.data.objects.new("VegGround", gme)
ground.visible_camera = False
rs.collection.objects.link(ground)


def cam_basis(axis):
    """回傳 (back, up)：相機往 -back 看。"""
    if axis == 0:
        return np.array([1.0, 0, 0]), np.array([0, 0, 1.0])
    if axis == 1:
        return np.array([0, -1.0, 0]), np.array([0, 0, 1.0])
    return np.array([0, 0, 1.0]), np.array([0, 1.0, 0])


def slices(me, key, hscale=1.0):
    """算出這個網格每一片的貼圖檔與卡片四角（網格本地座標）。"""
    lo, hi, ns, res = plan(me, hscale)
    ob = bpy.data.objects.new("VegSrc", me)
    rs.collection.objects.link(ob)
    ob.matrix_world = Matrix.Identity(4)
    ctr = (lo + hi) / 2
    size = hi - lo
    cards = []
    rs.render.resolution_x = rs.render.resolution_y = res
    for axis in (0, 1, 2):
        n = ns[axis]
        if n == 0:
            continue
        back, up = cam_basis(axis)
        right = np.cross(up, back)
        ext = [size[i] for i in range(3) if i != axis]
        half = max(ext) / 2 * 1.04 + 0.02
        camd.ortho_scale = half * 2
        a_lo, a_hi = lo[axis], hi[axis]
        sgn = back[axis]                         # 相機在 +axis（sgn=1）或 -axis 那邊
        far = (a_hi + 1.0) if sgn > 0 else (a_lo - 1.0)
        cpos = ctr.copy()
        cpos[axis] = far
        M = np.eye(4)
        M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = right, up, back, cpos
        cam.matrix_world = Matrix(M.tolist())
        edges = np.linspace(a_lo, a_hi, n + 1)
        if n == 1:
            edges = np.array([a_lo - 0.01, a_hi + 0.01])
        for i in range(n):
            s0, s1 = edges[i], edges[i + 1]
            d0, d1 = sorted((abs(far - s0), abs(far - s1)))
            camd.clip_start = max(d0, 0.001)
            camd.clip_end = d1
            f = os.path.join(TMP, f"{key}_{axis}{i}.png")
            if not (REUSE and os.path.exists(f)):
                rs.render.filepath = f
                bpy.ops.render.render(write_still=True, scene=rs.name)
            mid = (s0 + s1) / 2 if n > 1 else ctr[axis]
            pc = ctr.copy()
            pc[axis] = mid
            corners = [pc - right * half - up * half, pc + right * half - up * half,
                       pc + right * half + up * half, pc - right * half + up * half]
            cards.append((f, corners))
    rs.collection.objects.unlink(ob)
    bpy.data.objects.remove(ob)
    return cards, res


def atlas(cards, res, key):
    """各片 PNG 拼成一張貼圖集（WebP），回傳每片的 UV 範圍。"""
    n = len(cards)
    cols = math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    W, H = cols * res, rows * res
    A = np.zeros((H, W, 4), np.float32)
    uvs = []
    for k, (f, _) in enumerate(cards):
        im = bpy.data.images.load(f, check_existing=False)
        px = np.array(im.pixels[:], np.float32).reshape(res, res, 4)     # 由下往上
        bpy.data.images.remove(im)
        c, r = k % cols, k // cols
        A[r * res:(r + 1) * res, c * res:(c + 1) * res] = px
        e = 0.5 / res
        uvs.append(((c * res) / W + e, (r * res) / H + e, ((c + 1) * res) / W - e, ((r + 1) * res) / H - e))
    # 透明處的顏色往外擴（避免縮圖時邊緣出現黑邊）
    rgb, al = A[..., :3], A[..., 3:4]
    filled = al[..., 0] > 0.02
    acc = rgb * (al > 0.02)
    wsum = filled.astype(np.float32)
    for _ in range(8):
        nb = np.zeros_like(acc)
        nw = np.zeros_like(wsum)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nb += np.roll(np.roll(acc, dy, 0), dx, 1)
            nw += np.roll(np.roll(wsum, dy, 0), dx, 1)
        grow = (wsum == 0) & (nw > 0)
        acc[grow] = nb[grow] / nw[grow][:, None]
        wsum[grow] = 1
    A[..., :3] = np.where(filled[..., None], rgb, acc)
    out = bpy.data.images.new("veg_" + key, W, H, alpha=True)
    out.colorspace_settings.name = "Non-Color"           # 算圖已經是 sRGB 編碼，存檔不要再轉
    out.pixels = A.ravel()
    path = os.path.join(TEXD, key + ".webp")
    out.filepath_raw = path
    out.file_format = "WEBP"
    try:
        out.save(quality=92)
    except TypeError:
        out.save()
    bpy.data.images.remove(out)
    return uvs, "veg/" + key + ".webp"


# ---------------- 3. 每種網格：切片 → 卡片網格 ----------------
out_scene = bpy.data.scenes.new("VegOut")
types = []
mats_meta = {}
t_all = time.time()
for mname in sorted(inst):
    me = bpy.data.meshes[mname]
    # 哪個本地軸朝上（草叢的毛髮實例是 +Y 朝上）→ 轉成 Z 朝上再切片，實例矩陣乘回反轉
    R0 = np.array(inst[mname][0])[:3, :3]
    upc = int(np.argmax(np.abs(R0[2, :]) / np.linalg.norm(R0, axis=0)))
    if upc != 2:
        sgn = 1.0 if R0[2, upc] > 0 else -1.0
        fix = Matrix.Rotation(sgn * math.pi / 2, 4, "X") if upc == 1 else Matrix.Rotation(-sgn * math.pi / 2, 4, "Y")
        me = me.copy()
        me.transform(fix)
        finv = np.array(fix.inverted())
        inst[mname] = [M @ finv for M in inst[mname]]
        print(f"  {mname}: 本地第 {upc} 軸朝上 → 轉成 Z 朝上")
    key = "".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in mname)
    t0 = time.time()
    hs = float(np.median([np.linalg.norm(np.array(M)[:3, 2]) for M in inst[mname]]))
    cards, res = slices(me, key, hs)
    uvs, tex = atlas(cards, res, key)
    v, f, uv = [], [], []
    for (fpath, corners), (u0, v0, u1, v1) in zip(cards, uvs):
        b = len(v)
        v += [tuple(map(float, c)) for c in corners]
        f.append((b, b + 1, b + 2, b + 3))
        uv += [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    cm = bpy.data.meshes.new("V_" + key)
    cm.from_pydata(v, [], f)
    lay = cm.uv_layers.new(name="UVMap")
    lay.data.foreach_set("uv", np.array(uv, np.float32).ravel())
    mat = bpy.data.materials.new("V_" + key)
    cm.materials.append(mat)
    o = bpy.data.objects.new("V_" + key, cm)
    out_scene.collection.objects.link(o)
    mats_meta["V_" + key] = tex
    types.append({"mesh": "V_" + key, "src": mname, "count": len(inst[mname]), "tex": tex})
    print(f"切片 {mname}: {len(cards)} 片 {res}px {time.time() - t0:.0f}s", flush=True)
print(f"切片全部 {time.time() - t_all:.0f}s", flush=True)

# ---------------- 4. 實例：位置（three.js Y 朝上）、方位角、縮放 ----------------
blob = []
off = 0
maxerr = 0.0
for t in types:
    Ms = np.array(inst[t["src"]])                     # (n,4,4) Blender 世界
    pos = Ms[:, :3, 3]
    R = Ms[:, :3, :3]
    sx = np.linalg.norm(R[:, :, 0], axis=1)
    sy = np.linalg.norm(R[:, :, 1], axis=1)
    sz = np.linalg.norm(R[:, :, 2], axis=1)
    yaw = np.arctan2(R[:, 1, 0] / sx, R[:, 0, 0] / sx)
    # 檢查：只有繞 Z 轉（草叢 OB_Z、樹只轉方位）
    maxerr = max(maxerr, float(np.abs(R[:, 2, 0] / sx).max()), float(np.abs(R[:, 2, 1] / sy).max()))
    # Blender (x, y, z) → three (x, z, -y)；繞 Blender Z 轉 θ = 繞 three Y 轉 θ；縮放 (sx, sz, sy)
    arr = np.stack([pos[:, 0], pos[:, 2], -pos[:, 1], yaw, sx, sz, sy], 1).astype(np.float32)
    t["offset"] = off
    blob.append(arr.tobytes())
    off += arr.nbytes
print("非繞 Z 旋轉的最大分量（應接近 0）", round(maxerr, 4))
with open(os.path.join(OUT, "veg_inst.bin"), "wb") as fh:
    fh.write(b"".join(blob))
with open(os.path.join(OUT, "veg_inst.json"), "w", encoding="utf-8") as fh:
    json.dump({"stride": 7, "fields": ["x", "y", "z", "yaw", "sx", "sy", "sz"], "types": types}, fh,
              ensure_ascii=False, indent=1)

# ---------------- 5. 卡片網格 → veg.glb（貼圖網頁自己載，glb 只放幾何） ----------------
# 換場景匯出會讓 Blender 5.3 當掉 → 卡片物件搬到主場景、只選它們匯出
sel = list(out_scene.collection.objects)
for ob in sel:
    out_scene.collection.objects.unlink(ob)
    src_scene.collection.objects.link(ob)
bpy.context.view_layer.update()
for ob in bpy.context.view_layer.objects:
    ob.select_set(ob in sel)
glb = os.path.join(OUT, "veg.glb")
bpy.ops.export_scene.gltf(filepath=glb + ".tmp.glb", export_format="GLB", use_selection=True,
                          export_cameras=False, export_lights=False, export_yup=True,
                          export_materials="PLACEHOLDER")
os.replace(glb + ".tmp.glb", glb)
tris = sum(len(bpy.data.meshes[t["mesh"]].polygons) * 2 * t["count"] for t in types)
print("veg.glb", os.path.getsize(glb) // 1024, "KB；種類", len(types), "實例", sum(t["count"] for t in types),
      "三角形", tris)
print("DONE")
