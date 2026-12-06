"""把 lab/game 的 .blend 轉成網頁用的 .glb（穩定做法：烘貼圖 + Blender 內建 glTF 匯出）。

為什麼要烘：程式材質（節點運算、雜訊、物件座標）glTF 帶不過去，網頁上會變一片純色。
所以每個物件先用 Cycles 把「底色、粗糙度、法線」烘成 PNG，再換成標準 PBR 材質匯出。
同時輸出：
  - 天空環境 sky.hdr（把 Blender 的陰天世界算成全景 HDR，網頁用它打光，光線才會一樣）
  - cameras.json（Blender 每台算圖相機的位置、方向、垂直視角、對應的 Blender 算圖）

用法：blender -b <檔.blend> --factory-startup -P tools/export_web.py -- <輸出資料夾> [貼圖解析度]
"""
import json
import math
import os
import shutil
import sys

import bpy
from mathutils import Matrix

ARGS = sys.argv[sys.argv.index("--") + 1:]
OUT = os.path.abspath(ARGS[0])
RES = int(ARGS[1]) if len(ARGS) > 1 else 2048
REUSE = "rebake" not in ARGS      # 預設沿用已烘好的貼圖；加 rebake 才重烘
TEX = os.path.join(OUT, "tex")
os.makedirs(TEX, exist_ok=True)
BLEND_DIR = os.path.dirname(bpy.data.filepath)
RENDERS = os.path.join(BLEND_DIR, "renders")

sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.samples = 16
sc.cycles.use_denoising = False
sc.render.bake.margin = 8
sc.render.bake.use_clear = True

# 大平面（路面、遠景地面）不烘，直接給簡單材質；標線也是純色
NO_BAKE_PREFIX = ("Road", "EdgeLine", "Dash", "Below")


def select_only(ob):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob


def add_bake_uv(ob):
    """加一組 0~1、不重疊的 UV「Bake」來放烘焙結果；原本的 UVMap 留著給材質取樣。"""
    me = ob.data
    if "Bake" in me.uv_layers:
        return
    uv = me.uv_layers.new(name="Bake")
    for l in me.uv_layers:
        l.active_render = (l.name == "UVMap") or (l.name == "Bake" and len(me.uv_layers) == 1)
    me.uv_layers.active = uv
    select_only(ob)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.004, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode="OBJECT")


def bake_object(ob, name, res):
    """烘底色、粗糙度、法線，回傳三張圖。材質先複製一份，原本的不動。"""
    add_bake_uv(ob)
    imgs = {}
    for kind, colorspace in (("color", "sRGB"), ("rough", "Non-Color"), ("normal", "Non-Color"), ("ao", "Non-Color")):
        im = bpy.data.images.new(f"{name}_{kind}", res, res, alpha=False, float_buffer=False)
        im.colorspace_settings.name = colorspace
        imgs[kind] = im
    mats = []
    for slot in ob.material_slots:
        m = slot.material.copy()
        slot.material = m
        mats.append(m)
    nodes = []
    for m in mats:
        n = m.node_tree.nodes.new("ShaderNodeTexImage")
        uvn = m.node_tree.nodes.new("ShaderNodeUVMap")
        uvn.uv_map = "Bake"
        m.node_tree.links.new(uvn.outputs["UV"], n.inputs["Vector"])
        nodes.append(n)
    select_only(ob)
    if REUSE and all(os.path.exists(os.path.join(TEX, f"{name}_{k}.png")) for k in imgs):
        for k in imgs:                            # 已經烘過：直接讀舊圖（UV 是同一個網格同一種展開，位置一樣）
            imgs[k].source = "FILE"
            imgs[k].filepath = os.path.join(TEX, f"{name}_{k}.png")
            imgs[k].reload()
        print("reuse", name)
        return imgs
    for kind, btype, extra in (("color", "DIFFUSE", {"pass_filter": {"COLOR"}}),
                               ("rough", "ROUGHNESS", {}),
                               ("normal", "NORMAL", {"normal_space": "TANGENT"}),
                               ("ao", "AO", {})):     # 遮蔽：網頁只有環境光，靠它補回凹處、管下的暗部
        for m, n in zip(mats, nodes):
            n.image = imgs[kind]
            m.node_tree.nodes.active = n
            n.select = True
        bpy.ops.object.bake(type=btype, use_clear=True, margin=8, uv_layer="Bake", **extra)
        path = os.path.join(TEX, f"{name}_{kind}.png")
        imgs[kind].filepath_raw = path
        imgs[kind].file_format = "PNG"
        imgs[kind].save()
        print("baked", path)
    return imgs


