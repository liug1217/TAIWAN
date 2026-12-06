"""圓山大橋周邊的「粗模」— 先把街景裡看得到的東西都擺上，之後每一項再到 lab/ 精細建模、替換。

  1. 汐五高架（OSM layer 3 兩條）：箱型梁 + 橋墩 + 頂部護欄
  2. 路燈：中央分隔島雙臂燈、橋外側單臂燈
  3. 綠色防眩支柱（護欄上方）
  4. 建國北路指標牌（路面字「中山高速」不存在，已刪除）
  5. 背景：地面、基隆河、圓山綠地、城市方塊；車流方塊
由 build_world.py 呼叫：build_all(ctx)，ctx 帶中線資料與共用函式。
"""
import math
import random

import bpy
import numpy as np

XIWU_WAYS = ([49074700], [49164245, 339483436])   # 汐五高架兩向（街景點旁 23–30 m）
XIWU_W = 11.0           # 箱梁頂寬（2 車道 + 路肩）
XIWU_TOP = 13.0         # 高架路面高（主線路面 = 0）
XIWU_BOX_D = 2.6        # 箱梁深
XIWU_BOTTOM_W = 6.0
PIER_STEP = 70.0       # 街景：跨距長，近處看不到橋墩
GROUND_Z = -12.0        # 橋下地面
CLIP_R = 520.0          # 只建街景點附近這個半徑內
LAMP_STEP = 40.0
MEDIAN_LAMP_H = 12.0
EDGE_LAMP_H = 10.5
GLARE_STEP = 4.0        # 防眩支柱間距（每段護欄一支）
GLARE_H = 0.90
FONT = r"C:\Windows\Fonts\msjhbd.ttc"
CHAR_W, CHAR_L, CHAR_GAP = 2.4, 5.0, 1.0   # 路面字：橫寬、縱長（拉長給駕駛看）
N_CARS = 70
SEED = 7


MEDIAN_LAMP_AHEAD = 10.0    # 街景點前方最近中央燈：方位 81°、離中線 6.03 m → 沿路 10 m

# ---------- 小工具 ----------
def _travel(ctx):
    """街景車的行駛方向（沿 s 為 +1、逆 s 為 -1）。"""
    pano_side = 1 if ctx["pano_lat"] > 0 else -1
    return 1 if pano_side == ctx["side_a"] else -1



def coll(name):
    c = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(c)
    return c


