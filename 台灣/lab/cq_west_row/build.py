"""重慶北路三段西側（334 巷口南邊一排）— 灰色素模（SOP 第 3 步，只有形狀）。

參考圖：refs/（街景 panoid X0lb5QS7hoDtmnSHEgfyAw，2025/6）
四棟（由南往北）：
  S  Shih Hsin 補習班：3 樓，1 樓內縮入口＋黃色橫招牌、直立招牌、兩台冷氣
  G  灰色透天：2 樓，摺疊鐵門、橫條金屬板、陽台白色欄杆、大窗、女兒牆、兩側磁磚壁柱
  L  龍駿汽車：2 樓，整面車庫開口、綠色橫招牌、兩支立柱招牌、2 樓大窗＋鐵欄杆、外伸平屋簷
  P  大展當鋪：7 樓，粉紅磁磚、每層橫向窗帶、鐵窗、遮雨棚、陽台、側面小窗、頂樓鐵架
尺寸：OSM 949711639（三間共 12.8 m 面寬、深 18.7 m）、949711637（9.2 m × 24 m，退縮 1.3 m）；
樓高用台灣透天常見值（1 樓 3.6–4.2 m、樓上 3.1–3.4 m），細部照片目測比例。

座標（本地）：x = 沿街由南往北，y = 往建築裡面（街在 y < 0），z = 上；原點 = 三間輪廓的南端前緣。
世界座標：world_x = −25.2 − y，world_y = −5.6 + x（重慶世界原點 = spot01）。
執行：powershell -File tools\\blender_run.ps1 lab\\cq_west_row\\build.py [asset]
輸出：cq_west_row_<VER>.blend、renders/<VER>_*.png；加 asset → 搬到 game/assets/buildings/cq_west_row/
"""
import math
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
RENDERS = os.path.join(HERE, "renders")
os.makedirs(RENDERS, exist_ok=True)
VER = "m2"             # s1 = 灰色素模；m1 = 材質第 1 層（掃描底色＋照片校色）；m2 = 第 1–4 層全上
TEX = os.path.join(HERE, "textures")
SIGNS = os.path.join(HERE, "signs")    # make_signs.ps1 畫的招牌貼圖
LAYERS = 4 if VER >= "m2" else 1
# 第 2 層髒污強度（0 = 乾淨）：雨痕＋角落積灰＋地面潑濺
DIRT = {"pink_tile": 0.8, "yellow_tile": 0.6, "siding": 0.4, "white_tile": 0.8, "plaster_S": 0.7,
        "plaster": 1.0, "inner": 0.6, "ac": 0.6, "eave": 0.4, "sign": 0.35, "iron": 0.3}

# ===================== 材質（Poly Haven CC0，2k；尺寸 = 一張貼圖的實際公尺） =====================
# 目標顏色：從 refs/ 街景量的 sRGB 中位數（lab 量法見 SOP 第 5 步），底色乘到這個顏色
MATS = {
    "pink_tile":   ("brick_wall_001", 2.4, (163, 132, 128), 0.75),   # 大展：粉紅二丁掛（06 特寫量）
    "yellow_tile": ("brick_wall_003", 3.2, (157, 143, 116), 0.75),   # 龍駿 2 樓：米黃磁磚（05 特寫量）
    "siding":      ("painted_metal_shutter", 2.0, (183, 179, 175), 0.5),   # 灰屋橫條金屬板
    "white_tile":  ("long_white_tiles", 1.27, (166, 164, 159), 0.35),      # 灰屋壁柱小白磚
    "plaster_S":   ("painted_plaster_wall", 2.0, (175, 172, 165), 0.85),   # Shih Hsin 外牆（照片被樹擋，暫估）
    "plaster":     ("painted_plaster_wall", 2.0, (150, 148, 142), 0.85),   # 樓板邊、女兒牆、陽台板
    "inner":       ("grey_plaster", 1.0, (110, 108, 104), 0.9),            # 車庫、內縮牆、側牆
}
# 單色磁磚：掃描磚牆的顏色很花（紅、藍、黑磚混著），台灣二丁掛是同一色，
# 所以只取貼圖的明暗（灰階、對比壓到這個比例）再乘目標色
MONO = {"pink_tile": 0.35, "yellow_tile": 0.45}
# 第 5 步並排量測後的補償（屋簷、陽台遮住天空光，算圖比照片暗：龍駿磁磚 0.67、灰屋金屬板 0.73）
COMP = {"yellow_tile": 1.35, "siding": 1.3}
FLAT = {   # 沒用貼圖的：(sRGB, 粗糙度, 金屬)
    "glass":       ((115, 118, 123), 0.05, 0.0),
    "glass_curtain": ((150, 138, 160), 0.08, 0.0),   # 龍駿 2 樓：玻璃後面淡紫窗簾（05 特寫）
    "glass_dark":  ((62, 64, 68), 0.05, 0.0),        # 灰屋、Shih Hsin：窗內暗
    "glass_P":     ((112, 132, 128), 0.06, 0.0),     # 大展：偏綠的玻璃（06 特寫）
    "drip":        ((40, 34, 28), 0.8, 0.0),         # 冷氣滴水、鐵窗鏽水痕（半透明貼花）
    "frame_dark":  ((40, 38, 36), 0.4, 0.6),
    "frame_light": ((185, 185, 182), 0.35, 0.8),
    "iron":        ((45, 44, 44), 0.55, 0.7),
    "white_metal": ((215, 215, 212), 0.4, 0.3),
    "eave":        ((38, 34, 39), 0.6, 0.3),
    "green_sign":  ((128, 180, 157), 0.35, 0.0),
    "yellow_sign": ((193, 185, 139), 0.35, 0.0),
    "white_sign":  ((220, 222, 225), 0.35, 0.0),
    "p_sign":      ((185, 190, 200), 0.35, 0.0),
    "awning":      ((95, 140, 120), 0.6, 0.0),
    "ac":          ((200, 198, 190), 0.5, 0.1),
    "door":        ((70, 60, 50), 0.6, 0.0),
    "ground":      ((140, 130, 125), 0.85, 0.0),
}

