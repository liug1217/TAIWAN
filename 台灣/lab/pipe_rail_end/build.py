"""外側護牆鋼管欄杆的「尾端彎管」（lab）。

參考：使用者街景照片（2025-04，國道 1 號）：直管在護牆尾端用一段彎管往下彎，管尾落在護牆頂。
尺寸：跟正式區 bridge_parapet 同一支鋼管（5" 外徑 0.1398 m，管中心在護牆頂上 0.30 m）。
照片比例：管徑 77 px = 0.14 m → 1 px ≈ 1.8 mm；
  彎管水平長 ≈ 490 px ≈ 0.88 m，往下 ≈ 180 px ≈ 0.33 m（管中心到落點），落點附近約 55° 往下。
  直管和彎管接頭有一圈接縫（照片 x≈375 px）。

座標：原點 = 彎管起點正下方的護牆頂面；x = 沿路往尾端，z = 往上（管中心起點 z = 0.30）。
用法：blender -b --factory-startup -P build.py -- shape
"""
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
VER = "s2"     # s1：初版；s2：管尾插進頂面 2 cm、參考牆尾端在落點後

# ---------------- 參數（公尺）----------------
PIPE_D = 0.1398           # 跟 bridge_parapet 一樣
PIPE_Z = 0.30             # 管中心在護牆頂上（PIPE_GAP 0.23 + 半徑 0.07）
BEND_RUN = 0.88           # 彎管水平長
END_ANGLE = 55.0          # 落點處往下的角度（度，0 = 水平）
END_DROP_EXTRA = -0.02    # 管尾中心落在護牆頂上多高（負 = 插進護牆一點，照片是貼著頂面落下）
STRAIGHT_IN = 1.2         # 彎管前面接的直管長（看比例用）
SLEEVE_W, SLEEVE_T = 0.012, 0.003   # 接頭那圈：寬、凸出
SEG = 48                  # 彎管沿路切段數
RING = 32                 # 管圓周段數
WALL = (2.6, 0.45, 0.68)  # 參考用的護牆方塊：長、寬、高（頂面 = z 0）


def clear():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)


def bezier_path():
    """三次貝茲：起點水平，終點往下 END_ANGLE。回傳 (點, 切線)。"""
    p0 = np.array([0.0, PIPE_Z])
    p3 = np.array([BEND_RUN, END_DROP_EXTRA])
    a = math.radians(END_ANGLE)
    p1 = p0 + np.array([BEND_RUN * 0.5, 0.0])
    p2 = p3 - np.array([math.cos(a), -math.sin(a)]) * (PIPE_Z * 0.6)
    t = np.linspace(0, 1, SEG + 1)[:, None]
    pts = (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3
    d = 3 * (1 - t) ** 2 * (p1 - p0) + 6 * (1 - t) * t * (p2 - p1) + 3 * t ** 2 * (p3 - p2)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    return pts, d


def tube(bm, pts, tans, r, cap_start=False, cap_end=True):
    """沿 xz 平面路徑掃圓管（y = 0）。"""
    rings = []
    for (x, z), (tx, tz) in zip(pts, tans):
        nx, nz = -tz, tx                       # xz 平面裡的法向
        ring = []
        for i in range(RING):
            a = 2 * math.pi * i / RING
            c, s = math.cos(a), math.sin(a)
            ring.append(bm.verts.new((x + nx * c * r, s * r, z + nz * c * r)))
        rings.append(ring)
    for A, B in zip(rings[:-1], rings[1:]):
        for i in range(RING):
            j = (i + 1) % RING
            bm.faces.new((A[i], A[j], B[j], B[i]))
    if cap_start:
        bm.faces.new(rings[0][::-1])
    if cap_end:
        bm.faces.new(rings[-1])


def mesh_obj(name, bm, smooth=True):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def build():
    pts, tans = bezier_path()
    r = PIPE_D / 2
    # 彎管
    bm = bmesh.new()
    tube(bm, pts, tans, r)
    bend = mesh_obj("Pipe_End_Bend", bm)
    # 前面的直管
    bm = bmesh.new()
    sp = np.array([[-STRAIGHT_IN, PIPE_Z], [0.0, PIPE_Z]])
    tube(bm, sp, np.array([[1.0, 0.0], [1.0, 0.0]]), r, cap_start=True, cap_end=False)
    straight = mesh_obj("Pipe_Straight", bm)
    # 接頭那圈
    bm = bmesh.new()
    tube(bm, np.array([[-SLEEVE_W / 2, PIPE_Z], [SLEEVE_W / 2, PIPE_Z]]), np.array([[1.0, 0.0], [1.0, 0.0]]),
         r + SLEEVE_T, cap_start=True, cap_end=True)
    sleeve = mesh_obj("Pipe_Sleeve", bm)
    # 參考用護牆方塊（灰色素模階段只為了看比例）
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * WALL[0] + (BEND_RUN + 0.06 - WALL[0] / 2), v.co.y * WALL[1], v.co.z * WALL[2] - WALL[2] / 2))
    wall = mesh_obj("Wall_Ref", bm, smooth=False)
    return [bend, straight, sleeve], wall


