"""手機版護欄貼圖：每段各自的 BC1 圖集（uq2_*.bc1）手機顯示卡讀不了（沒有 S3TC），
從 .bc1 裡的縮小層解碼出 JPG（底色 1024、法線／ORM 512），網頁偵測到不支援 BC1 時改載這些。
用法：blender -b --factory-startup -P tools/make_bc1_fallback.py -- <web/yuanshan>
"""
import glob
import os
import sys

import bpy
import numpy as np

OUT = os.path.abspath(sys.argv[sys.argv.index("--") + 1])
TEX = os.path.join(OUT, "tex")
TARGET = {"color": 1024, "normal": 512, "orm": 512}


def decode_level(path, want):
    with open(path, "rb") as f:
        buf = f.read()
    W, H, n = np.frombuffer(buf, "<u4", 3, 4)
    off, w, h = 16, int(W), int(H)
    for _ in range(int(n)):
        size = ((w + 3) // 4) * ((h + 3) // 4) * 8
        if max(w, h) <= want:
            break
        off += size
        w, h = max(1, w // 2), max(1, h // 2)
    bw, bh = (w + 3) // 4, (h + 3) // 4
    blk = np.frombuffer(buf, dtype=[("c0", "<u2"), ("c1", "<u2"), ("i", "<u4")], count=bw * bh, offset=off)
    c0 = blk["c0"].astype(np.uint32)
    c1 = blk["c1"].astype(np.uint32)

    def dq(c):
        r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
        return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], 1).astype(np.float32)

    p0, p1 = dq(c0), dq(c1)
    four = (c0 > c1)[:, None]
    p2 = np.where(four, (2 * p0 + p1) / 3, (p0 + p1) / 2)
    p3 = np.where(four, (p0 + 2 * p1) / 3, 0.0)
    pal = np.stack([p0, p1, p2, p3], 1)                         # (N,4,3)
    sh = (2 * np.arange(16)).astype(np.uint32)
    idx = (blk["i"][:, None] >> sh) & 3                          # (N,16)
    px = np.take_along_axis(pal, idx[:, :, None].astype(np.int64).repeat(3, 2), 1)   # (N,16,3)
    img = px.reshape(bh, bw, 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 3)
    return img[:h, :w]                                           # 第 0 列 = 最上面


n = 0
for p in sorted(glob.glob(os.path.join(TEX, "uq2_*.bc1"))):
    kind = p.rsplit("_", 1)[1][:-4]
    img = decode_level(p, TARGET.get(kind, 512))
    h, w = img.shape[:2]
    im = bpy.data.images.new("lo", w, h, alpha=False)
    im.colorspace_settings.name = "Non-Color"                    # 原值照存（底色本來就是 sRGB 編碼）
    a = np.ones((h, w, 4), np.float32)
    a[..., :3] = np.flipud(img) / 255.0                          # Blender 由下往上
    im.pixels = a.ravel()
    dst = p[:-4] + "_lo.jpg"
    im.filepath_raw = dst
    im.file_format = "JPEG"
    try:
        im.save(quality=90)
    except TypeError:
        im.save()
    bpy.data.images.remove(im)
    n += 1
print("手機版貼圖", n)
