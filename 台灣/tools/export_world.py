"""整個建造區場景（game/world/<區>/*.blend）轉網頁 .glb。

export_web.py 是「每個物件各烘一張貼圖」，適合 lab 的單一元件；整座場景有上千個物件，那樣烘不完。
這裡按材質分四種處理（都是 glTF 標準 PBR，網頁照樣顯示）：
  1. 共用網格（中央護欄、防眩支柱…）：只烘一次（底色/粗糙度/法線/遮蔽），所有實例共用。
  2. 護牆段（Parapet_*）：掃掠出來的 UV（沿路公尺、斷面周長）換成 0~1，烘第一段，全部段共用。
  3. 其他程式材質（粗模的雜訊顏色、草地、樹、高架混凝土）：在平面上烘一塊「材質樣本」，
     做成無縫可重複貼圖，物件用公尺 UV 重複鋪。
  4. 純數值材質（鋼、車、水、招牌）：直接帶數值；柏油用原掃描貼圖（跟建造腳本同樣的增益）。
  0. 每段不同的材質（用了「物件隨機值 Object Info › Random」：外側護牆混凝土、中央護欄混凝土）：
     不共用。每個物件用自己的名字（= Blender 的隨機值）各烘一格 1024×512，32 格拼一張 4096 圖集，
     先存無損 PNG 母檔，再壓成高畫質 GPU 格式 BC7（.bc7，網頁直接上傳；手機另存 _lo.jpg）。烘出來就是 Blender 算的那一段，網頁不重算。
     同一網格裡不用隨機值的部分（鋼管、支架的漆）每段在 Blender 也完全一樣 → 那部分照舊共用一張。
最後同材質的物件合併成一個網格（網頁上少很多次繪製，比較順）。

用法：blender -b game/world/yuanshan/yuanshan_world.blend --factory-startup -P tools/export_world.py -- web/yuanshan [rebake]
不會改 .blend（只在記憶體裡處理，不存檔）。
"""
import json
import math
import os
import shutil
import sys
import time

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ARGS = sys.argv[sys.argv.index("--") + 1:]
OUT = os.path.abspath(ARGS[0])
REUSE = "rebake" not in ARGS
REUSE_LM = REUSE and "rebake_lm" not in ARGS     # rebake_lm：只重烘光照貼圖（幾何／遮擋變了），護欄每段貼圖照舊
# 分段（Kaggle 多台同時烘）：part=K/N → 每段各烘的圖集只烘 a % N == K 那幾張；uq_only → 烘完圖集就結束。
# 沒有 texconv（Linux）時只存 PNG 母檔，回本機再跑一次（不加 rebake）就會把 PNG 壓成 BC7 並沿用。
_part = next((a.split("=", 1)[1] for a in ARGS if a.startswith("part=")), "0/1")
PART_K, PART_N = (int(x) for x in _part.split("/"))
UQ_ONLY = "uq_only" in ARGS
TEX = os.path.join(OUT, "tex")
os.makedirs(TEX, exist_ok=True)
BLEND = bpy.data.filepath
HERE = os.path.dirname(BLEND)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
RENDERS = os.path.join(HERE, "renders")
VER = "w9"

sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.samples = 16
sc.cycles.use_denoising = False
try:                                          # 有 NVIDIA 顯卡就用 GPU 烘（每段各烘，量很大）
    _cp = bpy.context.preferences.addons["cycles"].preferences
    _cp.compute_device_type = "CUDA"
    _cp.get_devices()
    for _d in _cp.devices:
        _d.use = _d.type != "CPU"
    if any(_d.use for _d in _cp.devices):
        sc.cycles.device = "GPU"
    print("cycles device", sc.cycles.device)
except Exception as e:
    print("GPU 不可用，用 CPU", e)
PROC = {"TEX_NOISE", "TEX_VORONOI", "TEX_COORD", "OBJECT_INFO", "TEX_WAVE", "TEX_IMAGE", "TEX_GRADIENT"}
# 材質樣本的實際大小（公尺）：一張貼圖代表多大一塊
SWATCH_M = {"Ground_Grass": 24.0, "Trees": 24.0, "City": 12.0, "Viaduct_Concrete": 6.0}
SWATCH_RES = 1024


def save_img(im, name, jpeg=False):
    """高畫質：烘焙圖一律存無損 PNG（不再存 JPG）。"""
    path = os.path.join(TEX, name + ".png")
    im.filepath_raw = path
    im.file_format = "PNG"
    im.save()
    return path


def load_img(path, noncolor):
    im = bpy.data.images.load(path, check_existing=False)
    if noncolor:
        im.colorspace_settings.name = "Non-Color"
    return im


def is_proc(m):
    return m is not None and m.node_tree is not None and any(n.type in PROC for n in m.node_tree.nodes)


def select_only(ob):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob


# ---------------- 烘焙 ----------------
KINDS = (("color", "DIFFUSE", {"pass_filter": {"COLOR"}}, False, True),
         ("rough", "ROUGHNESS", {}, True, True),
         ("normal", "NORMAL", {"normal_space": "TANGENT"}, True, False),
         ("ao", "AO", {}, True, True))


def bake(ob, name, res, uv_name, kinds=("color", "rough", "normal", "ao")):
    """把 ob 的材質烘到 uv_name 這組 UV，回傳 {種類: 圖}。已經烘過就讀舊檔。"""
    files = {k: os.path.join(TEX, f"{name}_{k}.png") for k, *_ in KINDS if k in kinds}
    if REUSE and all(os.path.exists(p) for p in files.values()):
        print("reuse", name)
        return {k: load_img(p, k != "color") for k, p in files.items()}
    imgs = {}
    for k, _, _, nc, _ in KINDS:
        if k in kinds:
            im = bpy.data.images.new(f"{name}_{k}", res, res, alpha=False)
            im.colorspace_settings.name = "Non-Color" if nc else "sRGB"
            imgs[k] = im
    mats, nodes = [], []
    for slot in ob.material_slots:
        m = slot.material.copy()
        slot.material = m
        n = m.node_tree.nodes.new("ShaderNodeTexImage")
        u = m.node_tree.nodes.new("ShaderNodeUVMap")
        u.uv_map = uv_name
        m.node_tree.links.new(u.outputs["UV"], n.inputs["Vector"])
        mats.append(m)
        nodes.append(n)
    select_only(ob)
    for k, btype, extra, _, jpeg in KINDS:
        if k not in kinds:
            continue
        for m, n in zip(mats, nodes):
            n.image = imgs[k]
            m.node_tree.nodes.active = n
        bpy.ops.object.bake(type=btype, use_clear=True, margin=8, uv_layer=uv_name, **extra)
        save_img(imgs[k], f"{name}_{k}", jpeg)
        print("baked", name, k)
    return imgs


