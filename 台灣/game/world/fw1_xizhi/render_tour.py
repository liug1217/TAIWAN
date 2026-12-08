"""汐止段巡檢算圖：開 fw1_xizhi_world.blend，沿南下 W、北上 E 每 STEP 公尺一張（含圓山端）。
執行：powershell -File tools\\blender_run.ps1 game\\world\\fw1_xizhi\\render_tour.py [cpu]
輸出：renders/tour_<W|E>_s<里程>.png（不改 .blend）
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from osm_extract_yuanshan import to_tm2  # noqa: E402

STEP = 2000
CAM_H = 2.5
OUT = os.path.join(HERE, "renders")

bpy.ops.wm.open_mainfile(filepath=os.path.join(HERE, "fw1_xizhi_world.blend"))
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
ox, oy = sc["tm2_origin"]
dg = bpy.context.evaluated_depsgraph_get()
cd = bpy.data.cameras.new("Tour")
cd.lens = 18                                   # 90° 水平視角，跟街景一樣
cam = bpy.data.objects.new("Tour", cd)
sc.collection.objects.link(cam)
sc.camera = cam

dirs = json.load(open(os.path.join(ROOT, "osm", "fw1_xizhi_dirs.json"), encoding="utf-8"))["dirs"]
WB = "wbeam" in sys.argv          # 只拍每段 W 字護欄中間（鏡頭往右偏 25°）
WB_S = {"W": [350, 1500, 2200, 3200], "E": [14000, 15000, 15400, 17300]}


def point_at(d, s_want):
    """沿 dirs 折線取里程 s_want 的經緯度與方位。"""
    pts = dirs[d]["points"]
    acc = 0.0
    for i in range(1, len(pts)):
        a, b = pts[i - 1], pts[i]
        la = math.radians((a[0] + b[0]) / 2)
        dl = math.hypot((b[0] - a[0]) * 111320, (b[1] - a[1]) * 111320 * math.cos(la))
        if acc + dl >= s_want:
            t = (s_want - acc) / dl
            lat, lon = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            h = math.degrees(math.atan2((b[1] - a[1]) * math.cos(la), b[0] - a[0])) % 360
            return {"s": s_want, "lat": lat, "lon": lon, "heading": h}
        acc += dl
    return None


for d in ("W", "E"):
    last = -1e9
    smps = [point_at(d, s) for s in WB_S[d]] if WB else dirs[d]["samples"]
    for smp in smps:
        if smp is None or (not WB and smp["s"] - last < STEP - 1):
            continue
        x, y = to_tm2(smp["lat"], smp["lon"])
        x, y = x - ox, y - oy
        h = math.radians(smp["heading"])
        fwd = Vector((math.sin(h), math.cos(h), 0))
        right = Vector((fwd.y, -fwd.x, 0))
        p = Vector((x, y, 0)) + right * (3.5 if WB else 1.0)   # W 字護欄：站外側車道
        hit, loc, *_ = sc.ray_cast(dg, p + Vector((0, 0, 200)), Vector((0, 0, -1)))
        z = loc.z if hit else 0.0
        if hit and loc.z > 20:                 # 打到高架頂（汐五）→ 往下找路面
            hit2, loc2, *_ = sc.ray_cast(dg, loc - Vector((0, 0, 0.5)), Vector((0, 0, -1)))
            if hit2:
                z = loc2.z
        cam.location = (p.x, p.y, z + CAM_H)
        cam.rotation_euler = (math.radians(88 if WB else 90), 0, -h - (math.radians(25) if WB else 0))
        name = f"{'wb' if WB else 'tour'}_{d}_s{int(smp['s']):05d}.png"
        sc.render.filepath = os.path.join(OUT, name)
        bpy.ops.render.render(write_still=True)
        print("rendered", name, flush=True)
        last = smp["s"]
