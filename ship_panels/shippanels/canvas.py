"""The drawing surface, and the only code that writes to the terminal.

Two layers share one grid. Underneath is a pixel layer at 1x2 per cell, which
is what makes pixels square: slabs, bars, big digits and glow live there. On
top is one glyph per cell: text, box lines, or a cell of 2x4 dots.

A dot cell has one colour, so it belongs to the brightest thing drawn in it.
Dimmer dots are dropped, not merged, or a bright curve turns lumpy wherever it
crosses a grid.

Dots are octant blocks where the terminal is known to draw them itself. They
are solid and touch, so a curve is a stroke. Elsewhere they are braille, which
depends on the font: FreeMono, the fallback here, draws every EMPTY dot as a
hollow ring and turns a plot to mush.
"""
import math
import os
import unicodedata

TEXT = 9        # level of ordinary glyphs: dots never overwrite them


def octants():
    """Glyph for each 8-bit mask, bit n being dot n+1 in reading order. The
    26 masks that Unicode already had elsewhere are not in the octant block."""
    t = [None] * 256
    for cp in range(0x1CD00, 0x1CDE6):
        digits = unicodedata.name(chr(cp)).rsplit('-', 1)[1]
        t[sum(1 << (int(d) - 1) for d in digits)] = chr(cp)
    for i, c in enumerate(' ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█'):
        t[(i & 1) * 5 + (i >> 1 & 1) * 10 + (i >> 2 & 1) * 80
          + (i >> 3 & 1) * 160] = c
    for m, cp in ((1, 0x1CEA8), (2, 0x1CEAB), (64, 0x1CEA3), (128, 0x1CEA0),
                  (3, 0x1FB82), (63, 0x1FB85), (192, 0x2582), (252, 0x2586),
                  (20, 0x1FBE6), (40, 0x1FBE7)):
        t[m] = chr(cp)
    return t


def braille():
    order = (0x01, 0x08, 0x02, 0x10, 0x04, 0x20, 0x40, 0x80)
    return [chr(0x2800 + sum(b for i, b in enumerate(order) if m >> i & 1))
            for m in range(256)]


SOLID = 'KONSOLE_VERSION' in os.environ
DOTS = octants() if SOLID else braille()
MASK = {c: m for m, c in enumerate(DOTS)}
HALFTONE = DOTS[1 | 8 | 16 | 128] if SOLID else '░'


