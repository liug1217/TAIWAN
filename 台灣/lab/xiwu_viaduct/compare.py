"""汐五高架：跟街景逐張比對（只看形狀、位置、弧度）。

打開世界檔（預設 game/world/yuanshan/yuanshan_world.blend，或 -- <blend>），
用跟 Google 街景一模一樣的相機（網址 90y = 垂直視角 90°、h = 方位角、t = 俯仰）
在街景點算 Workbench 快速圖，再跟 refs 的街景截圖拼成「左：街景｜中：我們｜右：疊圖」。

用法：tools/blender_run.ps1 lab/xiwu_viaduct/compare.py [blend] [tag]
"""
import math
import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
REFS = os.path.join(ROOT, "game", "world", "yuanshan", "refs", "spot01")
SV_CAM_H = 2.57

P1 = (25.075561, 121.5242358)       # 起點
P2 = (25.075887, 121.5233025)       # 西 100 m 的街景點
# (檔名, 方位角 h, 俯仰 t, 垂直視角 y, 街景點)
VIEWS = [
    ("1_前方_h110.jpg", 110, 90, 90, P1),
    ("2_右邊_h200.jpg", 200, 85, 90, P1),
    ("3_後方_h290.jpg", 290, 88, 90, P1),
    ("4_左邊_h20.jpg", 20, 85, 90, P1),
    ("6_北高架放大_h85_y40.jpg", 85, 92, 40, P1),
    ("7_北高架遠處_h100_y20.jpg", 100, 91, 20, P1),
    ("8_西100m_後方_h290.jpg", 290, 90, 90, P2),
    ("9_北墩A特寫_h345_y50.jpg", 345, 95, 50, P2),
    ("10_中央路燈仰視_h81_t112_y45.jpg", 81, 112, 45, P1),
]


PANO = (25.075561, 121.5242358)      # 跟 build_world.py 同一點


def pano_local(ll=PANO):
    import json
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    from osm_extract_yuanshan import to_tm2
    d = json.load(open(os.path.join(ROOT, "osm", "yuanshan_section_twd97.json"), encoding="utf-8"))
    x, y = to_tm2(*ll)
    return (x - d["origin_tm2"][0], y - d["origin_tm2"][1])


def sv_cam(pos, heading, pitch_t, vfov):
    cd = bpy.data.cameras.new("SVCam")
    cd.sensor_fit = "VERTICAL"
    cd.sensor_height = 24.0
    cd.lens = 12.0 / math.tan(math.radians(vfov / 2))
    cd.clip_end = 4000
    ob = bpy.data.objects.new("SVCam", cd)
    ob.location = (pos[0], pos[1], SV_CAM_H)
    ob.rotation_euler = (math.radians(pitch_t), 0, math.radians(-heading))
    bpy.context.scene.collection.objects.link(ob)
    return ob


