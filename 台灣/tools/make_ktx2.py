"""統一貼圖格式：網頁所有獨立貼圖 → KTX2（Basis Universal）。電腦、手機載同一份檔案，
three.js 的 KTX2Loader 依顯示卡轉成它原生的壓縮格式（電腦 BC1/BC7、手機 ETC/ASTC），清晰度一樣。

  - 每段護欄圖集 uq2_*.bc1（匯出時直接壓成 BC1、沒留 PNG）：解開最大那層 → PNG → KTX2
  - 光照貼圖、植栽切片圖集等 PNG / JPG / WebP → KTX2
做法：把要轉的圖寫進一個暫存 glTF（每張圖一個材質），用 gltfpack 一次轉，輸出 .gltf 時貼圖存成各自的 .ktx2，
再搬回原本資料夾（檔名同、副檔名 .ktx2）。舊檔不刪。
用法：python -I tools/make_ktx2.py <gltfpack.exe> <web/yuanshan> [只轉檔名含這段字的]
"""
import glob
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

import numpy as np

GLTFPACK = sys.argv[1]
ROOT = os.path.abspath(sys.argv[2])
ONLY = sys.argv[3] if len(sys.argv) > 3 else None
TEX = os.path.join(ROOT, "tex")
BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"


def bc1_top(path):
    with open(path, "rb") as f:
        buf = f.read()
    W, H = (int(x) for x in np.frombuffer(buf, "<u4", 2, 4))
    bw, bh = (W + 3) // 4, (H + 3) // 4
    blk = np.frombuffer(buf, dtype=[("c0", "<u2"), ("c1", "<u2"), ("i", "<u4")], count=bw * bh, offset=16)
    c0, c1 = blk["c0"].astype(np.uint32), blk["c1"].astype(np.uint32)

    def dq(c):
        r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
        return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], 1).astype(np.float32)

    p0, p1 = dq(c0), dq(c1)
    four = (c0 > c1)[:, None]
    pal = np.stack([p0, p1, np.where(four, (2 * p0 + p1) / 3, (p0 + p1) / 2), np.where(four, (p0 + 2 * p1) / 3, 0.0)], 1)
    idx = (blk["i"][:, None] >> (2 * np.arange(16, dtype=np.uint32))) & 3
    px = np.take_along_axis(pal, idx[:, :, None].astype(np.int64).repeat(3, 2), 1)
    img = px.reshape(bh, bw, 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 3)[:H, :W]
    return np.round(img).astype(np.uint8)          # 第 0 列 = 圖的第一列（跟 glTF 的 UV 方向一樣，不翻）


def write_png(path, img):
    h, w = img.shape[:2]
    raw = b"".join(b"\x00" + img[y].tobytes() for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


meta = json.load(open(os.path.join(ROOT, "meta.json"), encoding="utf-8")) if os.path.exists(os.path.join(ROOT, "meta.json")) else {}
jobs = []          # (來源圖, 種類 color/normal/attrib, 輸出 .ktx2)
for p in sorted(glob.glob(os.path.join(TEX, "uq2_*.png"))):     # 匯出存的無損原圖
    k = p.rsplit("_", 1)[1][:-4]
    jobs.append((p, {"color": "color", "normal": "normal"}.get(k, "attrib"), p[:-4] + ".ktx2"))
if not jobs:                                                     # 舊版匯出只有 .bc1
    for p in sorted(glob.glob(os.path.join(TEX, "uq2_*.bc1"))):
        k = p.rsplit("_", 1)[1][:-4]
        jobs.append((p, {"color": "color", "normal": "normal"}.get(k, "attrib"), p[:-4] + ".ktx2"))
for pat, cls in (("tex/lm_*.png", "color"), ("tex/lm_*.jpg", "color"), ("veg/*.webp", "color"), ("veg/*.png", "color")):
    for p in sorted(glob.glob(os.path.join(ROOT, pat))):
        jobs.append((p, cls, os.path.splitext(p)[0] + ".ktx2"))
if ONLY:
    jobs = [j for j in jobs if ONLY in os.path.basename(j[0])]
print("要轉", len(jobs), "張", flush=True)

work = tempfile.mkdtemp(prefix="ktx2_")
# WebP（植栽切片，含透明）gltfpack 讀不了 → 先用 Blender 轉成 PNG（保留透明）
webp = [(i, s) for i, (s, _, _) in enumerate(jobs) if s.endswith(".webp")]
if webp:
    pairs = json.dumps([[s, os.path.join(work, f"t{i:04d}.png")] for i, s in webp])
    expr = ("import bpy,json\n"
            f"for s,d in json.loads({pairs!r}):\n"
            " im=bpy.data.images.load(s); im.colorspace_settings.name='Non-Color'\n"
            " im.filepath_raw=d; im.file_format='PNG'; im.save(); bpy.data.images.remove(im)\n")
    subprocess.run([BLENDER, "-b", "--factory-startup", "--python-expr", expr], check=True, stdout=subprocess.DEVNULL)
images, textures, materials = [], [], []
for i, (src, cls, dst) in enumerate(jobs):
    name = f"t{i:04d}.png"
    if src.endswith(".bc1"):
        write_png(os.path.join(work, name), bc1_top(src))
    elif src.endswith(".png"):
        shutil.copy(src, os.path.join(work, name))
    elif src.endswith(".jpg"):
        name = f"t{i:04d}.jpg"
        shutil.copy(src, os.path.join(work, name))
    images.append({"uri": name})
    textures.append({"source": i})
    slot = {"color": ("pbrMetallicRoughness", "baseColorTexture"), "normal": (None, "normalTexture"),
            "attrib": (None, "occlusionTexture")}[cls]
    m = {"name": f"m{i}"}
    if slot[0]:
        m[slot[0]] = {slot[1]: {"index": i}}
    else:
        m[slot[1]] = {"index": i}
    materials.append(m)
# 每個材質要有網格用到才會被保留：一個三角形一個網格
tri = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0) + struct.pack("<6f", 0, 0, 1, 0, 0, 1) + struct.pack("<9f", *([0, 0, 1] * 3))
with open(os.path.join(work, "a.bin"), "wb") as f:
    f.write(tri)


