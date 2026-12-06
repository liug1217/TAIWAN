"""New Jersey concrete median barrier (紐澤西混凝土護欄) — Taiwan freeway, Yuanshan section.

Reference: refs/ref01_yuanshan_median_user.webp, refs/ref02_streetview_yuanshan_bridge_w.jpg

Builds ONE reusable segment (mesh "NJ_Segment") and lays out linked copies with a real
gap between them, so a road can be lined by repeating the segment.

Materials: scanned CC0 textures from Poly Haven (textures/, see textures/CREDITS.md),
graded to the reference photo by MEASUREMENT, not by eye:
  the script renders the reference view, samples the barrier faces and the asphalt,
  and adjusts the concrete colour until its ratio to the asphalt matches ref01.
  Result is stored in calibration.json and reused on the next run.

Run:  powershell -File tools\\blender_run.ps1 lab\\guardrail_nj\\build_nj_barrier.py [-- calibrate]
Outputs next to this file: nj_barrier.blend, nj_segment.glb, renders/*.png
"""
import json
import math
import os
import random
import sys

import bmesh
import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
RENDERS = os.path.join(HERE, "renders")
TEX = os.path.join(HERE, "textures")
REF01 = os.path.join(HERE, "refs", "ref01_yuanshan_median_user.webp")
CALIB = os.path.join(HERE, "calibration.json")
os.makedirs(RENDERS, exist_ok=True)
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

# ===================== PARAMETERS (metres) =====================
# Profile: AASHTO New Jersey shape, 32 in (0.81 m), double-sided median version.
P = dict(
    height=0.81,          # total height above road surface
    base_half=0.305,      # half of 0.61 m base width
    curb_h=0.075,         # vertical reveal at the bottom
    break_h=0.33,         # height of slope break (55deg -> 84deg)
    break_inset=0.178,    # horizontal inset of the break from the base face
    top_half=0.076,       # half of 0.152 m top width
)
SEG_LEN = 4.00            # segment pitch along road (joint to joint)
JOINT_GAP = 0.02          # open gap between segments
EDGE_BEVEL = 0.012        # rounded arrises
SEG_MISALIGN = 0.004      # random sideways offset per segment (m)
N_SEGMENTS = 9            # how many to lay out in the test scene
PIT_SCALE = 260.0         # pinhole cells per metre (higher = smaller, denser pits)
PIT_RADIUS = 0.30         # fraction of a cell a pit may fill
SCRAPES_ON = False        # white vehicle scrape lines: off for now, add later
SCRAPE_SCALE = 2.6        # scrape lines per metre of height (wave bands)
DESAT = 0.6               # how much of the photo's warm hue to keep in the concrete albedo
PATCH_CELL = 1.6          # m along the road per patch slot
PATCH_CHANCE = 0.35       # share of slots holding a light repair patch (ref03 shows ~1 per 4 m)
PATCH_LIGHT = 1.30        # patch brightness vs. surrounding scan

CONCRETE_TEX = ("concrete_floor_worn_001", 3.00)   # Poly Haven id, real-world size (m)
ASPHALT_TEX = ("asphalt_02_nocrack", 3.00)   # Poly Haven asphalt_02, cracks removed (tools/remove_cracks.py)
ASPHALT_CONTRAST = 0.35   # extra aggregate contrast on the asphalt scan
VIADUCT_OVERHEAD = True   # test scene: elevated road deck above, like where ref01 was shot
ASPHALT_ALBEDO = 0.14     # aged grey asphalt, linear; everything else is matched relative to it

# Reference measurements from ref01 (linear-decoded display values), see README.
# Ratios = barrier face / asphalt, per channel. Photo is overcast, shade-free.
REF_ASPHALT = (0.424, 0.416, 0.396)
REF_RATIO_UPPER = (0.750, 0.688, 0.593)   # upper 84deg face
REF_RATIO_LOWER = (1.083, 1.010, 0.881)   # lower 55deg slope

VERSION = "v13"
RENDER_SAMPLES = 64
RES = (1800, 610)         # same aspect as ref01 (2000x678)
random.seed(7)


# ===================== HELPERS =====================
def sock(node, ident, out=False):
    """Find a socket by identifier (Mix node has several same-named sockets)."""
    for s in (node.outputs if out else node.inputs):
        if s.identifier == ident:
            return s
    names = [s.identifier for s in (node.outputs if out else node.inputs)]
    raise KeyError(f"{node.bl_idname}: no socket {ident}; have {names}")


def load_calib():
    if os.path.exists(CALIB):
        with open(CALIB, encoding="utf-8") as f:
            return json.load(f)
    # first guess: concrete ~1.5x asphalt albedo, warm (vertical faces get ~half the sky light)
    return {"concrete_gain": [0.42, 0.41, 0.39], "exposure": 0.0}


def save_calib(c):
    with open(CALIB, "w", encoding="utf-8") as f:
        json.dump(c, f, indent=1)