def load(path):
    im = bpy.data.images.load(path)
    w, h = im.size
    a = np.array(im.pixels[:], np.float32).reshape(h, w, 4)
    return a, w, h


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    blend = args[0] if args else os.path.join(ROOT, "game", "world", "yuanshan", "yuanshan_world.blend")
    tag = args[1] if len(args) > 1 else "w8"
    cycles = len(args) > 2 and args[2] == "cycles"   # 看材質：真的算圖（世界的陰天光）
    bpy.ops.wm.open_mainfile(filepath=blend)
    sc = bpy.context.scene
    # 穿模的房子：跟 blockouts.background 同一條規則（壓到任何 OSM 道路就刪）
    sys.path.insert(0, os.path.join(ROOT, "game", "world", "yuanshan"))
    import blockouts
    d = __import__("json").load(open(os.path.join(ROOT, "osm", "yuanshan_section_twd97.json"), encoding="utf-8"))
    ways = {w["osm_id"]: np.array([p["local"] for p in w["points"]], float) for w in d["ways"]}
    gone = 0
    riv = bpy.data.objects["River_Keelung"]
    r_tan = np.array([np.cos(riv.rotation_euler.z), np.sin(riv.rotation_euler.z)])
    r_c = np.array(riv.location[:2])
    for ob in [o for o in bpy.data.objects if o.name.startswith("City.")]:
        p = np.array(ob.location[:2])
        rad = 0.71 * max(ob.scale[0], ob.scale[1])
        if not blockouts.clear_of_roads(ways, p, rad) or blockouts.in_river(r_c, r_tan, p, rad):
            bpy.data.objects.remove(ob)
            gone += 1
    print(f"刪除穿模房子 {gone} 棟")

    for ob in sc.objects:                       # 紅色 OSM 線不要
        if ob.name.startswith("OSM_"):
            ob.hide_render = True
    if tag[0] == "m":                           # 換成 lab 的新高架（w9 起世界本身已是新高架）
        sys.path.insert(0, HERE)
        import viaduct
        old = [ob for ob in bpy.data.objects if ob.name.startswith("Xiwu")]
        for ob in old:
            bpy.data.objects.remove(ob)
        M = bpy.data.materials
        layer = int(tag[1]) if tag[0] == "m" and tag[1].isdigit() else 1    # m2… = 第 2 層
        mats = dict(concrete=viaduct.make_concrete(layer), pier=viaduct.make_concrete(layer, uv=False),
                    steel=M["Steel_Galvanized"],
                    lamp=viaduct.make_simple("Xiwu_LampGrey", (0.45, 0.46, 0.46), 0.45, 0.3),
                    asphalt=M["Asphalt_Freeway"], white=M["Paint_White"], yellow=M["Paint_Yellow"])
        c = bpy.data.collections.new("Xiwu_New")
        sc.collection.children.link(c)
        for name, spv in viaduct.SPEC.items():
            r, left, s = viaduct.path_from_curve(bpy.data.objects[name])
            viaduct.build(name.replace("Bezier_", ""), r, left, s, spv, mats, c)
    if cycles:
        sc.render.engine = "CYCLES"
        sc.cycles.samples = 24
        sc.cycles.use_denoising = True
        views = [v for v in VIEWS if v[0].split("_")[0] in ("1", "2", "4", "9", "10")]
    else:
        sc.render.engine = "BLENDER_WORKBENCH"
        sh = sc.display.shading
        sh.light = "STUDIO"
        sh.color_type = "MATERIAL"
        sh.show_cavity = True
        sh.show_object_outline = True
        views = VIEWS
    sc.render.resolution_x, sc.render.resolution_y = 800, 600
    sc.render.resolution_percentage = 100
    out_dir = os.path.join(HERE, "compare")
    os.makedirs(out_dir, exist_ok=True)
    rows = []
    for fn, h, t, y, ll in views:
        sc.camera = sv_cam(pano_local(ll), h, t, y)
        p = os.path.join(out_dir, f"{tag}_ours_{fn.split('_')[0]}_h{h}.png")
        sc.render.filepath = p
        bpy.ops.render.render(write_still=True)
        ref, w, hh = load(os.path.join(REFS, fn))
        ours, w2, h2 = load(p)
        assert (w, hh) == (w2, h2), (w, hh, w2, h2)
        mix = ref * 0.5 + ours * 0.5
        mix[..., 3] = 1
        rows.append(np.concatenate([ref, ours, mix], 1))
        one = bpy.data.images.new("one", w * 3, hh)
        one.pixels = rows[-1].ravel()
        one.filepath_raw = os.path.join(out_dir, f"{tag}_cmp_{fn.split('_')[0]}.png")
        one.file_format = "PNG"
        one.save()
    if cycles:                                  # 空拍：看高架頂面道路（OSM 2 車道）
        from mathutils import Vector
        p0 = pano_local(P1)
        cd = bpy.data.cameras.new("Air")
        cd.lens = 28
        cd.clip_end = 5000
        cam = bpy.data.objects.new("Air", cd)
        cam.location = (p0[0] - 60, p0[1] - 90, 55)
        cam.rotation_euler = (Vector((p0[0] + 10, p0[1] + 25, 8)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(cam)
        sc.camera = cam
        sc.render.resolution_x, sc.render.resolution_y = 1600, 900
        sc.render.filepath = os.path.join(out_dir, f"{tag}_aerial.png")
        bpy.ops.render.render(write_still=True)
    full = np.concatenate(rows[::-1], 0)        # Blender 影像原點在左下
    o = bpy.data.images.new("cmp", full.shape[1], full.shape[0])
    o.pixels = full.ravel()
    o.filepath_raw = os.path.join(out_dir, f"{tag}_compare.png")
    o.file_format = "PNG"
    o.save()
    print("比對圖", o.filepath_raw)


main()