def clay(obs, wall):
    m = bpy.data.materials.new("Clay")
    m.use_nodes = True
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.6, 0.6, 0.6, 1)
    w = bpy.data.materials.new("WallClay")
    w.use_nodes = True
    w.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.3, 0.3, 0.3, 1)
    for o in obs:
        o.data.materials.append(m)
    wall.data.materials.append(w)


def setup_scene():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 48
    sc.cycles.use_denoising = True
    sc.view_settings.view_transform = "AgX"
    w = bpy.data.worlds.new("W")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs["Color"].default_value = (0.8, 0.82, 0.85, 1)
    w.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.8
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
    sun.data.energy = 2.5
    sun.rotation_euler = (math.radians(50), math.radians(10), math.radians(150))
    sc.collection.objects.link(sun)


def camera(name, loc, target, lens=50, ortho=None):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    if ortho:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho
    ob = bpy.data.objects.new(name, cd)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return ob


def render(cam, path, res=(900, 900)):
    sc = bpy.context.scene
    sc.camera = cam
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)


def sheet(paths, out):
    ims = [bpy.data.images.load(p) for p in paths]
    w, h = ims[0].size
    arr = [np.array(i.pixels[:], np.float32).reshape(h, w, 4) for i in ims]
    full = np.concatenate([np.concatenate([arr[2], arr[3]], 1), np.concatenate([arr[0], arr[1]], 1)], 0)
    o = bpy.data.images.new("sheet", w * 2, h * 2)
    o.pixels = full.ravel()
    o.filepath_raw = out
    o.file_format = "PNG"
    o.save()


