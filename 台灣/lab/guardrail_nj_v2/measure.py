"""量測圖片某個矩形區域的平均顏色（sRGB 0-255）與飽和度，用來把算圖對齊街景。
用法：blender_run.ps1 measure.py -- 圖檔 x0 y0 x1 y1 [x0 y0 x1 y1 ...]（像素，左上為原點）"""
import sys

import bpy
import numpy as np

args = sys.argv[sys.argv.index("--") + 1:]
im = bpy.data.images.load(args[0])
w, h = im.size
a = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)[::-1, :, :3] * 255
nums = list(map(int, args[1:]))
for k in range(0, len(nums), 4):
    x0, y0, x1, y1 = nums[k:k + 4]
    r = a[y0:y1, x0:x1].reshape(-1, 3)
    m = r.mean(0)
    sat = (r.max(1) - r.min(1)).mean()
    print(f"MEAS {args[0].split(chr(92))[-1]} [{x0},{y0},{x1},{y1}] rgb=({m[0]:.0f},{m[1]:.0f},{m[2]:.0f}) "
          f"lum={m @ [0.2126, 0.7152, 0.0722]:.0f} chroma={sat:.1f} std={r.mean(1).std():.1f}")
