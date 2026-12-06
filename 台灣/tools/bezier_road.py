"""道路中心線：OSM 折線 → 平滑貝茲曲線（給所有建造腳本共用）。

做法（道路線形設計常用）：
  1. 用弦長當參數，對 OSM 點做「最小平方三次 B 樣條」擬合（節點每 KNOT_M 公尺一個），
     加二階差分平滑項 → 不會照著 OSM 的鋸齒走，曲率連續（C2），轉彎不會一段一段折。
  2. 每一段 B 樣條換成一段三次貝茲（數學上完全相等），可以在 Blender 裡看到控制點/把手、手動微調。
  3. 用真正的弧長重新取樣（預設每 0.5 m），切線、法線用解析導數算，不是用相鄰點差。

主要函式：
  fit(points, knot_m=20, smooth=1.0) -> Bezier
  Bezier.sample(step) -> (pts, tan, left, s)       跟 build_world 原本 median_line 的格式一樣
  Bezier.radius_min()                               最小轉彎半徑（檢查用）
  Bezier.to_blender(name)                           在 Blender 建一條貝茲曲線物件（不算圖，給人看/調）
"""
import numpy as np


def _bspline_basis(u, n_ctrl):
    """均勻三次 B 樣條在參數 u（0..1）的基底矩陣（len(u) × n_ctrl），端點夾住（clamped）。"""
    n_span = n_ctrl - 3
    t = np.clip(u, 0, 1 - 1e-12) * n_span
    i = np.floor(t).astype(int)
    f = t - i
    B = np.zeros((len(u), n_ctrl))
    # 均勻三次 B 樣條權重
    w = np.stack([(1 - f) ** 3, 3 * f ** 3 - 6 * f ** 2 + 4, -3 * f ** 3 + 3 * f ** 2 + 3 * f + 1, f ** 3], 1) / 6
    for k in range(4):
        np.add.at(B, (np.arange(len(u)), i + k), w[:, k])
    return B


class Bezier:
    """一串相接的三次貝茲段：segs[k] = (P0, P1, P2, P3)，每個是 2D 點。"""

    def __init__(self, segs):
        self.segs = np.asarray(segs, float)        # (n, 4, 2)

    # --- 單段 ---
    @staticmethod
    def _eval(c, f):
        a = (1 - f)[:, None]
        b = f[:, None]
        return a ** 3 * c[0] + 3 * a ** 2 * b * c[1] + 3 * a * b ** 2 * c[2] + b ** 3 * c[3]

    @staticmethod
    def _d1(c, f):
        a = (1 - f)[:, None]
        b = f[:, None]
        return 3 * a ** 2 * (c[1] - c[0]) + 6 * a * b * (c[2] - c[1]) + 3 * b ** 2 * (c[3] - c[2])

    @staticmethod
    def _d2(c, f):
        a = (1 - f)[:, None]
        b = f[:, None]
        return 6 * a * (c[2] - 2 * c[1] + c[0]) + 6 * b * (c[3] - 2 * c[2] + c[1])

    def dense(self, per_seg=200):
        """密集取樣：點、一階、二階導數。"""
        f = np.linspace(0, 1, per_seg, endpoint=False)
        P, D, DD = [], [], []
        for c in self.segs:
            P.append(self._eval(c, f)); D.append(self._d1(c, f)); DD.append(self._d2(c, f))
        last = self.segs[-1]
        one = np.array([1.0])
        P.append(self._eval(last, one)); D.append(self._d1(last, one)); DD.append(self._d2(last, one))
        return np.concatenate(P), np.concatenate(D), np.concatenate(DD)

    def sample(self, step=0.5):
        """用弧長等距取樣，回傳 (點, 單位切線, 左法線, 弧長)。"""
        P, D, _ = self.dense()
        seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
        s_dense = np.concatenate([[0], np.cumsum(seg)])
        s = np.arange(0, s_dense[-1], step)
        if s[-1] < s_dense[-1] - 1e-6:
            s = np.append(s, s_dense[-1])
        pts = np.stack([np.interp(s, s_dense, P[:, 0]), np.interp(s, s_dense, P[:, 1])], 1)
        d = np.stack([np.interp(s, s_dense, D[:, 0]), np.interp(s, s_dense, D[:, 1])], 1)
        tan = d / np.linalg.norm(d, axis=1)[:, None]
        left = np.stack([-tan[:, 1], tan[:, 0]], 1)
        # 取樣點重新算弧長（跟點完全一致）
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
        return pts, tan, left, s

    def curvature(self):
        _, D, DD = self.dense()
        return (D[:, 0] * DD[:, 1] - D[:, 1] * DD[:, 0]) / np.maximum(np.linalg.norm(D, axis=1) ** 3, 1e-12)

    def radius_min(self):
        k = np.abs(self.curvature())
        return 1.0 / max(k.max(), 1e-12)

    def to_blender(self, name, z=0.05):
        """建一條 Blender 貝茲曲線（只給人看／調整，不算圖）。"""
        import bpy
        cu = bpy.data.curves.new(name, "CURVE")
        cu.dimensions = "3D"
        sp = cu.splines.new("BEZIER")
        n = len(self.segs)
        sp.bezier_points.add(n)                 # n 段 → n+1 個點
        for k in range(n + 1):
            bp = sp.bezier_points[k]
            if k < n:
                p, hr = self.segs[k][0], self.segs[k][1]
            else:
                p, hr = self.segs[-1][3], 2 * self.segs[-1][3] - self.segs[-1][2]
            hl = self.segs[k - 1][2] if k > 0 else 2 * p - hr
            bp.co = (p[0], p[1], z)
            bp.handle_left = (hl[0], hl[1], z)
            bp.handle_right = (hr[0], hr[1], z)
            bp.handle_left_type = bp.handle_right_type = "ALIGNED"
        ob = bpy.data.objects.new(name, cu)
        bpy.context.scene.collection.objects.link(ob)
        ob.hide_render = True
        return ob