def compare(obs, wall):
    """材質＋比對：載入正式區 BP_Module（外側護牆一段 5.55 m），切掉尾端那截直管換成彎管，
    彎管用 BP_Module 自己的鋼管漆；鏡頭接近使用者照片（從路上看護牆、稍微俯看）。"""
    root = os.path.dirname(os.path.dirname(HERE))
    path = os.path.join(root, "game", "assets", "roadside", "bridge_parapet", "bridge_parapet.blend")
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.objects = ["BP_Module"]
    bp = dst.objects[0]
    bpy.context.scene.collection.objects.link(bp)
    me = bp.data
    paint_i = next(i for i, m in enumerate(me.materials) if "Paint" in m.name)
    paint = me.materials[paint_i]
    co = np.array([v.co for v in me.vertices])
    pmask = np.zeros(len(co), bool)
    for p in me.polygons:
        if p.material_index == paint_i:
            pmask[list(p.vertices)] = True
    wall_top = co[~pmask, 2].max()
    x_end = co[~pmask, 0].max()                    # 護牆（混凝土）的尾端；鋼管本身會伸進下一段
    # 管中心：管頂往下一個半徑（支架頂會把最低點拉低，不能用上下平均）；橫向用管上半圈的點
    ztop = co[pmask, 2].max()
    zc = ztop - PIPE_D / 2
    up = pmask & (co[:, 2] > zc + 0.02)
    yc = (co[up, 1].min() + co[up, 1].max()) / 2
    x_cut = x_end - 0.06 - BEND_RUN
    print(f"BP_Module 管中心 y {yc:.3f} z {zc:.3f}，護牆頂 {wall_top:.3f}，切管於 x {x_cut:.3f}")
    bm = bmesh.new()
    bm.from_mesh(me)
    pf = [f for f in bm.faces if f.material_index == paint_i and min(v.co.z for v in f.verts) > wall_top + 0.1 - 0.08
          and max(v.co.x for v in f.verts) > x_cut - 0.3]
    geom = list({v for f in pf for v in f.verts}) + list({e for f in pf for e in f.edges}) + pf
    bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(x_cut, 0, 0), plane_no=(1, 0, 0), clear_outer=True)
    bm.to_mesh(me)
    bm.free()
    for o in obs:
        if o.name.startswith("Pipe_Straight"):
            bpy.data.objects.remove(o)
            continue
        o.location = (x_cut, yc, zc - PIPE_Z)
        o.data.materials.clear()
        o.data.materials.append(paint)
    bpy.data.objects.remove(wall)
    # 柏油地面、陰天
    sc = bpy.context.scene
    for o in list(sc.objects):
        if o.type == "LIGHT":
            bpy.data.objects.remove(o)
    w = sc.world.node_tree.nodes["Background"]
    w.inputs["Color"].default_value = (0.75, 0.78, 0.82, 1)
    w.inputs["Strength"].default_value = 1.0
    bpy.ops.mesh.primitive_plane_add(size=30, location=(x_end - 2, 3, 0))
    g = bpy.context.active_object
    gm = bpy.data.materials.new("Asph")
    gm.use_nodes = True
    gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.09, 0.095, 0.1, 1)
    g.data.materials.append(gm)
    rd = os.path.join(HERE, "renders")
    tgt = Vector((x_cut + 0.3, yc, wall_top + 0.05))
    cam = camera("Cam_user", (x_cut + 0.3, yc + 2.6, wall_top + 0.9), tuple(tgt), 35)
    render(cam, os.path.join(rd, "m1_cmp_user_angle.png"), (900, 900))
    cam2 = camera("Cam_oblique2", (x_cut - 1.2, yc + 2.2, wall_top + 0.8), (x_cut + 0.5, yc, wall_top + 0.1), 35)
    render(cam2, os.path.join(rd, "m1_cmp_oblique.png"), (900, 900))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "pipe_rail_end_cmp.blend"))
    print("DONE")