def pbr_material(name, imgs):
    """glTF 標準 PBR：底色貼圖、粗糙度貼圖、法線貼圖，全部走 Bake UV。"""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    uvn = nt.nodes.new("ShaderNodeUVMap")
    uvn.uv_map = "Bake"

    def tex(kind):
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = imgs[kind]
        nt.links.new(uvn.outputs["UV"], n.inputs["Vector"])
        return n
    nt.links.new(tex("color").outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex("rough").outputs["Color"], bsdf.inputs["Roughness"])
    bsdf.inputs["Metallic"].default_value = 0.0
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.uv_map = "Bake"
    nt.links.new(tex("normal").outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    # glTF 遮蔽貼圖：匯出器認得名為「glTF Material Output」的節點群組的 Occlusion 輸入
    grp = bpy.data.node_groups.get("glTF Material Output")
    if grp is None:
        grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
        grp.interface.new_socket(name="Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    gn = nt.nodes.new("ShaderNodeGroup")
    gn.node_tree = grp
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(tex("ao").outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs[0], gn.inputs["Occlusion"])
    return m


def flat_material(src):
    """不烘的物件：取原材質 Principled 的底色/粗糙度數值。"""
    m = bpy.data.materials.new(src.name + "_web")
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    sp = next((n for n in src.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if sp is not None:
        for k in ("Base Color", "Roughness", "Metallic"):
            if not sp.inputs[k].is_linked:
                p.inputs[k].default_value = sp.inputs[k].default_value
    return m


def road_material():
    """柏油：原貼圖先乘上建造腳本的反照率增益存成新圖，用公尺 UV＋貼圖縮放（KHR_texture_transform），網頁上照樣重複鋪。"""
    import numpy as np
    src_dir = os.path.join(os.path.dirname(os.path.dirname(BLEND_DIR)), "game", "assets", "roads", "asphalt", "textures")
    target = (0.093 * 0.95, 0.102 * 0.95, 0.105 * 0.95)
    out = {}
    for kind in ("diff", "rough", "nor_gl"):
        im = bpy.data.images.load(os.path.join(src_dir, f"asphalt_02_nocrack_{kind}_2k.png"), check_existing=True)
        if kind == "diff":
            a = np.array(im.pixels[:], dtype=np.float32).reshape(-1, 4)
            med = np.median(a[::97, :3], 0)
            # 跟材質節點一樣：在線性值上乘增益（Blender 讀進來的 pixels 是線性的）
            # Blender 材質是：線性貼圖值 × (目標 / sRGB 中位數)。這裡照做：先解碼成線性、乘、再編碼回 sRGB
            g = np.array(target) / med
            s_ = a[:, :3]
            lin = np.where(s_ <= 0.04045, s_ / 12.92, ((s_ + 0.055) / 1.055) ** 2.4) * g
            a[:, :3] = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(np.clip(lin, 0, None), 1 / 2.4) - 0.055)
            im2 = bpy.data.images.new("asphalt_web_diff", im.size[0], im.size[1])
            im2.pixels = np.clip(a, 0, 1).ravel()
            im2.filepath_raw = os.path.join(TEX, "asphalt_web_diff.png")
            im2.file_format = "PNG"
            im2.save()
            im = im2
        elif kind == "rough":
            a = np.array(im.pixels[:], dtype=np.float32).reshape(-1, 4)
            a[:, :3] = 0.82 + a[:, :3] * 0.18          # 跟建造腳本的 MapRange 0.82–1.0 一樣
            im2 = bpy.data.images.new("asphalt_web_rough", im.size[0], im.size[1])
            im2.pixels = a.ravel()
            im2.colorspace_settings.name = "Non-Color"
            im2.filepath_raw = os.path.join(TEX, "asphalt_web_rough.png")
            im2.file_format = "PNG"
            im2.save()
            im = im2
        else:
            im.colorspace_settings.name = "Non-Color"
        out[kind] = im
    m = bpy.data.materials.new("Asphalt_web")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Specular IOR Level"].default_value = 0.25
    uvn = nt.nodes.new("ShaderNodeUVMap")
    uvn.uv_map = "UVMap"
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (0.5, 0.5, 1)      # 貼圖 2 m 一格
    nt.links.new(uvn.outputs["UV"], mp.inputs["Vector"])

    def tex(kind):
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = out[kind]
        nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
        return n
    nt.links.new(tex("diff").outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex("rough").outputs["Color"], bsdf.inputs["Roughness"])
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(tex("nor_gl").outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def metre_uv(ob):
    me = ob.data
    uv = me.uv_layers.get("UVMap") or me.uv_layers.new(name="UVMap")
    for poly in me.polygons:
        for li in poly.loop_indices:
            co = ob.matrix_world @ me.vertices[me.loops[li].vertex_index].co
            uv.data[li].uv = (co.x, co.y)


# ---------------- 1. 烘焙 ----------------
done_meshes = {}
for ob in list(bpy.data.objects):
    if ob.type != "MESH" or ob.hide_render:
        continue
    if ob.name.startswith(NO_BAKE_PREFIX):
        if ob.name.startswith("Road"):
            metre_uv(ob)
            ob.data.materials[0] = road_material()
        else:
            ob.data.materials[0] = flat_material(ob.data.materials[0])
        continue
    me = ob.data
    if me.name in done_meshes:                   # 共用網格（支架實例）只烘一次
        continue
    single = me.users > 1 and not me.name.startswith("PP_Bracket")
    if single:                                   # 護牆段共用網格但材質靠物件座標/隨機值，每段各烘一份
        ob.data = me.copy()
        me = ob.data
    select_only(ob)
    for mod in list(ob.modifiers):
        bpy.ops.object.modifier_apply(modifier=mod.name)
    safe = ob.name.replace(".", "_")
    res = RES if ob.name.startswith("PP_Segment") else RES // 2
    imgs = bake_object(ob, safe, res)
    pm = pbr_material(safe + "_pbr", imgs)
    ob.data.materials.clear()
    for slot in ob.material_slots:
        slot.link = "DATA"
    ob.data.materials.append(pm)
    ob.material_slots[0].link = "DATA"
    ob.material_slots[0].material = pm
    for l in list(ob.data.uv_layers):            # 只留 Bake UV（匯出成 TEXCOORD_0）
        if l.name != "Bake":
            ob.data.uv_layers.remove(l)
    done_meshes[me.name] = pm
# 共用支架網格的其他實例：修改器已套用在網格上，清掉物件層級的覆蓋
for ob in bpy.data.objects:
    if ob.type == "MESH" and ob.data.name in done_meshes:
        for slot in ob.material_slots:
            slot.link = "DATA"

# ---------------- 2. 相機 ----------------
C = Matrix.Rotation(-math.pi / 2, 4, "X")        # Blender Z 朝上 → glTF/three.js Y 朝上
cams = []
web_ref = os.path.join(OUT, "ref")
os.makedirs(web_ref, exist_ok=True)
for ob in bpy.data.objects:
    if ob.type != "CAMERA" or "res" not in ob:
        continue
    w, h = ob["res"]
    cd = ob.data
    if cd.type == "ORTHO":
        continue
    if cd.sensor_fit == "VERTICAL":
        vfov = 2 * math.atan(cd.sensor_height / 2 / cd.lens)
    else:
        hfov = 2 * math.atan(cd.sensor_width / 2 / cd.lens)
        vfov = 2 * math.atan(math.tan(hfov / 2) * h / w)
    m = C @ ob.matrix_world
    loc, rot, _ = m.decompose()
    ref = ob["ref_render"]
    src = os.path.join(RENDERS, ref)
    if os.path.exists(src):
        shutil.copy(src, os.path.join(web_ref, ref))
    cams.append({"name": ob.name, "pos": list(loc), "quat": [rot.x, rot.y, rot.z, rot.w],
                 "vfov": math.degrees(vfov), "res": [w, h], "ref": "ref/" + ref})
with open(os.path.join(OUT, "cameras.json"), "w", encoding="utf-8") as f:
    json.dump({"exposure_stops": sc.view_settings.exposure, "view_transform": sc.view_settings.view_transform,
               "cameras": cams}, f, ensure_ascii=False, indent=1)
print("cameras", len(cams))

# ---------------- 3. 匯出 glb ----------------
for ob in bpy.data.objects:
    ob.select_set(ob.type == "MESH" and not ob.hide_render)
glb = os.path.join(OUT, "model.glb")
bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB", use_selection=True, export_apply=True,
                          export_cameras=False, export_lights=False, export_yup=True,
                          export_image_format="AUTO")
print("exported", glb, os.path.getsize(glb) // 1024, "KB")

# ---------------- 4. 天空 HDR ----------------
exposure = sc.view_settings.exposure
world = sc.world
for ob in bpy.data.objects:
    ob.hide_render = True
cd = bpy.data.cameras.new("Pano")
cd.type = "PANO"
try:
    cd.panorama_type = "EQUIRECTANGULAR"
except AttributeError:
    cd.cycles.panorama_type = "EQUIRECTANGULAR"
pano = bpy.data.objects.new("Pano", cd)
sc.collection.objects.link(pano)
pano.location = (0, 0, 2)
pano.rotation_euler = (math.pi / 2, 0, 0)
sc.camera = pano
sc.render.resolution_x, sc.render.resolution_y = 1024, 512
sc.render.resolution_percentage = 100
sc.cycles.samples = 32
sc.render.image_settings.file_format = "HDR"
sc.render.filepath = os.path.join(OUT, "sky.hdr")
bpy.ops.render.render(write_still=True)
print("sky", sc.render.filepath)