def pack(idx, extra, suffix):
    """把 idx 這幾張圖用 gltfpack 轉成 KTX2，存成 <原檔名><suffix>。"""
    gl = {"asset": {"version": "2.0"}, "buffers": [{"uri": "a.bin", "byteLength": len(tri)}],
          "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 36}, {"buffer": 0, "byteOffset": 36, "byteLength": 24},
                          {"buffer": 0, "byteOffset": 60, "byteLength": 36}],
          "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": [0, 0, 0], "max": [1, 1, 0]},
                        {"bufferView": 1, "componentType": 5126, "count": 3, "type": "VEC2"},
                        {"bufferView": 2, "componentType": 5126, "count": 3, "type": "VEC3"}],
          "images": images, "textures": textures, "materials": materials,
          "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1, "NORMAL": 2}, "material": i}]} for i in idx],
          "nodes": [{"mesh": k, "translation": [k * 2, 0, 0]} for k in range(len(idx))],
          "scenes": [{"nodes": list(range(len(idx)))}], "scene": 0}
    json.dump(gl, open(os.path.join(work, "in.gltf"), "w"))
    out = os.path.join(work, "out" + suffix)
    os.makedirs(out)
    cmd = [GLTFPACK, "-i", os.path.join(work, "in.gltf"), "-o", os.path.join(out, "o.gltf"),
           # 看得出差別的（底色、光照貼圖、法線）用 UASTC 最高畫質；ORM（粗糙度、遮蔽）用 ETC1S
           "-tc", "-tu", "color,normal", "-tq", "10", "-km", "-noq", "-v"] + extra
    print(" ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)
    og = json.load(open(os.path.join(out, "o.gltf")))
    for m in og["materials"]:                      # 用材質名對回原圖
        i = int(m["name"][1:])
        t = (m.get("pbrMetallicRoughness", {}).get("baseColorTexture") or m.get("normalTexture") or m.get("occlusionTexture"))
        tex = og["textures"][t["index"]]
        src_i = tex.get("extensions", {}).get("KHR_texture_basisu", {}).get("source", tex.get("source"))
        dst = jobs[i][2][:-5] + suffix
        shutil.copy(os.path.join(out, og["images"][src_i]["uri"]), dst + ".tmp")
        os.replace(dst + ".tmp", dst)
        print(os.path.basename(dst), os.path.getsize(dst) // 1024, "KB", flush=True)


pack(list(range(len(jobs))), [], ".ktx2")
# 護欄遠處用的小張（1024）：網頁只把車子附近的段載成 4096，遠的用這張 → 手機記憶體夠、不卡
uq = [i for i, j in enumerate(jobs) if os.path.basename(j[0]).startswith("uq2_")]
if uq:
    pack(uq, ["-tl", "1024"], "_lo.ktx2")
shutil.rmtree(work, ignore_errors=True)
