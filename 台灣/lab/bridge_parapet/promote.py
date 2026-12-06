"""把實驗區的橋外側護牆（p1e，使用者 2026-12-06 同意）搬進正式物件區。

從 lab/bridge_parapet/bridge_parapet.blend 取中間那一段（護牆＋兩支支架＋兩節鋼管），
合成一個「單元」網格 BP_Module，存到 game/assets/roadside/bridge_parapet/bridge_parapet.blend。

單元座標（建造腳本照這個擺）：
  x = 沿路，0 ~ SEG_LEN（5.55 m，每段施工縫 1.2 cm 含在內）
  y = 0 是路側面牆腳，+y 朝路面，-y 朝橋外
  z = 0 是柏油面
鋼管最後一節會伸進下一個單元到下一支支架旁的縫（單元首尾相接剛好接上）。

執行：blender -b lab/bridge_parapet/bridge_parapet.blend --factory-startup -P lab/bridge_parapet/promote.py
"""
import os

import bpy
from mathutils import Matrix

HERE = os.path.dirname(bpy.data.filepath)
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT_DIR = os.path.join(ROOT, "game", "assets", "roadside", "bridge_parapet")
os.makedirs(OUT_DIR, exist_ok=True)

ns = {"__file__": os.path.join(HERE, "build.py"), "__name__": "bp_build"}
src = open(os.path.join(HERE, "build.py"), encoding="utf-8").read().rsplit("\nmain()", 1)[0]
exec(compile(src, "build.py", "exec"), ns)
SEG_LEN, JOINT, SEG_START = ns["SEG_LEN"], ns["JOINT"], ns["SEG_START"]
BRACKET_X0, BRACKET_STEP, JOINT_OFF = ns["BRACKET_X0"], ns["BRACKET_STEP"], ns["JOINT_OFF"]

K = 3                                              # 中間那段
seg = bpy.data.objects[f"PP_Segment.{K:03d}"]
x_mod = SEG_START + K * SEG_LEN                    # 單元起點（縫的中心）
picked = [seg, bpy.data.objects[f"PP_Bracket.{2 * K:03d}"], bpy.data.objects[f"PP_Bracket.{2 * K + 1:03d}"]]
# 鋼管：第 i 節在 cuts[i]~cuts[i+1]；cuts[0] 是起點，cuts[j+1] 是第 j 支支架旁的縫
for i in (2 * K + 1, 2 * K + 2):
    picked.append(bpy.data.objects[f"PP_Pipe.{i:03d}"])

dg = bpy.context.evaluated_depsgraph_get()
to_local = Matrix.Translation((-x_mod, -seg.location.y, 0))   # 拿掉實驗用的前後錯位
parts = []
for ob in picked:
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))   # 倒角修改器套用
    me.transform(to_local @ ob.matrix_world)
    o = bpy.data.objects.new("tmp_" + ob.name, me)
    bpy.context.scene.collection.objects.link(o)
    parts.append(o)
for o in bpy.context.view_layer.objects:
    o.select_set(o in parts)
bpy.context.view_layer.objects.active = parts[0]
bpy.ops.object.join()
mod = bpy.context.view_layer.objects.active
mod.name = mod.data.name = "BP_Module"
mod.location = (0, 0, 0)

# 只留 BP_Module（材質、貼圖跟著它）
for ob in list(bpy.data.objects):
    if ob is not mod:
        bpy.data.objects.remove(ob)
for c in list(bpy.data.collections):
    bpy.data.collections.remove(c)
bpy.ops.outliner.orphans_purge(do_recursive=True)
mod["seg_len"] = SEG_LEN
mod["source"] = "lab/bridge_parapet p1e"
tris = sum(len(p.vertices) - 2 for p in mod.data.polygons)
print("BP_Module tris", tris, "materials", [m.name for m in mod.data.materials])
out = os.path.join(OUT_DIR, "bridge_parapet.blend")
bpy.ops.wm.save_as_mainfile(filepath=out, relative_remap=True)
bpy.ops.file.make_paths_relative()
bpy.ops.wm.save_mainfile()
for im in bpy.data.images:
    print("image", im.name, im.filepath, os.path.exists(bpy.path.abspath(im.filepath)))
print("saved", out)