def mix(a, b, t):
    if t <= 0:
        return a
    if t >= 1:
        return b
    return (int(a[0] + (b[0] - a[0]) * t),
            int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


class Canvas:
    def __init__(self, w, h, bg):
        self.w, self.h, self.bg = w, h, bg
        self.ch = [[None] * w for _ in range(h)]
        self.fg = [[None] * w for _ in range(h)]
        self.lv = [[0] * w for _ in range(h)]
        self.px = [[bg] * w for _ in range(h * 2)]
        self.solid = [bytearray(w) for _ in range(h * 2)]
        self.glows = []
        self.cuts = []
        self.hot = {}

    def copy(self):
        c = Canvas.__new__(Canvas)
        c.w, c.h, c.bg = self.w, self.h, self.bg
        c.ch = [r[:] for r in self.ch]
        c.fg = [r[:] for r in self.fg]
        c.lv = [r[:] for r in self.lv]
        c.px = [r[:] for r in self.px]
        c.solid = self.solid
        c.glows = []
        c.cuts = []
        c.hot = {}
        return c

    # -- pixel layer: x in cells, y in half-cells ---------------------------

    def rect(self, x, y, w, h, col, solid=False):
        x0, x1 = max(0, x), min(self.w, x + w)
        if x1 <= x0:
            return
        run = [col] * (x1 - x0)
        for yy in range(max(0, y), min(self.h * 2, y + h)):
            self.px[yy][x0:x1] = run
            if solid:
                self.solid[yy][x0:x1] = b'\1' * (x1 - x0)

    def slab(self, x, y, w, h, col, cut=0, under=None, glow=None, radius=9,
             power=0.5):
        """A filled block. With `cut`, its bottom-right corner is taken off at
        dot resolution, showing `under`, or the lit screen if that is None.
        A cut slab must sit on whole cells.

        The glyph is the missing corner, not the remaining slab: terminals
        soften glyph edges, which would rule a dark seam across the slab."""
        self.rect(x, y, w, h, col, True)
        if cut:
            rows = (cut + 1) // 2
            for r in range((y + h) // 2 - rows, (y + h) // 2):
                for c in range(x + w - cut, x + w):
                    m = 0
                    for i in range(8):
                        dx = (x + w) * 2 - (c * 2 + (i & 1)) - 1
                        dy = (y + h) * 2 - (r * 4 + (i >> 1)) - 1
                        if dx + dy < cut * 2 - 1:
                            m |= 1 << i
                    if not m or not (0 <= c < self.w and 0 <= r < self.h):
                        continue
                    if under is None:
                        self.px[r * 2][c] = self.px[r * 2 + 1][c] = self.bg
                        self.solid[r * 2][c] = self.solid[r * 2 + 1][c] = 0
                        self.cuts.append((r, c, m, col))
                    else:
                        self.text(c, r, DOTS[m], under)
        if glow:
            self.glows.append((x, y, w, h, glow, radius, power))

    def apply_glow(self):
        """Light spilling off the slabs, onto everything that is not a slab."""
        W, H = self.w, self.h * 2
        acc = {}
        for x, y, w, h, col, R, k in self.glows:
            x2, y2 = x + w - 1, y + h - 1
            for yy in range(max(0, y - R), min(H, y2 + R + 1)):
                dy = y - yy if yy < y else yy - y2 if yy > y2 else 0
                sol = self.solid[yy]
                for xx in range(max(0, x - R), min(W, x2 + R + 1)):
                    if sol[xx]:
                        continue
                    dx = x - xx if xx < x else xx - x2 if xx > x2 else 0
                    t = 1 - (dx * dx + dy * dy) ** 0.5 / R
                    if t > 0:
                        t *= t * k
                        a = acc.get((yy, xx))
                        if a is None:
                            acc[yy, xx] = [col[0] * t, col[1] * t, col[2] * t]
                        else:
                            a[0] += col[0] * t
                            a[1] += col[1] * t
                            a[2] += col[2] * t
        for (yy, xx), a in acc.items():
            p = self.px[yy][xx]
            # Screen, not add: overlapping spill saturates instead of clipping.
            self.px[yy][xx] = tuple(
                int(255 - (255 - p[i]) * (255 - min(255, a[i])) / 255)
                for i in range(3))
        for r, c, m, col in self.cuts:
            self.text(c, r, DOTS[m], self.px[r * 2][c])
            self.px[r * 2][c] = self.px[r * 2 + 1][c] = col

    def bitmap(self, x, y, rows, col):
        for j, row in enumerate(rows):
            if 0 <= y + j < self.h * 2:
                line = self.px[y + j]
                for i, bit in enumerate(row):
                    if bit != ' ' and 0 <= x + i < self.w:
                        line[x + i] = col

    # -- glyph layer: x, y in cells ------------------------------------------

    def text(self, x, y, s, col, level=TEXT):
        if not 0 <= y < self.h:
            return
        ch, fg, lv = self.ch[y], self.fg[y], self.lv[y]
        for i, c in enumerate(s):
            if 0 <= x + i < self.w:
                ch[x + i] = c
                fg[x + i] = col
                lv[x + i] = level

    def blank(self, x, y, w=1):
        if 0 <= y < self.h:
            for i in range(max(0, x), min(self.w, x + w)):
                self.ch[y][i] = None
                self.lv[y][i] = 0

    def frame(self, x, y, w, h, col):
        self.text(x, y, '┌' + '─' * (w - 2) + '┐', col)
        self.text(x, y + h - 1, '└' + '─' * (w - 2) + '┘', col)
        for j in range(y + 1, y + h - 1):
            self.text(x, j, '│', col)
            self.text(x + w - 1, j, '│', col)

    # -- dots: x, y in dots, two to a pixel each way -------------------------

    def dot(self, x, y, level, col, glow=False):
        cx, cy = x >> 1, y >> 2
        if not (0 <= cx < self.w and 0 <= cy < self.h):
            return
        cur = self.lv[cy][cx]
        if level < cur:
            return
        bit = 1 << ((y & 3) * 2 + (x & 1))
        if level == cur:
            bit |= MASK[self.ch[cy][cx]]
        self.ch[cy][cx] = DOTS[bit]
        self.fg[cy][cx] = col
        self.lv[cy][cx] = level
        if glow:
            self.hot[cx, cy * 2 + ((y & 3) >> 1)] = 1

    def line(self, x0, y0, x1, y1, level, col, glow=False, thick=False):
        n = max(1, math.ceil(max(abs(x1 - x0), abs(y1 - y0))))
        sx, sy = (x1 - x0) / n, (y1 - y0) / n
        steep = abs(sy) > abs(sx)
        for i in range(n + 1):
            x, y = int(x0 + sx * i + 0.5), int(y0 + sy * i + 0.5)
            self.dot(x, y, level, col, glow)
            if thick:
                self.dot(x + steep, y + (not steep), level, col)

    def bloom(self, col, k=0.10):
        """Glow around the curves drawn with glow=True."""
        acc = {}
        for (x, y) in self.hot:
            for dx, dy, f in BLOOM:
                p = (x + dx, y + dy)
                acc[p] = acc.get(p, 0.0) + f
        W, H = self.w, self.h * 2
        for (x, y), v in acc.items():
            if 0 <= x < W and 0 <= y < H and not self.solid[y][x]:
                self.px[y][x] = mix(self.px[y][x], col, min(0.5, v * k))
        self.hot = {}

    def tint(self, x, y, w, h, col, t):
        for yy in range(max(0, y), min(self.h, y + h)):
            fg = self.fg[yy]
            for xx in range(max(0, x), min(self.w, x + w)):
                if fg[xx] is not None:
                    fg[xx] = mix(fg[xx], col, t)
                self.px[yy * 2][xx] = mix(self.px[yy * 2][xx], col, t)
                self.px[yy * 2 + 1][xx] = mix(self.px[yy * 2 + 1][xx], col, t)


BLOOM = [(dx, dy, 1 - (dx * dx + dy * dy) ** 0.5 / 3.2)
         for dx in range(-3, 4) for dy in range(-3, 4)
         if (dx * dx + dy * dy) ** 0.5 < 3.2]


def emit(cv, prev):
    """The cells that differ from prev, as one string. Whole rows are compared
    first, because that comparison runs in C and most rows have not moved."""
    out = []
    lf = lb = None
    for r in range(cv.h):
        ch, fg, a, b = cv.ch[r], cv.fg[r], cv.px[r * 2], cv.px[r * 2 + 1]
        if prev is not None:
            pch, pfg = prev.ch[r], prev.fg[r]
            pa, pb = prev.px[r * 2], prev.px[r * 2 + 1]
            if ch == pch and a == pa and b == pb and fg == pfg:
                continue
        at = -1
        for c in range(cv.w):
            g, t, u = ch[c], a[c], b[c]
            if (prev is not None and g == pch[c] and t == pa[c]
                    and u == pb[c] and (g is None or fg[c] == pfg[c])):
                continue
            if at != c:
                out.append('\x1b[%d;%dH' % (r + 1, c + 1))
            at = c + 1
            if g is None:
                if t == u:
                    g, f = ' ', lf
                else:
                    g, f = '▀', t
            else:
                f = fg[c]
                if t != u:
                    u = ((t[0] + u[0]) >> 1, (t[1] + u[1]) >> 1,
                         (t[2] + u[2]) >> 1)
            if f != lf:
                out.append('\x1b[38;2;%d;%d;%dm' % f)
                lf = f
            if u != lb:
                out.append('\x1b[48;2;%d;%d;%dm' % u)
                lb = u
            out.append(g)
    return ''.join(out)
