"""Poly Haven（CC0）第二批植物：tools/fetch_polyhaven.ps1 下載的 glTF → 一個 .blend（放本機快取，檔案太大不進 git）。

  - island_tree_01 / 02 / 03（亞熱帶闊葉樹，跟原本的 tree_small_02 混種，樹不會全部一樣）
  - shrub_01 / 03 / 04、fern_02（河岸灌木、林下蕨類）
每個 glTF 裡「最上層物件」= 一個變體；變體底下的網格合併成一個 PH_<素材>_<編號>，
頂點換算成原點在根部中心、Z 朝上。貼圖留在快取資料夾（絕對路徑）。
用法：blender -b -P tools/extract_polyhaven_veg2.py -- [快取資料夾]
"""
import os
import sys

import bpy
from mathutils import Matrix

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
CACHE = args[0] if args else os.path.join(os.path.expanduser("~"), "Documents", "polyhaven_cache")
ASSETS = ["island_tree_01", "island_tree_02", "island_tree_03", "shrub_01", "shrub_03", "shrub_04", "fern_02"]
OUT = os.path.join(CACHE, "polyhaven_veg2.blend")


def root_of(ob):
    while ob.parent:
        ob = ob.parent
    return ob


bpy.ops.wm.read_factory_settings(use_empty=True)
keep = []
for a in ASSETS:
    d = os.path.join(CACHE, a)
    gl = next((os.path.join(d, f) for f in os.listdir(d) if f.endswith(".gltf")), None) if os.path.isdir(d) else None
    if not gl:
        print("缺", a)
        continue
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=gl)
    new = [o for o in bpy.data.objects if o not in before]
    groups = {}
    for o in new:
        if o.type == "MESH" and len(o.data.polygons):
            groups.setdefault(root_of(o).name, []).append(o)
    for i, (rn, obs) in enumerate(sorted(groups.items())):
        name = f"PH_{a}_{i}"
        mes = []
        for o in obs:
            me = o.data.copy()
            me.transform(o.matrix_world)
            mes.append(me)
        tmp = [bpy.data.objects.new(f"_t{j}", me) for j, me in enumerate(mes)]
        for t in tmp:
            bpy.context.scene.collection.objects.link(t)
        for o in bpy.context.view_layer.objects:
            o.select_set(o in tmp)
        bpy.context.view_layer.objects.active = tmp[0]
        if len(tmp) > 1:
            bpy.ops.object.join()
        j = bpy.context.view_layer.objects.active
        me = j.data
        me.name = name
        xs = [v.co.x for v in me.vertices]
        ys = [v.co.y for v in me.vertices]
        zs = [v.co.z for v in me.vertices]
        me.transform(Matrix.Translation((-(min(xs) + max(xs)) / 2, -(min(ys) + max(ys)) / 2, -min(zs))))
        print(f"  {name}: 面 {len(me.polygons)} 尺寸 {max(xs)-min(xs):.2f} x {max(ys)-min(ys):.2f} x {max(zs)-min(zs):.2f}"
              f" 材質 {[m.name for m in me.materials if m]}")
        keep.append(me)
        bpy.data.objects.remove(j)
    for o in new:
        if o.name in bpy.data.objects:
            bpy.data.objects.remove(o)

c = bpy.data.collections.new("Vegetation_PolyHaven2")
bpy.context.scene.collection.children.link(c)
for i, me in enumerate(keep):
    ob = bpy.data.objects.new(me.name, me)
    ob.location = (i * 10.0, 0, 0)
    c.objects.link(ob)
bpy.ops.outliner.orphans_purge(do_recursive=True)
for im in bpy.data.images:
    if im.filepath:
        im.filepath = bpy.path.abspath(im.filepath)
bpy.ops.wm.save_as_mainfile(filepath=OUT, relative_remap=False)
print("存好", OUT, "網格", len(keep))