def asset():
    """搬到正式區（使用者 2026-12-06 同意）：用正式區 BP_Module 做兩個尾端單元，存成新檔
    game/assets/roadside/bridge_parapet/bridge_parapet_end.blend（原本的 bridge_parapet.blend 不動）：
      BP_Module_EndX：單元 +x 端是護牆尾端（彎管往 +x 落下）
      BP_Module_Start：單元 −x 端是護牆尾端（彎管往 −x 落下，鏡像）"""
    root = os.path.dirname(os.path.dirname(HERE))
    src_path = os.path.join(root, "game", "assets", "roadside", "bridge_parapet", "bridge_parapet.blend")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(src_path, link=False) as (src, dst):
        dst.objects = ["BP_Module"]
    base = dst.objects[0]
    seg_len = float(base["seg_len"])
    pts, tans = bezier_path()
    r = PIPE_D / 2
    for name, side in (("BP_Module_EndX", +1), ("BP_Module_Start", -1)):
        me = base.data.copy()
        me.name = name
        paint_i = next(i for i, m in enumerate(me.materials) if "Paint" in m.name)
        co = np.array([v.co for v in me.vertices])
        pmask = np.zeros(len(co), bool)
        for p in me.polygons:
            if p.material_index == paint_i:
                pmask[list(p.vertices)] = True
        wall_top = co[~pmask, 2].max()
        zc = co[pmask, 2].max() - PIPE_D / 2
        up = pmask & (co[:, 2] > zc + 0.02)
        yc = (co[up, 1].min() + co[up, 1].max()) / 2
        if side > 0:
            x_land = co[~pmask, 0].max() - 0.06
        else:
            x_land = co[~pmask, 0].min() + 0.06
        x_cut = x_land - side * BEND_RUN
        bm = bmesh.new()
        bm.from_mesh(me)
        # 只切鋼管（護牆頂上 2 cm 以上、靠尾端那一側），支架不動
        pf = [f for f in bm.faces if f.material_index == paint_i and min(v.co.z for v in f.verts) > wall_top + 0.02
              and (max(v.co.x for v in f.verts) > x_cut - 0.3 if side > 0 else min(v.co.x for v in f.verts) < x_cut + 0.3)]
        geom = list({v for f in pf for v in f.verts}) + list({e for f in pf for e in f.edges}) + pf
        bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(x_cut, 0, 0), plane_no=(side, 0, 0), clear_outer=True)
        # 切口補一圈蓋（藏在接頭那圈裡）＋彎管＋接頭
        def place(x, y, z):
            return (x_cut + side * x, yc + y, z + zc - PIPE_Z)
        for path_pts, path_tans, rad, cs, ce in ((pts, tans, r, False, True),
                                                 (np.array([[-SLEEVE_W / 2, PIPE_Z], [SLEEVE_W / 2, PIPE_Z]]),
                                                  np.array([[1.0, 0.0], [1.0, 0.0]]), r + SLEEVE_T, True, True)):
            tb = bmesh.new()
            tube(tb, path_pts, path_tans, rad, cap_start=cs, cap_end=ce)
            for v in tb.verts:
                v.co = Vector(place(*v.co))
            if side < 0:
                bmesh.ops.reverse_faces(tb, faces=tb.faces)
            bmesh.ops.recalc_face_normals(tb, faces=tb.faces)
            tmp = bpy.data.meshes.new("tmp")
            tb.to_mesh(tmp)
            tb.free()
            for p in tmp.polygons:
                p.use_smooth = True
            nv = len(bm.verts)
            bm.from_mesh(tmp)
            bm.verts.ensure_lookup_table()
            for f in bm.faces:
                if all(v.index >= nv for v in f.verts):
                    f.material_index = paint_i
            bpy.data.meshes.remove(tmp)
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(name, me)
        ob["seg_len"] = seg_len
        ob["source"] = "lab/pipe_rail_end/build.py asset"
        bpy.context.scene.collection.objects.link(ob)
        print(f"{name}：管中心 y {yc:.3f} z {zc:.3f}，切管 x {x_cut:.3f}，落點 x {x_land:.3f}")
    bpy.data.objects.remove(base)
    out = os.path.join(root, "game", "assets", "roadside", "bridge_parapet", "bridge_parapet_end.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print("ASSET", out)


def main():
    if "asset" in sys.argv:
        asset()
        return
    clear()
    obs, wall = build()
    if "cmp" in sys.argv:
        setup_scene()
        compare(obs, wall)
        return
    clay(obs, wall)
    setup_scene()
    rd = os.path.join(HERE, "renders")
    os.makedirs(rd, exist_ok=True)
    c = (BEND_RUN * 0.3, 0, 0.15)
    shots = [
        ("oblique", camera("Cam_oblique", (BEND_RUN * 0.3 + 1.6, 2.4, 1.1), c, 50)),
        ("front", camera("Cam_front", (BEND_RUN * 0.3, 3.2, 0.2), c, 50)),               # 從路上正看（使用者照片角度）
        ("detail", camera("Cam_detail", (BEND_RUN + 0.5, 0.7, 0.35), (BEND_RUN - 0.05, 0, 0.03), 50)),   # 管尾落點
        ("section", camera("Cam_section", (BEND_RUN * 0.3, 4, 0.1), (BEND_RUN * 0.3, 0, 0.1), ortho=2.6)),  # 正交側面
    ]
    paths = []
    for name, cam in shots:
        p = os.path.join(rd, f"{VER}_{name}.png")
        render(cam, p)
        paths.append(p)
    sheet(paths, os.path.join(rd, f"{VER}_sheet.png"))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "pipe_rail_end.blend"))
    print("DONE")


main()
