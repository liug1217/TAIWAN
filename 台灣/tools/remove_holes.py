"""去掉 PBR 貼圖上的圓形孔洞（例如模板螺栓孔），diff / rough / nor_gl 一起處理。

孔的位置用手標（像素，左上為原點），每個孔用旁邊 OFFSET 像素處的乾淨紋理蓋掉，
邊緣柔化，並把亮度調成孔周圍的平均亮度。

用法（Blender 內建 Python）：
  blender -b --factory-startup -P tools/remove_holes.py -- <tex_dir> <tex_id> x,y,r [x,y,r ...]
輸出：<tex_id>_noholes_{diff,rough,nor_gl}_2k.png
"""
import os
import sys

import bpy
import numpy as np

args = sys.argv[sys.argv.index("--") + 1:]
TEX_DIR, TEX_ID = args[0], args[1]
HOLES = [tuple(int(v) for v in s.split(",")) for s in args[2:]]
OFFSET = 160    # 從右邊多少像素的地方複製乾淨紋理


def load(name, non_color):
    im = bpy.data.images.load(os.path.join(TEX_DIR, name))
    if non_color:
        im.colorspace_settings.name = "Non-Color"
    w, h = im.size
    return im, np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)


def save(src_im, arr, name):
    h, w, _ = arr.shape
    im = bpy.data.images.new(name, w, h, alpha=False, float_buffer=False)
    im.colorspace_settings.name = src_im.colorspace_settings.name
    im.pixels = np.clip(arr, 0, 1).ravel()
    im.filepath_raw = os.path.join(TEX_DIR, name)
    im.file_format = "PNG"
    im.save()
    print("wrote", im.filepath_raw)


maps = {k: load(f"{TEX_ID}_{k}_2k.jpg", k != "diff") for k in ("diff", "rough", "nor_gl")}
h, w = maps["diff"][1].shape[:2]
yy, xx = np.mgrid[0:h, 0:w]
for x, y, r in HOLES:
    row = h - 1 - y                                   # Blender 像素由下往上
    d = np.hypot(xx - x, yy - row)
    m = np.clip((1.6 * r - d) / (0.6 * r), 0, 1)[..., None]   # 內圈全蓋、外圈柔化
    ring = (d > 1.8 * r) & (d < 3.0 * r)
    for k, (im, a) in maps.items():
        src = np.roll(a, -OFFSET, axis=1)
        if k == "diff":                               # 亮度對齊孔周圍
            gain = a[ring, :3].mean(0) / np.maximum(src[ring, :3].mean(0), 1e-4)
            src = src * np.append(gain, 1.0)
        a[...] = a * (1 - m) + src * m
    print("filled hole", x, y, r)
for k, (im, a) in maps.items():
    save(im, a, f"{TEX_ID}_noholes_{k}_2k.png")
