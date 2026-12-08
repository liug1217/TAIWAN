"""圓山大橋（原版）跟延伸段交界算圖：東、西兩個交界各拍 南下駕駛、北上駕駛、空拍。
執行：powershell -File tools\\blender_run.ps1 game\\world\\yuanshan\\render_junction.py [cpu]
輸出：renders/junc_<E|W>_<南下|北上|air>.png（不改 .blend）
"""
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "renders")
bpy.ops.wm.open_mainfile(filepath=os.path.join(HERE, "yuanshan_world.blend"))
sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.samples = 16
sc.cycles.use_denoising = True
if "cpu" in sys.argv:
    sc.cycles.device = "CPU"
else:
    cp = bpy.context.preferences.addons["cycles"].preferences
    cp.compute_device_type = "CUDA"
    cp.get_devices()
    for d in cp.devices:
        d.use = d.type != "CPU"
    sc.cycles.device = "GPU"
sc.render.resolution_x, sc.render.resolution_y = 800, 485
dg = bpy.context.evaluated_depsgraph_get()
cd = bpy.data.cameras.new("J")
cam = bpy.data.objects.new("J", cd)
sc.collection.objects.link(cam)
sc.camera = cam

rs = bpy.data.objects["Road_Surface"]
V = np.array([rs.matrix_world @ v.co for v in rs.data.vertices])[:, :2]


def end(sign):
    """圓山路面的一端（sign=+1 東端、-1 西端）：端點中心、往外的方向。"""
    C = (V[0::2] + V[1::2]) / 2                 # ribbon 每站 2 點（左右緣）→ 中線
    if (C[-1, 0] - C[0, 0]) * sign < 0:
        C = C[::-1]
    a, b = C[-1], C[-60]
    t = (a - b) / np.linalg.norm(a - b)
    return a, t


def ground(p):
    """往下打，穿過汐五高架（> 20 m），取第一個 < 20 m 的面（路面／橋面）。"""
    o = Vector((p[0], p[1], 80))
    for _ in range(8):
        hit, loc, *_ = sc.ray_cast(dg, o, Vector((0, 0, -1)))
        if not hit:
            return 0.0
        if loc.z < 20:
            return loc.z
        o = loc - Vector((0, 0, 0.05))
    return 0.0


def shoot(name, p, look, h=2.5, lens=18):
    z = ground(p) + h
    cam.location = (p[0], p[1], z)
    d = Vector((look[0] - p[0], look[1] - p[1], (ground(look) + 1.0) - z))
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    cd.lens = lens
    sc.render.filepath = os.path.join(OUT, name)
    bpy.ops.render.render(write_still=True)
    print("rendered", name, flush=True)


for tag, sign in (("E", 1), ("W", -1)):
    a, t = end(sign)
    n = np.array([-t[1], t[0]])                # t 往外時的左手邊
    # 台灣靠右行駛：往外開的車在 t 的右邊；往內（開上大橋）的在左邊
    out_side, in_side = -n * 9.0, n * 9.0
    shoot(f"junc_{tag}_out.png", a - t * 80 + out_side, a + t * 120 + out_side)    # 從大橋開出去
    shoot(f"junc_{tag}_in.png", a + t * 80 + in_side, a - t * 120 + in_side)       # 從延伸段開上大橋
    air = a + n * 60 - t * 40
    shoot(f"junc_{tag}_air.png", air, a + t * 30, h=45, lens=22)
