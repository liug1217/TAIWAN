"""中央樹籬分隔島（汐止—東湖段）— lab。SOP：素模（形狀）→ 材質 → 對照 → game/assets。

兩道 game/assets 的 nj_barrier 背對背＋中間植栽槽＋修剪成圓角方塊的灌木叢（spec.md）。
模組 12 m：原點 = 起點、兩道護欄正中；+X 沿路、+Y 往左。
執行：powershell -File tools\\blender_run.ps1 lab\\fw1_hedge_median\\build.py [cpu]
輸出：renders/<VER>_*.png、fw1_hedge_median.blend
"""
import math
import os
import random
import sys

import bmesh
import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
ASSETS = os.path.join(ROOT, "game", "assets")
RENDERS = os.path.join(HERE, "renders")
os.makedirs(RENDERS, exist_ok=True)
VER = "m4"             # s1 太像馬鈴薯 → s2 枕頭狀（subsurf）→ s3 倒角方塊＋voxel remesh（形狀 OK）→ m1 材質
CPU = "cpu" in sys.argv

MOD_LEN = 12.0
SEG_LEN = 4.0
PLANTER_W = 1.40          # 兩道護欄底之間
SOIL_Z = 0.45
HEDGE_TOP = (1.55, 1.70)
HEDGE_W = (1.00, 1.20)
CLUMP_LEN = (2.0, 6.0)
CLUMP_GAP = (0.3, 1.2)


def clay(name, rgb=(0.6, 0.6, 0.6)):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = rgb + (1,)
    p.inputs["Roughness"].default_value = 0.8
    return m


def _nodes(m):
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(p.outputs["BSDF"], out.inputs["Surface"])
    return nt, p


def _ramp(nt, fac, stops):
    r = nt.nodes.new("ShaderNodeValToRGB")
    e = r.color_ramp.elements
    e[0].position, e[0].color = stops[0][0], stops[0][1] + (1,)
    e[1].position, e[1].color = stops[-1][0], stops[-1][1] + (1,)
    for pos, col in stops[1:-1]:
        el = e.new(pos)
        el.color = col + (1,)
    nt.links.new(fac, r.inputs["Fac"])
    return r