# ===================== 參數 =====================
W3 = 12.8 / 3          # 每間透天面寬
DEPTH = 18.7
PILASTER = 0.35        # 灰屋兩側壁柱寬
# S：Shih Hsin
S_FLOORS = (3.6, 3.2, 3.0)
S_PARAPET = 0.8
# G：灰色透天
G_GROUND = 4.4         # 1 樓（含上方橫條金屬板）
G_GATE_H = 2.7
G_SECOND = 3.3
G_PARAPET = 0.75
# L：龍駿
L_GROUND = 3.0
L_SIGN_H = 1.3
L_SECOND = 3.1
L_EAVE_OUT = 0.7
# P：大展當鋪
P_X0, P_X1 = 19.2, 28.4
P_SETBACK = 1.3
P_DEPTH = 24.0
P_GROUND = 3.8
P_FLOOR = 3.1
P_FLOORS = 7
P_PARAPET = 0.8

OBJS = []


def box(name, x0, x1, y0, y1, z0, z1):
    bpy.ops.mesh.primitive_cube_add(size=1, location=((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))
    ob = bpy.context.active_object
    ob.name = name
    ob.scale = (abs(x1 - x0), abs(y1 - y0), abs(z1 - z0))
    OBJS.append(ob)
    return ob


def ribs(name, x0, x1, y, z0, z1, pitch=0.15, out=0.02):
    """橫條金屬板：每 pitch 一條凸肋。"""
    box(name + "_Panel", x0, x1, y, y + 0.05, z0, z1)
    z = z0 + pitch / 2
    k = 0
    while z < z1 - 0.02:
        box(f"{name}_Rib{k}", x0, x1, y - out, y, z - 0.02, z + 0.02)
        z += pitch
        k += 1


def window(name, x0, x1, z0, z1, y, cols, transom=None, frame=0.06, recess=0.15):
    """窗：窗洞四邊框＋內縮玻璃＋直分割＋（可選）上方橫楣。"""
    box(name + "_Glass", x0, x1, y + recess, y + recess + 0.02, z0, z1)
    yf0, yf1 = y + recess - 0.04, y + recess + 0.02
    for (a, b, c, d, tag) in ((x0, x1, z0, z0 + frame, "B"), (x0, x1, z1 - frame, z1, "T"),
                              (x0, x0 + frame, z0, z1, "L"), (x1 - frame, x1, z0, z1, "R")):
        box(f"{name}_Frame{tag}", a, b, yf0, yf1, c, d)
    ym0, ym1 = yf0 + 0.006, yf1 - 0.006          # 分割條比外框薄一點，交接處不重疊（重疊會出黑點）
    for k in range(1, cols):
        xm = x0 + (x1 - x0) * k / cols
        box(f"{name}_Mull{k}", xm - frame / 2, xm + frame / 2, ym0, ym1, z0 + frame, (transom or z1) - frame / 2)
    if transom:
        box(name + "_Transom", x0 + frame, x1 - frame, ym0 + 0.003, ym1 - 0.003, transom - frame / 2, transom + frame / 2)
        for k in range(1, cols):
            xm = x0 + (x1 - x0) * k / cols
            box(f"{name}_TMull{k}", xm - frame / 2, xm + frame / 2, ym0, ym1, transom + frame / 2, z1 - frame)
    # 窗洞側壁（內縮看得到的牆厚）
    box(name + "_RevealB", x0, x1, y, y + recess, z0 - 0.02, z0)


def wall_with_opening(name, x0, x1, z0, z1, ox0, ox1, oz0, oz1, y0=0.0, y1=0.25):
    """一面牆中間挖一個方洞（用四塊拼，不用布林）。"""
    if oz0 > z0:
        box(name + "_Below", x0, x1, y0, y1, z0, oz0)
    if z1 > oz1:
        box(name + "_Above", x0, x1, y0, y1, oz1, z1)
    if ox0 > x0:
        box(name + "_Left", x0, ox0, y0, y1, oz0, oz1)
    if x1 > ox1:
        box(name + "_Right", ox1, x1, y0, y1, oz0, oz1)


def railing(name, x0, x1, y, z0, h, n_rails=5, post_step=0.9, d=0.04):
    """欄杆：立柱＋橫桿（灰屋白色欄杆是橫向管）。"""
    n_post = max(2, int(round((x1 - x0) / post_step)) + 1)
    for k in range(n_post):
        x = x0 + (x1 - x0) * k / (n_post - 1)
        box(f"{name}_Post{k}", x - d, x + d, y - d, y + d, z0, z0 + h)
    for k in range(n_rails):
        z = z0 + 0.12 + (h - 0.12) * k / (n_rails - 1)
        box(f"{name}_Rail{k}", x0, x1, y - d / 2, y + d / 2, z - d / 2, z + d / 2)


def ac_unit(name, x0, z0, y=0.0, w=0.8, h=0.6, dpt=0.3):
    box(name, x0, x0 + w, y - dpt, y, z0, z0 + h)
    box(name + "_Bracket", x0 + 0.05, x0 + w - 0.05, y - dpt - 0.02, y, z0 - 0.05, z0)


# ===================== S：Shih Hsin =====================
def build_s():
    x0, x1 = 0.0, W3
    zf = [0.0]
    for h in S_FLOORS:
        zf.append(zf[-1] + h)
    top = zf[-1]
    box("S_Body", x0, x1, 1.2, DEPTH, 0, zf[1])                    # 1 樓內縮入口
    box("S_BodyUp", x0, x1, 0.25, DEPTH, zf[1], top)
    box("S_PierL", x0, x0 + 0.3, 0, 1.2, 0, zf[1])
    box("S_PierR", x1 - 0.3, x1, 0, 1.2, 0, zf[1])
    box("S_Door", 1.6, 2.6, 1.15, 1.2, 0, 2.2)
    box("S_DoorFrame", 1.5, 2.7, 1.12, 1.18, 2.2, 2.3)
    box("S_SignBoard", x0 + 0.05, x1 - 0.05, -0.25, 0, 2.85, 3.85)  # 黃色橫招牌
    box("S_VertSign", x1 - 0.95, x1 - 0.1, -0.35, -0.2, 3.9, 8.6)   # 直立招牌（補習班）
    box("S_VertSignArm", x1 - 0.6, x1 - 0.45, -0.2, 0.25, 6.0, 6.1)
    ac_unit("S_AC1", 0.35, 1.5, y=1.2)
    ac_unit("S_AC2", 0.35, 2.2, y=1.2)
    box("S_Slab1", x0, x1, -0.15, 0.25, zf[1] - 0.15, zf[1])        # 1、2 樓之間樓板外緣
    for i, (z0, z1) in enumerate(((zf[1], zf[2]), (zf[2], zf[3]))):
        wall_with_opening(f"S_F{i + 2}", x0, x1, z0, z1, 0.45, x1 - 0.45, z0 + 0.9, z1 - 0.5)
        window(f"S_W{i + 2}", 0.45, x1 - 0.45, z0 + 0.9, z1 - 0.5, 0.0, 4, transom=z1 - 1.0)
    box("S_Parapet", x0, x1, 0, 0.25, top, top + S_PARAPET)
    box("S_Coping", x0 - 0.02, x1 + 0.02, -0.05, 0.3, top + S_PARAPET, top + S_PARAPET + 0.06)


# ===================== G：灰色透天 =====================
def build_g():
    x0, x1 = W3, 2 * W3
    top = G_GROUND + G_SECOND
    for nm, a, b in (("L", x0, x0 + PILASTER), ("R", x1 - PILASTER, x1)):
        box(f"G_Pilaster{nm}", a, b, -0.05, 0.3, 0, top + G_PARAPET)   # 兩側磁磚壁柱
    ix0, ix1 = x0 + PILASTER, x1 - PILASTER
    box("G_Body", x0, x1, 0.6, DEPTH, 0, top)
    # 1 樓摺疊鐵門（內縮 0.6）：立桿＋上下橫軌
    gx0, gx1 = ix0 + 0.35, ix1 - 0.1
    box("G_GateTrack", gx0, gx1, 0.5, 0.6, G_GATE_H - 0.12, G_GATE_H)
    box("G_GateBottom", gx0, gx1, 0.5, 0.6, 0, 0.06)
    n = int((gx1 - gx0) / 0.11)
    for k in range(n + 1):
        x = gx0 + (gx1 - gx0) * k / n
        box(f"G_GateBar{k}", x - 0.012, x + 0.012, 0.52, 0.58, 0.06, G_GATE_H - 0.12)
    box("G_GatePierL", ix0, gx0, 0.25, 0.6, 0, G_GATE_H)              # 鐵門左邊牆（壁畫那塊）
    ac_unit("G_AC", ix0 + 0.05, G_GATE_H - 0.55, y=0.25, w=0.85, h=0.6)
    ribs("G_SidingLow", ix0, ix1, 0.25, G_GATE_H, G_GROUND)           # 橫條金屬板
    # 陽台
    box("G_BalconySlab", ix0, ix1, -0.45, 0.3, G_GROUND, G_GROUND + 0.15)
    railing("G_Railing", ix0 + 0.05, ix1 - 0.05, -0.4, G_GROUND + 0.15, 1.05, n_rails=6)
    wz0, wz1 = G_GROUND + 0.25, G_GROUND + 2.35
    # 窗上方是金屬板（不再疊一面牆，疊了會閃黑）
    wall_with_opening("G_F2", ix0, ix1, G_GROUND + 0.15, wz1, ix0 + 0.25, ix1 - 0.25, wz0, wz1, y0=0.25, y1=0.5)
    window("G_W2", ix0 + 0.25, ix1 - 0.25, wz0, wz1, 0.25, 3, transom=wz1 - 0.55)
    ribs("G_SidingUp", ix0, ix1, 0.25, wz1, top - 0.15)
    box("G_Cornice", x0, x1, -0.15, 0.3, top - 0.15, top)
    box("G_Parapet", ix0, ix1, 0.1, 0.3, top, top + G_PARAPET)
    box("G_Coping", x0, x1, 0.05, 0.35, top + G_PARAPET, top + G_PARAPET + 0.06)


# ===================== L：龍駿汽車 =====================
def build_l():
    x0, x1 = 2 * W3, 3 * W3
    z2 = L_GROUND + L_SIGN_H
    top = z2 + L_SECOND
    box("L_Body", x0, x1, 6.0, DEPTH, 0, z2)                          # 車庫很深
    box("L_GarageCeil", x0, x1, 0, 6.0, L_GROUND - 0.1, z2)
    box("L_PierL", x0, x0 + 0.17, 0, 6.0, 0, L_GROUND)
    box("L_PierR", x1 - 0.17, x1, 0, 6.0, 0, L_GROUND)
    box("L_Sign", x0 + 0.02, x1, -0.3, 0, L_GROUND, z2)               # 綠色橫招牌
    box("L_PostSignL", x0 + 0.05, x0 + 0.65, -0.5, -0.1, 0, L_GROUND)  # 立柱招牌「四輪定位」
    box("L_PostSignR", x1 - 0.6, x1 - 0.05, -0.5, -0.1, 0, L_GROUND)   # 「輪胎鋁圈」
    box("L_BodyUp", x0, x1, 0.2, DEPTH, z2, top)
    wz0, wz1 = z2 + 0.45, z2 + 2.55
    wall_with_opening("L_F2", x0, x1, z2, top, x0 + 0.45, x1 - 0.45, wz0, wz1, y0=0.0, y1=0.2)
    window("L_W2", x0 + 0.45, x1 - 0.45, wz0, wz1, 0.0, 4, transom=wz1 - 0.6)
    box("L_Ledge", x0 + 0.35, x1 - 0.35, -0.25, 0.0, wz0 - 0.1, wz0)
    railing("L_Railing", x0 + 0.4, x1 - 0.4, -0.22, wz0, 0.9, n_rails=3, post_step=0.12, d=0.015)
    # 外伸平屋簷（前緣有封簷板）
    box("L_EaveSlab", x0 - 0.1, x1 + 0.1, -L_EAVE_OUT, 0.3, top, top + 0.15)
    box("L_EaveFascia", x0 - 0.1, x1 + 0.1, -L_EAVE_OUT - 0.05, -L_EAVE_OUT + 0.03, top - 0.15, top + 0.2)
    box("L_RoofParapet", x0, x1, 0.3, 0.5, top + 0.15, top + 0.6)
    # 灰屋跟龍駿之間的直立招牌（垂直街面伸出）
    box("L_VertSign", x0 - 0.07, x0 + 0.07, -1.4, -0.15, 3.6, 8.1)
    box("L_VertSignArmT", x0 - 0.03, x0 + 0.03, -0.3, 0.0, 7.7, 7.8)
    box("L_VertSignArmB", x0 - 0.03, x0 + 0.03, -0.3, 0.0, 4.0, 4.1)


# ===================== P：大展當鋪 =====================
def build_p():
    x0, x1, y0 = P_X0, P_X1, P_SETBACK
    zf = [0.0, P_GROUND] + [P_GROUND + P_FLOOR * k for k in range(1, P_FLOORS)]
    top = zf[-1]
    box("P_Body", x0, x1, y0 + 0.6, y0 + P_DEPTH, 0, P_GROUND)
    box("P_BodyUp", x0, x1, y0 + 0.25, y0 + P_DEPTH, P_GROUND, top)
    box("P_ShopGlass", x0 + 0.4, x1 - 0.3, y0 + 0.55, y0 + 0.6, 0, 2.9)
    box("P_PierS", x0, x0 + 0.4, y0, y0 + 0.6, 0, P_GROUND)
    box("P_Sign", x0 - 0.05, x1, y0 - 0.35, y0, 2.95, 3.75)            # 大展當鋪招牌
    box("P_SignSide", x0 - 0.35, x0, y0 - 0.35, y0 + 4.0, 2.95, 3.75)   # 招牌轉角包到巷子側
    for i in range(1, P_FLOORS):
        z0, z1 = zf[i], zf[i + 1]
        oz0, oz1 = z0 + 0.95, z1 - 0.45
        wall_with_opening(f"P_F{i + 1}", x0, x1, z0, z1, x0 + 0.5, x1 - 0.3, oz0, oz1, y0=y0, y1=y0 + 0.25)
        window(f"P_W{i + 1}", x0 + 0.5, x1 - 0.3, oz0, oz1, y0, 6, frame=0.08)
        box(f"P_Band{i + 1}", x0, x1, y0 - 0.06, y0, z0 - 0.08, z0 + 0.08)   # 每層樓板線
        # 側面（巷子側，x = x0）小窗：每層 3 個，凸出窗框
        for k, yy in enumerate((5.0, 11.0, 17.0)):
            box(f"P_SideWin{i + 1}_{k}", x0 - 0.08, x0, y0 + yy, y0 + yy + 1.2, oz0, oz0 + 1.3)
    # 鐵窗（凸出鐵架）：3、6 樓左半
    for fl in (3, 6):
        z0 = zf[fl - 1] + 0.85
        cx0, cx1, cz1 = x0 + 0.4, x0 + 4.6, zf[fl] - 0.35
        box(f"P_Cage{fl}_Top", cx0, cx1, y0 - 0.55, y0, cz1 - 0.05, cz1)
        box(f"P_Cage{fl}_Bot", cx0, cx1, y0 - 0.55, y0, z0, z0 + 0.05)
        for k in range(9):
            x = cx0 + (cx1 - cx0) * k / 8
            box(f"P_Cage{fl}_Bar{k}", x - 0.015, x + 0.015, y0 - 0.55, y0 - 0.52, z0, cz1)
    # 綠色遮雨棚（4 樓窗上方，斜）
    aw = box("P_Awning4", x0 + 0.4, x1 - 0.2, y0 - 0.7, y0, zf[4] - 0.5, zf[4] - 0.42)
    aw.rotation_euler = (math.radians(-14), 0, 0)
    # 5 樓右側陽台
    z5 = zf[4]
    box("P_Balcony5", x1 - 2.4, x1 - 0.2, y0 - 0.6, y0, z5, z5 + 0.12)
    railing("P_Railing5", x1 - 2.35, x1 - 0.25, y0 - 0.55, z5 + 0.12, 1.0, n_rails=4, post_step=0.5, d=0.02)
    for k, (xx, fl) in enumerate(((x1 - 2.0, 3), (x1 - 1.0, 3), (x1 - 1.6, 6), (x0 + 5.5, 7))):
        ac_unit(f"P_AC{k}", xx, zf[fl - 1] + 0.3, y=y0, w=0.75, h=0.55)
    box("P_Parapet", x0, x1, y0, y0 + 0.25, top, top + P_PARAPET)
    # 頂樓鐵架（加蓋）：柱＋上框
    rx0, rx1, ry0, ry1, rz1 = x0 + 0.5, x1 - 0.5, y0 + 0.6, y0 + 6.0, top + 2.6
    for k, (xx, yy) in enumerate(((rx0, ry0), (rx1, ry0), (rx0, ry1), (rx1, ry1), ((rx0 + rx1) / 2, ry0))):
        box(f"P_RoofPost{k}", xx - 0.04, xx + 0.04, yy - 0.04, yy + 0.04, top, rz1)
    box("P_RoofBeamF", rx0, rx1, ry0 - 0.04, ry0 + 0.04, rz1 - 0.08, rz1)
    box("P_RoofBeamB", rx0, rx1, ry1 - 0.04, ry1 + 0.04, rz1 - 0.08, rz1)
    for k in range(7):
        yy = ry0 + (ry1 - ry0) * k / 6
        box(f"P_RoofPurlin{k}", rx0, rx1, yy - 0.03, yy + 0.03, rz1, rz1 + 0.06)
    # 後段逃生鐵梯籠（側面靠後）
    box("P_FireCage", x0 - 0.9, x0, y0 + 20.0, y0 + 22.5, P_GROUND, top + 1.0)


# ===================== 材質第 1 層 =====================
def srgb2lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def tex_mat(key):
    """掃描貼圖材質：世界座標 box 投影（每面照實際尺寸貼，不拉伸），底色中位數校到照片顏色。"""
    name, size, target, rough_mul = MATS[key]
    target = tuple(min(255, t * COMP.get(key, 1.0)) for t in target)
    m = bpy.data.materials.new("M_" + key)
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes.new, nt.links.new
    bsdf = nt.nodes["Principled BSDF"]
    geo = N("ShaderNodeTexCoord")
    sc = N("ShaderNodeVectorMath")
    sc.operation = "SCALE"
    sc.inputs["Scale"].default_value = 1.0 / size
    L(geo.outputs["Object"], sc.inputs[0])

    def img(kind, noncolor):
        n = N("ShaderNodeTexImage")
        n.image = bpy.data.images.load(os.path.join(TEX, f"{name}_{kind}_2k.jpg"), check_existing=True)
        if noncolor:
            n.image.colorspace_settings.name = "Non-Color"
        n.projection = "BOX"
        n.projection_blend = 0.15
        L(sc.outputs[0], n.inputs["Vector"])
        return n

    d = img("diff", False)
    px = d.image.pixels[:]
    import numpy as np
    arr = np.array(px).reshape(-1, 4)[::53, :3]
    med = np.median(arr, 0)
    med_lin = [srgb2lin(v * 255) for v in med]
    gain = N("ShaderNodeMix")
    gain.data_type = "RGBA"
    gain.blend_type = "MULTIPLY"
    gain.inputs[0].default_value = 1.0
    if key in MONO:
        # 灰階明暗 / 中位亮度 → 1 附近，對比壓成 MONO 倍：v' = 1 + (v − 1) × c，再乘目標色
        bw = N("ShaderNodeRGBToBW")
        L(d.outputs["Color"], bw.inputs["Color"])
        y_med = 0.2126 * med_lin[0] + 0.7152 * med_lin[1] + 0.0722 * med_lin[2]
        c = MONO[key]
        mm = N("ShaderNodeMath")
        mm.operation = "MULTIPLY_ADD"
        mm.inputs[1].default_value = c / max(y_med, 1e-4)
        mm.inputs[2].default_value = 1.0 - c
        L(bw.outputs["Val"], mm.inputs[0])
        L(mm.outputs[0], gain.inputs[6])
        gain.inputs[7].default_value = tuple(srgb2lin(t) for t in target) + (1,)
    else:
        L(d.outputs["Color"], gain.inputs[6])
        gain.inputs[7].default_value = tuple(srgb2lin(target[i]) / max(med_lin[i], 1e-4) for i in range(3)) + (1,)
    L(gain.outputs[2], bsdf.inputs["Base Color"])
    r = img("rough", True)
    mr = N("ShaderNodeMath")
    mr.operation = "MULTIPLY"
    mr.inputs[1].default_value = rough_mul / 0.75
    L(r.outputs["Color"], mr.inputs[0])
    L(mr.outputs[0], bsdf.inputs["Roughness"])
    nm = N("ShaderNodeNormalMap")
    L(img("nor_gl", True).outputs["Color"], nm.inputs["Color"])
    L(nm.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def flat_mat(key):
    rgb, rough, metal = FLAT[key]
    m = bpy.data.materials.new("M_" + key)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = tuple(srgb2lin(v) for v in rgb) + (1,)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    if key.startswith("glass"):
        p.inputs["Specular IOR Level"].default_value = 0.8
    return m


# 物件名稱 → 材質（由上往下第一個符合的）
RULES = [
    ("Drip", "drip"), ("Wire", "iron"),
    ("L_W2_Glass", "glass_curtain"), ("G_W2_Glass", "glass_dark"), ("S_W*_Glass", "glass_dark"),
    ("P_W*_Glass", "glass_P"), ("P_SideWin", "glass_P"),
    ("_Glass", "glass"), ("P_ShopGlass", "glass"),
    ("L_Sign", "img:L_Sign"), ("L_PostSignL", "img:L_PostSignL"), ("L_PostSignR", "img:L_PostSignR"),
    ("S_SignBoard", "img:S_SignBoard"), ("S_VertSignArm", "iron"),
    ("S_VertSign", "img:S_VertSign"), ("P_SignSide", "p_sign"), ("P_Sign", "img:P_Sign"),
    ("G_W2_", "frame_dark"), ("S_W", "frame_dark"), ("L_W2_", "frame_light"), ("P_W", "frame_light"),
    ("G_Railing", "white_metal"), ("_Railing", "iron"), ("P_Cage", "iron"), ("P_Roof", "iron"), ("P_FireCage", "iron"), ("G_Gate", "iron"),
    ("_Bracket", "iron"), ("ArmT", "iron"), ("ArmB", "iron"), ("S_VertSignArm", "iron"),
    ("_AC", "ac"),
    ("L_Eave", "eave"),
    ("L_Sign", "green_sign"), ("L_PostSign", "green_sign"), ("L_VertSign", "white_sign"),
    ("S_SignBoard", "yellow_sign"), ("S_VertSign", "yellow_sign"),
    ("P_Sign", "p_sign"), ("P_Awning", "awning"),
    ("S_Door", "door"),
    ("G_Pilaster", "white_tile"), ("G_Siding", "siding"),
    ("G_GatePierL", "inner"), ("G_Body", "inner"), ("L_Body", "inner"), ("L_GarageCeil", "inner"),
    ("L_Pier", "inner"), ("S_Body", "inner"), ("S_Pier", "inner"), ("P_Body", "pink_tile"), ("P_PierS", "inner"),
    ("L_BodyUp", "yellow_tile"), ("L_F2", "yellow_tile"), ("L_RoofParapet", "plaster"), ("L_Ledge", "plaster"),
    ("P_Band", "plaster"), ("P_SideWin", "glass"), ("P_F", "pink_tile"), ("P_Parapet", "pink_tile"),
    ("P_Balcony", "plaster"),
    ("S_F", "plaster_S"), ("S_BodyUp", "plaster_S"), ("S_Parapet", "plaster_S"),
    ("G_", "plaster"), ("S_", "plaster"), ("L_", "plaster"),
]


# ---------- 第 2 層：髒污、雨痕 ----------
def _base_socket(m):
    """回傳接到 Base Color 的輸出（沒有連線就做一個 RGB 節點）。"""
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    inp = bsdf.inputs["Base Color"]
    if inp.links:
        src = inp.links[0].from_socket
        nt.links.remove(inp.links[0])
    else:
        rgb = nt.nodes.new("ShaderNodeRGB")
        rgb.outputs[0].default_value = inp.default_value[:]
        src = rgb.outputs[0]
    return nt, bsdf, src


def add_dirt(m, s):
    """雨痕（直向拉長的雜訊，從窗台、樓板往下流）＋角落積灰（AO）＋近地面潑濺＋大片明暗不均。
    全部都是乘上去的暗化，s = 強度。座標用世界位置，所以相鄰物件的髒污接得起來。"""
    nt, bsdf, src = _base_socket(m)
    N, L = nt.nodes.new, nt.links.new
    geo = N("ShaderNodeTexCoord")
    sep = N("ShaderNodeSeparateXYZ")
    L(geo.outputs["Object"], sep.inputs[0])

    def factor(fac_socket, f0, f1, lo, hi):
        mr = N("ShaderNodeMapRange")
        mr.clamp = True
        L(fac_socket, mr.inputs["Value"])
        mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = f0, f1
        mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = lo, hi
        return mr.outputs["Result"]

    # 雨痕：x、y 方向密、z 方向拉很長
    mp = N("ShaderNodeMapping")
    L(geo.outputs["Object"], mp.inputs["Vector"])
    mp.inputs["Scale"].default_value = (7.0, 7.0, 0.35)
    nz = N("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 1.0
    nz.inputs["Detail"].default_value = 6.0
    nz.inputs["Roughness"].default_value = 0.6
    L(mp.outputs["Vector"], nz.inputs["Vector"])
    streak = factor(nz.outputs["Fac"], 0.5, 0.72, 1.0, 1.0 - 0.32 * s)
    # 角落、凹處積灰
    ao = N("ShaderNodeAmbientOcclusion")
    ao.samples = 8
    ao.inputs["Distance"].default_value = 0.35
    cav = factor(ao.outputs["AO"], 0.3, 1.0, 1.0 - 0.45 * s, 1.0)
    # 近地面潑濺（0–0.7 m）
    grd = factor(sep.outputs["Z"], 0.0, 0.7, 1.0 - 0.3 * s, 1.0)
    # 大片明暗不均
    big = N("ShaderNodeTexNoise")
    big.inputs["Scale"].default_value = 0.35
    big.inputs["Detail"].default_value = 3.0
    L(geo.outputs["Object"], big.inputs["Vector"])
    blot = factor(big.outputs["Fac"], 0.35, 0.65, 1.0 - 0.15 * s, 1.03)
    cur = src
    for f in (streak, cav, grd, blot):
        mx = N("ShaderNodeMix")
        mx.data_type = "RGBA"
        mx.blend_type = "MULTIPLY"
        mx.inputs[0].default_value = 1.0
        L(cur, mx.inputs[6])
        cm = N("ShaderNodeCombineColor")
        for i in range(3):
            L(f, cm.inputs[i])
        L(cm.outputs[0], mx.inputs[7])
        cur = mx.outputs[2]
    # 髒的地方偏黃褐一點（台北雨痕是灰褐色）
    tint = N("ShaderNodeMix")
    tint.data_type = "RGBA"
    tint.blend_type = "MULTIPLY"
    L(factor(nz.outputs["Fac"], 0.5, 0.75, 0.0, 0.25 * s), tint.inputs[0])
    L(cur, tint.inputs[6])
    tint.inputs[7].default_value = (0.85, 0.78, 0.68, 1)
    L(tint.outputs[2], bsdf.inputs["Base Color"])
    # 雨痕處比較不反光
    if not bsdf.inputs["Roughness"].links:
        L(factor(nz.outputs["Fac"], 0.5, 0.75, bsdf.inputs["Roughness"].default_value,
                 min(1.0, bsdf.inputs["Roughness"].default_value + 0.2 * s)), bsdf.inputs["Roughness"])


# ---------- 第 3 層：細節顆粒、麻點 ----------
def add_grain(m, s):
    """細小顆粒（凹凸）＋麻點（小黑點），粉刷牆和招牌用；有掃描法線的疊在上面。"""
    nt = m.node_tree
    N, L = nt.nodes.new, nt.links.new
    bsdf = nt.nodes["Principled BSDF"]
    geo = N("ShaderNodeTexCoord")
    nz = N("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 180.0
    nz.inputs["Detail"].default_value = 4.0
    L(geo.outputs["Object"], nz.inputs["Vector"])
    bump = N("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.12 * s
    bump.inputs["Distance"].default_value = 0.002
    L(nz.outputs["Fac"], bump.inputs["Height"])
    nin = bsdf.inputs["Normal"]
    if nin.links:
        L(nin.links[0].from_socket, bump.inputs["Normal"])
    L(bump.outputs["Normal"], nin)
    # 麻點：Voronoi 小點變暗
    vo = N("ShaderNodeTexVoronoi")
    vo.feature = "F1"
    vo.inputs["Scale"].default_value = 60.0
    L(geo.outputs["Object"], vo.inputs["Vector"])
    mr = N("ShaderNodeMapRange")
    L(vo.outputs["Distance"], mr.inputs["Value"])
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.0, 0.08
    mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 1.0 - 0.35 * s, 1.0
    _, _, src = _base_socket(m)
    mx = N("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.blend_type = "MULTIPLY"
    mx.inputs[0].default_value = 1.0
    L(src, mx.inputs[6])
    cm = N("ShaderNodeCombineColor")
    for i in range(3):
        L(mr.outputs["Result"], cm.inputs[i])
    L(cm.outputs[0], mx.inputs[7])
    L(mx.outputs[2], bsdf.inputs["Base Color"])


# ---------- 第 4 層：招牌、窗簾、電線、滴水痕 ----------
def sign_mat(name):
    """招牌：make_signs.ps1 畫的圖，用物件外框（Generated）的 x、z 貼在正面。"""
    m = bpy.data.materials.new("M_sign_" + name)
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes.new, nt.links.new
    bsdf = nt.nodes["Principled BSDF"]
    tc = N("ShaderNodeTexCoord")
    sep = N("ShaderNodeSeparateXYZ")
    L(tc.outputs["Generated"], sep.inputs[0])
    cmb = N("ShaderNodeCombineXYZ")
    L(sep.outputs["X"], cmb.inputs["X"])
    L(sep.outputs["Z"], cmb.inputs["Y"])
    im = N("ShaderNodeTexImage")
    im.image = bpy.data.images.load(os.path.join(SIGNS, name + ".png"), check_existing=True)
    im.extension = "EXTEND"
    L(cmb.outputs[0], im.inputs["Vector"])
    L(im.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.35
    return m


def drip_mat():
    """滴水痕貼花：上濃下淡，半透明疊在牆上。"""
    m = bpy.data.materials.new("M_drip")
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes.new, nt.links.new
    out = nt.nodes["Material Output"]
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = tuple(srgb2lin(v) for v in FLAT["drip"][0]) + (1,)
    bsdf.inputs["Roughness"].default_value = 0.8
    tc = N("ShaderNodeTexCoord")
    sep = N("ShaderNodeSeparateXYZ")
    L(tc.outputs["Generated"], sep.inputs[0])
    nz = N("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 8.0
    L(tc.outputs["Generated"], nz.inputs["Vector"])
    a = N("ShaderNodeMath")
    a.operation = "MULTIPLY"
    L(sep.outputs["Z"], a.inputs[0])                 # 上面 1、下面 0
    L(nz.outputs["Fac"], a.inputs[1])
    a2 = N("ShaderNodeMath")
    a2.operation = "MULTIPLY"
    a2.inputs[1].default_value = 0.9
    L(a.outputs[0], a2.inputs[0])
    tr = N("ShaderNodeBsdfTransparent")
    mix = N("ShaderNodeMixShader")
    L(a2.outputs[0], mix.inputs[0])
    L(tr.outputs[0], mix.inputs[1])
    L(bsdf.outputs[0], mix.inputs[2])
    L(mix.outputs[0], out.inputs["Surface"])
    return m


def build_drips():
    """冷氣機下方、鐵窗下方的水痕（照 05、06 特寫：冷氣下面牆面有深色流痕）。"""
    for ob in list(OBJS):
        n = ob.name
        if n.endswith(("_AC", "_AC1", "_AC2")) or (n.startswith("P_AC") and "_" not in n[4:]) or n.endswith("_Bot"):
            x0 = ob.location.x - ob.dimensions.x / 2
            x1 = ob.location.x + ob.dimensions.x / 2
            ytop = ob.location.y + ob.dimensions.y / 2      # 貼在背後的牆面上
            zb = ob.location.z - ob.dimensions.z / 2
            w = x1 - x0
            for k, (fx, ln) in enumerate(((0.2, 1.6), (0.55, 1.1), (0.8, 2.0))):
                xc = x0 + w * fx
                box(f"{n}_Drip{k}", xc - 0.07, xc + 0.07, ytop - 0.012, ytop - 0.006, max(zb - ln, 0.05), zb)


def build_wires():
    """門面上的電線（05 特寫：灰屋、龍駿 2 樓樓板附近一大把黑色電線，下垂）。"""
    wires = [((0.0, -0.25, 4.55), (12.9, -0.25, 4.6), 0.35), ((2.0, -0.3, 4.7), (12.9, -0.3, 4.75), 0.25),
             ((4.3, -0.2, 4.45), (12.9, -0.22, 4.5), 0.45), ((8.5, -0.4, 4.9), (12.9, -0.25, 6.1), 0.2),
             ((12.9, -0.25, 4.6), (16.0, -2.0, 6.2), 0.3)]
    for i, (a, b, sag) in enumerate(wires):
        cu = bpy.data.curves.new(f"Wire{i}", "CURVE")
        cu.dimensions = "3D"
        cu.bevel_depth = 0.008
        sp = cu.splines.new("POLY")
        n = 24
        sp.points.add(n - 1)
        for k in range(n):
            t = k / (n - 1)
            p = [a[j] + (b[j] - a[j]) * t for j in range(3)]
            p[2] -= sag * 4 * t * (1 - t)
            sp.points[k].co = (p[0], p[1], p[2], 1)
        ob = bpy.data.objects.new(f"Wire{i}", cu)
        bpy.context.scene.collection.objects.link(ob)
        OBJS.append(ob)


def match(pattern, name):
    """規則字串：一般是子字串；有 * 的話每一段都要出現（P_W*_Glass）。"""
    return all(p in name for p in pattern.split("*"))


def apply_materials():
    cache = {}
    if LAYERS >= 4:
        build_wires()
        build_drips()
    for ob in OBJS:
        key = next((k for pre, k in RULES if match(pre, ob.name)), "plaster")
        if key not in cache:
            if key.startswith("img:"):
                cache[key] = sign_mat(key[4:])
            elif key == "drip":
                cache[key] = drip_mat()
            else:
                cache[key] = tex_mat(key) if key in MATS else flat_mat(key)
            dk = "sign" if key.startswith("img:") else key
            if LAYERS >= 2 and dk in DIRT:
                add_dirt(cache[key], DIRT[dk])
            if LAYERS >= 3 and (dk in DIRT and dk != "iron"):
                add_grain(cache[key], 0.5 if key in MATS else 1.0)   # 有掃描法線的弱一點
        ob.data.materials.clear()
        ob.data.materials.append(cache[key])
    for ob in OBJS:                                  # 貼圖、髒污都用物件座標（= 房子本地公尺），接縫連得起來
        ob.select_set(True)
    bpy.context.view_layer.objects.active = OBJS[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)   # 原點全部歸到房子原點：物件座標 = 房子本地座標，放進世界轉向也不會拉伸
    return cache


# ===================== 場景 =====================
def scene():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 48
    sc.cycles.use_denoising = True
    sc.view_settings.view_transform = "AgX"
    clay = bpy.data.materials.new("Clay")
    clay.use_nodes = True
    clay.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.6, 0.6, 0.6, 1)
    clay.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.7
    mat_stage = VER.startswith("m")
    if mat_stage:
        apply_materials()
    else:
        for ob in OBJS:
            ob.data.materials.append(clay)
    w = bpy.data.worlds.new("Sky")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs["Color"].default_value = (0.8, 0.85, 0.9, 1)
    w.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.6 if mat_stage else 0.7
    sun = bpy.data.lights.new("Sun", "SUN")
    sun.energy = 1.8 if mat_stage else 3.0          # 街景是薄雲天：直射光弱、天空光強
    sun.angle = math.radians(3)
    so = bpy.data.objects.new("Sun", sun)
    so.rotation_euler = (math.radians(50), 0, math.radians(200))
    sc.collection.objects.link(so)
    bpy.ops.mesh.primitive_plane_add(size=200, location=(10, 0, -0.001))
    g = bpy.context.active_object
    g.name = "Ground"
    g.data.materials.append(flat_mat("ground") if mat_stage else clay)


def cam(name, loc, target=None, lens=None, fov=None, ortho=None, rot=None, clip_start=0.1):
    cd = bpy.data.cameras.new(name)
    cd.sensor_fit = "HORIZONTAL"
    if fov:
        cd.lens = 18.0 / math.tan(math.radians(fov / 2))
    elif lens:
        cd.lens = lens
    if ortho:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho
    cd.clip_start = clip_start
    cd.clip_end = 500
    ob = bpy.data.objects.new(name, cd)
    ob.location = loc
    if rot:
        ob.rotation_euler = rot
    else:
        dx, dy, dz = (target[i] - loc[i] for i in range(3))
        ob.rotation_euler = (math.atan2(math.hypot(dx, dy), -dz), 0, math.atan2(dy, dx) - math.pi / 2)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def render(c, fname, res=(1200, 800)):
    sc = bpy.context.scene
    sc.camera = c
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.filepath = os.path.join(RENDERS, fname)
    bpy.ops.render.render(write_still=True)
    print("rendered", fname)


ASSET_DIR = os.path.join(os.path.dirname(os.path.dirname(HERE)), "game", "assets", "buildings", "cq_west_row")


def promote():
    """搬到正式區：只留房子本體（去掉地面、太陽），貼圖、招牌一起複製，路徑改相對。
    全部物件放在 CQ_West_Row 集合、掛在 CQ_West_Row_Root（本地原點 = 三間透天輪廓南端前緣，x 沿街往北、y 往屋裡）。"""
    import shutil
    for sub in ("textures", "signs"):
        dst = os.path.join(ASSET_DIR, sub)
        os.makedirs(dst, exist_ok=True)
        for f in os.listdir(os.path.join(HERE, sub)):
            shutil.copy2(os.path.join(HERE, sub, f), dst)
    for n in ("Ground", "Sun"):
        ob = bpy.data.objects.get(n)
        if ob:
            bpy.data.objects.remove(ob)
    col = bpy.data.collections.new("CQ_West_Row")
    bpy.context.scene.collection.children.link(col)
    root = bpy.data.objects.new("CQ_West_Row_Root", None)
    col.objects.link(root)
    for ob in OBJS:
        for u in list(ob.users_collection):
            u.objects.unlink(ob)
        col.objects.link(ob)
        ob.parent = root
    for im in bpy.data.images:
        if im.filepath:
            p = bpy.path.abspath(im.filepath)
            im.filepath = os.path.join(ASSET_DIR, os.path.basename(os.path.dirname(p)), os.path.basename(p))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(ASSET_DIR, "cq_west_row.blend"))
    bpy.ops.file.make_paths_relative()
    bpy.ops.wm.save_mainfile()
    print("asset saved", ASSET_DIR, len(OBJS), "objects")


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_s()
    build_g()
    build_l()
    build_p()
    scene()
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, f"cq_west_row_{VER}.blend"))
    if "asset" in sys.argv:
        promote()
        return
    # 1 斜看（像街景 h320 往北斜看）
    render(cam("Cam_Oblique", (-3.0, -11.0, 1.8), (13.0, 2.0, 6.0), lens=20), f"{VER}_1_oblique.png")
    # 2 正面（跟街景 spot02 h275 同位置、同視角 90°，可以並排比）
    render(cam("Cam_Front", (9.4, -9.5, 2.5), rot=(math.radians(90), 0, 0), fov=90), f"{VER}_2_front_sv.png", (800, 484))
    # 3 細節特寫：灰屋陽台＋龍駿 2 樓、屋簷
    render(cam("Cam_Detail", (7.0, -4.5, 5.2), (8.6, 0.0, 6.2), lens=28), f"{VER}_3_detail.png")
    if VER.startswith("m"):
        # 材質階段：跟街景特寫 05（h265 仰 15°）、06（h300 仰 25°）同參數，並排比顏色
        sv = (9.4, -9.5, 2.5)
        render(cam("Cam_SV05", sv, rot=(math.radians(105), 0, math.radians(10)), fov=45), f"{VER}_5_sv05.png", (800, 484))
        render(cam("Cam_SV06", sv, rot=(math.radians(115), 0, math.radians(-25)), fov=45), f"{VER}_6_sv06.png", (800, 484))
        return
    # 4 側面輪廓（正交）：藏掉 Shih Hsin 和大展，從南邊看灰屋＋龍駿的側面，看陽台、招牌、屋簷各外伸多少（街在右）
    for ob in OBJS:
        if ob.name.startswith(("S_", "P_")):
            ob.hide_render = True
    bpy.context.scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.25, 0.3, 0.4, 1)  # 背景調深，輪廓才看得清楚
    render(cam("Cam_Section", (-30.0, 0.5, 4.8), rot=(math.radians(90), 0, math.radians(-90)), ortho=11),
           f"{VER}_4_section.png")


main()
