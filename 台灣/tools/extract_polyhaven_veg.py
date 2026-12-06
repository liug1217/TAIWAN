"""從舊圓山場景的 web 匯出（使用者桌面 台灣\\web圓山\\scene.glb、grass.glb）拆出 Poly Haven 植物，
存成遊戲素材 game/assets/vegetation/polyhaven_veg.blend（貼圖另存 textures/）。

  - tree_small_02（闊葉樹，樹幹/枝/葉）
  - shrub_02 a~d（灌木）
  - grass_medium_01 / grass_medium_02 / grass_bermuda_01（草叢，37 種）
網格頂點換算到「原點在根部、Z 朝上」，物件變換歸零；之後 details.py 用 libraries.load 拿網格來擺。
用法：tools/blender_run.ps1 tools/extract_polyhaven_veg.py [來源資料夾]
"""
import os
import sys

import bpy
from mathutils import Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "game", "assets", "vegetation")
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
SRC = args[0] if args else r"C:\Users\liug1\Desktop\台灣\web圓山"


def bake(ob, name):
    """世界變換烤進頂點，原點移到底部中心。"""
    me = ob.data.copy()
    me.name = name
    me.transform(ob.matrix_world)
    xs = [v.co.x for v in me.vertices]
    ys = [v.co.y for v in me.vertices]
    zs = [v.co.z for v in me.vertices]
    cx, cy, z0 = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, min(zs)
    me.transform(Matrix.Translation((-cx, -cy, -z0)))
    print(f"  {name}: 面 {len(me.polygons)}  尺寸 {max(xs)-min(xs):.2f} x {max(ys)-min(ys):.2f} x {max(zs)-min(zs):.2f}")
    return me


bpy.ops.wm.read_factory_settings(use_empty=True)
keep = []
bpy.ops.import_scene.gltf(filepath=os.path.join(SRC, "scene.glb"))
seen = {}
for ob in bpy.data.objects:
    if ob.type != "MESH":
        continue
    mn = {m.name for m in ob.data.materials if m}
    if "tree_small_02_leaves" in mn and "tree" not in seen:
        seen["tree"] = bake(ob, "PH_tree_small_02")
    elif mn == {"shrub_02"} and ob.data.name not in seen:
        seen[ob.data.name] = bake(ob, f"PH_shrub_02_{len([k for k in seen if k != 'tree'])}")
keep += list(seen.values())
bpy.ops.import_scene.gltf(filepath=os.path.join(SRC, "grass.glb"))
gi = 0
for ob in list(bpy.data.objects):
    if ob.type == "MESH" and ob.data.materials and ob.data.materials[0] and ob.data.materials[0].name.startswith("grass_") \
            and len(ob.data.polygons) >= 100:
        keep.append(bake(ob, f"PH_{ob.data.materials[0].name}_{gi:02d}"))
        gi += 1

# 只留這些網格：清掉場景，每個網格一個物件放進 Vegetation_PolyHaven 集合
for ob in list(bpy.data.objects):
    bpy.data.objects.remove(ob)
c = bpy.data.collections.new("Vegetation_PolyHaven")
bpy.context.scene.collection.children.link(c)
for i, me in enumerate(keep):
    ob = bpy.data.objects.new(me.name, me)
    ob.location = (i * 8.0, 0, 0)
    c.objects.link(ob)
bpy.ops.outliner.orphans_purge(do_recursive=True)

os.makedirs(os.path.join(OUT, "textures"), exist_ok=True)
for im in bpy.data.images:
    if im.packed_file is None and not im.filepath:
        continue
    p = os.path.join(OUT, "textures", f"{im.name}.png")
    im.filepath_raw = p
    im.file_format = "PNG"
    im.save()
    if im.packed_file:
        im.unpack(method="REMOVE")
    im.filepath = p
    print("  貼圖", im.name, tuple(im.size))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "polyhaven_veg.blend"), relative_remap=True)
print("存好", os.path.join(OUT, "polyhaven_veg.blend"), "網格", len(keep))
