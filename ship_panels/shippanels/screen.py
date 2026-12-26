"""The panel: where every module sits, and how each one draws itself.

A module is a rectangle in cells with two halves. fixed() is drawn once per
layout and kept; live() is drawn over a copy of that every frame.
"""
import math
import os
import platform
import time

from .canvas import HALFTONE, Canvas, mix
from .font import pinwheel, word

EIGHTH = ' ▏▎▍▌▋▊▊▊'


def rate(v):
    for unit in ('B', 'K', 'M', 'G'):
        if v < 1000 or unit == 'G':
            return ('%.1f%s' if v < 10 and unit != 'B' else '%.0f%s') % (v, unit)
        v /= 1024


def logscale(v, top=1e9):
    """1 KB/s to 1 GB/s on a log scale: links idle at 0.001% of capacity."""
    return max(0.0, min(1.0, math.log10(max(v, 1e3) / 1e3)
                        / math.log10(top / 1e3)))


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


def bar(cv, T, x, y, w, v, col=None):
    """A segmented bar, one segment per cell, in a dark track."""
    cv.rect(x, y * 2, w, 2, T.ink, True)
    if v is None:
        cv.text(x + 1, y, 'NO SIGNAL'[:w - 1], T.inkdim)
        return
    n = max(0.0, min(1.0, v)) * w
    full = int(n)
    s = '▊' * full
    if full < w:
        s += EIGHTH[int((n - full) * 8)]
    cv.text(x, y, s, col or T.pale)


class Banks(Module):
    """Two banks of four gauges on a tall slab."""

    def rows(self, S):
        g = S.gpu
        ratio = lambda a, b: g[a] / g[b] if g.get(a) and g.get(b) else None
        fan = g.get('fan')
        return (('GPU', g.get('load')), ('VRAM', ratio('used', 'total')),
                ('PWR', ratio('watts', 'limit')),
                ('FAN', fan / 100 if fan is not None else None),
                ('CPU', S.cpu), ('RAM', S.mem), ('SWAP', S.swap),
                ('ROOT', S.root))

    def place(self):
        """Row of each gauge and title, closing up when height is short."""
        step = 3 if self.h >= 32 else 2 if self.h >= 20 else 1
        a = 1 if self.h >= 12 else 0
        out, y = [], self.y + a
        titles = []
        for b in range(2):
            titles.append(y)
            y += step
            for _ in range(4):
                out.append(y)
                y += step
            if step == 2 and self.h >= 23:
                y += 1
        return titles, out, step

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        cv.slab(x, y * 2, w, h * 2, T.slab, 6 if h >= 24 else 4 if h >= 22 else 0,
                glow=T.glow)
        titles, rows, step = self.place()
        cv.text(x + 1, titles[0], 'BANK 100  GRAPHICS'[:w - 2], T.ink)
        cv.text(x + 1, titles[1], 'BANK 200  SYSTEM'[:w - 2], T.ink)
        for r in rows:
            cv.rect(x + 1, r * 2, 6, 2, T.ink, True)
            if step > 1 and r - 1 not in titles:
                cv.text(x + 8, r - 1, ('╷ ' * w)[:w - 9], T.inkdim)
        if self.y + h - 2 > rows[-1]:
            for j in range(2):
                cv.text(x + 1, y + h - 2 + j, '▪▪▪', T.ink)
            cv.text(x + 6, y + h - 1, platform.machine().upper(), T.ink)

    def live(self, cv, T, S, E):
        x, w = self.x, self.w
        _, rows, _ = self.place()
        for r, (name, v) in zip(rows, self.rows(S)):
            v = E(name, v)
            alarm = v is not None and v > 0.92
            cv.text(x + 2, r, name, T.white)
            bar(cv, T, x + 8, r, w - 14, v, T.hot if alarm else None)
            if v is not None:
                cv.text(x + w - 5, r, '%3d%%' % round(v * 100), T.ink)


