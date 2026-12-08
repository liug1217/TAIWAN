"""手機版護欄貼圖（清楚版）：uq2_*.bc1 → uq2_*.etc（ETC1 壓縮，手機顯示卡原生格式，ETC2 也能直接讀）。

手機沒有 BC1（S3TC）；用 JPG 解壓後是每像素 4 位元組，4096 圖集 23 張手機記憶體會爆。
ETC1 跟 BC1 一樣每像素 0.5 位元組 → 手機也能用跟電腦一樣的解析度：底色 4096、法線 2048、ORM 1024。
檔案格式跟 .bc1 一樣：表頭 'ETC1' 寬 高 層數（<u4），接著每層 ETC1 資料（大端序 64 位元一塊）。
用法：python tools/make_etc_mobile.py <web/yuanshan>
"""
import glob
import os
import sys
import time

import numpy as np

TEX = os.path.join(os.path.abspath(sys.argv[1]), "tex")
TARGET = {"color": 4096, "normal": 2048, "orm": 1024}
MODS = np.array([[2, 8], [5, 17], [9, 29], [13, 42], [18, 60], [24, 80], [33, 106], [47, 183]], np.float32)
# 像素索引（msb lsb）00 → +a、01 → +b、10 → -a、11 → -b
TAB = np.stack([MODS[:, 0], MODS[:, 1], -MODS[:, 0], -MODS[:, 1]], 1)        # (8, 4)


def bc1_levels(path):
    with open(path, "rb") as f:
        buf = f.read()
    W, H, n = (int(x) for x in np.frombuffer(buf, "<u4", 3, 4))
    off, w, h, out = 16, W, H, []
    for _ in range(n):
        size = ((w + 3) // 4) * ((h + 3) // 4) * 8
        out.append((w, h, off))
        off += size
        w, h = max(1, w // 2), max(1, h // 2)
    return buf, out


def bc1_decode(buf, w, h, off):
    bw, bh = (w + 3) // 4, (h + 3) // 4
    blk = np.frombuffer(buf, dtype=[("c0", "<u2"), ("c1", "<u2"), ("i", "<u4")], count=bw * bh, offset=off)
    c0, c1 = blk["c0"].astype(np.uint32), blk["c1"].astype(np.uint32)

    def dq(c):
        r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
        return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], 1).astype(np.float32)

    p0, p1 = dq(c0), dq(c1)
    four = (c0 > c1)[:, None]
    pal = np.stack([p0, p1, np.where(four, (2 * p0 + p1) / 3, (p0 + p1) / 2), np.where(four, (p0 + 2 * p1) / 3, 0.0)], 1)
    idx = (blk["i"][:, None] >> (2 * np.arange(16, dtype=np.uint32))) & 3
    px = np.take_along_axis(pal, idx[:, :, None].astype(np.int64).repeat(3, 2), 1)
    return px.reshape(bh, bw, 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 3)[:h, :w]


def sub_fit(P):
    """P: (n, 8, 3) 子區塊像素 → (base4 (n,3), table (n,), idx (n,8), err (n,))"""
    avg = P.mean(1)
    base4 = np.clip(np.round(avg * 15 / 255), 0, 15)
    base = base4 * 17
    cand = np.clip(base[:, None, None, :] + TAB[None, :, :, None], 0, 255)          # (n, 8t, 4, 3)
    d = ((P[:, None, :, None, :] - cand[:, :, None, :, :]) ** 2).sum(-1)              # (n, 8t, 8px, 4)
    j = d.argmin(-1)                                                                  # (n, 8t, 8px)
    e = d.min(-1).sum(-1)                                                             # (n, 8t)
    t = e.argmin(1)
    r = np.arange(len(P))
    return base4.astype(np.uint32), t.astype(np.uint32), j[r, t], e[r, t]


# 子區塊裡 8 個像素的 (x, y)
SUB = {0: ([(x, y) for x in (0, 1) for y in range(4)], [(x, y) for x in (2, 3) for y in range(4)]),      # 左右
       1: ([(x, y) for y in (0, 1) for x in range(4)], [(x, y) for y in (2, 3) for x in range(4)])}      # 上下