def simple_mat(name, rgb, rough=0.8, metal=0.0, noise=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    if noise:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        nz = nt.nodes.new("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 0.6
        nz.inputs["Detail"].default_value = 6
        nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
        mr = nt.nodes.new("ShaderNodeMapRange")
        nt.links.new(nz.outputs["Fac"], mr.inputs["Value"])
        mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.3, 0.7
        mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 1 - noise, 1 + noise
        vm = nt.nodes.new("ShaderNodeVectorMath")
        vm.operation = "SCALE"
        vm.inputs[0].default_value = rgb
        nt.links.new(mr.outputs["Result"], vm.inputs["Scale"])
        nt.links.new(vm.outputs[0], p.inputs["Base Color"])
    else:
        p.inputs["Base Color"].default_value = rgb + (1,)
    return m


def box(verts, faces, cx, cy, z0, sx, sy, sz):
    b = len(verts)
    for z in (z0, z0 + sz):
        for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            verts.append((cx + x * sx / 2, cy + y * sy / 2, z))
    faces += [(b, b + 3, b + 2, b + 1), (b + 4, b + 5, b + 6, b + 7)]
    for k in range(4):
        k2 = (k + 1) % 4
        faces.append((b + k, b + k2, b + 4 + k2, b + 4 + k))


def mesh(name, verts, faces, mats):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    for m in mats:
        me.materials.append(m)
    return me


def inst(me, name, loc, ang, c, scale=None):
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    ob.rotation_euler = (0, 0, ang)
    if scale:
        ob.scale = scale
    c.objects.link(ob)
    return ob


def path_frames(pts, ctx, step=1.0, name=None):
    """OSM 折線 → 貝茲曲線（tools/bezier_road.py），沿弧長取樣；回傳點、切線、左法線、弧長。"""
    import bezier_road
    bz = bezier_road.fit(pts, 20.0, 1.0)
    if name:
        bz.to_blender(name)
        print(f"貝茲 {name}：{len(bz.segs)} 段，離 OSM 最大 {bz.fit_error[1]:.2f} m，最小半徑 {bz.radius_min():.0f} m")
    return bz.sample(step)


def clip_near(pts, center, radius):
    keep = np.linalg.norm(pts - center, axis=1) < radius
    best, cur = (0, 0), None
    for i, k in enumerate(np.append(keep, False)):
        if k and cur is None:
            cur = i
        elif not k and cur is not None:
            if i - cur > best[1] - best[0]:
                best = (cur, i)
            cur = None
    a, b = best
    return pts[max(a - 1, 0):min(b + 1, len(pts))]


def dist_to(poly, p):
    return float(np.min(np.linalg.norm(poly - p, axis=1)))


def seg_dist(poly, p):
    """點到折線（線段，不只頂點）的最短距離。"""
    a, b = poly[:-1], poly[1:]
    e = b - a
    t = np.clip(np.einsum("ij,ij->i", p - a, e) / np.maximum(np.einsum("ij,ij->i", e, e), 1e-9), 0, 1)
    return float(np.min(np.linalg.norm(a + e * t[:, None] - p, axis=1)))


ROAD_CLEAR = 18.0       # 房子外緣離任何 OSM 道路（主線、高架、匝道）中心線至少這麼遠


RIVER_W = 140.0         # 基隆河寬（background 的河面）


def in_river(pano, tan_k, p, rad):
    """河面：過街景點、沿主線切線方向寬 RIVER_W 的長條；房子壓到河就算穿模。"""
    return abs(float(np.dot(p - pano, tan_k))) < RIVER_W / 2 + rad


def clear_of_roads(ways, p, rad):
    """房子（半徑 rad 的圓）不能壓到任何 OSM 道路 → 不穿模。"""
    return all(seg_dist(pts, p) > rad + ROAD_CLEAR for pts in ways.values() if len(pts) > 1)


# ---------- 1. 汐五高架 ----------
def xiwu_v2(ctx, c):
    """w9：lab/xiwu_viaduct 照街景精細建模的變斷面箱梁（viaduct.py）＋ OSM 頂面道路＋鵝頸路燈。"""
    import viaduct
    import details
    W = ctx["ways"]
    for ids in XIWU_WAYS:                       # 先建貝茲中心線物件（viaduct.SPEC 的里程以它為準）
        pts = np.vstack([W[ids[0]]] + [W[i][1:] for i in ids[1:]])
        path_frames(clip_near(pts, ctx["pano"], CLIP_R), ctx, name=f"Bezier_Xiwu_{ids[0]}")
    mats = dict(concrete=viaduct.make_concrete(2), pier=viaduct.make_concrete(2, uv=False),
                steel=ctx["steel"], lamp_mesh=details.lamp_mesh("viaduct"),
                parapet=bpy.data.materials.get("NJ_Concrete"),     # 跟主線中央護欄同材質
                asphalt=ctx["asphalt"], white=ctx["white"], yellow=ctx["yellow"])
    for name, spv in viaduct.SPEC.items():
        r, left, s = viaduct.path_from_curve(bpy.data.objects[name])
        viaduct.build(name.replace("Bezier_", ""), r, left, s, spv, mats, c)
    print("汐五高架（精細 v2）完成")


def xiwu(ctx, c):
    con = simple_mat("Viaduct_Concrete", (0.30, 0.29, 0.27), 0.85, noise=0.12)
    W = ctx["ways"]
    h, bw, top, d = XIWU_W / 2, XIWU_BOTTOM_W / 2, XIWU_TOP, XIWU_BOX_D
    prof = [(-h, top), (h, top), (h, top - 0.35), (bw, top - d), (-bw, top - d), (-h, top - 0.35)][::-1]
    pier_me = None
    n_pier = 0
    for ids in XIWU_WAYS:
        pts = np.vstack([W[ids[0]]] + [W[i][1:] for i in ids[1:]])
        pts = clip_near(pts, ctx["pano"], CLIP_R)
        r, tan, left, s = path_frames(pts, ctx, name=f"Bezier_Xiwu_{ids[0]}")
        ctx["sweep"](f"Xiwu_{ids[0]}", r, left, s, prof, 30.0, con, c)
        for sg in (+1, -1):     # 頂部兩側混凝土護欄
            a = sg * h
            pp = [(a, top), (a, top + 1.0), (a - sg * 0.3, top + 1.0), (a - sg * 0.3, top)]
            if sg < 0:
                pp = pp[::-1]
            ctx["sweep"](f"XiwuParapet_{ids[0]}_{sg}", r, left, s, pp, 30.0, con, c)
        if pier_me is None:
            v, f = [], []
            hgt = top - d - GROUND_Z
            box(v, f, 0, 0, GROUND_Z, 2.4, 3.2, hgt - 1.2)
            box(v, f, 0, 0, top - d - 1.2, 2.8, XIWU_BOTTOM_W + 1.0, 1.2)
            pier_me = mesh("Xiwu_Pier", v, f, [con])
        for t in np.arange(PIER_STEP / 2, s[-1], PIER_STEP):
            p, l = ctx["frame_at"](r, left, s, t)
            if dist_to(ctx["mid"], p) < 19.5:      # 不能插在主線路面上
                continue
            inst(pier_me, f"Xiwu_Pier.{n_pier:03d}", (p[0], p[1], 0), math.atan2(l[1], l[0]) - math.pi / 2, c)
            n_pier += 1
    print(f"汐五高架 2 條，橋墩 {n_pier} 座")


# ---------- 2. 路燈、防眩支柱 ----------
def lamps_and_posts(ctx, c):
    steel = ctx["steel"]
    mid, left, s = ctx["mid"], ctx["left"], ctx["s"]
    if ctx.get("swan_lamps"):                   # w9：照街景的鵝頸臂路燈（details.py）
        import details
        med_me, edge_me = details.lamp_mesh("median"), details.lamp_mesh("edge")
        e = ctx["edge_off"]
        n = 0
        # 街景（refs/spot01/10 仰視）：最近的中央燈在起點前方 MEDIAN_LAMP_AHEAD m，建國北路牌掛在它旁邊
        t0 = s[ctx["pano_k"]] + _travel(ctx) * MEDIAN_LAMP_AHEAD
        for t in np.arange(t0 % LAMP_STEP, s[-1], LAMP_STEP):
            p, l = ctx["frame_at"](mid, left, s, t)
            ang = math.atan2(l[1], l[0]) - math.pi / 2
            inst(med_me, f"Lamp_Median.{n:03d}", (p[0], p[1], 0), ang, c)
            if ctx.get("edge_lamps", True):
                for sg in (+1, -1):
                    q, _ = ctx["frame_at"](mid, left, s, t + LAMP_STEP / 2)
                    q = q + l * sg * e
                    inst(edge_me, f"Lamp_Edge.{n:03d}{'L' if sg > 0 else 'R'}", (q[0], q[1], 0),
                         ang + (math.pi if sg > 0 else 0), c)     # 臂朝路面
            n += 1
        print(f"鵝頸路燈 {n} 組")
        return
    head = simple_mat("Lamp_Head", (0.55, 0.56, 0.55), 0.4, 0.6)
    # 中央雙臂燈（本地 x 沿路、y 橫向）
    v, f = [], []
    z0 = 0.81
    box(v, f, 0, 0, z0, 0.22, 0.22, MEDIAN_LAMP_H - z0)
    for sg in (+1, -1):
        box(v, f, 0, sg * 1.3, MEDIAN_LAMP_H - 0.1, 0.10, 2.6, 0.10)
        box(v, f, 0, sg * 2.6, MEDIAN_LAMP_H - 0.25, 0.35, 0.7, 0.18)
    med_me = mesh("Lamp_Median", v, f, [steel])
    v, f = [], []
    box(v, f, 0, 0, 0.55, 0.20, 0.20, EDGE_LAMP_H - 0.55)
    box(v, f, 0, -1.1, EDGE_LAMP_H - 0.1, 0.10, 2.2, 0.10)
    box(v, f, 0, -2.2, EDGE_LAMP_H - 0.25, 0.35, 0.7, 0.18)
    edge_me = mesh("Lamp_Edge", v, f, [steel])
    e = ctx["edge_off"]
    n = 0
    for t in np.arange(10.0, s[-1], LAMP_STEP):
        p, l = ctx["frame_at"](mid, left, s, t)
        ang = math.atan2(l[1], l[0]) - math.pi / 2
        inst(med_me, f"Lamp_Median.{n:03d}", (p[0], p[1], 0), ang, c)
        for sg in (+1, -1):
            q, _ = ctx["frame_at"](mid, left, s, t + LAMP_STEP / 2)
            q = q + l * sg * e
            inst(edge_me, f"Lamp_Edge.{n:03d}{'L' if sg > 0 else 'R'}", (q[0], q[1], 0),
                 ang + (0 if sg > 0 else math.pi), c)
        n += 1
    if ctx.get("skip_glare"):       # 已換成正式區精細防眩板（build_world.place_glare_posts）
        print(f"路燈 {n} 組（防眩支柱用正式元件）")
        return
    # 防眩支柱：方管 + 底部三角加勁板，綠色
    green = simple_mat("Glare_Green", (0.07, 0.30, 0.12), 0.55, noise=0.08)
    v, f = [], []
    z0 = 0.81
    box(v, f, 0, 0, z0, 0.06, 0.12, GLARE_H)
    box(v, f, 0, 0, z0, 0.50, 0.20, 0.01)                       # 底板
    b = len(v)                                                  # 三角加勁板（沿路方向）
    for y in (-0.005, 0.005):
        v += [(-0.24, y, z0), (0.24, y, z0), (0.0, y, z0 + 0.40)]
    f += [(b, b + 1, b + 2), (b + 3, b + 5, b + 4), (b, b + 3, b + 4, b + 1), (b + 1, b + 4, b + 5, b + 2),
          (b + 2, b + 5, b + 3, b)]
    glare_me = mesh("Glare_Post", v, f, [green])
    k = 0
    for t in np.arange(1.0, s[-1] - 1, GLARE_STEP):
        p, l = ctx["frame_at"](mid, left, s, t)
        inst(glare_me, f"Glare_Post.{k:04d}", (p[0], p[1], 0), math.atan2(l[1], l[0]) - math.pi / 2, c)
        k += 1
    print(f"路燈 {n} 組，防眩支柱 {k} 支")


# ---------- 3. 路面字、指標牌 ----------
def text_obj(body, font, mat, c):
    cu = bpy.data.curves.new(body, "FONT")
    cu.body = body
    cu.font = font
    cu.align_x, cu.align_y = "CENTER", "CENTER"
    cu.materials.append(mat)
    ob = bpy.data.objects.new("Txt_" + body, cu)
    c.objects.link(ob)
    return ob


def road_text_and_sign(ctx, c):
    font = bpy.data.fonts.load(FONT)
    white = ctx["white"]
    mid, left, s, tan = ctx["mid"], ctx["left"], ctx["s"], ctx["tan"]
    k = ctx["pano_k"]
    side_a = ctx["side_a"]
    # 路面字「中山高速」已刪除（2026-12-06）：圓山段路面實際上沒有這組字
    # 建國北路牌：掛在中央燈桿旁，面向東行（街景 h110 前方）車輛
    pano_side = 1 if ctx["pano_lat"] > 0 else -1
    travel = _travel(ctx)
    t = s[k] + travel * MEDIAN_LAMP_AHEAD                # 街景：牌掛在最近那支中央燈旁（原本 22 m 太遠）
    p, l = ctx["frame_at"](mid, left, s, t)
    d = np.array([l[1], -l[0]]) * travel
    face = math.atan2(-d[1], -d[0])                   # 面板朝向來車
    green = simple_mat("Sign_Green", (0.02, 0.22, 0.10), 0.5)
    v, f = [], []
    box(v, f, 0, 0, 0, 0.06, 0.9, 3.4)
    panel = mesh("Sign_Panel", v, f, [green])
    base = p + l * pano_side * 0.25
    inst(panel, "Sign_JianguoN", (base[0], base[1], 4.2), face, c)
    for j, ch in enumerate(["建", "國", "北", "路", "↗"]):
        ob = text_obj(ch, font, white, c)
        off = np.array([math.cos(face), math.sin(face)]) * 0.04
        ob.location = (base[0] + off[0], base[1] + off[1], 4.2 + 3.4 - 0.4 - j * 0.66)
        ob.rotation_euler = (math.pi / 2, 0, face + math.pi / 2)
        ob.scale = (0.62, 0.62, 1)
    print("路面字與指標牌完成")


# ---------- 4. 背景與車流 ----------
def background(ctx, c):
    rnd = random.Random(SEED)
    pano, mid = ctx["pano"], ctx["mid"]
    tan_k = ctx["tan"][ctx["pano_k"]]
    grass = simple_mat("Ground_Grass", (0.10, 0.13, 0.06), 0.95, noise=0.25)
    water = simple_mat("River_Water", (0.05, 0.065, 0.065), 0.08)
    trees = simple_mat("Trees", (0.045, 0.075, 0.035), 0.9, noise=0.45)
    city_mats = [simple_mat(f"City_{i}", (g, g * 0.98, g * 0.95), 0.8, noise=0.05)
                 for i, g in enumerate((0.25, 0.35, 0.45, 0.55))]
    bpy.ops.mesh.primitive_plane_add(size=6000, location=(pano[0], pano[1], GROUND_Z))
    g = bpy.context.active_object
    g.name = "Ground"
    g.data.materials.append(grass)
    # 基隆河：垂直橋的方向、寬 140 m，在街景點附近
    ang = math.atan2(tan_k[1], tan_k[0])
    bpy.ops.mesh.primitive_plane_add(size=1, location=(pano[0], pano[1], GROUND_Z + 0.05))
    r = bpy.context.active_object
    r.name = "River_Keelung"
    r.scale = (RIVER_W, 4000, 1)
    r.rotation_euler = (0, 0, ang)
    r.data.materials.append(water)
    # 圓山綠地（街景 h200 方向的樹林小丘）
    for i, (hd, dist, rad) in enumerate(((200, 330, 160), (230, 420, 120), (175, 380, 110))):
        a = math.radians(90 - hd)
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=rad,
                                              location=(pano[0] + math.cos(a) * dist, pano[1] + math.sin(a) * dist, GROUND_Z))
        h = bpy.context.active_object
        h.name = f"Hill_Trees.{i}"
        h.scale = (1, 1, 0.17)
        h.data.materials.append(trees)
    for o in list(bpy.context.scene.collection.objects):
        if o.name.startswith(("Ground", "River_", "Hill_")):
            bpy.context.scene.collection.objects.unlink(o)
            c.objects.link(o)
    # 城市方塊
    v, f = [], []
    box(v, f, 0, 0, 0, 1, 1, 1)
    unit = mesh("City_Block", v, f, [city_mats[0]])
    n = 0
    while n < 260:
        a = rnd.uniform(0, 2 * math.pi)
        dist = rnd.uniform(450, 1900)
        p = pano + np.array([math.cos(a), math.sin(a)]) * dist
        sc = (rnd.uniform(18, 45), rnd.uniform(18, 45), rnd.uniform(12, 95))
        rot = rnd.uniform(0, math.pi)
        rad = 0.71 * max(sc[0], sc[1])
        if dist_to(mid, p) < 160 or not clear_of_roads(ctx["ways"], p, rad):
            continue
        if ctx.get("details"):                         # w9：用 OSM 實際河面判斷
            import details
            if details.in_water(pano, p[None])[0] or details.dist_to_shore(pano, p[None])[0] < rad + 10:
                continue
        elif in_river(pano, tan_k, p, rad):
            continue                                   # 壓到道路（主線、汐五高架、匝道）或河 → 不放（避免穿模）
        ob = inst(unit, f"City.{n:03d}", (p[0], p[1], GROUND_Z), rot, c, sc)
        ob.material_slots[0].link = "OBJECT"          # 同一網格、每棟不同灰
        ob.material_slots[0].material = rnd.choice(city_mats)
        n += 1
    if ctx.get("details"):                      # w9：基隆端做法的草地、樹、棕櫚、灌木；程序式河水
        import details
        details.apply_ground_and_water()
        details.osm_river(ctx, GROUND_Z)
        details.carousel(ctx, c, GROUND_Z)
        details.vegetation(ctx, coll("Vegetation"), clear_of_roads, GROUND_Z)
    print("背景完成")


def traffic(ctx, c):
    rnd = random.Random(SEED + 1)
    mid, left, s = ctx["mid"], ctx["left"], ctx["s"]
    cols = [(0.80, 0.80, 0.80), (0.55, 0.56, 0.58), (0.02, 0.02, 0.02), (0.15, 0.16, 0.18), (0.08, 0.20, 0.55)]
    mats = [simple_mat(f"Car_{i}", cc, 0.3, 0.5) for i, cc in enumerate(cols)]
    glass = simple_mat("Car_Glass", (0.02, 0.025, 0.03), 0.1)
    v, f = [], []
    box(v, f, 0, 0, 0.25, 4.5, 1.8, 0.85)
    car_body = len(f)
    box(v, f, -0.2, 0, 1.1, 2.4, 1.6, 0.5)
    car = mesh("Car", v, f, [mats[0], glass])
    for i in range(car_body, len(f)):
        car.polygons[i].material_index = 1
    v, f = [], []
    box(v, f, 4.5, 0, 0.4, 2.2, 2.4, 2.4)
    box(v, f, -1.4, 0, 1.0, 12.0, 2.5, 2.9)
    truck = mesh("Truck", v, f, [simple_mat("Truck_Orange", (0.55, 0.15, 0.03), 0.6)])
    inner, lw = ctx["inner"], ctx["lane_w"]
    n = 0
    while n < N_CARS:
        t = rnd.uniform(10, s[-1] - 10)
        side = rnd.choice((1, -1))
        lane = rnd.randint(0, 3)
        p, l = ctx["frame_at"](mid, left, s, t)
        q = p + l * side * (inner + (lane + 0.5) * lw + rnd.uniform(-0.3, 0.3))
        if np.linalg.norm(q - ctx["pano"]) < 18:
            continue
        travel = 1 if side == ctx["side_a"] else -1
        d = np.array([l[1], -l[0]]) * travel
        is_truck = rnd.random() < 0.12
        ob = inst(truck if is_truck else car, f"Traffic.{n:03d}", (q[0], q[1], 0), math.atan2(d[1], d[0]), c)
        if not is_truck:
            ob.material_slots[0].link = "OBJECT"
            ob.material_slots[0].material = rnd.choice(mats)
        n += 1
    print(f"車流 {n} 台")


def build_all(ctx):
    if ctx.get("xiwu_v2"):
        xiwu_v2(ctx, coll("Xiwu_Viaduct"))
    else:
        xiwu(ctx, coll("Blockout_Xiwu"))
    lamps_and_posts(ctx, coll("Blockout_Lamps_Glare"))
    road_text_and_sign(ctx, coll("Blockout_Text_Sign"))
    background(ctx, coll("Blockout_Background"))
    # 車流粗模已刪除（2026-12-06 使用者：先刪掉，之後換成精細建模的卡車、貨車、一般車）
    # traffic(ctx, coll("Blockout_Traffic"))