def fit(points, knot_m=20.0, smooth=1.0):
    """OSM 折線 → 平滑三次貝茲（C2）。knot_m = 節點間距（越大越平順），smooth = 平滑項權重。"""
    pts = np.asarray(points, float)
    # 先把太密/重複的點去掉，再用弦長參數化
    keep = np.concatenate([[True], np.linalg.norm(np.diff(pts, axis=0), axis=1) > 0.05])
    pts = pts[keep]
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    L = s[-1]
    # 均勻細分取樣，讓每公尺權重一樣（OSM 點疏密不均）
    ss = np.linspace(0, L, max(int(L / 0.5), 8))
    q = np.stack([np.interp(ss, s, pts[:, 0]), np.interp(ss, s, pts[:, 1])], 1)
    n_span = max(int(round(L / knot_m)), 1)
    n_ctrl = n_span + 3
    B = _bspline_basis(ss / L, n_ctrl)
    # 二階差分平滑（控制點折角越小越好）
    Dm = np.diff(np.eye(n_ctrl), 2, axis=0)
    lam = smooth * len(ss) / n_ctrl
    A = B.T @ B + lam * Dm.T @ Dm
    # 端點固定在 OSM 端點（加很大權重）
    Bend = _bspline_basis(np.array([0.0, 1.0]), n_ctrl)
    W = 1e4
    A += W * Bend.T @ Bend
    rhs = B.T @ q + W * Bend.T @ q[[0, -1]]
    C = np.linalg.solve(A, rhs)                 # B 樣條控制點 (n_ctrl, 2)
    # 每段 B 樣條 → 貝茲（均勻三次）：用該段四個控制點
    segs = []
    for i in range(n_span):
        c0, c1, c2, c3 = C[i:i + 4]
        P0 = (c0 + 4 * c1 + c2) / 6
        P1 = (2 * c1 + c2) / 3
        P2 = (c1 + 2 * c2) / 3
        P3 = (c1 + 4 * c2 + c3) / 6
        segs.append((P0, P1, P2, P3))
    bz = Bezier(segs)
    # 擬合誤差（OSM 點到曲線的距離）
    P, _, _ = bz.dense(80)
    err = np.array([np.min(np.linalg.norm(P - p, axis=1)) for p in pts])
    bz.fit_error = (float(err.mean()), float(err.max()))
    return bz