def make_seamless(im):
    """offset 混合：中間用原圖、邊緣用錯開半張的圖 → 上下左右接得起來。"""
    w, h = im.size
    a = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
    b = np.roll(np.roll(a, h // 2, 0), w // 2, 1)
    yy = 1 - np.abs(np.linspace(-1, 1, h))[:, None]
    xx = 1 - np.abs(np.linspace(-1, 1, w))[None, :]
    wgt = np.clip(np.minimum(yy, xx) * 3, 0, 1)[..., None]
    im.pixels = (a * wgt + b * (1 - wgt)).ravel()


def swatch(mat, size_m):
    """在 size_m × size_m 的平面上烘這個材質，做成無縫貼圖。"""
    name = "sw_" + mat.name.replace(".", "_")
    files = {k: os.path.join(TEX, f"{name}_{k}.png") for k in ("color", "rough", "normal")}
    if REUSE and all(os.path.exists(p) for p in files.values()):
        print("reuse", name)
        return {k: load_img(p, k != "color") for k, p in files.items()}
    bpy.ops.mesh.primitive_plane_add(size=size_m, location=(0, 0, -500))
    pl = bpy.context.active_object
    pl.data.uv_layers[0].name = "UVMap"
    pl.data.materials.append(mat)
    imgs = bake(pl, name, SWATCH_RES, "UVMap", kinds=("color", "rough", "normal"))
    for k, im in imgs.items():
        make_seamless(im)
        save_img(im, f"{name}_{k}", k != "normal")
    bpy.data.objects.remove(pl)
    return imgs


# ---------------- 網頁材質 ----------------
def occl_group():
    grp = bpy.data.node_groups.get("glTF Material Output")
    if grp is None:
        grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
        grp.interface.new_socket(name="Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    return grp


def pbr(name, imgs, scale=None, spec=None):
    """標準 PBR，走 UVMap；scale = 每幾公尺重複一次（重複鋪的樣本貼圖用）。"""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    if spec is not None:
        bsdf.inputs["Specular IOR Level"].default_value = spec
    uvn = nt.nodes.new("ShaderNodeUVMap")
    uvn.uv_map = "UVMap"
    src = uvn.outputs["UV"]
    if scale:
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (1 / scale, 1 / scale, 1)
        nt.links.new(src, mp.inputs["Vector"])
        src = mp.outputs["Vector"]

    def tex(k):
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = imgs[k]
        nt.links.new(src, n.inputs["Vector"])
        return n
    nt.links.new(tex("color").outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex("rough").outputs["Color"], bsdf.inputs["Roughness"])
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.uv_map = "UVMap"
    nt.links.new(tex("normal").outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    if "ao" in imgs:
        gn = nt.nodes.new("ShaderNodeGroup")
        gn.node_tree = occl_group()
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tex("ao").outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs[0], gn.inputs["Occlusion"])
    return m


def flat(src):
    """數值材質：底色/粗糙度/金屬度/自發光照抄；底色接了混色（標線漆）就取漆的顏色。"""
    m = bpy.data.materials.new(src.name + "_web")
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    sp = next((n for n in src.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if src.node_tree else None
    if sp is None:
        return m
    for k in ("Base Color", "Roughness", "Metallic", "Alpha", "Transmission Weight", "Emission Color", "Emission Strength"):
        i = sp.inputs.get(k)
        if i is not None and not i.is_linked:
            p.inputs[k].default_value = i.default_value
    bc = sp.inputs["Base Color"]
    if bc.is_linked and bc.links[0].from_node.type == "MIX":
        mx = bc.links[0].from_node
        a, b = np.array(mx.inputs[6].default_value), np.array(mx.inputs[7].default_value)
        p.inputs["Base Color"].default_value = tuple(a * 0.15 + b * 0.85)   # 漆面大部分完整、少量磨損
    # 注意：Blender 5 材質預設 blend_method = HASHED，不代表透明；只有 Alpha < 1 才當透明
    if sp.inputs.get("Alpha") and sp.inputs["Alpha"].default_value < 1:
        m.blend_method = "BLEND"
    return m


def asphalt():
    """跟 build_world.make_asphalt 同一張掃描圖、同樣的反照率增益與粗糙度範圍，每 3 m 重複。"""
    ns = {"__file__": os.path.join(HERE, "build_world.py"), "__name__": "build_world"}
    exec(compile(open(os.path.join(HERE, "build_world.py"), encoding="utf-8").read().rsplit("\nmain()", 1)[0],
                 "build_world", "exec"), ns)
    tex_name, tile = ns["ASPHALT_TEX"]
    albedo, hue, rr = ns["ASPHALT_ALBEDO"], np.array(ns["ASPHALT_HUE"]), ns["ASPHALT_ROUGH"]
    src_dir = os.path.join(ROOT, "game", "assets", "roads", "asphalt", "textures")
    out = {}
    for kind, key in (("diff", "color"), ("rough", "rough"), ("nor_gl", "normal")):
        im = bpy.data.images.load(os.path.join(src_dir, f"{tex_name}_{kind}_2k.png"), check_existing=True)
        if kind == "nor_gl":
            im.colorspace_settings.name = "Non-Color"
            out[key] = im
            continue
        a = np.array(im.pixels[:], dtype=np.float32).reshape(-1, 4)
        im2 = bpy.data.images.new("asphalt_" + key, im.size[0], im.size[1])
        if kind == "diff":
            med = np.median(a[::97, :3], 0)
            g = albedo * hue / hue.mean() / med        # 建造腳本：線性貼圖值 × (目標 / sRGB 中位數)
            s_ = a[:, :3]
            lin = np.where(s_ <= 0.04045, s_ / 12.92, ((s_ + 0.055) / 1.055) ** 2.4) * g
            a[:, :3] = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(np.clip(lin, 0, None), 1 / 2.4) - 0.055)
        else:
            im2.colorspace_settings.name = "Non-Color"
            a[:, :3] = rr[0] + a[:, :3] * (rr[1] - rr[0])
        im2.pixels = np.clip(a, 0, 1).ravel()
        save_img(im2, "asphalt_" + key, True)
        out[key] = im2
    return pbr("Asphalt_web", out, scale=tile, spec=ns["ASPHALT_SPEC"]), ns


def box_uv(ob, layer="UVMap"):
    """公尺為單位的三面投影 UV（依面朝向挑 XY / XZ / YZ），用世界座標 → 相鄰物件花紋接得上。"""
    me = ob.data
    bm = bmesh.new()
    bm.from_mesh(me)
    uv = bm.loops.layers.uv.get(layer) or bm.loops.layers.uv.new(layer)
    mw = ob.matrix_world
    rot = mw.to_3x3()
    for f in bm.faces:
        n = rot @ f.normal
        ax = max(range(3), key=lambda i: abs(n[i]))
        for l in f.loops:
            c = mw @ l.vert.co
            l[uv].uv = (c.x, c.y) if ax == 2 else ((c.x, c.z) if ax == 1 else (c.y, c.z))
    bm.to_mesh(me)
    bm.free()


def keep_only_uv(me, name):
    for l in list(me.uv_layers):
        if l.name != name:
            me.uv_layers.remove(l)
    me.uv_layers[0].name = "UVMap"


# ================= 1. 準備：文字轉網格、拿掉不算圖的東西 =================
# 植栽（Poly Haven 每棵 200 萬面、草叢 25 萬叢）不進 model.glb：另外由 tools/export_veg.py 做成切片貼圖 + 實例清單（veg.glb）。
# 但留在場景裡當遮擋物 → 地面／高架的光照貼圖烘得到樹蔭（跟 Blender 算圖一樣）。
VEG_PREFIX = ("Veg_", "Grass_Field")
veg_occluders = []
for ob in list(bpy.data.objects):
    if ob.hide_render or ob.type not in ("MESH", "FONT", "CURVE"):
        bpy.data.objects.remove(ob)          # OSM 檢查線（不算圖）、相機、燈：不匯出
    elif ob.name.startswith(("PH_", "Bezier_")):
        bpy.data.objects.remove(ob)
    elif ob.name.startswith(VEG_PREFIX):
        veg_occluders.append(ob)
gf = bpy.data.objects.get("Grass_Field")
if gf is not None:                           # 草叢底下的草地片本身要進 model.glb（不帶粒子）
    g2 = bpy.data.objects.new("Ground_GrassField", gf.data.copy())
    gf.users_collection[0].objects.link(g2)
    g2.matrix_world = gf.matrix_world
for ob in veg_occluders:
    ob.hide_select = False
for ob in [o for o in bpy.data.objects if o.type in ("FONT", "CURVE")]:
    select_only(ob)
    bpy.ops.object.convert(target="MESH")
VEG_SET = set(veg_occluders)
for ob in [o for o in bpy.data.objects if o.type == "MESH" and o.modifiers and o not in VEG_SET]:
    select_only(ob)
    for mod in list(ob.modifiers):
        bpy.ops.object.modifier_apply(modifier=mod.name)

meshes = [o for o in bpy.data.objects if o.type == "MESH" and o not in VEG_SET]
print("植栽遮擋物（不匯出）", len(veg_occluders))
print("物件", len(meshes))
# 掃掠出來的封閉斷面，面的方向可能朝內：Cycles 算圖會自動翻面看不出來，但烘遮蔽會全黑、網頁打光也會變黑 → 統一朝外
for me in {o.data for o in meshes if o.name.startswith(("Parapet_", "Rail_", "Xiwu"))}:
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()

# ================= 2. 材質分類 =================
road_mat, BW = asphalt()
final = {}          # 物件名 → 網頁材質
shared_done = {}    # 網格名 → 網頁材質
swatch_done = {}    # 原材質名 → 網頁材質
flat_done = {}
parapet_done = {}
LIT_PREFIX = ("Xiwu", "City", "Ground", "Hill")   # 用光照貼圖顯示的粗模（共用網格也各自處理）

def obj_mats(ob):
    return [s.material for s in ob.material_slots]          # 物件層級的材質（城市方塊共用網格但顏色各自設定）


users_mats = {}
for ob in meshes:
    users_mats.setdefault(ob.data.name, set()).add(tuple(m.name if m else "" for m in obj_mats(ob)))


# ================= 2a. 每段不同的材質：每個物件各烘自己的一格 =================
UQ_TILE = (1024, 512)            # 每段一格（寬 × 高 像素）；護牆 5.55 m ≈ 每公尺 180 像素
UQ_ATLAS = 4096
UQ_COLS, UQ_ROWS = UQ_ATLAS // UQ_TILE[0], UQ_ATLAS // UQ_TILE[1]
UQ_PER = UQ_COLS * UQ_ROWS
UQ_SAMPLES = {"color": 16, "rough": 8, "normal": 8, "ao": 32}   # 每格像素取樣數（底色要抗鋸齒，遮蔽要去雜點）
uq_meta = {}                     # 網頁材質名 → {color, normal, orm}


def uses_random(nt):
    for n in nt.nodes:
        if n.type == "OBJECT_INFO" and n.outputs["Random"].is_linked:
            return True
        if n.type == "GROUP" and n.node_tree and uses_random(n.node_tree):
            return True
    return False


def split_mesh(me, mats, keep, name):
    """複製網格，只留材質槽在 keep 裡的面（槽重新編號）。"""
    m2 = me.copy()
    m2.name = name
    bm = bmesh.new()
    bm.from_mesh(m2)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index not in keep], context="FACES")
    remap = {s: i for i, s in enumerate(keep)}
    for f in bm.faces:
        f.material_index = remap[f.material_index]
    bm.to_mesh(m2)
    bm.free()
    m2.materials.clear()
    for s in keep:
        m2.materials.append(mats[s])
    return m2


def uv_get(lay):
    co = np.zeros(len(lay.data) * 2, np.float32)
    lay.data.foreach_get("uv", co)
    return co.reshape(-1, 2)


def tile_uv(me):
    """新增 UV「Tile」：展開後島嶼排進 0~1，橫向先壓一半 → 放進 2:1 的格子比例正確。原本的 UV 照舊給材質用。"""
    render_uv = next(l.name for l in me.uv_layers if l.active_render)
    lay = me.uv_layers.new(name="Tile")
    me.uv_layers.active = lay
    tmp = bpy.data.objects.new("UQ_tmp", me)
    sc.collection.objects.link(tmp)
    select_only(tmp)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.0, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    co = uv_get(me.uv_layers["Tile"])
    if np.ptp(co[:, 1]) > np.ptp(co[:, 0]):        # 長邊（沿路方向）轉成橫的，才填得滿 2:1 的格子
        co = np.stack([co[:, 1], 1.0 - co[:, 0]], 1)
    co[:, 0] *= UQ_TILE[1] / UQ_TILE[0]
    me.uv_layers["Tile"].data.foreach_set("uv", co.ravel())
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.pack_islands(margin=0.006, rotate=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.data.objects.remove(tmp)
    me.uv_layers.active = me.uv_layers[render_uv]
    for l in me.uv_layers:
        l.active_render = l.name == render_uv


def bc1_encode(img):
    """RGB 0~255（H×W×3，第 0 列 = 圖的最上面）→ BC1/DXT1 位元組。每 4×4 用主成分軸找兩端色。"""
    H, W = img.shape[:2]
    H4, W4 = (H + 3) // 4 * 4, (W + 3) // 4 * 4
    if (H4, W4) != (H, W):
        img = np.pad(img, ((0, H4 - H), (0, W4 - W), (0, 0)), mode="edge")
    blocks = img.reshape(H4 // 4, 4, W4 // 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 3).astype(np.float32)
    out = np.zeros(len(blocks), dtype=[("c0", "<u2"), ("c1", "<u2"), ("i", "<u4")])
    sh = (2 * np.arange(16)).astype(np.uint32)
    for a in range(0, len(blocks), 65536):
        b = blocks[a:a + 65536]
        mean = b.mean(1, keepdims=True)
        d = b - mean
        cov = np.einsum("nki,nkj->nij", d, d)
        v = np.ones((len(b), 3), np.float32) / np.sqrt(3)
        for _ in range(6):
            v = np.einsum("nij,nj->ni", cov, v)
            v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-12
        t = np.einsum("nki,ni->nk", d, v)
        e0 = np.clip(mean[:, 0] + v * t.max(1, keepdims=True), 0, 255)
        e1 = np.clip(mean[:, 0] + v * t.min(1, keepdims=True), 0, 255)

        def q(e):
            r = np.round(e[:, 0] * 31 / 255).astype(np.uint32)
            g = np.round(e[:, 1] * 63 / 255).astype(np.uint32)
            bb = np.round(e[:, 2] * 31 / 255).astype(np.uint32)
            return (r << 11) | (g << 5) | bb

        c0, c1 = q(e0), q(e1)
        sw = c0 < c1
        c0, c1 = np.where(sw, c1, c0), np.where(sw, c0, c1)

        def dq(c):
            r, g, bb = (c >> 11) & 31, (c >> 5) & 63, c & 31
            return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (bb << 3) | (bb >> 2)], 1).astype(np.float32)

        p0, p1 = dq(c0), dq(c1)
        pal = np.stack([p0, p1, (2 * p0 + p1) / 3, (p0 + 2 * p1) / 3], 1)
        dist = ((b[:, :, None, :] - pal[:, None, :, :]) ** 2).sum(-1)
        idx = dist.argmin(2).astype(np.uint32)
        idx[c0 == c1] = 0
        out["c0"][a:a + 65536] = c0
        out["c1"][a:a + 65536] = c1
        out["i"][a:a + 65536] = (idx << sh).sum(1, dtype=np.uint32)
    return out.tobytes()


def write_bc1(path, img):
    """含縮小層（mipmap）的 .bc1：表頭 'BC1\\0' 寬 高 層數，接著每層 BC1 資料。縮到 4×4 為止。"""
    levels, cur = [], img.astype(np.float32)
    while True:
        levels.append(bc1_encode(cur))
        if min(cur.shape[:2]) <= 4:
            break
        h, w = cur.shape[0] // 2 * 2, cur.shape[1] // 2 * 2
        cur = cur[:h, :w].reshape(h // 2, 2, w // 2, 2, 3).mean((1, 3))
    with open(path + ".tmp", "wb") as f:
        f.write(b"BC1\0" + np.array([img.shape[1], img.shape[0], len(levels)], "<u4").tobytes())
        for lv in levels:
            f.write(lv)
    os.replace(path + ".tmp", path)


TEXCONV = os.path.expanduser(r"~\Documents\tools\texconv\texconv.exe")     # 微軟 DirectXTex（BC7 壓縮，用顯示卡算）


def write_png8(path, img):
    """無損 8 位元 RGB PNG（第 0 列 = 圖的最上面，跟 glTF UV 一樣）。"""
    import struct
    import zlib
    img = np.ascontiguousarray(img, dtype=np.uint8)
    h, w = img.shape[:2]
    raw = np.concatenate([np.zeros((h, 1), np.uint8), img.reshape(h, w * 3)], 1).tobytes()

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)

    with open(path + ".tmp", "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    os.replace(path + ".tmp", path)


def write_bc7(png, dst):
    """無損 PNG → .bc7（texconv 壓 BC7 含全部縮小層，再把 DDS 的資料搬進跟 .bc1 一樣的簡單格式：
    表頭 'BC7\\0' 寬 高 層數（<u4），接著每層 BC7 資料，每 4×4 一塊 16 位元組）。原值照存，不做 gamma 轉換。"""
    import subprocess
    import tempfile
    tmp = tempfile.mkdtemp(prefix="bc7_")
    subprocess.run([TEXCONV, "-nologo", "-y", "-f", "BC7_UNORM", "-m", "0", "--ignore-srgb", "-o", tmp, png],
                   check=True, stdout=subprocess.DEVNULL)
    dds = os.path.join(tmp, os.path.splitext(os.path.basename(png))[0] + ".dds")
    buf = open(dds, "rb").read()
    h, w = (int(x) for x in np.frombuffer(buf, "<u4", 2, 12))          # DDS 表頭：dwHeight、dwWidth
    mips = int(np.frombuffer(buf, "<u4", 1, 28)[0]) or 1               # dwMipMapCount
    four = buf[84:88]                                                  # 像素格式的 FourCC
    off = 4 + 124 + (20 if four == b"DX10" else 0)
    with open(dst + ".tmp", "wb") as f:
        f.write(b"BC7\0" + np.array([w, h, mips], "<u4").tobytes() + buf[off:])
    os.replace(dst + ".tmp", dst)
    shutil.rmtree(tmp, ignore_errors=True)


def write_lo_jpg(img, dst, size):
    """手機版（還不支援 BC7）：縮成 size 的 JPG。"""
    f = img.shape[0] // size
    small = img.reshape(size, f, img.shape[1] // f, f, 3).mean((1, 3)) if f > 1 else img.astype(np.float32)
    h, w = small.shape[:2]
    im = bpy.data.images.new("lo", w, h, alpha=False)
    im.colorspace_settings.name = "Non-Color"
    a = np.ones((h, w, 4), np.float32)
    a[..., :3] = np.flipud(small) / 255.0
    im.pixels = a.ravel()
    im.filepath_raw = dst
    im.file_format = "JPEG"
    sc.render.image_settings.quality = 95
    im.save()
    bpy.data.images.remove(im)


def write_uq(stem, img, lo_size):
    """每段護欄圖集：無損 PNG 母檔 → 電腦用 .bc7、手機用 _lo.jpg。"""
    png = stem + ".png"
    write_png8(png, img)
    if os.path.exists(TEXCONV):
        write_bc7(png, stem + ".bc7")
    write_lo_jpg(img, stem + "_lo.jpg", lo_size)


def placeholder(name, rgb, nc):
    im = bpy.data.images.new(name, 4, 4, alpha=False)
    im.colorspace_settings.name = "Non-Color" if nc else "sRGB"
    im.pixels = list(rgb + (1.0,)) * 16
    im.pack()
    return im


PH = {"color": placeholder("uq_ph_color", (0.5, 0.5, 0.5), False), "rough": placeholder("uq_ph_rough", (1.0, 1.0, 1.0), True),
      "normal": placeholder("uq_ph_normal", (0.5, 0.5, 1.0), True), "ao": placeholder("uq_ph_ao", (1.0, 1.0, 1.0), True)}

uq_groups = {}
for ob in meshes:
    mats = obj_mats(ob)
    if any(m and m.node_tree and uses_random(m.node_tree) for m in mats):
        uq_groups.setdefault(ob.data.name, []).append(ob)
extra_objs = []
for tpl_name, obs in uq_groups.items():
    obs.sort(key=lambda o: o.name)
    tag = tpl_name.replace(".", "_")
    T = obs[0].data
    mats = obj_mats(obs[0])
    U = [i for i, m in enumerate(mats) if m and m.node_tree and uses_random(m.node_tree)]
    P = [i for i in range(len(mats)) if i not in U]
    print(f"每段各烘：{tpl_name} {len(obs)} 段，各自的材質槽 {[mats[i].name for i in U]}，共用的 {[mats[i].name for i in P]}")
    Tc = split_mesh(T, mats, U, tpl_name + "_UQ")
    tile_uv(Tc)
    Tp = split_mesh(T, mats, P, tpl_name + "_P") if P else None
    n_atlas = (len(obs) + UQ_PER - 1) // UQ_PER
    # 烘焙：每段烘到自己的一張小圖（1024×512），烘完再拼成圖集。
    # （直接烘到 4096 圖集時，Blender 每烘一段都要把整張圖集掃一遍 → 慢 30 倍）
    obj_mats_bake = {}
    for i, ob in enumerate(obs):
        a, t = divmod(i, UQ_PER)
        mw = ob.matrix_world.copy()
        me = Tc.copy()
        ob.data = me                                # 物件名字不變 → Blender 的隨機值不變
        for slot in ob.material_slots:
            slot.link = "DATA"
        me.materials.clear()
        lst = []
        for m in Tc.materials:                      # 每段一份材質複製（只多了圖片節點，不影響隨機值）
            mb = m.copy()
            n = mb.node_tree.nodes.new("ShaderNodeTexImage")
            u = mb.node_tree.nodes.new("ShaderNodeUVMap")
            u.uv_map = "Tile"
            mb.node_tree.links.new(u.outputs["UV"], n.inputs["Vector"])
            mb.node_tree.nodes.active = n
            me.materials.append(mb)
            lst.append((mb, n))
        obj_mats_bake[ob.name] = lst
        co = uv_get(me.uv_layers["Tile"])           # 先放在自己小圖裡（留邊）
        co[:, 0] = 0.006 + 0.988 * co[:, 0]
        co[:, 1] = 0.012 + 0.976 * co[:, 1]
        me.uv_layers["Tile"].data.foreach_set("uv", co.ravel())
        ob["uq_atlas"] = a
        ob["uq_tile"] = t
        if Tp is not None:                          # 漆的部分：每段在 Blender 也一樣，另放一個共用網格的物件
            p = bpy.data.objects.new(ob.name + "_P", Tp)
            ob.users_collection[0].objects.link(p)
            p.matrix_world = mw
            extra_objs.append(p)
    # ---- 烘「各自」的部分：每種一次烘全部段（每段寫進自己圖集裡自己的格子）----
    all_files = [{k: os.path.join(TEX, f"uq2_{tag}_{a:02d}_{k}.bc7") for k in ("color", "normal", "orm")}   # uq2：長邊轉橫的排法
                 for a in range(n_atlas)]
    def atlas_names(a):
        return [o.name for o in obs if o["uq_atlas"] == a]

    def atlas_done(a):
        # 跑過的不重跑：.bc7（或 Kaggle 的 png 母檔）已存在就沿用；有清單（.json）時段落名單要一樣才算
        f = all_files[a]
        if not REUSE:
            return False
        man = f["color"][:-len("_color.bc7")] + ".json"
        if os.path.exists(man):
            with open(man, encoding="utf-8") as fh:
                if json.load(fh) != atlas_names(a):
                    print("段落變了，重烘", tag, a, flush=True)
                    return False
        if all(os.path.exists(p) for p in f.values()):
            return True                             # 已經是 BC7 的不再跑；只有舊 .bc1 的不算好（送 Kaggle 烘 PNG 母檔，回來壓 BC7）
        pngs = {k: p[:-4] + ".png" for k, p in f.items()}
        if all(os.path.exists(p) for p in pngs.values()):     # Kaggle 烘好的 PNG 母檔：有 texconv 就壓成 BC7
            if os.path.exists(TEXCONV):
                for k in f:
                    write_bc7(pngs[k], f[k])
                print("png → bc7", tag, a, flush=True)
            return True
        return False

    todo = [a for a in range(n_atlas) if a % PART_N == PART_K and not atlas_done(a)]
    print(f"  {tag}: {len(obs)} 段 {n_atlas} 張，要烘 {todo}", flush=True)
    if "dry" in ARGS:                               # dry：只列出要烘哪些，不烘
        todo = []
    if todo:
        bobs = [o for o in obs if o["uq_atlas"] in todo]
        print(f"  烘圖集 {todo}（part {PART_K}/{PART_N}），{len(bobs)} 段", flush=True)
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        for o in bobs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = bobs[0]
        got = {a: {k: np.zeros((UQ_ATLAS, UQ_ATLAS, 3), np.uint8) for k, *_ in KINDS} for a in todo}
        TW, TH = UQ_TILE
        for k, btype, extra, nc, _ in KINDS:
            ims = {}
            for ob in bobs:
                im = bpy.data.images.new(f"uq_{k}_{ob.name}", TW, TH, alpha=False)
                im.colorspace_settings.name = "Non-Color" if nc else "sRGB"
                for mb, n in obj_mats_bake[ob.name]:
                    n.image = im
                    mb.node_tree.nodes.active = n
                ims[ob.name] = im
            sc.cycles.samples = UQ_SAMPLES[k]
            t0 = time.time()
            bpy.ops.object.bake(type=btype, use_clear=True, margin=4, uv_layer="Tile", **extra)
            print(f"  {tag} {k} {time.time() - t0:.0f} s", flush=True)
            sc.cycles.samples = 16
            px = np.empty(TW * TH * 4, np.float32)
            for ob in bobs:
                im = ims[ob.name]
                im.pixels.foreach_get(px)
                t = ob["uq_tile"]
                col, row = t % UQ_COLS, t // UQ_COLS
                y0 = (UQ_ROWS - 1 - row) * TH          # 圖集由上往下存，UV 的 row 從下面數
                # Blender 由下往上 → 圖由上往下；存 8 位元省記憶體
                got[ob["uq_atlas"]][k][y0:y0 + TH, col * TW:(col + 1) * TW] = \
                    np.round(np.flipud(px.reshape(TH, TW, 4)[..., :3]) * 255.0).astype(np.uint8)
                bpy.data.images.remove(im)
        for a in todo:
            g, files = got[a], all_files[a]
            write_uq(files["color"][:-4], g["color"], 1024)
            write_uq(files["normal"][:-4], g["normal"], 512)
            orm = np.stack([g["ao"][..., 0], g["rough"][..., 0], np.zeros_like(g["ao"][..., 0])], -1).astype(np.float32)
            orm = orm.reshape(UQ_ATLAS // 2, 2, UQ_ATLAS // 2, 2, 3).mean((1, 3))   # 遮蔽／粗糙度變化慢，半解析度
            write_uq(files["orm"][:-4], np.round(orm).astype(np.uint8), 512)
            got[a] = None
            with open(files["color"][:-len("_color.bc7")] + ".json", "w", encoding="utf-8") as fh:
                json.dump(atlas_names(a), fh)
            print("uq written", tag, a, flush=True)
    else:
        print("reuse uq", tag)
    if UQ_ONLY:
        continue
    for a in range(n_atlas):
        files = all_files[a]
        aobs = [o for o in obs if o["uq_atlas"] == a]
        wm = pbr(f"UQ_{tag}_{a:02d}", PH)
        uq_meta[wm.name] = {k: "tex/" + os.path.basename(p if os.path.exists(p) or not os.path.exists(p[:-4] + ".bc1")
                                                          else p[:-4] + ".bc1")      # 沿用的舊圖集是 .bc1
                            for k, p in files.items()}
        for o in aobs:
            final[o.name] = [wm]
    for o in obs:                                   # UV 從「自己小圖」換成「圖集裡自己的格子」
        t = o["uq_tile"]
        col, row = t % UQ_COLS, t // UQ_COLS
        co = uv_get(o.data.uv_layers["Tile"])
        co[:, 0] = (col + co[:, 0]) / UQ_COLS
        co[:, 1] = (row + co[:, 1]) / UQ_ROWS
        o.data.uv_layers["Tile"].data.foreach_set("uv", co.ravel())
        keep_only_uv(o.data, "Tile")
    # ---- 共用的漆：烘一次（放在第一段的位置烘，周圍遮蔽跟 Blender 一樣）----
    if Tp is not None:
        b = Tp.uv_layers.new(name="Bake")
        Tp.uv_layers.active = b
        tmp = bpy.data.objects.new("UQP_bake", Tp)
        sc.collection.objects.link(tmp)
        tmp.matrix_world = obs[0].matrix_world
        select_only(tmp)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.004, scale_to_bounds=False)
        bpy.ops.object.mode_set(mode="OBJECT")
        imgs = bake(tmp, "mesh_" + tag + "_paint", 2048, "Bake")
        bpy.data.objects.remove(tmp)
        shared_done[Tp.name] = pbr(Tp.name + "_pbr", imgs)
        keep_only_uv(Tp, "Bake")
        for p in extra_objs:
            if p.data is Tp:
                final[p.name] = [shared_done[Tp.name]]
if UQ_ONLY:
    print(f"== uq_only part {PART_K}/{PART_N} 完成", flush=True)
    sys.exit(0)
meshes += extra_objs
print("每段各烘的材質", len(uq_meta))

for ob in meshes:
    if ob.name in final:
        continue
    me = ob.data
    mats = obj_mats(ob)
    src = mats[0] if mats else None
    if ob.name.startswith("Road_Surface"):
        final[ob.name] = [road_mat]
        continue
    if src is None:
        continue
    if not any(is_proc(m) for m in mats):
        out = []
        for m in mats:                            # 車身＋車窗：每個材質槽各自轉
            if m.name not in flat_done:
                flat_done[m.name] = flat(m)
            out.append(flat_done[m.name])
        final[ob.name] = out
        continue
    if ob.name.startswith("Parapet_"):
        side = ob.name.split(".")[0]
        # 掃掠 UV：u = 沿路 0~段長、v = 斷面周長 → 0~1
        uvl = me.uv_layers["UVMap"]
        co = np.zeros(len(uvl.data) * 2, np.float32)
        uvl.data.foreach_get("uv", co)
        co = co.reshape(-1, 2)
        side_faces = len(me.polygons) - 2
        nside = sum(len(me.polygons[i].loop_indices) for i in range(side_faces))
        umax, vmax = co[:nside, 0].max(), co[:nside, 1].max()
        b = me.uv_layers.new(name="Bake")
        bd = co.copy()
        bd[:nside, 0] /= max(umax, 1e-6) * 1.02
        bd[:nside, 1] /= vmax * 1.02
        bd[nside:] = 0.995                         # 端面縮到角落（端面被隔壁段擋住看不到）
        b.data.foreach_set("uv", bd.ravel())
        if side not in parapet_done:
            imgs = bake(ob, f"{side}_seg", 1024, "Bake")
            parapet_done[side] = pbr(f"{side}_pbr", imgs)
        keep_only_uv(me, "Bake")
        final[ob.name] = [parapet_done[side]]
        continue
    if me.users > 1 and len(users_mats[me.name]) == 1 and not ob.name.startswith(LIT_PREFIX):
        if me.name not in shared_done:
            b = me.uv_layers.new(name="Bake")
            me.uv_layers.active = b
            select_only(ob)
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.mesh.select_all(action="SELECT")
            bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.004, scale_to_bounds=False)
            bpy.ops.object.mode_set(mode="OBJECT")
            imgs = bake(ob, "mesh_" + me.name.replace(".", "_"), 2048 if me.name.startswith("BP_") else 1024, "Bake")
            shared_done[me.name] = pbr(me.name + "_pbr", imgs)
            keep_only_uv(me, "Bake")
        final[ob.name] = [shared_done[me.name]]
        continue
    key = src.name
    if key not in swatch_done:
        size = next((v for k, v in SWATCH_M.items() if key.startswith(k)), 8.0)
        suffix = "_tile" if key.startswith("Paint_") else "_lit"    # _lit：網頁用「貼圖 × 烘光」
        swatch_done[key] = (pbr(key + suffix, swatch(src, size), scale=size), size)
    if me.users > 1:
        ob.data = me = me.copy()                  # 共用網格但顏色不同：各自用世界座標 UV
    box_uv(ob)
    keep_only_uv(me, "UVMap")
    final[ob.name] = [swatch_done[key][0]]

# ================= 3. 換材質、同材質合併 =================
groups = {}
instanced = {}       # 共用網格（護牆單元、中央護欄、防眩支柱）：不合併，用 glTF GPU 實例（EXT_mesh_gpu_instancing）
for ob in meshes:
    if ob.name in final and ob.data.name in shared_done:
        me = ob.data
        if me.name not in instanced:
            me.materials.clear()
            for m in final[ob.name]:
                me.materials.append(m)
            instanced[me.name] = []
        for slot in ob.material_slots:
            slot.link = "DATA"
        instanced[me.name].append(ob)
for ob in meshes:
    if ob.name not in final or ob.data.name in instanced:
        continue
    if ob.data.users > 1:
        ob.data = ob.data.copy()                   # 合併前先獨立（共用網格的 UV 已是 Bake）
    ob.data.materials.clear()
    for m in final[ob.name]:
        ob.data.materials.append(m)
    for slot in ob.material_slots:
        slot.link = "DATA"
    for l in list(ob.data.uv_layers)[1:]:
        ob.data.uv_layers.remove(l)
    if ob.data.uv_layers:
        ob.data.uv_layers[0].name = "UVMap"
    else:
        ob.data.uv_layers.new(name="UVMap")
    groups.setdefault("+".join(m.name for m in final[ob.name]), []).append(ob)
merged = []
for mname, obs in groups.items():
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    if len(obs) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.name = "W_" + mname
    merged.append(ob)
    print("合併", mname, len(obs))
inst_roots = []
for mname, obs in instanced.items():
    root = bpy.data.objects.new("I_" + mname, None)      # 匯出器的 GPU 實例只認「同一個空物件底下」的物件
    sc.collection.objects.link(root)
    for o in obs:
        mw = o.matrix_world.copy()
        o.parent = root
        o.matrix_world = mw
    inst_roots.append(root)
    print("實例", mname, len(obs))

# ================= 3b. 光照貼圖（lightmap）：把 Blender Cycles 的光烘成貼圖 =================
# 粗模（名稱 _lit：高架、橋墩、城市、地面、樹）在網頁用「底色貼圖 × 光照貼圖」顯示，
# 明暗（含高架下的遮擋、地面反彈光）直接是 Cycles 算的；用第二組 UV「LM」（glTF TEXCOORD_1）。
# 用三.js 內建的 lightMap（uv1）。整個場景都在，遮擋才算得到。
def blur(a, r):
    """簡單方框模糊三次 ≈ 高斯，去掉烘焙雜點（光照本來就很柔）。"""
    for _ in range(3):
        for ax in (0, 1):
            c = np.cumsum(np.pad(a, [(r + 1, r) if i == ax else (0, 0) for i in range(3)], mode="edge"), axis=ax)
            hi = np.take(c, np.arange(2 * r + 1, c.shape[ax]), axis=ax)
            lo = np.take(c, np.arange(0, c.shape[ax] - 2 * r - 1), axis=ax)
            a = (hi - lo) / (2 * r + 1)
    return a


lightmaps = {}
for ob in merged:
    mname = ob.data.materials[0].name
    if not mname.endswith("_lit"):
        continue
    lm_res = 4096 if mname.startswith("Viaduct") else 2048
    path = os.path.join(TEX, f"lm_{mname}.png")
    me = ob.data
    lm = me.uv_layers.new(name="LM")
    me.uv_layers.active = lm
    select_only(ob)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.0, area_weight=0.0, scale_to_bounds=False)
    bpy.ops.uv.pack_islands(margin=4.0 / lm_res, rotate=True)
    bpy.ops.object.mode_set(mode="OBJECT")
    me.uv_layers.active = me.uv_layers["UVMap"]
    for l in me.uv_layers:
        l.active_render = l.name == "UVMap"
    if not (REUSE_LM and os.path.exists(path)):
        im = bpy.data.images.new("lm_" + mname, lm_res, lm_res, alpha=False, float_buffer=True)
        im.colorspace_settings.name = "Linear Rec.709"
        mat = me.materials[0]
        n = mat.node_tree.nodes.new("ShaderNodeTexImage")
        u = mat.node_tree.nodes.new("ShaderNodeUVMap")
        u.uv_map = "LM"
        mat.node_tree.links.new(u.outputs["UV"], n.inputs["Vector"])
        n.image = im
        mat.node_tree.nodes.active = n
        sc.cycles.samples = 64
        bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, use_clear=True, margin=6, uv_layer="LM")
        a = np.array(im.pixels[:], dtype=np.float32).reshape(lm_res, lm_res, 4)
        a[..., :3] = blur(a[..., :3], 1)
        print("lightmap", mname, "max", round(float(a[..., :3].max()), 3))
        # 存 8-bit sRGB PNG（暗部精度比線性好）；網頁讀成 sRGB 再解回線性
        a[..., :3] = np.where(a[..., :3] <= 0.0031308, a[..., :3] * 12.92,
                              1.055 * np.power(np.clip(a[..., :3], 0, None), 1 / 2.4) - 0.055)
        out = bpy.data.images.new("lm8_" + mname, lm_res, lm_res, alpha=False)
        out.colorspace_settings.name = "Non-Color"   # 已經自己編碼成 sRGB，存檔時不要再轉
        a[..., 3] = 1
        out.pixels = np.clip(a, 0, 1).ravel()
        out.filepath_raw = path
        out.file_format = "PNG"
        out.save()
        mat.node_tree.nodes.remove(n)
        mat.node_tree.nodes.remove(u)
        sc.cycles.samples = 16
    else:
        print("reuse lightmap", mname)
    lightmaps[mname] = "tex/" + os.path.basename(path)


# ================= 4. 相機（照 build_world 重建，跟 w3 算圖同位置同視角） =================
ns = BW
ways = ns["load_ways"]()
mid, tan, left, s, side_a = ns["median_line"](ways)
pano = ns["pano_local"]()
k = int(np.argmin(np.linalg.norm(mid - pano, axis=1)))
cams_def = []
for name, h, pt in (("w_sv03_driver_east_h110", 110, 88), ("w_sv02_driver_west_h290", 290, 88),
                    ("w_sv01_outer_edge_h200", 200, 80), ("sv01_oblique_west_h320", 320, 90)):
    cams_def.append((ns["sv_cam"]("Cam_" + name, pano, h, pt), f"{VER}_{name}.png", (800, 484)))
p, tdir = mid[k], tan[k]
air = p + left[k] * side_a * 45 - tdir * 60
cams_def.append((ns["look_at_cam"]("Cam_Aerial", (air[0], air[1], 35.0), (*(p + tdir * 40), 0.0), 30),
                 f"{VER}_aerial.png", (1600, 900)))
bpy.context.view_layer.update()
C = Matrix.Rotation(-math.pi / 2, 4, "X")
web_ref = os.path.join(OUT, "ref")
os.makedirs(web_ref, exist_ok=True)
cams = []
for ob, ref, (w, h) in cams_def:
    cd = ob.data
    if cd.sensor_fit == "VERTICAL":
        vfov = 2 * math.atan(cd.sensor_height / 2 / cd.lens)
    else:
        sw = cd.sensor_width if cd.sensor_fit == "HORIZONTAL" or w >= h else cd.sensor_height
        vfov = 2 * math.atan(math.tan(math.atan(sw / 2 / cd.lens)) * h / w)
    loc, rot, _ = (C @ ob.matrix_world).decompose()
    src = os.path.join(RENDERS, ref)
    if os.path.exists(src):
        shutil.copy(src, os.path.join(web_ref, ref))
    cams.append({"name": ob.name, "pos": list(loc), "quat": [rot.x, rot.y, rot.z, rot.w],
                 "vfov": math.degrees(vfov), "res": [w, h], "ref": "ref/" + ref})
with open(os.path.join(OUT, "cameras.json"), "w", encoding="utf-8") as f:
    json.dump({"exposure_stops": sc.view_settings.exposure, "view_transform": sc.view_settings.view_transform,
               "lightmaps": lightmaps, "unique": uq_meta, "cameras": cams}, f, ensure_ascii=False, indent=1)
print("cameras", len(cams))

# ================= 5. 匯出 glb =================
inst_children = {o for r in inst_roots for o in r.children}
for ob in bpy.data.objects:
    ob.select_set(ob in merged or ob in inst_roots or ob in inst_children)
glb = os.path.join(OUT, "model.glb")
tmp = glb + ".tmp.glb"                       # 先寫暫存檔，寫完才換掉 → 網頁不會讀到寫一半的檔
bpy.ops.export_scene.gltf(filepath=tmp, export_format="GLB", use_selection=True, export_apply=True,
                          export_cameras=False, export_lights=False, export_yup=True, export_image_format="AUTO",
                          export_gpu_instances=True)
os.replace(tmp, glb)
print("exported", glb, os.path.getsize(glb) // 1024, "KB")

# ================= 6. 天空 HDR ＋ 河面反射探針 =================
# 河面：Cycles 的水會倒映橋、橋墩、河岸；網頁只會反射天空 → 太亮。
# 在橋下河面上方算一張含場景的全景（反射探針），網頁的水用它當反射環境。
river = next((o for o in merged if o.name.startswith("W_River")), None)
probe = None
if river is not None:
    rz = max((river.matrix_world @ v.co).z for v in river.data.vertices)
    # 探針放在橋旁 40 m 的開闊水面（看得到的水大多在橋旁；放橋正下方會把橋底的暗面套到整片水）
    q = mid[k] + left[k] * side_a * 40.0
    probe = (float(q[0]), float(q[1]), rz + 1.5)
    cdp = bpy.data.cameras.new("Probe")
    cdp.type = "PANO"
    try:
        cdp.panorama_type = "EQUIRECTANGULAR"
    except AttributeError:
        cdp.cycles.panorama_type = "EQUIRECTANGULAR"
    pr = bpy.data.objects.new("Probe", cdp)
    sc.collection.objects.link(pr)
    pr.location = probe
    pr.rotation_euler = (math.pi / 2, 0, 0)
    river.hide_render = True
    sc.camera = pr
    sc.render.resolution_x, sc.render.resolution_y = 1024, 512
    sc.render.resolution_percentage = 100
    sc.cycles.samples = 64
    sc.cycles.use_denoising = True
    sc.render.image_settings.file_format = "HDR"
    sc.render.filepath = os.path.join(OUT, "probe_river.hdr")
    bpy.ops.render.render(write_still=True)
    sc.cycles.use_denoising = False
    print("probe", probe)
for ob in bpy.data.objects:
    ob.hide_render = True
cd = bpy.data.cameras.new("Pano")
cd.type = "PANO"
try:
    cd.panorama_type = "EQUIRECTANGULAR"
except AttributeError:
    cd.cycles.panorama_type = "EQUIRECTANGULAR"
pano_ob = bpy.data.objects.new("Pano", cd)
sc.collection.objects.link(pano_ob)
pano_ob.rotation_euler = (math.pi / 2, 0, 0)
sc.camera = pano_ob
sc.render.resolution_x, sc.render.resolution_y = 1024, 512
sc.render.resolution_percentage = 100
sc.cycles.samples = 32
sc.render.image_settings.file_format = "HDR"
sc.render.filepath = os.path.join(OUT, "sky.hdr")
bpy.ops.render.render(write_still=True)
print("DONE")
