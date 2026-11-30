"""第一人称机位的软件光栅化（numpy）：相机在原点、朝 +z（Unity 左手系，x 右 y 上）、竖直 FOV 45、近裁面 0.1、16:9。

只用来做联系表 / 自查：平直着色 + 背面剔除（同游戏 Character shader 的 _Cull=Back，顺带验证三角形绕序）+ 贴图最近点采样。
"""
import math

import numpy as np

from .skelmap import SPEC

FOV = SPEC["fpp"]["camera"]["fov"]
NEAR = SPEC["fpp"]["camera"]["near"]
LIGHT = np.array([-0.35, 0.75, -0.55])
LIGHT = LIGHT / np.linalg.norm(LIGHT)


def _clip_near(tri, uv):
    """三角形对 z=NEAR 做 Sutherland–Hodgman 裁剪，返回多边形（点与 uv）。"""
    pts, uvs = [], []
    n = len(tri)
    for i in range(n):
        a, b = tri[i], tri[(i + 1) % n]
        ua, ub = uv[i], uv[(i + 1) % n]
        ina, inb = a[2] >= NEAR, b[2] >= NEAR
        if ina:
            pts.append(a)
            uvs.append(ua)
        if ina != inb:
            t = (NEAR - a[2]) / (b[2] - a[2])
            pts.append(a + (b - a) * t)
            uvs.append(ua + (ub - ua) * t)
    return pts, uvs


class Frame:
    def __init__(self, w=480, h=270, bg=(38, 44, 52)):
        self.w, self.h = w, h
        self.img = np.zeros((h, w, 3), np.float32)
        self.img[:] = np.array(bg, np.float32) / 255.0
        yy = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
        self.img *= 1.15 - 0.3 * yy                      # 上亮下暗的背景，便于看出手在画面里的高低
        self.z = np.full((h, w), np.inf, np.float32)
        self.f = 1.0 / math.tan(math.radians(FOV) / 2)
        self.aspect = w / h
        self.drawn = 0          # 画出了像素的三角形数
        self.behind = 0         # 整个在近裁面后面的三角形数
        self.nearcut = 0        # 被近裁面切开、且切剩的部分画进了画面的三角形数（= 网格穿到相机近处 / 后面被看见）

    def project(self, p):
        x = (p[..., 0] / p[..., 2]) * self.f / self.aspect
        y = (p[..., 1] / p[..., 2]) * self.f
        return np.stack([(x * 0.5 + 0.5) * self.w, (0.5 - y * 0.5) * self.h], -1)

    def draw(self, tris, uvs=None, tex=None, color=(0.7, 0.7, 0.7), cull=True):
        """tris: [T,3,3] 相机空间；uvs: [T,3,2]；tex: [H,W,3] 0..1。"""
        for k in range(len(tris)):
            tri = tris[k]
            n = np.cross(tri[1] - tri[0], tri[2] - tri[0])
            nn = np.linalg.norm(n)
            if nn < 1e-12:
                continue
            n = n / nn
            if cull and np.dot(n, -tri[0]) <= 0:
                continue
            if tri[:, 2].max() < NEAR:
                self.behind += 1
                continue
            uv = uvs[k] if uvs is not None else np.zeros((3, 2))
            if tri[:, 2].min() < NEAR:
                pts, puv = _clip_near(list(tri), list(uv))
                if len(pts) < 3:
                    continue
                polys = [(np.array([pts[0], pts[i], pts[i + 1]]), np.array([puv[0], puv[i], puv[i + 1]]))
                         for i in range(1, len(pts) - 1)]
            else:
                polys = [(tri, uv)]
            # Unity 的法线朝外 = cross(b-a, c-a)；亮度：环境 + 方向光（从左上后方来）
            shade = 0.38 + 0.62 * max(0.0, float(np.dot(n, LIGHT)))
            before = self.drawn
            for t3, u3 in polys:
                self._raster(t3, u3, tex, color, shade)
            if len(polys) > 1 or polys[0][0] is not tri:
                self.nearcut += self.drawn > before

    def _raster(self, t3, u3, tex, color, shade):
        s = self.project(t3)
        x0, x1 = int(max(0, math.floor(s[:, 0].min()))), int(min(self.w - 1, math.ceil(s[:, 0].max())))
        y0, y1 = int(max(0, math.floor(s[:, 1].min()))), int(min(self.h - 1, math.ceil(s[:, 1].max())))
        if x0 > x1 or y0 > y1:
            return
        xs, ys = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        (ax, ay), (bx, by), (cx, cy) = s
        den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(den) < 1e-12:
            return
        l0 = ((by - cy) * (xs - cx) + (cx - bx) * (ys - cy)) / den
        l1 = ((cy - ay) * (xs - cx) + (ax - cx) * (ys - cy)) / den
        l2 = 1 - l0 - l1
        m = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        if not m.any():
            return
        iz = np.array([1 / t3[0, 2], 1 / t3[1, 2], 1 / t3[2, 2]])
        zinv = l0 * iz[0] + l1 * iz[1] + l2 * iz[2]
        z = 1 / zinv
        zb = self.z[y0:y1 + 1, x0:x1 + 1]
        m &= z < zb
        if not m.any():
            return
        zb[m] = z[m]
        if tex is not None:
            u = (l0 * u3[0, 0] * iz[0] + l1 * u3[1, 0] * iz[1] + l2 * u3[2, 0] * iz[2]) / zinv
            v = (l0 * u3[0, 1] * iz[0] + l1 * u3[1, 1] * iz[1] + l2 * u3[2, 1] * iz[2]) / zinv
            th, tw = tex.shape[:2]
            px = np.clip((u * tw).astype(int), 0, tw - 1)
            py = np.clip(((1 - v) * th).astype(int), 0, th - 1)
            col = tex[py, px]
        else:
            col = np.broadcast_to(np.array(color, np.float32), xs.shape + (3,))
        reg = self.img[y0:y1 + 1, x0:x1 + 1]
        lum = col.max(-1, keepdims=True)
        glow = (lum > 0.85) & (col[..., :1] > col[..., 2:3] + 0.3)       # 发光色不受光照
        out = np.where(glow, col, col * shade)
        reg[m] = out[m]
        self.drawn += 1

    def image(self):
        return (np.clip(self.img, 0, 1) * 255).astype(np.uint8)


def label(img, text, xy=(6, 4), color=(255, 255, 255)):
    from PIL import Image, ImageDraw

    im = Image.fromarray(img)
    d = ImageDraw.Draw(im)
    d.text((xy[0] + 1, xy[1] + 1), text, fill=(0, 0, 0))
    d.text(xy, text, fill=color)
    return np.array(im)
