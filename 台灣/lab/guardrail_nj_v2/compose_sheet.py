"""把多張圖排成格狀比較圖（Blender 內建 numpy，不需 PIL）。
用法：blender_run.ps1 compose_sheet.py -- 輸出.png 欄數 圖1 圖2 ..."""
import sys

import bpy
import numpy as np

args = sys.argv[sys.argv.index("--") + 1:]
out, cols, files = args[0], int(args[1]), args[2:]
W, H, PAD = 800, 485, 8


def load(p):
    im = bpy.data.images.load(p)
    w, h = im.size
    a = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)   # 由下往上
    ys = (np.arange(H) * h / H).astype(int)
    xs = (np.arange(W) * w / W).astype(int)
    return a[ys][:, xs]


rows = (len(files) + cols - 1) // cols
sheet = np.ones(((H + PAD) * rows + PAD, (W + PAD) * cols + PAD, 4), np.float32)
for i, f in enumerate(files):
    r, c = divmod(i, cols)
    y0 = sheet.shape[0] - PAD - (r + 1) * (H + PAD) + PAD   # 第一列在最上面
    x0 = PAD + c * (W + PAD)
    sheet[y0:y0 + H, x0:x0 + W] = load(f)
img = bpy.data.images.new("sheet", sheet.shape[1], sheet.shape[0])
img.pixels = sheet.ravel()
img.filepath_raw = out
img.file_format = "PNG"
img.save()
print("saved", out)
