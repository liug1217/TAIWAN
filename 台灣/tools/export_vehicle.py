"""精細建模的車（lab/vehicles/<車>_m2.blend）→ 網頁 web/vehicles/<車>.glb

  - 程序材質（車漆、輪胎、輪框、黑色飾條、車牌的雜訊髒污）網頁算不出來 → 展 UV、烘成一張貼圖集
    （底色、粗糙度、法線）；玻璃、車燈是單純參數，照原樣匯出。
  - 四個輪子（輪胎＋輪框）拆成各自的物件，原點在輪心 → 網頁可以轉動、轉向。
  - 車頭轉到 Blender -Y（= three.js +Z，跟開車程式的車頭方向一樣），底部 z = 0、前後左右置中。
用法：blender -b lab/vehicles/sedan_m2.blend --factory-startup -P tools/export_vehicle.py -- <輸出.glb>
"""
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

OUT = os.path.abspath(sys.argv[sys.argv.index("--") + 1])
RES = 4096
BAKE = ("Body", "Dark", "Plate", "Rim", "Tire")      # 程序材質 → 烘貼圖
WHEEL = ("Tire", "Rim")

sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.samples = 64
car = next(o for o in bpy.data.objects if o.type == "MESH" and o.name.startswith("Car_"))
for o in list(bpy.data.objects):
    if o is not car:
        bpy.data.objects.remove(o)
me = car.data
me.transform(car.matrix_world)
car.matrix_world = Matrix.Identity(4)
names = [m.name if m else "" for m in me.materials]

# ---- 車頭方向：紅色尾燈在哪一邊 x → 車頭在另一邊；轉到 -Y ----
co = np.array([v.co[:] for v in me.vertices])
red = names.index("LampRed")
rx = np.mean([me.polygons[i].center.x for i in range(len(me.polygons)) if me.polygons[i].material_index == red])
ang = -math.pi / 2 if rx < 0 else math.pi / 2          # 尾燈在 -X → 車頭 +X → 轉 -90°（+X → -Y）
me.transform(Matrix.Rotation(ang, 4, "Z"))
co = np.array([v.co[:] for v in me.vertices])
lo, hi = co.min(0), co.max(0)
me.transform(Matrix.Translation((-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2])))
print("車身尺寸", np.round(hi - lo, 3), "尾燈 x", round(rx, 2))

# ---- 展 UV ----
uv = me.uv_layers.new(name="UVMap")
me.uv_layers.active = uv
bpy.context.view_layer.objects.active = car
car.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.003, scale_to_bounds=False)
bpy.ops.uv.pack_islands(margin=4.0 / RES, rotate=True)
bpy.ops.object.mode_set(mode="OBJECT")


# ---- 烘焙 ----
def bake_pass(kind, btype, nc, **extra):
    im = bpy.data.images.new("car_" + kind, RES, RES, alpha=False)
    im.colorspace_settings.name = "Non-Color" if nc else "sRGB"
    nodes = []
    for m in me.materials:
        if m is None:
            continue
        if m.name in BAKE:
            n = m.node_tree.nodes.new("ShaderNodeTexImage")
            n.image = im
            m.node_tree.nodes.active = n
            nodes.append((m, n))
        else:                                       # 不烘的材質也要有作用中的圖片節點（指向暫存圖）
            n = m.node_tree.nodes.new("ShaderNodeTexImage")
            n.image = bpy.data.images.new("dummy", 4, 4)
            m.node_tree.nodes.active = n
            nodes.append((m, n))
    bpy.ops.object.bake(type=btype, use_clear=True, margin=8, uv_layer="UVMap", **extra)
    for m, n in nodes:
        m.node_tree.nodes.remove(n)
    path = os.path.join(os.path.dirname(OUT), "tex", f"{os.path.splitext(os.path.basename(OUT))[0]}_{kind}.png")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.filepath_raw = path
    im.file_format = "PNG"
    im.save()
    print("烘好", kind)
    return im


color = bake_pass("color", "DIFFUSE", False, pass_filter={"COLOR"})
rough = bake_pass("rough", "ROUGHNESS", True)
normal = bake_pass("normal", "NORMAL", True, normal_space="TANGENT")


def bsdf_of(m):
    return next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


# ---- 匯出用材質：烘焙的換成「貼圖集」材質（金屬度沿用原值），其他照舊 ----
for i, m in enumerate(list(me.materials)):
    if m is None or m.name not in BAKE:
        continue
    b = bsdf_of(m)
    metal = b.inputs["Metallic"].default_value if not b.inputs["Metallic"].is_linked else 0.6
    nm = bpy.data.materials.new("Car_" + m.name)
    nt = nm.node_tree
    p = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tc = nt.nodes.new("ShaderNodeTexImage"); tc.image = color
    tr = nt.nodes.new("ShaderNodeTexImage"); tr.image = rough
    tn = nt.nodes.new("ShaderNodeTexImage"); tn.image = normal
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(tc.outputs["Color"], p.inputs["Base Color"])
    nt.links.new(tr.outputs["Color"], p.inputs["Roughness"])
    nt.links.new(tn.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], p.inputs["Normal"])
    p.inputs["Metallic"].default_value = metal
    me.materials[i] = nm
    print("材質", m.name, "金屬度", round(metal, 2))

# ---- 拆輪子：輪胎＋輪框的面，依前後左右分四顆 ----
wid = {i for i, n in enumerate(names) if n in WHEEL}
bm = bmesh.new()
bm.from_mesh(me)
bm.faces.ensure_lookup_table()
groups = {}
for f in bm.faces:
    if f.material_index in wid:
        c = f.calc_center_median()
        key = ("F" if c.y < 0 else "R") + ("L" if c.x < 0 else "R")
        groups.setdefault(key, []).append(f.index)
bm.free()
wheels = []
for key in ("FL", "FR", "RL", "RR"):
    idx = set(groups[key])
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in idx], context="FACES")
    wm = bpy.data.meshes.new("Wheel_" + key)
    bm.to_mesh(wm)
    bm.free()
    for m in me.materials:
        wm.materials.append(m)
    wc = np.array([v.co[:] for v in wm.vertices])
    ctr = (wc.min(0) + wc.max(0)) / 2
    wm.transform(Matrix.Translation(Vector(-ctr)))
    wo = bpy.data.objects.new("Wheel_" + key, wm)
    sc.collection.objects.link(wo)
    wo.location = Vector(ctr)
    wheels.append(wo)
    print("輪子", key, np.round(ctr, 3))
bm = bmesh.new()
bm.from_mesh(me)
bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index in wid], context="FACES")
bm.to_mesh(me)
bm.free()
car.name = "Car_Body"

for o in bpy.data.objects:
    o.select_set(True)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
bpy.ops.export_scene.gltf(filepath=OUT, export_format="GLB", use_selection=True, export_yup=True,
                          export_cameras=False, export_lights=False, export_image_format="AUTO")   # 無損 PNG；之後 gltfpack 轉 KTX2
print("匯出", OUT, os.path.getsize(OUT) // 1024, "KB")