def _math(nt, op, a, b, c=None):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    for i, v in enumerate((a, b, c)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = v
        else:
            nt.links.new(v, n.inputs[i])
    return n.outputs[0]


def hedge_mat():
    """修剪灌木（照片 r7/r9）：整體黃綠，頂面跟外突的葉團亮、凹處深綠；細小葉片的點狀明暗。
    葉片：物件座標 Voronoi（約 4 cm 一片）＋大塊 Noise 讓整叢深淺不均；凹處用 AO 壓暗；朝上的面亮。"""
    m = bpy.data.materials.new("Hedge_Leaves")
    nt, p = _nodes(m)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    leaf = nt.nodes.new("ShaderNodeTexVoronoi")
    leaf.inputs["Scale"].default_value = 42.0          # m1 的 24 太大太規則
    nt.links.new(tc.outputs["Object"], leaf.inputs["Vector"])
    big = nt.nodes.new("ShaderNodeTexNoise")
    big.inputs["Scale"].default_value = 1.2
    big.inputs["Detail"].default_value = 4.0
    nt.links.new(tc.outputs["Object"], big.inputs["Vector"])
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.inputs["Distance"].default_value = 0.25
    ao.samples = 8
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], sep.inputs["Vector"])
    sepc = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(leaf.outputs["Color"], sepc.inputs["Color"])
    up = nt.nodes.new("ShaderNodeMapRange")
    up.inputs["From Min"].default_value = -0.2
    up.inputs["From Max"].default_value = 1.0
    up.inputs["To Min"].default_value = 0.0
    up.inputs["To Max"].default_value = 0.25
    nt.links.new(sep.outputs["Z"], up.inputs["Value"])
    # 亮度 = (葉片隨機 × 0.45 ＋ 大塊雜訊 × 0.30 ＋ 朝上 0~0.25) × AO^1.6
    v = _math(nt, "MULTIPLY", sepc.outputs["Red"], 0.45)
    v = _math(nt, "MULTIPLY_ADD", big.outputs["Fac"], 0.30, v)
    v = _math(nt, "ADD", v, up.outputs["Result"])
    v = _math(nt, "MULTIPLY", v, _math(nt, "POWER", ao.outputs["AO"], 1.6))
    col = _ramp(nt, v, [(0.05, (0.020, 0.040, 0.010)),     # 凹處深綠
                        (0.35, (0.070, 0.140, 0.020)),
                        (0.62, (0.200, 0.330, 0.045)),     # 黃綠
                        (0.90, (0.420, 0.560, 0.120))])    # 頂面亮葉
    nt.links.new(col.outputs["Color"], p.inputs["Base Color"])
    rough = nt.nodes.new("ShaderNodeMapRange")
    rough.inputs["To Min"].default_value = 0.75
    rough.inputs["To Max"].default_value = 0.45
    nt.links.new(sepc.outputs["Green"], rough.inputs["Value"])
    nt.links.new(rough.outputs["Result"], p.inputs["Roughness"])
    p.inputs["Specular IOR Level"].default_value = 0.35
    p.inputs["Subsurface Weight"].default_value = 0.08     # 薄葉透光一點
    p.inputs["Subsurface Radius"].default_value = (0.05, 0.12, 0.02)
    bump = nt.nodes.new("ShaderNodeBump")                 # 每片葉子邊緣的細凹凸
    bump.inputs["Strength"].default_value = 0.6
    bump.inputs["Distance"].default_value = 0.01
    nt.links.new(leaf.outputs["Distance"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    return m


def soil_mat():
    """植栽槽土面：深褐、潮濕不均。"""
    m = bpy.data.materials.new("Planter_Soil")
    nt, p = _nodes(m)
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 6.0
    n.inputs["Detail"].default_value = 8.0
    col = _ramp(nt, n.outputs["Fac"], [(0.35, (0.030, 0.024, 0.018)), (0.55, (0.070, 0.055, 0.038)),
                                       (0.75, (0.110, 0.090, 0.060))])
    nt.links.new(col.outputs["Color"], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = 0.95
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.5
    nt.links.new(n.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    return m


def nj_mesh():
    path = os.path.join(ASSETS, "roadside", "nj_barrier", "nj_barrier.blend")
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.objects = ["NJ_Segment_v2.000"]
    ob = dst.objects[0]
    bpy.context.collection.objects.link(ob)
    bpy.context.view_layer.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    me.name = "NJ_Barrier"
    bpy.data.objects.remove(ob)
    return me


def hedge_clump(name, L, W, H, z0, seed, m):
    """修剪灌木一叢：圓角方塊、底部縮進、頂面微隆，表面細碎凹凸（葉團）。"""
    bm = bmesh.new()
    r = bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(L, W, H - z0), verts=r["verts"])
    bmesh.ops.translate(bm, vec=(L / 2, 0, (H + z0) / 2), verts=r["verts"])
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=0.20, segments=6, profile=0.5, affect="EDGES")   # profile 沒給 = 0 → 凹角變階梯（m1–m3 的台階）
    for v in bm.verts:
        t = (v.co.z - z0) / (H - z0)
        v.co.y *= 0.82 + 0.18 * min(1.0, t * 1.6)            # 底部縮進
        # （頂面微隆拿掉：沿整叢長度的拋物線在兩端看起來像疊一層台階，照片頂面是平的）
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    rm = ob.modifiers.new("Remesh", "REMESH")    # 均勻網格（subsurf 會鼓成枕頭）
    rm.mode = "VOXEL"
    rm.voxel_size = 0.035
    rm.use_smooth_shade = True
    tex = bpy.data.textures.new(f"{name}_n", "VORONOI")
    tex.noise_scale = 0.08                 # 修剪面的細碎葉團（小）
    tex.distance_metric = "DISTANCE"
    dp = ob.modifiers.new("Leaf", "DISPLACE")
    dp.texture = tex
    dp.strength = 0.035
    dp.mid_level = 0.6
    dp.texture_coords = "GLOBAL"
    tex2 = bpy.data.textures.new(f"{name}_c", "CLOUDS")
    tex2.noise_scale = 0.9                 # 修剪不平整的大起伏（很淡）
    tex2.noise_basis = "ORIGINAL_PERLIN"
    dp2 = ob.modifiers.new("Lumps", "DISPLACE")
    dp2.texture = tex2
    dp2.strength = 0.05
    dp2.mid_level = 0.5
    dp2.texture_coords = "GLOBAL"
    ob.location.x += seed * 0.0
    return ob


def build_module(seed, x0=0.0, m_conc=None, m_soil=None, m_hedge=None):
    rnd = random.Random(seed)
    col = bpy.data.collections.new(f"HM_Module_s{seed}")
    bpy.context.scene.collection.children.link(col)
    lc = bpy.context.view_layer.layer_collection.children[col.name]
    bpy.context.view_layer.active_layer_collection = lc
    root = bpy.data.objects.new(f"HM_Root_s{seed}", None)
    col.objects.link(root)
    root.location.x = x0
    me = nj_mesh()
    co = np.array([v.co for v in me.vertices])
    ymin, ymax = float(co[:, 1].min()), float(co[:, 1].max())
    nj_w = ymax - ymin
    half_all = PLANTER_W / 2 + nj_w
    for side in (-1, 1):                         # 右側 = 本向（−Y），左側 = 對向（+Y，轉 180°）
        for k in range(int(MOD_LEN / SEG_LEN)):
            o = bpy.data.objects.new(f"NJ_{'R' if side < 0 else 'L'}_{k}", me)
            if side < 0:
                o.location = (k * SEG_LEN, -half_all - ymin, 0)
            else:
                o.location = ((k + 1) * SEG_LEN, half_all + ymin, 0)
                o.rotation_euler = (0, 0, math.pi)
            o.parent = root
            col.objects.link(o)
    # 植栽槽土面
    bpy.ops.mesh.primitive_cube_add(size=1, location=(MOD_LEN / 2, 0, SOIL_Z / 2))
    soil = bpy.context.active_object
    soil.name = "Planter_Soil"
    soil.scale = (MOD_LEN, PLANTER_W + 0.05, SOIL_Z)
    soil.data.materials.append(m_soil)
    soil.parent = root
    # 灌木叢
    x = rnd.uniform(0, 0.6)
    n = 0
    while x < MOD_LEN - 0.8:
        L = min(rnd.uniform(*CLUMP_LEN), MOD_LEN - x)
        W = rnd.uniform(*HEDGE_W)
        H = rnd.uniform(*HEDGE_TOP)
        ob = hedge_clump(f"Hedge_s{seed}_{n}", L, W, H, SOIL_Z - 0.05, seed, m_hedge)
        ob.location = (x, rnd.uniform(-0.05, 0.05), 0)
        ob.parent = root
        n += 1
        x += L + rnd.uniform(*CLUMP_GAP)
    print(f"模組 s{seed}：灌木 {n} 叢、NJ 寬 {nj_w:.3f} m、總寬 {2 * half_all:.2f} m")
    return root


# ===================== 場景、相機 =====================
def scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU" if CPU else "GPU"
    sc.cycles.samples = 48
    sc.cycles.use_denoising = True
    sc.view_settings.view_transform = "AgX"
    w = bpy.data.worlds.new("W")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs["Color"].default_value = (0.55, 0.58, 0.62, 1)   # 陰天（街景都是陰天）
    w.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.5
    sun = bpy.data.lights.new("Sun", "SUN")
    sun.energy = 1.6
    sun.angle = math.radians(4)
    so = bpy.data.objects.new("Sun", sun)
    so.rotation_euler = (math.radians(50), 0, math.radians(35))
    sc.collection.objects.link(so)
    bpy.ops.mesh.primitive_plane_add(size=80, location=(MOD_LEN / 2, 0, -0.001))
    g = bpy.context.active_object
    g.name = "Road"
    g.data.materials.append(clay("Road_Clay", (0.25, 0.25, 0.25)))


def cam(name, loc, rot, lens=35, ortho=None):
    cd = bpy.data.cameras.new(name)
    if ortho:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho
    else:
        cd.lens = lens
    ob = bpy.data.objects.new(name, cd)
    ob.location = loc
    ob.rotation_euler = tuple(math.radians(a) for a in rot)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def render(c, fname, res=(1000, 600)):
    sc = bpy.context.scene
    sc.camera = c
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.filepath = os.path.join(RENDERS, fname)
    bpy.ops.render.render(write_still=True)
    print("rendered", fname)


def main():
    scene()
    # NJ 用 nj_barrier 自帶材質（舊、水痕青苔），樹籬和土面是新材質
    build_module(1, 0.0, None, soil_mat(), hedge_mat())
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "fw1_hedge_median.blend"))
    # 照片對照：跟街景 r7 一樣站在車道上（離護欄約 5 m、高 2.5 m、90° 視角）
    render(cam("C_Photo", (6.0, -6.0, 2.5), (88, 0, 0), 18), f"{VER}_photo.png", (800, 485))
    # 4 視角：街景式斜看（車道上 2.5 m）、側立面（沿路）、斷面（路的方向看）、俯視
    render(cam("C_Oblique", (14.5, -5.5, 2.5), (84, 0, 62), 30), f"{VER}_oblique.png")
    render(cam("C_Side", (MOD_LEN / 2, -20, 1.0), (90, 0, 0), ortho=13.0), f"{VER}_side.png")
    render(cam("C_Section", (-15, 0, 0.9), (90, 0, -90), ortho=4.5), f"{VER}_section.png")
    render(cam("C_Top", (MOD_LEN / 2, 0, 20), (0, 0, 0), ortho=13.0), f"{VER}_top.png")


main()