def etc1_encode(img):
    H, W = img.shape[:2]
    blocks = img.reshape(H // 4, 4, W // 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(-1, 4, 4, 3).astype(np.float32)  # [n, y, x]
    out = np.zeros((len(blocks), 2), np.uint32)
    for a in range(0, len(blocks), 16384):
        B = blocks[a:a + 16384]
        best = None
        for flip in (0, 1):
            res = []
            for s in SUB[flip]:
                P = np.stack([B[:, y, x] for x, y in s], 1)
                res.append(sub_fit(P))
            err = res[0][3] + res[1][3]
            if best is None:
                best = (flip, res, err)
                pick = np.zeros(len(B), bool)
                keep = (np.zeros(len(B), np.uint32), res)
                cur_err = err
                hi_lo = None
            take = err < cur_err if flip == 1 else np.zeros(len(B), bool)
            # 組合
            b1, t1, j1, _ = res[0]
            b2, t2, j2, _ = res[1]
            hi = (b1[:, 0] << 28) | (b2[:, 0] << 24) | (b1[:, 1] << 20) | (b2[:, 1] << 16) | (b1[:, 2] << 12) | (b2[:, 2] << 8) \
                | (t1 << 5) | (t2 << 2) | np.uint32(flip)
            lo = np.zeros(len(B), np.uint32)
            for jj, s in ((j1, SUB[flip][0]), (j2, SUB[flip][1])):
                for k, (x, y) in enumerate(s):
                    bit = np.uint32(x * 4 + y)
                    v = jj[:, k].astype(np.uint32)
                    lo |= ((v >> 1) & 1) << (bit + np.uint32(16))
                    lo |= (v & 1) << bit
            if flip == 0:
                hi_lo = (hi, lo)
            else:
                hi_lo = (np.where(take, hi, hi_lo[0]), np.where(take, lo, hi_lo[1]))
                cur_err = np.where(take, err, cur_err)
        out[a:a + 16384, 0], out[a:a + 16384, 1] = hi_lo
    return out.astype(">u4").tobytes()


def etc1_decode(data, w, h):
    """檢查用。"""
    blk = np.frombuffer(data, ">u4").reshape(-1, 2)
    hi, lo = blk[:, 0], blk[:, 1]
    flip = hi & 1
    b1 = np.stack([(hi >> 28) & 15, (hi >> 20) & 15, (hi >> 12) & 15], 1) * 17
    b2 = np.stack([(hi >> 24) & 15, (hi >> 16) & 15, (hi >> 8) & 15], 1) * 17
    t1, t2 = (hi >> 5) & 7, (hi >> 2) & 7
    out = np.zeros((len(hi), 4, 4, 3), np.float32)
    for x in range(4):
        for y in range(4):
            bit = x * 4 + y
            j = (((lo >> (bit + 16)) & 1) << 1) | ((lo >> bit) & 1)
            in1 = np.where(flip == 0, x < 2, y < 2)
            base = np.where(in1[:, None], b1, b2)
            t = np.where(in1, t1, t2)
            out[:, y, x] = np.clip(base + TAB[t, j][:, None], 0, 255)
    return out.reshape(h // 4, w // 4, 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(h, w, 3)


def write_etc(path, img):
    levels, cur = [], img.astype(np.float32)
    while True:
        levels.append(etc1_encode(cur))
        if min(cur.shape[:2]) <= 4:
            break
        h, w = cur.shape[0] // 2, cur.shape[1] // 2
        cur = cur[:h * 2, :w * 2].reshape(h, 2, w, 2, 3).mean((1, 3))
    with open(path + ".tmp", "wb") as f:
        f.write(b"ETC1" + np.array([img.shape[1], img.shape[0], len(levels)], "<u4").tobytes())
        for lv in levels:
            f.write(lv)
    os.replace(path + ".tmp", path)
    return levels[0]


files = sorted(glob.glob(os.path.join(TEX, "uq2_*.bc1")))
only = sys.argv[2] if len(sys.argv) > 2 else None
for p in files:
    if only and only not in p:
        continue
    kind = p.rsplit("_", 1)[1][:-4]
    buf, lv = bc1_levels(p)
    w, h, off = next(((w, h, o) for w, h, o in lv if max(w, h) <= TARGET[kind]), lv[-1])
    t0 = time.time()
    img = bc1_decode(buf, w, h, off)
    top = write_etc(p[:-4] + ".etc", img)
    dec = etc1_decode(top, w, h)
    psnr = 10 * np.log10(255 ** 2 / max(((dec - img) ** 2).mean(), 1e-6))
    print(f"{os.path.basename(p)} {w}x{h} PSNR {psnr:.1f} dB {time.time() - t0:.0f}s", flush=True)