def profile_points():
    h, b, c = P["height"], P["base_half"], P["curb_h"]
    bh, bi, t = P["break_h"], P["break_inset"], P["top_half"]
    # (y, z), counter-clockwise looking down +X
    return [(-b, 0.0), (b, 0.0), (b, c), (b - bi, bh), (t, h),
            (-t, h), (-(b - bi), bh), (-b, c)]


# ===================== GEOMETRY =====================
def build_segment_mesh():
    length = SEG_LEN - JOINT_GAP
    prof = profile_points()
    bm = bmesh.new()
    ring0 = [bm.verts.new((0.0, y, z)) for y, z in prof]
    ring1 = [bm.verts.new((length, y, z)) for y, z in prof]
    n = len(prof)
    # arc length around the profile, so texture is not stretched on the sloped faces
    s = [0.0]
    for i in range(n):
        (y0, z0), (y1, z1) = prof[i], prof[(i + 1) % n]
        s.append(s[-1] + math.hypot(y1 - y0, z1 - z0))
    uv = bm.loops.layers.uv.new("UVMap")
    for i in range(n):
        j = (i + 1) % n
        f = bm.faces.new((ring0[i], ring0[j], ring1[j], ring1[i]))
        for loop, (u, v) in zip(f.loops, ((0, s[i]), (0, s[i + 1]), (length, s[i + 1]), (length, s[i]))):
            loop[uv].uv = (u, v)
    for ring in (list(reversed(ring0)), ring1):   # end caps: planar y/z
        f = bm.faces.new(ring)
        for loop in f.loops:
            loop[uv].uv = (loop.vert.co.y, loop.vert.co.z)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("NJ_Segment")
    bm.to_mesh(me)
    bm.free()
    return me  # origin: segment start, road level, centre line


def segment_object(me, name, x):
    ob = bpy.data.objects.new(name, me)
    ob.location = (x, 0.0, 0.0)
    bpy.context.collection.objects.link(ob)
    bev = ob.modifiers.new("Bevel", "BEVEL")
    bev.width = EDGE_BEVEL
    bev.segments = 3
    bev.limit_method = "ANGLE"
    bev.angle_limit = math.radians(20)
    bev.harden_normals = True
    ws = ob.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
    ws.keep_sharp = True
    return ob


# ===================== NODE HELPERS =====================
def new_mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    return m, nt


def mix_rgb(nt, a, b, fac, blend="MIX"):
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.blend_type = blend
    if isinstance(fac, (int, float)):
        sock(mx, "Factor_Float").default_value = fac
    else:
        nt.links.new(fac, sock(mx, "Factor_Float"))
    for ident, v in (("A_Color", a), ("B_Color", b)):
        if isinstance(v, tuple):
            sock(mx, ident).default_value = v
        else:
            nt.links.new(v, sock(mx, ident))
    return sock(mx, "Result_Color", out=True)


def ramp(nt, src, stops, interp="LINEAR"):
    r = nt.nodes.new("ShaderNodeValToRGB")
    r.color_ramp.interpolation = interp
    els = r.color_ramp.elements
    while len(els) > len(stops):
        els.remove(els[-1])
    while len(els) < len(stops):
        els.new(0.5)
    for el, (pos, col) in zip(els, stops):
        el.position = pos
        el.color = col if len(col) == 4 else (*col, 1.0)
    nt.links.new(src, r.inputs["Fac"])
    return r.outputs["Color"]


def noise(nt, vec, scale, detail=6.0, rough=0.6, dist=0.0):
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = detail
    n.inputs["Roughness"].default_value = rough
    n.inputs["Distortion"].default_value = dist
    nt.links.new(vec, n.inputs["Vector"])
    return n.outputs["Fac"]


def mapping(nt, vec, scale=(1, 1, 1), loc=(0, 0, 0)):
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = scale
    mp.inputs["Location"].default_value = loc
    nt.links.new(vec, mp.inputs["Vector"])
    return mp


def math_node(nt, op, a, b=None, clamp=False):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = v
        else:
            nt.links.new(v, n.inputs[i])
    return n.outputs[0]


def bw(nt, color):
    n = nt.nodes.new("ShaderNodeRGBToBW")
    nt.links.new(color, n.inputs["Color"])
    return n.outputs["Val"]


def image(nt, vec, path, non_color=False):
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = bpy.data.images.load(path, check_existing=True)
    if non_color:
        n.image.colorspace_settings.name = "Non-Color"
    n.interpolation = "Cubic"
    nt.links.new(vec, n.inputs["Vector"])
    return n


def pbr_set(nt, tex_id, size_m, uv_vec):
    """Diffuse/rough/normal image nodes for a Poly Haven texture set, tiled at real size."""
    s = 1.0 / size_m
    mp = mapping(nt, uv_vec, (s, s, 1))
    v = mp.outputs["Vector"]
    diff = image(nt, v, tex_path(tex_id, "diff"))
    rough = image(nt, v, tex_path(tex_id, "rough"), True)
    nor = image(nt, v, tex_path(tex_id, "nor_gl"), True)
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.uv_map = "UVMap"
    nt.links.new(nor.outputs["Color"], nm.inputs["Color"])
    return mp, diff.outputs["Color"], rough.outputs["Color"], nm


