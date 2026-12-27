"""The console round a screen, and what every module on one is made from.

A module is a rectangle in cells with two halves. fixed() is drawn once per
layout and kept; live() is drawn over a copy of that every frame.
"""
import math
import os

from .canvas import Canvas, mix


class Module:
    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = x, y, w, h

    def fixed(self, cv, T, S):
        pass

    def live(self, cv, T, S, E):
        pass


class Ease:
    """Values glide to their readings instead of stepping with the sampler."""

    def __init__(self):
        self.v, self.dt = {}, 0.05

    def __call__(self, key, target, tau=0.25, start=0.0):
        """start=None begins at the target: for axes, which must not lie."""
        if target is None:
            return None
        cur = self.v.get(key, target if start is None else start)
        cur += (target - cur) * (1 - math.exp(-self.dt / tau))
        self.v[key] = cur
        return cur


MIN_W, MIN_H = 64, 20


class Panel:
    def __init__(self, W, H, layout, tag, names, page, sensors):
        self.S = sensors
        self.gap = None         # (row, height) of a break between two screens
        self.W, self.H, self.tag = W, H, tag
        self.names, self.page = names, page
        self.framed = W >= 104 and H >= 40
        if self.framed:
            sh = H - 8
            sw = min(W - 12, int(sh * 3.3))
            self.sx, self.sy = (W - sw) // 2, 3
        else:
            sh, sw = H - 2, W - 4
            self.sx, self.sy = 2, 1
        self.sw, self.sh = sw, sh
        self.modules = layout(self.sx, self.sy, sw, sh, self)

    def build(self, T, S, upto=None):
        """The still half of the picture, with the first `upto` modules on."""
        cv = Canvas(self.W, self.H, T.hull)
        cv.bg = T.bg
        if self.framed:
            self.console(cv, T)
        cv.rect(self.sx - 2, self.sy * 2 - 2, self.sw + 4, self.sh * 2 + 4, T.bg)
        if self.gap:
            self.divide(cv, T)
        if not self.framed:
            cv.text(self.sx, 0, self.names[self.page], T.white)
        self.lamps(cv, T, None, self.page)
        for m in self.modules[:upto]:
            m.fixed(cv, T, S)
        cv.apply_glow()
        return cv

    def console(self, cv, T):
        """The hardware the screen is bolted into."""
        W, H, x, y = self.W, self.H, self.sx - 2, self.sy - 1
        w, h = self.sw + 4, self.sh + 2
        for i, k in ((3, 0.35), (2, 0.8)):
            cv.rect(x - i, y * 2 - i + 1, w + 2 * i, h * 2 + 2 * i - 2,
                    mix(T.hull, T.seam, k))
        for gx in (x - 8, x + w + 7):
            if 3 < gx < W - 3:
                for r in range(2, H - 2):
                    cv.text(gx, r, '│', T.seam)
        for gx in range(x - 14, 4, -7):
            cv.text(gx, H - 4, '●', T.seam)
        host = os.uname().nodename.upper()
        cv.text(x, 0, 'STATION ' + host, T.print)
        cv.text(x + len(host) + 10, 0, self.names[self.page], T.lamp)
        cv.text(x + w - 7, 0, 'SB-3560', T.print)
        if x >= 8:
            cv.text(x - 7, y + 1, self.tag, T.print)
        cv.rect(0, H * 2 - 2, W, 2, T.metal)
        cv.rect(0, H * 2 - 2, W, 1, mix(T.metal, T.lamp, 0.25))
        for gx in range(4, W - 2, 23):
            cv.text(gx, H - 1, '●', T.hull)
            cv.text(gx + 3, H - 1, '▏', T.metal2)
            cv.text(gx + 11, H - 1, '▏', T.metal2)

    def divide(self, cv, T):
        """Hull between two screens on one station."""
        y, h = self.gap
        x, w = self.sx - 2, self.sw + 4
        cv.rect(x, y * 2, w, h * 2, T.hull)
        if self.framed:
            for r in (y * 2, (y + h) * 2 - 1):
                cv.rect(x - 2, r, w + 4, 1, mix(T.hull, T.seam, 0.8))
            cv.text(x, y + h - 2, 'TMU 90', T.print)
            cv.text(x + w - 7, y + h - 2, '1B-3500', T.print)
            cv.text(x, self.sy + self.sh + 2, 'AMU 30', T.print)
            if x >= 8:
                cv.text(x - 7, y + h + 1, '7A', T.print)

    def keys(self):
        w, y = self.sw, self.sy + self.sh + 1
        return [(self.sx + w * (i + 1) // 11 - 3, y) for i in range(10)]

    def lamps(self, cv, T, pressed, page=0):
        if not self.framed:
            return
        for i, (x, y) in enumerate(self.keys()):
            if pressed is None:
                cv.slab(x, y * 2 + 1, 6, 2, T.lamp, glow=T.lampglow, radius=5,
                        power=0.6)
                s = 'F%d' % (i + 1)
                if self.sw // 11 > len(self.names[i]) + 4:
                    s += ' ' + self.names[i]
                cv.text(x + 3 - (len(s) + 1) // 2, y + 2, s,
                        T.lamp if i == page else T.print)
            elif i in pressed:
                cv.rect(x, y * 2 + 1, 6, 2, T.lampglow)
