"""全線巡檢：照 web/yuanshan/road.json（含路面高）每 STEP m 拍一張駕駛視角＋斜上方，檢查高架、汐五、交界。
執行：powershell -File tools\\blender_run.ps1 game\\world\\yuanshan\\render_route.py [cpu]
輸出：renders/route_s<里程>.png、route_air_s<里程>.png
"""
import json
import math
import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
OUT = os.path.join(HERE, "renders")
STEP = 2000
bpy.ops.wm.open_mainfile(filepath=os.path.join(HERE, "yuanshan_world.blend"))
sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.samples = 12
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
d = json.load(open(os.path.join(ROOT, "web", "yuanshan", "road.json"), encoding="utf-8"))
M = np.array(d["mid"])            # three.js：x, 高, −y
P = np.stack([M[:, 0], -M[:, 2]], 1)
Z = M[:, 1]
Lf = np.array(d["left"])
Lf = np.stack([Lf[:, 0], -Lf[:, 2]], 1)
S = np.array(d["s"])
lane = d["inner_sh"] + 1.5 * d["lane_w"]
cd = bpy.data.cameras.new("R")
cam = bpy.data.objects.new("R", cd)
sc.collection.objects.link(cam)
sc.camera = cam
cd.clip_end = 4000


def look(p, z, q, zq, lens):
    from mathutils import Vector
    cam.location = (p[0], p[1], z)
    dv = Vector((q[0] - p[0], q[1] - p[1], zq - z))
    cam.rotation_euler = dv.to_track_quat("-Z", "Y").to_euler()
    cd.lens = lens


for sv in np.arange(100, S[-1] - 100, STEP):
    i = int(np.searchsorted(S, sv))
    j = int(np.searchsorted(S, sv + 60))
    side = -d["side_a"]               # 往 s 減少方向那側也行；這裡站 side_a 那側、往 s 增加方向看
    side = d["side_a"]
    p = P[i] + Lf[i] * side * lane
    q = P[j] + Lf[j] * side * lane
    look(p, Z[i] + 1.3, q, Z[j] + 1.0, 18)
    sc.render.filepath = os.path.join(OUT, f"route_s{int(sv):05d}.png")
    bpy.ops.render.render(write_still=True)
    a = P[i] - (P[j] - P[i]) * 2 + Lf[i] * 70
    look(a, Z[i] + 45, P[j], Z[j], 22)
    sc.render.filepath = os.path.join(OUT, f"route_air_s{int(sv):05d}.png")
    bpy.ops.render.render(write_still=True)
    print("rendered", int(sv), f"z={Z[i]:.1f}", flush=True)