def tex_path(tex_id, kind):
    for ext in ("png", "jpg"):
        p = os.path.join(TEX, f"{tex_id}_{kind}_2k.{ext}")
        if os.path.exists(p):
            return p
    raise FileNotFoundError(f"{tex_id}_{kind}_2k.(png|jpg) in {TEX}")


def tex_median(tex_id):
    im = bpy.data.images.load(tex_path(tex_id, "diff"), check_existing=True)
    a = np.array(im.pixels[:]).reshape(-1, 4)[::97, :3]
    return np.median(a, 0)


# ===================== MATERIALS =====================
def make_concrete(gain):
    """Weathered freeway concrete, built in layers from the references:
    ref01 (user photo), ref03 (Street View closer), user close-up (pitted, speckled).

      scan base (Poly Haven, graded to measured albedo)
      + multi-scale mottled grime            (dark clouds, ref01/close-up)
      + rain run-off streaks from the top    (vertical, ref03)
      + dirt line on the slope break ledge   (ref03)
      + darker, grainier lower slope + foot grime (tyre dust)
      + joint dirt within a few cm of each segment end
      + large light repair patches, smoother and slightly raised (ref01/ref03)
      + pinholes / bug holes + dark & light flecks (close-up), suppressed in patches
    Small features use the 2D UV (metres along road / up the face) so they are
    equally dense on every segment and face."""
    m, nt = new_mat("NJ_Concrete_Weathered")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    rnd = oi.outputs["Random"]
    rvec = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(math_node(nt, "MULTIPLY", rnd, 9.73), rvec.inputs["X"])
    nt.links.new(math_node(nt, "MULTIPLY", rnd, 5.31), rvec.inputs["Y"])
    uvoff = nt.nodes.new("ShaderNodeVectorMath")
    uvoff.operation = "ADD"
    nt.links.new(tc.outputs["UV"], uvoff.inputs[0])
    nt.links.new(rvec.outputs["Vector"], uvoff.inputs[1])
    uv = uvoff.outputs["Vector"]            # per-segment shifted UV (2D, metres)

    add = nt.nodes.new("ShaderNodeVectorMath")
    add.operation = "ADD"
    nt.links.new(tc.outputs["Object"], add.inputs[0])
    nt.links.new(rvec.outputs["Vector"], add.inputs[1])
    co = add.outputs["Vector"]              # per-segment shifted object coords (3D)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])
    x, z = sep.outputs["X"], sep.outputs["Z"]

    def smooth(v, a, b, inv=False):
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.interpolation_type = "SMOOTHSTEP"
        mr.inputs["From Min"].default_value = a
        mr.inputs["From Max"].default_value = b
        mr.inputs["To Min"].default_value = 1.0 if inv else 0.0
        mr.inputs["To Max"].default_value = 0.0 if inv else 1.0
        nt.links.new(v, mr.inputs["Value"])
        return mr.outputs["Result"]

    def darken(col, amount_rgb, fac):
        return mix_rgb(nt, col, mix_rgb(nt, col, (*amount_rgb, 1), 1.0, "MULTIPLY"), fac)

    # ---- base scan, graded to the calibrated albedo ----
    _, diff, rough, nmap = pbr_set(nt, CONCRETE_TEX[0], CONCRETE_TEX[1], uv)
    med = tex_median(CONCRETE_TEX[0])
    g = tuple(float(gain[i] / med[i]) for i in range(3)) + (1.0,)
    base = mix_rgb(nt, diff, g, 1.0, "MULTIPLY")
    col = base

    # ---- mottled grime clouds at two scales ----
    m1 = ramp(nt, noise(nt, mapping(nt, co, (1, 1, 1.6)).outputs["Vector"], 2.0, 6, 0.65, 0.5),
              [(0.38, (1, 1, 1)), (0.72, (0.42, 0.41, 0.38))])
    m2 = ramp(nt, noise(nt, co, 9.0, 8, 0.75, 0.3), [(0.40, (1, 1, 1)), (0.68, (0.66, 0.64, 0.60))])
    col = mix_rgb(nt, col, m1, 1.0, "MULTIPLY")
    col = mix_rgb(nt, col, m2, 1.0, "MULTIPLY")

    # ---- rain run-off streaks: start at the top, fade downward ----
    st_n = noise(nt, mapping(nt, co, (7.0, 7.0, 0.25)).outputs["Vector"], 1.0, 4, 0.55)
    st = ramp(nt, st_n, [(0.50, (0, 0, 0)), (0.64, (1, 1, 1))])
    st_fade = smooth(z, 0.25, 0.80)
    col = darken(col, (0.62, 0.60, 0.56), math_node(nt, "MULTIPLY", bw(nt, st), st_fade))

    # ---- dirt line on the slope-break ledge (z ~ break height) ----
    ledge = math_node(nt, "SUBTRACT", 1.0,
                      math_node(nt, "DIVIDE", math_node(nt, "ABSOLUTE",
                                math_node(nt, "SUBTRACT", z, P["break_h"] + 0.01)), 0.045), clamp=True)
    ledge_n = bw(nt, ramp(nt, noise(nt, co, 4.0, 4, 0.6), [(0.3, (0.4,) * 3), (0.7, (1,) * 3)]))
    col = darken(col, (0.58, 0.56, 0.52), math_node(nt, "MULTIPLY", ledge, ledge_n))

    # ---- lower slope darker & grainier, foot grime from tyre dust ----
    lower = smooth(z, P["break_h"] - 0.03, P["break_h"] + 0.03, inv=True)
    col = darken(col, (0.80, 0.78, 0.74), lower)
    foot = smooth(z, 0.03, 0.16, inv=True)
    foot_n = bw(nt, ramp(nt, noise(nt, mapping(nt, co, (3, 3, 1)).outputs["Vector"], 2.0, 4, 0.6),
                         [(0.3, (0.5,) * 3), (0.7, (1,) * 3)]))
    col = darken(col, (0.45, 0.42, 0.37), math_node(nt, "MULTIPLY", foot, foot_n))

    # ---- top surface collects dirt ----
    top = smooth(z, P["height"] - 0.012, P["height"] - 0.004)
    col = darken(col, (0.80, 0.78, 0.75), top)

    # ---- joint dirt: within ~8 cm of each segment end ----
    seg_len = SEG_LEN - JOINT_GAP
    dend = math_node(nt, "MINIMUM", x, math_node(nt, "SUBTRACT", seg_len, x))
    jdirt = smooth(dend, 0.0, 0.08, inv=True)
    col = darken(col, (0.55, 0.53, 0.50), jdirt)

    # ---- large repair patches (ref01/ref03): rectangles of newer, lighter mortar ----
    # cells of PATCH_CELL m along the road; each cell may hold one patch with its own
    # width, start offset and bottom edge; top edge runs to just under the top arris.
    xs = math_node(nt, "ADD", x, math_node(nt, "MULTIPLY", rnd, 17.0))
    cell = math_node(nt, "FLOOR", math_node(nt, "DIVIDE", xs, PATCH_CELL))
    frac = math_node(nt, "FRACT", math_node(nt, "DIVIDE", xs, PATCH_CELL))

    def cell_rand(seed):
        wn = nt.nodes.new("ShaderNodeTexWhiteNoise")
        wn.noise_dimensions = "2D"
        cv = nt.nodes.new("ShaderNodeCombineXYZ")
        nt.links.new(cell, cv.inputs["X"])
        cv.inputs["Y"].default_value = seed
        nt.links.new(cv.outputs["Vector"], wn.inputs["Vector"])
        return wn.outputs["Value"]

    has = math_node(nt, "LESS_THAN", cell_rand(1.0), PATCH_CHANCE)
    p0 = math_node(nt, "MULTIPLY", cell_rand(2.0), 0.35)                   # start within cell
    pw = math_node(nt, "MULTIPLY_ADD", cell_rand(3.0), 0.45)               # width fraction
    pw.node.inputs[2].default_value = 0.25
    jag = math_node(nt, "MULTIPLY", noise(nt, mapping(nt, co, (1, 1, 1)).outputs["Vector"], 9.0, 5, 0.7), 0.09)
    fr = math_node(nt, "ADD", frac, jag)
    inx = math_node(nt, "MULTIPLY", math_node(nt, "GREATER_THAN", fr, p0),
                    math_node(nt, "LESS_THAN", fr, math_node(nt, "ADD", p0, pw)))
    zb = math_node(nt, "MULTIPLY_ADD", cell_rand(4.0), 0.50)               # bottom edge height
    zb.node.inputs[2].default_value = 0.10
    zj = math_node(nt, "ADD", z, math_node(nt, "MULTIPLY", jag, 0.6))
    inz = math_node(nt, "MULTIPLY", math_node(nt, "GREATER_THAN", zj, zb),
                    math_node(nt, "LESS_THAN", zj, P["height"] - 0.025))
    patch = math_node(nt, "MULTIPLY", math_node(nt, "MULTIPLY", has, inx), inz)
    patch_tex = bw(nt, ramp(nt, noise(nt, co, 5.0, 5, 0.6), [(0.25, (0.78,) * 3), (0.75, (1.12,) * 3)]))
    patch_col = mix_rgb(nt, base, (PATCH_LIGHT, PATCH_LIGHT, PATCH_LIGHT * 0.98, 1), 1.0, "MULTIPLY")
    patch_col = mix_rgb(nt, patch_col, ramp(nt, patch_tex, [(0, (0, 0, 0)), (1, (1, 1, 1))]), 1.0, "MULTIPLY")
    patch_col = mix_rgb(nt, patch_col, m2, 0.5, "MULTIPLY")               # patches get dirty too, less
    col = mix_rgb(nt, col, patch_col, patch)

    # ---- pinholes / bug holes (2D on the UV: uniform on every face & segment) ----
    def pits(scale, radius):
        v = nt.nodes.new("ShaderNodeTexVoronoi")
        v.voronoi_dimensions = "2D"
        v.inputs["Scale"].default_value = scale
        v.inputs["Randomness"].default_value = 1.0
        nt.links.new(uv, v.inputs["Vector"])
        size = math_node(nt, "MULTIPLY", bw(nt, v.outputs["Color"]), radius)
        return math_node(nt, "LESS_THAN", v.outputs["Distance"], size)
    pit = math_node(nt, "MAXIMUM", pits(PIT_SCALE, PIT_RADIUS), pits(PIT_SCALE * 0.3, PIT_RADIUS * 0.6))
    pit = math_node(nt, "MULTIPLY", pit, math_node(nt, "SUBTRACT", 1.0, math_node(nt, "MULTIPLY", patch, 0.75)))
    col = darken(col, (0.22, 0.21, 0.20), pit)

    # ---- flecks (2D): dark dirt/aggregate and light sand grains ----
    fd = ramp(nt, noise(nt, uv, 420.0, 1, 0.5), [(0.62, (0, 0, 0)), (0.66, (1, 1, 1))])
    col = darken(col, (0.48, 0.46, 0.43), math_node(nt, "MULTIPLY", bw(nt, fd),
                                                     math_node(nt, "SUBTRACT", 1.0, math_node(nt, "MULTIPLY", patch, 0.6))))
    fl = ramp(nt, noise(nt, mapping(nt, uv, (1, 1, 1), (31, 7, 0)).outputs["Vector"], 480.0, 1, 0.5),
              [(0.70, (0, 0, 0)), (0.73, (1, 1, 1))])
    col = mix_rgb(nt, col, mix_rgb(nt, col, (1.45, 1.45, 1.40, 1), 1.0, "MULTIPLY"), bw(nt, fl))

    # ---- optional vehicle scrapes (off for now) ----
    smask = None
    if SCRAPES_ON:
        wave = nt.nodes.new("ShaderNodeTexWave")
        wave.wave_type = "BANDS"
        wave.bands_direction = "Z"
        wave.inputs["Scale"].default_value = SCRAPE_SCALE
        wave.inputs["Distortion"].default_value = 6.0
        wave.inputs["Detail Scale"].default_value = 0.25
        nt.links.new(mapping(nt, co, (0.35, 0.35, 1.0)).outputs["Vector"], wave.inputs["Vector"])
        line = ramp(nt, wave.outputs["Fac"], [(0.0, (0, 0, 0)), (0.975, (0, 0, 0)), (0.99, (1, 1, 1))])
        gaps = ramp(nt, noise(nt, mapping(nt, co, (0.6, 0.6, 3.0)).outputs["Vector"], 2.0, 3, 0.5),
                    [(0.60, (0, 0, 0)), (0.66, (1, 1, 1))])
        smask = math_node(nt, "MULTIPLY", math_node(nt, "MULTIPLY", bw(nt, line), bw(nt, gaps)),
                          math_node(nt, "MULTIPLY", smooth(z, 0.12, 0.22), math_node(nt, "LESS_THAN", z, 0.72)))
        col = mix_rgb(nt, col, mix_rgb(nt, col, (1.7, 1.65, 1.55, 1), 1.0, "MULTIPLY"),
                      math_node(nt, "MULTIPLY", smask, 0.8))

    nt.links.new(col, bsdf.inputs["Base Color"])

    # ---- roughness: matte scan; patches a bit smoother (troweled) ----
    r2 = nt.nodes.new("ShaderNodeMapRange")
    r2.inputs["To Min"].default_value = 0.74
    r2.inputs["To Max"].default_value = 0.98
    nt.links.new(bw(nt, rough), r2.inputs["Value"])
    rr = math_node(nt, "SUBTRACT", r2.outputs["Result"], math_node(nt, "MULTIPLY", patch, 0.10))
    nt.links.new(rr, bsdf.inputs["Roughness"])

    # ---- height for bump: grain, sunken pits, raised patch layer (gives an edge) ----
    h = math_node(nt, "MULTIPLY_ADD", pit, -1.0)
    nt.links.new(noise(nt, uv, 300.0, 2, 0.5), h.node.inputs[2])
    h = math_node(nt, "ADD", h, math_node(nt, "MULTIPLY", patch, 0.8))
    if smask is not None:
        h = math_node(nt, "SUBTRACT", h, math_node(nt, "MULTIPLY", smask, 0.4))
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.6
    bump.inputs["Distance"].default_value = 0.0015
    nt.links.new(h, bump.inputs["Height"])
    nt.links.new(nmap.outputs["Normal"], bump.inputs["Normal"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def make_asphalt():
    m, nt = new_mat("Asphalt_Freeway")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    tc = nt.nodes.new("ShaderNodeTexCoord")
    _, diff_a, rough_a, nmap = pbr_set(nt, ASPHALT_TEX[0], ASPHALT_TEX[1], tc.outputs["UV"])
    # anti-tiling: second sample, rotated/shifted, blended by a large soft noise mask
    uv2 = mapping(nt, tc.outputs["UV"], (1, 1, 1), (1.37, 0.71, 0))
    uv2.inputs["Rotation"].default_value = (0, 0, math.radians(37))
    _, diff_b, rough_b, _ = pbr_set(nt, ASPHALT_TEX[0], ASPHALT_TEX[1], uv2.outputs["Vector"])
    blend = bw(nt, ramp(nt, noise(nt, tc.outputs["Object"], 0.25, 3, 0.5), [(0.4, (0,) * 3), (0.6, (1,) * 3)]))
    diff = mix_rgb(nt, diff_a, diff_b, blend)
    bc = nt.nodes.new("ShaderNodeBrightContrast")     # ref01 aggregate reads more contrasty
    bc.inputs["Contrast"].default_value = ASPHALT_CONTRAST
    nt.links.new(diff, bc.inputs["Color"])
    diff = bc.outputs["Color"]
    rough = mix_rgb(nt, rough_a, rough_b, blend)
    tone = ramp(nt, noise(nt, tc.outputs["Object"], 0.12, 3, 0.5), [(0.3, (0.88,) * 3), (0.7, (1.08,) * 3)])
    diff = mix_rgb(nt, diff, tone, 1.0, "MULTIPLY")
    med = tex_median(ASPHALT_TEX[0])
    # grade to ref01 asphalt hue (slightly warm neutral grey)
    hue = np.array(REF_ASPHALT) / np.mean(REF_ASPHALT)
    g = tuple(float(ASPHALT_ALBEDO * hue[i] / med[i]) for i in range(3)) + (1.0,)
    col = mix_rgb(nt, diff, g, 1.0, "MULTIPLY")


    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])
    y, x = sep.outputs["Y"], sep.outputs["X"]

    def band(y0, y1):
        a = math_node(nt, "GREATER_THAN", y, y0)
        b = math_node(nt, "LESS_THAN", y, y1)
        return math_node(nt, "MULTIPLY", a, b)

    # tyre paths: two soft darker bands per lane (lane = y -0.78 .. -4.35, 3.57 m)
    def soft_band(yc, half):
        d = math_node(nt, "ABSOLUTE", math_node(nt, "SUBTRACT", y, yc))
        return math_node(nt, "SUBTRACT", 1.0, math_node(nt, "DIVIDE", d, half), clamp=True)
    tyre = math_node(nt, "MAXIMUM", soft_band(-1.65, 0.55), soft_band(-3.45, 0.55))
    tyre_n = bw(nt, ramp(nt, noise(nt, mapping(nt, tc.outputs["Object"], (0.15, 1.0, 1.0)).outputs["Vector"], 1.5, 3, 0.5),
                         [(0.3, (0.5,) * 3), (0.7, (1.0,) * 3)]))
    tmask = math_node(nt, "MULTIPLY", tyre, tyre_n)
    col = mix_rgb(nt, col, mix_rgb(nt, col, (0.70, 0.70, 0.70, 1), 1.0, "MULTIPLY"), tmask)

    worn = bw(nt, ramp(nt, noise(nt, tc.outputs["Object"], 30.0, 3, 0.6),
                       [(0.3, (0.6,) * 3), (0.6, (1.0,) * 3)]))
    # yellow edge line next to the median, white dashed lane line (4 m dash / 6 m gap)
    ym = math_node(nt, "MULTIPLY", band(-0.85, -0.70), worn)
    col = mix_rgb(nt, col, (0.50, 0.33, 0.07, 1), ym)
    dash = math_node(nt, "LESS_THAN", math_node(nt, "MODULO", x, 10.0), 4.0)
    wm = math_node(nt, "MULTIPLY", math_node(nt, "MULTIPLY", band(-4.43, -4.28), dash), worn)
    col = mix_rgb(nt, col, (0.55, 0.55, 0.53, 1), wm)

    nt.links.new(col, bsdf.inputs["Base Color"])
    nt.links.new(bw(nt, rough), bsdf.inputs["Roughness"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    return m


# ===================== SCENE =====================
def setup_world_overcast():
    w = bpy.data.worlds.new("Overcast")
    bpy.context.scene.world = w
    try:
        w.use_nodes = True
    except Exception:
        pass
    nt = w.node_tree
    bg = nt.nodes.get("Background") or nt.nodes.new("ShaderNodeBackground")
    # CIE-overcast-like sky: zenith ~3x brighter than the horizon, so vertical faces
    # come out darker than upward-tilted ones (ref01: upper face 0.69x the lower slope)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sepz = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sepz.inputs["Vector"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = -0.2
    mr.inputs["From Max"].default_value = 1.0
    mr.inputs["To Min"].default_value = 0.35
    mr.inputs["To Max"].default_value = 1.15
    nt.links.new(sepz.outputs["Z"], mr.inputs["Value"])
    bg.inputs["Color"].default_value = (0.78, 0.80, 0.82, 1)
    nt.links.new(mr.outputs["Result"], bg.inputs["Strength"])
    out = nt.nodes.get("World Output") or nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    sun_d = bpy.data.lights.new("SoftSun", "SUN")
    sun_d.energy = 0.0   # overcast: no direct sun (kept as a switch)
    sun_d.angle = math.radians(25)
    sun = bpy.data.objects.new("SoftSun", sun_d)
    sun.rotation_euler = (math.radians(35), 0, math.radians(200))
    bpy.context.collection.objects.link(sun)


def add_camera(name, loc, rot_deg, lens):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    cd.sensor_width = 36
    ob = bpy.data.objects.new(name, cd)
    ob.location = loc
    ob.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    bpy.context.collection.objects.link(ob)
    return ob


def render(cam, path, res=RES, samples=RENDER_SAMPLES):
    sc = bpy.context.scene
    sc.camera = cam
    sc.cycles.samples = samples
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print("rendered", path)
    return path


def read_png(path):
    im = bpy.data.images.load(path, check_existing=False)
    w, h = im.size
    a = np.array(im.pixels[:]).reshape(h, w, 4)[::-1, :, :3]   # top-left origin, linear
    bpy.data.images.remove(im)
    return a


def measure(path, cam):
    """Median colour of the near barrier faces and the asphalt in a rendered view."""
    bpy.context.view_layer.update()
    a = read_png(path)
    h, w, _ = a.shape
    sc = bpy.context.scene
    b, bi, t, bh = P["base_half"], P["break_inset"], P["top_half"], P["break_h"]

    def face_y(z):  # near (negative-y) face position at height z
        if z <= bh:
            return -(b - bi * (z - P["curb_h"]) / (bh - P["curb_h"]))
        return -((b - bi) - ((b - bi) - t) * (z - bh) / (P["height"] - bh))

    def sample(points):
        vals = []
        for p in points:
            c = world_to_camera_view(sc, cam, Vector(p))
            if not (0 < c.x < 1 and 0 < c.y < 1 and c.z > 0):
                continue
            px, py = int(c.x * w), int((1 - c.y) * h)
            vals.append(a[max(py - 2, 0):py + 3, max(px - 2, 0):px + 3].reshape(-1, 3))
        if not vals:
            raise RuntimeError(f"no sample points in view of {cam.name}, first {points[0]}")
        return np.median(np.concatenate(vals), 0)

    xs = np.linspace(-7, 7, 60)
    upper = sample([(x, face_y(z) - 0.002, z) for x in xs for z in (0.45, 0.55, 0.65)])
    lower = sample([(x, face_y(z) - 0.002, z) for x in xs for z in (0.20, 0.25)])
    asph = sample([(x, y, 0.0) for x in xs for y in (-1.2, -1.5, -1.9)])  # foreground asphalt between yellow line and frame edge
    return upper, lower, asph


def swap_concrete(gain):
    me = bpy.data.meshes["NJ_Segment"]
    old = me.materials[0]
    me.materials[0] = make_concrete(gain)
    bpy.data.materials.remove(old)


def calibrate(cam, calib, iters=6):
    """Adjust film exposure (match asphalt brightness) and concrete albedo
    (match face/asphalt ratios) until the render agrees with ref01."""
    sc = bpy.context.scene
    ref_up, ref_lo = np.array(REF_RATIO_UPPER), np.array(REF_RATIO_LOWER)
    ref_as = np.array(REF_ASPHALT)
    for it in range(iters):
        swap_concrete(calib["concrete_gain"])
        sc.view_settings.exposure = calib["exposure"]
        p = render(cam, os.path.join(RENDERS, "_calib.png"), (720, 244), 24)
        up, lo, asph = measure(p, cam)
        r_up, r_lo = up / asph, lo / asph
        err = np.abs(np.concatenate([r_up / ref_up, r_lo / ref_lo])).max()
        print(f"[calib {it}] asphalt {asph.round(3)} (ref {ref_as}) upper/asph {r_up.round(3)} "
              f"(ref {ref_up}) lower/asph {r_lo.round(3)} (ref {ref_lo})")
        # match the dominant upper face; the lower slope depends on lighting we can't
        # reproduce exactly (ref01 is shot under the overhead viaduct)
        corr = ref_up / r_up
        gain = np.array(calib["concrete_gain"]) * corr
        gain = gain.mean() + DESAT * (gain - gain.mean())       # photo WB is warm; keep 60% of hue
        calib["concrete_gain"] = [float(v) for v in np.clip(gain, 0.08, 0.40)]
        calib["exposure"] = float(calib["exposure"] + 0.8 * 1.0 * math.log2(ref_as.mean() / asph.mean()))
        calib["last_measure"] = {"upper_ratio": r_up.round(3).tolist(), "lower_ratio": r_lo.round(3).tolist(),
                                 "asphalt": asph.round(3).tolist()}
        if np.all(np.abs(corr - 1) < 0.03) and abs(ref_as.mean() / asph.mean() - 1) < 0.05:
            break
    save_calib(calib)
    return calib


def compare_sheet(render_path, out_path):
    """Reference photo on top, render below, same width — for side-by-side review."""
    ref = read_png(REF01)
    ren = read_png(render_path)
    w = ren.shape[1]
    ys = (np.arange(int(ref.shape[0] * w / ref.shape[1])) * ref.shape[1] / w).astype(int)
    xs = (np.arange(w) * ref.shape[1] / w).astype(int)
    ref_r = ref[ys][:, xs]
    sheet = np.concatenate([ref_r, np.ones((6, w, 3)), ren], 0)[::-1]
    h = sheet.shape[0]
    im = bpy.data.images.new("compare", w, h)
    im.pixels = np.concatenate([sheet, np.ones((h, w, 1))], 2).ravel()
    im.filepath_raw = out_path
    im.file_format = "PNG"
    im.save()
    print("saved", out_path)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"
    sc.render.engine = "CYCLES"
    sc.cycles.use_denoising = True
    sc.view_settings.view_transform = "AgX"
    sc.render.image_settings.color_management = "FOLLOW_SCENE"

    calib = load_calib()
    concrete = make_concrete(calib["concrete_gain"])
    asphalt = make_asphalt()

    me = build_segment_mesh()
    me.materials.append(concrete)
    x0 = -SEG_LEN * N_SEGMENTS / 2
    for i in range(N_SEGMENTS):
        ob = segment_object(me, f"NJ_Segment.{i:03d}", x0 + i * SEG_LEN + JOINT_GAP / 2)
        # real segments never line up perfectly: few-mm offset and tiny yaw (ref01 joints)
        ob.location.y = random.uniform(-SEG_MISALIGN, SEG_MISALIGN)
        ob.location.z = 0.001
        ob.rotation_euler.z = math.radians(random.uniform(-0.12, 0.12))

    # road deck (real-size mesh, UV = metres)
    bm = bmesh.new()
    vs = [bm.verts.new(v) for v in ((-40, -30, 0), (40, -30, 0), (40, 30, 0), (-40, 30, 0))]
    f = bm.faces.new(vs)
    uvl = bm.loops.layers.uv.new("UVMap")
    for loop in f.loops:
        loop[uvl].uv = (loop.vert.co.x, loop.vert.co.y)
    rme = bpy.data.meshes.new("Road_Test")
    bm.to_mesh(rme)
    bm.free()
    road = bpy.data.objects.new("Road_Test", rme)
    bpy.context.collection.objects.link(road)
    road.data.materials.append(asphalt)

    setup_world_overcast()
    if VIADUCT_OVERHEAD:
        # ref01 is shot under the Xizhi-Wugu viaduct: a wide deck ~9 m up blocks the zenith
        bm = bmesh.new()
        vs = [bm.verts.new(v) for v in ((-40, -12, 9), (40, -12, 9), (40, 3, 9), (-40, 3, 9))]
        bm.faces.new(vs)
        vme = bpy.data.meshes.new("Viaduct_Deck")
        bm.to_mesh(vme)
        bm.free()
        deck = bpy.data.objects.new("Viaduct_Deck", vme)
        bpy.context.collection.objects.link(deck)
        dm = bpy.data.materials.new("Viaduct_Concrete")
        dm.use_nodes = True
        dm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.25, 0.24, 0.22, 1)
        deck.data.materials.append(dm)
        deck.visible_camera = False          # affects light only; keeps the sky in the render

    cam1 = add_camera("Cam_Ref01", (0.0, -6.5, 2.5), (74, 0, 0), 14)
    cam2 = add_camera("Cam_Joint", (x0 + 4 * SEG_LEN + 1.3, -1.7, 1.0), (80, 0, 38), 35)
    cam3 = add_camera("Cam_Profile", (x0 - 3, 0, 0.42), (90, 0, -90), 50)
    cam3.data.type = "ORTHO"
    cam3.data.ortho_scale = 1.1

    if "calibrate" in ARGS or not os.path.exists(CALIB):
        calib = calibrate(cam1, calib)
        swap_concrete(calib["concrete_gain"])
    sc.view_settings.exposure = calib["exposure"]
    print("concrete albedo (linear median):", [round(v, 3) for v in calib["concrete_gain"]],
          "exposure:", round(calib["exposure"], 2))

    blend = os.path.join(HERE, "nj_barrier.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print("saved", blend)

    p1 = render(cam1, os.path.join(RENDERS, f"{VERSION}_ref01_view.png"))
    up, lo, asph = measure(p1, cam1)
    print("final ratios upper", (up / asph).round(3), "ref", REF_RATIO_UPPER,
          "lower", (lo / asph).round(3), "ref", REF_RATIO_LOWER)
    compare_sheet(p1, os.path.join(RENDERS, f"{VERSION}_compare.png"))
    render(cam2, os.path.join(RENDERS, f"{VERSION}_joint_closeup.png"), (1200, 800))
    render(cam3, os.path.join(RENDERS, f"{VERSION}_profile.png"), (800, 800))

    # glb of one segment, modifiers applied (geometry + UVs; materials need baking first)
    first = bpy.data.objects["NJ_Segment.000"]
    for ob in bpy.context.view_layer.objects:
        ob.select_set(ob == first)
    bpy.context.view_layer.objects.active = first
    keep = first.location.copy()
    first.location = (0, 0, 0)
    bpy.ops.export_scene.gltf(filepath=os.path.join(HERE, "nj_segment.glb"),
                              use_selection=True, export_apply=True)
    first.location = keep
    print("exported glb")


main()