def polyline(cv, pts, level, col, glow=False, thick=False):
    last = None
    for p in pts:
        if p is not None and last is not None:
            cv.line(last[0], last[1], p[0], p[1], level, col, glow, thick)
        last = p


class Trend(Module):
    """CPU and GPU load. The window opens with the history it has, so the
    chart is full from the start, and the labels say how long it is."""

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        cv.frame(x, y, w - 4, h, T.line)
        iw, ih = w - 6, h - 2
        for i in range(1, 4):
            c = x + 1 + iw * i // 4
            for j in range(ih):
                cv.text(c, y + 1 + j, '│', T.grid, 0)
        for i in range(1, 4):
            r = y + 1 + ih * i // 4
            cv.text(x + 1, r, '─' * iw, T.grid, 0)
            for k in range(1, 4):
                cv.text(x + 1 + iw * k // 4, r, '┼', T.grid, 0)
        cv.text(x + 2, y, ' LOAD % ', T.white)

    def live(self, cv, T, S, E):
        x, y, h, iw = self.x, self.y, self.h, self.w - 6
        hist = list(S.hist)
        if len(hist) < 3:
            return
        now = hist[-1][0]
        span = max(8.0, now - hist[0][0])
        dw, dh = iw * 2, (h - 2) * 4
        most = max(max(r[1], r[2] or 0) for r in hist)
        top = E('trend', next((s for s in (0.25, 0.5) if most < s * 0.92), 1),
                0.4, None)
        for i in range(5):
            cv.text(x + self.w - 3, y + round((h - 1) * i / 4),
                    '%-3d' % round(top * (100 - 25 * i)), T.text)
        for idx, lvl, col in ((2, 2, T.mid), (1, 3, T.white)):
            pts, s = [], None
            for rec in hist:
                if rec[idx] is None:
                    pts.append(None)
                    continue
                s = rec[idx] if s is None else s + (rec[idx] - s) * 0.35
                pts.append(((x + 1) * 2 + (1 - (now - rec[0]) / span) * (dw - 1),
                            (y + 1) * 4 + max(0, 1 - s / top) * (dh - 2)))
            polyline(cv, pts, lvl, col, lvl == 3, True)
        for i in range(1, 4):
            cv.text(x + iw * i // 4, y + h - 1,
                    '%d' % -round(span * (1 - i / 4)), T.text)
        cv.text(x + 1, y + h - 1, '%ds' % -round(span), T.text)
        if iw > 26:
            cv.text(x + iw - 11, y, ' CPU ', T.white)
            cv.text(x + iw - 6, y, '━', T.white)
            cv.text(x + iw - 5, y, ' GPU ', T.mid)
            cv.text(x + iw, y, '━', T.mid)


def card(cv, T, x, y, w, h, s, lines):
    """A pale card: big lettering, small print, halftone foot, cut corner."""
    rows = word(s, w, h * 2 - 5)
    top = y + (len(rows) + 2) // 2
    foot = max(1, (h - (top - y)) // 3)
    cv.rect(x, y * 2, w, h * 2, T.pale)
    for r in range(y + h - foot, y + h):
        cv.text(x, r, HALFTONE * w, T.slab)
    cut = 4 if foot > 1 and w > 6 else 2
    cv.slab(x, (y + h) * 2 - 2, w, 2, T.pale, cut, T.well)
    cv.bitmap(x + (w > len(rows[0])), y * 2 + 1, rows, T.ink)
    for i, l in enumerate(lines):
        if top + i < y + h - foot:
            cv.text(x + (w > len(l)), top + i, l[:w], T.inkdim if i else T.ink)


class Cards(Module):
    """Two-tone slab: a gauge on top, a title strip, then a rack of cards."""
    glow_power = 0.5

    def split(self):
        ch = max(5, self.h * 9 // 20)
        return self.h - ch - 3, ch

    def rack(self, cv, T, texts, lines, foot=0):
        """texts share the width in proportion to their length."""
        top, ch = self.split()
        x, y, w = self.x, self.y + top + 2, self.w
        h = self.h - top - 2 - foot
        cv.rect(x, y * 2, w, h * 2, T.slab, True)
        cv.rect(x + 1, y * 2, w - 2, h * 2 - 1, T.well, True)
        room = w - 3 - len(texts)
        total = sum(len(t) for t in texts)
        cx, used = x + 2, 0
        for t, l in zip(texts, lines):
            used += len(t)
            end = x + 2 + room * used // total + texts.index(t)
            cw = end - cx
            card(cv, T, cx, y, max(3, cw), h - 1, t, l)
            cx = end + 1

    def base(self, cv, T, title, sub, foot=0):
        top, _ = self.split()
        cv.slab(self.x, self.y * 2, self.w, self.h * 2, T.slab, glow=T.glow)
        cv.rect(self.x, (self.y + top) * 2, self.w, 4, T.pale, True)
        if foot:
            cv.slab(self.x, (self.y + self.h - foot) * 2, self.w, foot * 2,
                    T.pale, 4 if foot > 1 else 2)
        cv.text(self.x + 1, self.y + top, title[:self.w - 4], T.ink)
        cv.text(self.x + 1, self.y + top + 1, sub[:self.w - 4], T.ink)
        cv.text(self.x + self.w - 3, self.y + top, '⇅', T.ink)

    def gauge(self, cv, T, y, name, v, value):
        x, w = self.x + 2, self.w - 4
        cv.text(x, y, name, T.ink)
        cv.text(x + w - len(value), y, value, T.ink)
        cv.text(x, y + 1, '━' * w, T.ink)
        cv.text(x, y + 1, '━' * round(max(0, min(1, v)) * w), T.white)


class Load(Cards):
    def fixed(self, cv, T, S):
        self.base(cv, T, 'LOAD AVERAGE', '1M 5M 15M')

    def live(self, cv, T, S, E):
        top, _ = self.split()
        v = S.load[0] / S.threads
        self.gauge(cv, T, self.y + max(0, (top - 1) // 2), 'CAPACITY', E('la', v),
                   '%d%%' % round(v * 100))
        self.rack(cv, T, 'ABC', [('%.2f' % l, m) for l, m in
                                 zip(S.load, ('1M', '5M', '15M'))])


class Gpu(Cards):
    def fixed(self, cv, T, S):
        self.base(cv, T, '', '')
        top, _ = self.split()
        if top >= 3:
            n = min(20, top * 4)
            for i, j in pinwheel(n):
                cv.dot((self.x + self.w - 1) * 2 - n + i, self.y * 4 + j, 1,
                       T.white)

    def live(self, cv, T, S, E):
        top, _ = self.split()
        g = S.gpu
        name = g.get('name', 'NO GPU').replace('NVIDIA ', '').upper()
        name = name.replace('GEFORCE ', '')
        cv.text(self.x + 1, self.y, 'UNIT', T.ink)
        if g.get('temp') is not None:
            cv.text(self.x + 1, self.y + 1, '%d°C' % g['temp'], T.ink)
        cv.text(self.x + 1, self.y + top, name[:self.w - 4], T.ink)
        if g.get('watts') is not None:
            cv.text(self.x + 1, self.y + top + 1, '%d W' % g['watts'], T.ink)
        clk = g.get('clock')
        vram = g.get('used')
        self.rack(cv, T, ['GPU'], [(
            '%d MHZ' % clk if clk is not None else 'NO SIGNAL',
            '%.1f GB' % (vram / 1024) if vram is not None else '')])


class Link(Cards):
    """Network in and out over the uptime counter."""

    def fixed(self, cv, T, S):
        self.foot = 2 if self.h >= 18 else 1
        self.base(cv, T, 'UPTIME', platform.system().upper(), self.foot)

    def live(self, cv, T, S, E):
        top, _ = self.split()
        y = self.y
        cv.text(self.x + 1, y, 'DATA LINK', T.ink)
        a = max(1, top // 4)
        self.gauge(cv, T, y + a, 'DOWN', E('rx', logscale(S.rx)),
                   rate(S.rx) + '/S')
        if top >= 5:
            self.gauge(cv, T, y + max(a + 2, top * 5 // 8), 'UP',
                       E('tx', logscale(S.tx)), rate(S.tx) + '/S')
        up = int(S.uptime)
        d, hh, mm = up // 86400, up // 3600 % 24, up // 60 % 60
        self.uptime_rack(cv, T, ('%02d' % d, '%02d' % hh, '%02d' % mm),
                         self.foot)
        cv.text(self.x + 1, y + self.h - 1, 'PROC %05d' % S.nproc, T.ink)
        if S.born and self.w > 22:
            cv.text(self.x + 12, y + self.h - 1, '+%d' % S.born, T.ink)

    def uptime_rack(self, cv, T, t, foot):
        top, _ = self.split()
        x, y, w = self.x, self.y + top + 2, self.w
        h = self.h - top - 2 - foot
        cv.rect(x + 1, y * 2, w - 2, h * 2 - 1, T.well, True)
        cx = x + 1
        for i, (s, l) in enumerate(zip(t, ('DAYS', 'HRS', 'MIN'))):
            end = x + (w - 1) * (i + 1) // 3
            card(cv, T, cx, y, end - cx, h - 1, s, (l,))
            cx = end + 1


class Phase(Module):
    """CPU load against CPU temperature, leaving a trail."""

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        cv.frame(x, y, w, h, T.line)
        cv.line((x + 1) * 2, (y + h - 1) * 4 - 1, (x + w - 1) * 2 - 1,
                (y + 1) * 4, 1, T.grid)
        cv.text(x + 2, y, ' TEMP ', T.white)
        cv.text(x + w - 7, y + h - 1, ' LOAD ', T.white)

    def live(self, cv, T, S, E):
        x, y, w, h = self.x, self.y, self.w, self.h
        if S.cpu_temp is None:
            cv.text(x + 2, y + h // 2, 'NO SIGNAL'[:w - 3], T.mid)
            return
        dw, dh = (w - 2) * 2 - 1, (h - 2) * 4 - 1

        def at(load, temp):
            t = max(0.0, min(1.0, (temp - 30) / 65))
            return (x + 1) * 2 + load * dw, (y + 1) * 4 + (1 - t) * dh

        hist = [r for r in S.hist if r[3] is not None][-160:]
        sm, st, pts = None, None, []
        for r in hist:
            sm = r[1] if sm is None else sm + (r[1] - sm) * 0.25
            st = r[3] if st is None else st + (r[3] - st) * 0.12
            pts.append(at(sm, st))
        polyline(cv, pts[:-40], 2, T.mid)
        polyline(cv, pts[-41:], 3, T.text, True)
        if not pts:
            return
        px, py = (E('phx', pts[-1][0], 0.2, None),
                  E('phy', pts[-1][1], 0.2, None))
        cx, cy = int(px) >> 1, int(py) >> 2
        for i in range(1, w - 1):
            if abs(x + i - cx) in (2, 3):
                cv.text(x + i, cy, '─', T.white)
        for d in (-1, 1):
            if y < cy + d < y + h - 1:
                cv.text(cx, cy + d, '│', T.white)
        cv.text(cx, cy, '■', T.white)
        cv.text(x + 2, y + 1, '%d°C' % S.cpu_temp, T.text)


class Clocks(Module):
    """Clock of every thread as a candle: range over 5 s, bright at now."""
    low = 9.0

    def cols(self, n):
        iw = self.w - 7
        return [self.x + 5 + int((i + 0.5) * iw / n) for i in range(n)]

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        cv.frame(x, y, w, h, T.line)
        cols = self.cols(S.threads)
        for i in range(4):
            r = y + 2 + round((h - 5) * i / 3)
            cv.text(x + 5, r, '─' * (w - 7), T.line if i in (0, 3) else T.grid)
        for c in cols:
            for r in range(y + 2, y + h - 2):
                cv.text(c, r, '┼' if cv.ch[r][c] == '─' else '│', T.grid)
        gap = cols[1] - cols[0] if len(cols) > 1 else 9
        step = 1 if gap >= 3 else 2 if gap >= 2 else 4
        for i, c in enumerate(cols):
            if i % step == 0:
                cv.text(c - (i > 9), y + h - 2, '%d' % i, T.text)
        cv.rect(x + 1, y * 2, 10, 2, T.pale, True)
        cv.text(x + 1, y, '  CLOCKS  ', T.ink)
        cv.text(x + w - 13, y + 1 if h > 9 else y, 'THREAD / GHZ', T.white)

    def live(self, cv, T, S, E):
        if not S.fmax:
            return
        y0, span = (self.y + 2) * 2, (self.h - 5) * 2
        recent = list(S.freqs)
        # The axis starts under the slowest clock seen, in half GHz steps.
        low = min((f for v in recent for f in v if f), default=0)
        self.low = min(self.low, int(low * 2) / 2)
        base = E('base', self.low, 0.4, None)
        for i in range(4):
            cv.text(self.x + 1, self.y + 2 + round((self.h - 5) * i / 3),
                    '%.1f' % (S.fmax - (S.fmax - base) * i / 3), T.text)
        for i, c in enumerate(self.cols(S.threads)):
            v = [f[i] for f in recent if f[i]]
            if not v:
                continue
            row = lambda f: y0 + round(min(1, max(0, (S.fmax - f) / (S.fmax - base))) * span)
            a, b = row(max(v)), row(min(v))
            now = round(E(('f', i), row(v[-1]), 0.12, None))
            now = max(a, min(b, now))
            for r in range(min(a, now - 1) // 2, max(b, now + 1) // 2 + 1):
                cv.blank(c, r)
            cv.rect(c, a, 1, b - a + 1, T.mid)
            cv.rect(c, now - 1, 1, 3, T.white)


class Lamps(Module):
    """A column of buttons, lit when the thing they name is active."""

    def __init__(self, x, y, w, h, source):
        super().__init__(x, y, w, h)
        self.source = source

    def live(self, cv, T, S, E):
        items = self.source(S)
        step = 3 if len(items) * 3 <= self.h + 1 else 2
        items = items[:(self.h + 1) // step]
        for i, (name, on, alarm) in enumerate(items):
            y = self.y + i * step
            g = E(('lamp', self.source.__name__, name), 1.0 if on else 0.0, 0.12)
            if g > 0.06:
                col = mix(T.bg, T.red if alarm else T.slab, g)
                cv.rect(self.x, y * 2, self.w, 3 if step == 3 else 2, col)
            fg = mix(T.mid, T.white if alarm else T.ink, min(1, g * 1.4))
            cv.text(self.x + max(0, (self.w - len(name)) // 2), y,
                    name[:self.w], fg)


def status(S):
    g = S.gpu
    vram = g['used'] / g['total'] if g.get('used') and g.get('total') else 0
    hottest = S.temps[0][0] if S.temps else 0
    return (('NET', S.rx + S.tx > 2e4, False),
            ('GPU', (g.get('load') or 0) > 0.1, False),
            ('VRAM', vram > 0.5, vram > 0.95),
            ('SWAP', (S.swap or 0) > 0.02, (S.swap or 0) > 0.8),
            ('HOT', hottest >= 80, hottest >= 90))


def short(k):
    return k.upper().replace('NVME', 'NV').replace('N1', '')


def drives(S):
    return [(short(k), sum(S.disks.get(k, (0, 0))) > 0, False)
            for k in S.drives]


class Procs(Module):
    """Busiest programs. Each tile is a step up in load."""
    STEPS = (0.002, 0.03, 0.15, 0.5, 1.0)

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        cv.frame(x, y, w, h, T.line)
        self.tiles = 5 if w >= 38 else 4 if w >= 34 else 3
        self.split = w - 2 - self.tiles * 3
        for r in range(y + 1, y + h - 1):
            cv.text(x + self.split, r, '│', T.grid)
        if h >= 14:
            for r in range(y + 2, y + h - 1, 2):
                cv.text(x + 1, r, '─' * (w - 2), T.grid)
                cv.text(x + self.split, r, '┼', T.grid)
        cv.text(x + 2, y, ' PROCESS ', T.white)

    def live(self, cv, T, S, E):
        step = 2 if self.h >= 14 else 1
        rows = range(self.y + 1, self.y + self.h - 1, step)
        for r, (use, name) in zip(rows, S.procs):
            pct = '%3d' % round(use * 100)
            room = self.split - 6
            cv.text(self.x + 1, r, name.upper()[:room], T.white)
            cv.text(self.x + self.split - 4, r, pct, T.text)
            steps = self.STEPS if self.tiles == 5 else self.STEPS[1:]
            n = max(1, sum(use >= s for s in steps[:self.tiles]))
            for i in range(n):
                tx = self.x + self.w - 1 - (i + 1) * 3
                cv.rect(tx, r * 2, 2, step, T.red if use >= 4 else T.slab)
                if step == 2:
                    cv.text(tx + 1, r, '▖', T.inkdim)


class Lobes(Module):
    """Load per thread as an antenna pattern, sibling threads mirrored.

    Radius is auto-ranged, because a desktop at rest would otherwise be a dot;
    the range in force is printed beside the plot.
    """
    STEP = 180

    def geometry(self):
        side = 13 if self.w - self.h * 2 >= 12 else 0
        self.side = side
        # px units: one cell wide, half a cell high, so circles are round
        self.R = min((self.w - side) / 2 - 5, self.h - 3.5)
        self.cx = self.x + side * 0.75 + (self.w - side * 0.75) / 2
        self.cy = self.y * 2 + self.h

    def polar(self, a, r):
        return (self.cx + math.sin(a) * r) * 2, (self.cy - math.cos(a) * r) * 2

    def ring(self, cv, r, col, lvl, a0=0.0, a1=math.tau):
        n = max(12, int(r * 2 * (a1 - a0) * 1.3))
        for i in range(n + 1):
            x, y = self.polar(a0 + (a1 - a0) * i / n, r)
            cv.dot(int(x), int(y), lvl, col)

    def fixed(self, cv, T, S):
        self.geometry()
        R, n = self.R, S.threads
        rings = 6 if R > 18 else 3
        faint = mix(T.bg, T.grid, 0.75)
        for i in range(1, rings + 1):
            edge = i == rings
            self.ring(cv, R * i / rings, T.mid if edge else faint, 1)
        spokes = 24 if R > 24 else 12
        for i in range(spokes):
            a = math.tau * i / spokes
            p, q = self.polar(a, R / rings), self.polar(a, R)
            cv.line(p[0], p[1], q[0], q[1], 1, faint)
        for a in (0.25, 0.75):
            p, q = self.polar(0, 0), self.polar(math.tau * a, R)
            cv.line(p[0], p[1], q[0], q[1], 1, T.mid)
        for s in (1, -1):
            for k in (0.25, 0.75):
                m = s * k * math.pi
                self.ring(cv, R + 4.6, T.line, 2, m - 0.42, m + 0.42)
        skip = 1 if R * math.tau / n > 4.5 else 2
        for slot, th in enumerate(S.order):
            if slot % skip:
                continue
            a = math.tau * (slot + 0.5) / n
            x, y = self.polar(a, R + 2.4)
            s = '%d' % th
            cv.text(int(x / 2 - len(s) / 2 + 0.5), int(y) // 4, s, T.mid)

        # how much each angle hears from each slot, precomputed
        self.lobe = []
        width = max(math.tau / n * 1.5, 0.3)
        for i in range(self.STEP):
            a = math.tau * i / self.STEP
            w = []
            for slot in range(n):
                d = abs((a - math.tau * (slot + 0.5) / n + math.pi)
                        % math.tau - math.pi)
                if d < width:
                    w.append((slot, math.cos(d / width * math.pi / 2) ** 2))
            self.lobe.append(w)

    def trace(self, vals, scale):
        out = []
        for i, w in enumerate(self.lobe):
            r = (sum(vals[s] * k for s, k in w)
                 / max(1e-6, sum(k for _, k in w)) / scale)
            out.append(self.polar(math.tau * i / self.STEP,
                                  max(0.02, min(1.0, r)) * self.R))
        out.append(out[0])
        return out

    def live(self, cv, T, S, E):
        n = S.threads
        now = [E(('c', t), S.cores[t], 0.35) for t in S.order]
        avg = [E(('a', t), S.cores[t], 2.5) for t in S.order]
        want = next(s for s in (0.1, 0.25, 0.5, 1.0)
                    if max(avg + now) <= s or s == 1.0)
        scale = E('range', want, 0.8) or want
        scale = max(scale, 0.05)

        # single petals of the busiest threads, behind the envelopes
        half = max(math.tau / n * 1.5, 0.3)
        for s in sorted(range(n), key=lambda i: -avg[i])[:6]:
            r = min(1.0, avg[s] / scale) * self.R
            if r < self.R * 0.12:
                continue
            mid = math.tau * (s + 0.5) / n
            pts = [self.polar(mid + half * k / 12,
                              r * math.cos(k / 12 * math.pi / 2) ** 0.8)
                   for k in range(-11, 12)]
            polyline(cv, pts, 2, T.line)
        polyline(cv, self.trace(now, scale), 3, T.white, True, True)

        if self.side:
            self.block(cv, T, S, want)
        else:
            cv.text(self.x, self.y, 'RNG %d%%' % (want * 100), T.text)

    def block(self, cv, T, S, want):
        """The one warm thing on the screen: whatever is running hottest."""
        x, y, w = self.x + 1, self.y + 1, 12
        if S.temps:
            t, name = S.temps[0]
            col = T.red if t >= 85 else T.hot
            h = min(8, self.h - 6)
            for r in range(y + 6, y + h):
                cv.text(x, r, '╱' * w, T.ink)
            cv.rect(x, y * 2, w, h * 2, col)
            cv.slab(x, (y + h) * 2 - 4, w, 4, col, 4, T.bg)
            cv.text(x + 1, y, 'HOTTEST', T.ink)
            rows = word('%d' % t, 9, 7)
            cv.bitmap(x + 1, y * 2 + 3, rows, T.ink)
            cv.text(x + w - 3, y + 5, '°C', T.ink)
            cv.text(x + 1, y + 5, name[:w - 5], T.ink)
            for i, (t, name) in enumerate(S.temps[1:5]):
                r = y + h + 1 + i
                if r < self.y + self.h - 4 and self.side:
                    cv.text(x, r, '%-8s%3d' % (name[:8], t), T.text)
        cv.text(x, self.y + self.h - 2, 'RANGE', T.mid)
        cv.text(x + 6, self.y + self.h - 2, '%d%%' % (want * 100), T.white)


class Foot(Module):
    """The strip of tags along the bottom."""

    def tags(self):
        r = platform.release().split('-')[0]
        return 'LINUX ' + r, time.strftime('%Y-%m-%d'), time.strftime('%H:%M:%S')

    def fixed(self, cv, T, S):
        pass

    def live(self, cv, T, S, E):
        x, y = self.x, self.y
        for t in self.tags():
            if x + len(t) + 2 > self.x + self.w - 22:
                break
            cv.rect(x, y * 2, len(t) + 2, 2, T.slab)
            cv.text(x + 1, y, t, T.ink)
            x += len(t) + 3
        s = 'DISK R %s W %s' % (
            rate(sum(v[0] for v in S.disks.values())),
            rate(sum(v[1] for v in S.disks.values())))
        cv.text(self.x + self.w - len(s) - 3, y, s, T.text)
        cv.text(self.x + self.w - 1, y, '✕', T.white)


# -- layout ------------------------------------------------------------------

MIN_W, MIN_H = 64, 20


class Panel:
    page = 0

    def __init__(self, W, H, layout=None, tag='7C'):
        self.gap = None         # (row, height) of a break between two screens
        self.W, self.H, self.tag = W, H, tag
        self.framed = W >= 104 and H >= 40
        if self.framed:
            sh = H - 8
            sw = min(W - 12, int(sh * 3.3))
            self.sx, self.sy = (W - sw) // 2, 3
        else:
            sh, sw = H - 2, W - 4
            self.sx, self.sy = 2, 1
        self.sw, self.sh = sw, sh
        if layout:
            self.modules = layout(self.sx, self.sy, sw, sh, self)
        else:
            self.modules = self.full() if self.framed else self.compact()

    def full(self):
        X, Y, W, H = self.sx, self.sy, self.sw, self.sh
        a = max(24, W * 23 // 100)
        b = max(20, W * 20 // 100)
        c = max(7, W * 65 // 1000)
        xb, xc = X + a + 1, X + a + b + 2
        xd = xc + c + 1
        wd = X + W - xd
        t1 = max(10, H * 24 // 100)
        t2 = max(9, H * 24 // 100)
        y2 = Y + t1
        y3 = y2 + t2 + 1
        h3 = Y + H - 2 - y3
        wg = max(13, wd * 30 // 100)
        wl = max(18, wd * 36 // 100)
        xl = X + W - wg - 1 - wl
        return [
            Banks(X, Y, a, t1 + t2),
            Trend(xb, Y, xl - 1 - xb, t1),
            Load(xl, Y, wl, t1),
            Gpu(X + W - wg, Y, wg, t1),
            Phase(xb, y2, b, t2),
            Lamps(xc, y2, c, t2, status),
            Clocks(xd, y2, wd, t2),
            Link(X, y3, a, Y + H - y3),
            Procs(xb, y3, b, h3 + 1),
            Lamps(xc, y3, c, h3, drives),
            Lobes(xd, y3, wd, h3 + 1),
            Foot(xb, Y + H - 1, X + W - xb, 1),
        ]

    def compact(self):
        X, Y, W, H = self.sx, self.sy, self.sw, self.sh
        a = 26
        r = min(W - a - 1, max(30, (H - 1) * 2))
        m = W - a - r - 2
        hb = min(H, 12 if H < 30 else 22)
        out = [Banks(X, Y, a, hb)]
        if H - hb >= 6:
            out.append(Procs(X, Y + hb, a, H - hb))
        if m >= 24:
            t = (H - 1) // 2
            out += [Trend(X + a + 1, Y, m, t),
                    Clocks(X + a + 1, Y + t, m, H - 1 - t)]
            r = W - a - m - 2
        else:
            r = W - a - 1
        out += [Lobes(X + W - r, Y, r, H - 1),
                Foot(X + a + 1, Y + H - 1, W - a - 1, 1)]
        return out

    def build(self, T, S, upto=None):
        """The still half of the picture, with the first `upto` modules on."""
        cv = Canvas(self.W, self.H, T.hull)
        cv.bg = T.bg
        if self.framed:
            self.console(cv, T)
        cv.rect(self.sx - 2, self.sy * 2 - 2, self.sw + 4, self.sh * 2 + 4, T.bg)
        if self.gap:
            self.divide(cv, T)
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
        """Hull between two screens on one station, with the keys on it."""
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
        if self.gap:
            y = self.gap[0] + 1
        return [(self.sx + w * (i + 1) // 9 - 3, y) for i in range(8)]

    def lamps(self, cv, T, pressed, page=0):
        if not self.framed:
            return
        for i, (x, y) in enumerate(self.keys()):
            if pressed is None:
                cv.slab(x, y * 2 + 1, 6, 2, T.lamp, glow=T.lampglow, radius=5,
                        power=0.6)
                cv.text(x + 2, y + 2, 'F%d' % (i + 1), T.print)
                if i == page:
                    cv.text(x + 5, y + 2, '★', T.lamp)
                if i in (6, 7):
                    cv.text(x + 5, y + 2, '▲▼'[i - 6], T.print)
            elif i in pressed:
                cv.rect(x, y * 2 + 1, 6, 2, T.lampglow)



