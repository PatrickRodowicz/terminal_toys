"""The other cyan screens: meters, schematic, tables."""
import math
import os
import platform

from .canvas import mix
from .screen import (Cards, Foot, Module, bar, logscale, rate,
                     short)
from .font import word

GB = 1024 ** 3


def size(b):
    for unit in ('B', 'K', 'M', 'G', 'T'):
        if b < 1000 or unit == 'T':
            return ('%.1f%s' if b < 10 and unit != 'B' else '%.0f%s') % (b, unit)
        b /= 1024


def count(v):
    for unit in ('', 'K', 'M'):
        if v < 1000 or unit == 'M':
            return ('%.1f%s' if v < 10 and unit else '%.0f%s') % (v, unit)
        v /= 1000


def ratio(a, b):
    return a / b if a is not None and b else None


def right(cv, x, y, s, col):
    """Text ending at column x."""
    cv.text(x - len(s) + 1, y, s, col)


# -- wiring --------------------------------------------------------------------

JOIN = dict(zip(range(16), ' │─└││┌├─┘─┴┐┤┬┼'))
STEP = {(0, -1): 1, (1, 0): 2, (0, 1): 4, (-1, 0): 8}


class Wires:
    """Right-angled lines, with pulses that travel at the rate carried."""

    def __init__(self):
        self.bits, self.runs, self.phase = {}, {}, {}

    def add(self, key, *pts):
        cells = [pts[0]]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            dx, dy = (x1 > x0) - (x1 < x0), (y1 > y0) - (y1 < y0)
            while (x0, y0) != (x1, y1):
                b = self.bits
                b[x0, y0] = b.get((x0, y0), 0) | STEP[dx, dy]
                x0, y0 = x0 + dx, y0 + dy
                b[x0, y0] = b.get((x0, y0), 0) | STEP[-dx, -dy]
                cells.append((x0, y0))
        self.runs[key] = cells

    def draw(self, cv, col):
        for (x, y), b in self.bits.items():
            cv.text(x, y, JOIN[b], col)

    def flow(self, cv, T, dt, key, level, back=False):
        """level 0..1 sets the speed. Nothing moves when nothing flows."""
        if not level or level <= 0:
            return
        cells = self.runs[key]
        if back:
            cells = cells[::-1]
        k = key, back
        p = self.phase[k] = (self.phase.get(k, 0) + dt * (3 + 30 * level)) % 12
        for i in range(int(p), len(cells) + 3, 12):
            for j, col in ((0, T.white), (1, T.pale), (2, T.line)):
                if 0 <= i - j < len(cells):
                    x, y = cells[i - j]
                    b = self.bits[x, y]
                    cv.text(x, y, '━' if b == 10 else '┃' if b == 5 else '■',
                            col)


def box(cv, T, x, y, w, h, title=None):
    cv.rect(x, y * 2, w, h * 2, T.bg)
    for r in range(y, y + h):
        cv.blank(x, r, w)
    cv.frame(x, y, w, h, T.line)
    if title:
        cv.slab(x, y * 2, w, 2, T.slab, glow=T.glow, radius=5, power=0.3)
        cv.text(x, y, (' ' + title).ljust(w)[:w], T.ink)


# -- F2: meters ----------------------------------------------------------------

class Heat(Module):
    """Every temperature in the machine, on the red block."""

    def fixed(self, cv, T, S):
        cut = 6 if self.h > 12 else 4
        cv.slab(self.x, self.y * 2, self.w, self.h * 2, T.red, cut,
                glow=T.red, radius=6, power=0.22)
        for r in range(self.y + len(S.temps) + 3, self.y + self.h - 3):
            cv.text(self.x, r, '╱' * self.w, T.ink)

    def live(self, cv, T, S, E):
        x, y, w = self.x, self.y, self.w
        cv.text(x + 1, y, 'TEMPERATURE °C'[:w - 1], T.ink)
        step = 2 if self.h >= len(S.temps) * 2 + 3 else 1
        rows = (self.h - 4) // step
        for i, (t, name) in enumerate(S.temps[:rows]):
            r = y + 2 + i * step
            cv.text(x + 1, r, name[:7], T.ink)
            n = w - 13
            v = E(('heat', name), min(1, t / 100))
            cv.rect(x + 9, r * 2, n, step, mix(T.red, T.ink, 0.3))
            cv.rect(x + 9, r * 2, round(n * v), step, T.ink)
            right(cv, x + w - 2, r, '%d' % t, T.ink)


class Tiles(Module):
    """A tile per drive, filled while it is moving data."""

    def fixed(self, cv, T, S):
        x, y, w = self.x, self.y, self.w
        cv.rect(x, y * 2, w, 2, T.slab, True)
        cv.text(x + 1, y, 'DRIVES', T.ink)
        right(cv, x + w - 2, y, '%d' % len(S.drives), T.ink)
        n = len(S.drives)
        self.cells = []
        if not n:
            return
        cols = max(1, min(w // 10, max(3, math.ceil(n / 3))))
        rows = math.ceil(n / cols)
        th = max(3, min(7, (self.h - 1) // rows))
        for i, d in enumerate(S.drives):
            c, r = i % cols, i // cols
            x0, x1 = x + w * c // cols, x + w * (c + 1) // cols
            if y + 1 + (r + 1) * th <= y + self.h:
                self.cells.append((d, x0, y + 1 + r * th, x1 - x0 - (
                    c < cols - 1), th))

    def live(self, cv, T, S, E):
        for d, x, y, w, h in self.cells:
            rd, wr = S.disks.get(d, (0, 0))
            g = E(('tile', d), 1.0 if rd + wr > 0 else 0.0, 0.15)
            cv.rect(x, y * 2, w, h * 2 - 1, mix(T.bg, T.slab, g))
            lit = g > 0.5
            ink = T.ink if lit else T.white
            if not lit:
                cv.frame(x, y, w, h, T.line)
            cv.text(x + 1, y + 1, short(d), ink)
            temp = S.drive_temp.get(d.split('n1')[0])
            if temp and w >= 11:
                right(cv, x + w - 2, y + 1, '%d°' % temp, ink)
            dim = T.ink if lit else T.text
            if h >= 5:
                cv.text(x + 1, y + 2, ('R ' + rate(rd))[:w - 2], dim)
                cv.text(x + 1, y + 3, ('W ' + rate(wr))[:w - 2], dim)
            elif h == 4:
                cv.text(x + 1, y + 2, rate(rd + wr)[:w - 2], dim)


class Memory(Cards):
    """Where the RAM is."""
    KEYS = (('PROGRAMS', 'AnonPages'), ('CACHE', 'Cached'), ('SHARED', 'Shmem'),
            ('KERNEL', 'Slab'), ('FREE', 'MemFree'))

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        foot = 3 if h >= 18 else 0
        cv.slab(x, y * 2, w, (h - foot) * 2, T.slab, 0 if foot else 6,
                glow=T.glow)
        cv.text(x + 1, y, 'MEMORY', T.ink)
        right(cv, x + w - 2, y, size(S.meminfo.get('MemTotal', 0) * 1024), T.ink)
        for r in range(y + h - foot, y + h):
            cv.text(x, r, '╱' * w, T.line)

    def live(self, cv, T, S, E):
        total = S.meminfo.get('MemTotal', 1)
        for i, (name, k) in enumerate(self.KEYS):
            r = self.y + 2 + i * (3 if self.h >= 20 else 2)
            if r + 1 >= self.y + self.h - (3 if self.h >= 18 else 0):
                break
            v = S.meminfo.get(k, 0)
            self.gauge(cv, T, r, name, E(('mem', k), v / total), size(v * 1024))


class Pressure(Module):
    """Share of time spent waiting for a resource, from /proc/pressure."""

    def fixed(self, cv, T, S):
        cv.slab(self.x, self.y * 2, self.w, self.h * 2, T.slab, 4, glow=T.glow)

    def live(self, cv, T, S, E):
        x, y, w, h = self.x, self.y, self.w, self.h
        cv.text(x + 1, y, 'WAITING %', T.ink)
        cw = (w - 2) // 3
        step = max(2, min(6, (h - 4) // 3))
        for i, k in enumerate(('cpu', 'memory', 'io')):
            cx = x + 1 + i * cw + (w - 2 - cw * 3) // 2
            cv.text(cx + 1, y + 2, ('CPU', 'MEM', 'I/O')[i], T.ink)
            for j, v in enumerate(S.psi.get(k, (None,) * 3)):
                r = y + 3 + j * step
                if r >= y + h - 1:
                    break
                cv.rect(cx, r * 2, cw - 1, 2, T.red if v and v >= 50 else T.ink)
                s = '--' if v is None else '%.1f' % v if v < 10 else '%.0f' % v
                right(cv, cx + cw - 2, r, s[:cw - 1], T.white)
                if step >= 3:
                    cv.text(cx, r + 1, ('10S', '60S', '5M')[j], T.inkdim)


class Meters(Module):
    """Tall stacked meters. The pointer on the scale is the recent peak."""

    def read(self, S):
        g = S.gpu
        return [('CPU', S.cpu, '%d%%'), ('GPU', g.get('load'), '%d%%'),
                ('RAM', S.mem, '%d%%'),
                ('VRAM', ratio(g.get('used'), g.get('total')), '%d%%'),
                ('SWAP', S.swap, '%d%%')]

    def slots(self):
        n = 6
        return [(self.x + 2 + (self.w - 4) * i // n,
                 (self.w - 4) // n) for i in range(n)]

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        cv.frame(x, y, w, h, T.line)
        cv.text(x + 2, y, ' LEVELS ', T.white)
        self.top, self.n = y + 3, h - 6
        for sx, sw in self.slots()[:5]:
            for j in range(self.n + 1):
                r = self.top + j
                major = round(j * 4 / self.n) != round((j - 1) * 4 / self.n) \
                    or j == 0
                cv.text(sx + 3, r, '├' if major else '│', T.line)
        for i in range(5):
            r = self.top + round(self.n * i / 4)
            for sx, sw in self.slots()[:5]:
                cv.text(sx, r, '%3d' % (100 - 25 * i), T.mid)

    def live(self, cv, T, S, E):
        slots = self.slots()
        for (sx, sw), (name, v, fmt) in zip(slots, self.read(S)):
            self.stack(cv, T, E, sx + 5, max(3, sw - 8), name, v,
                       '%d%%' % round((v or 0) * 100), T.pale, sx + 3)
        if S.temps:
            t, name = S.temps[0]
            sx, sw = slots[5]
            col = T.red if t >= 85 else T.hot
            wd = max(6, sw - 3)
            cv.frame(sx + 1, self.top - 1, wd, self.n + 3, col)
            for j in range(0, self.n + 1, 2):
                cv.text(sx + 1, self.top + j, '┤', col)
            self.stack(cv, T, E, sx + 3, wd - 4, 'HOTTEST', t / 100,
                       ('%s %d°C' % (name, t))[:wd - 2], col, None)

    def stack(self, cv, T, E, x, w, name, v, label, col, scale):
        base = self.top + self.n
        cv.text(x, self.y + 1, name, col if scale is None else T.white)
        if v is None:
            cv.text(x, base + 1, 'N/A', T.mid)
            return
        v = max(0.0, min(1.0, E(('m', name if scale else 'hot'), v)))
        n = (self.n + 1) * 2
        lit = round(v * n)
        for j in range(n // 2):
            r = base - j
            on = j * 2 < lit
            cv.rect(x, r * 2 + 1, w, 1, col if on else mix(T.bg, col, 0.13))
        cv.text(x, base + 1, label,
                col if scale is None else T.text)
        if scale is not None:
            pk = max(v, E.v.get(('pk', name), 0) - E.dt * 0.03)
            E.v['pk', name] = pk
            cv.text(scale + 1, base - round(pk * self.n), '◀', T.white)


class Dials(Module):
    """How full each filesystem is."""

    def fixed(self, cv, T, S):
        self.n = max(1, self.h // 4)
        self.used = min(self.n, max(1, len(S.mounts)))
        self.pitch = min(6, self.h // self.used)
        for i in range(self.used):
            cv.slab(self.x, (self.y + i * self.pitch) * 2, self.w,
                    self.pitch * 2 - 1, T.slab, glow=T.glow, radius=6,
                    power=0.35)

    def live(self, cv, T, S, E):
        if not S.mounts:
            cv.text(self.x + 1, self.y + 1, 'READING', T.ink)
        for i, (name, used, total, disk) in enumerate(S.mounts[:self.used]):
            y = self.y + i * self.pitch
            v = E(('dial', name), used / total)
            # One ink throughout: thin for the scale, thick for the reading.
            cx, cy = (self.x + 4) * 2, y * 4 + 6
            for k in range(96):
                a = math.tau * (k + 0.5) / 96
                for q in (5.4, 4.6, 3.6, 2.8) if k / 96 < v else (5.4,):
                    cv.dot(math.floor(cx + math.sin(a) * q),
                           math.floor(cy - math.cos(a) * q), 1, T.ink)
            w = self.w - 9
            cv.text(self.x + 8, y, name.upper()[:w], T.ink)
            s = '%d%%' % round(v * 100)
            hot = used / total > 0.92
            cv.rect(self.x + 8, (y + 1) * 2, 6, 2, T.red if hot else T.ink)
            cv.text(self.x + 9, y + 1, s, T.white)
            if self.pitch >= 4:
                cv.text(self.x + 8, y + 2,
                        ('%s OF %s' % (size(used), size(total)))[:w], T.ink)


def meters(X, Y, W, H, panel=None):
    if H < 32 or W < 92:
        a = max(20, W * 30 // 100)
        return [Meters(X, Y, W - a - 1, H - 1), Dials(X + W - a, Y, a, H - 1),
                Foot(X, Y + H - 1, W, 1)]
    t = H * 44 // 100
    a, c, d = max(21, W * 17 // 100), max(20, W * 20 // 100), W * 19 // 100
    b = W - a - c - d - 3
    e = max(25, W * 24 // 100)
    return [
        Heat(X, Y, a, t),
        Tiles(X + a + 1, Y, b, t),
        Memory(X + a + b + 2, Y, c, t),
        Pressure(X + W - d, Y, d, t),
        Meters(X, Y + t + 1, W - e - 1, H - t - 3),
        Dials(X + W - e, Y + t + 1, e, H - t - 3),
        Foot(X, Y + H - 1, W, 1),
    ]


# -- F3: schematic ---------------------------------------------------------------

class Bus(Module):
    """An upright rail with a level in it."""

    def __init__(self, x, y, w, h, name, value):
        super().__init__(x, y, w, h)
        self.name, self.value = name, value

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y * 2, self.w, self.h * 2
        cv.slab(x, y + 2, w, h - 4, T.slab, glow=T.glow)
        for i in (0, 1):
            cv.rect(x + 2 - i, y + i, w - 4 + 2 * i, 1, T.slab, True)
            cv.rect(x + 2 - i, y + h - 1 - i, w - 4 + 2 * i, 1, T.slab, True)

    def live(self, cv, T, S, E):
        x, y, w, h = self.x, self.y, self.w, self.h
        v = E(('bus', self.name), self.value(S) or 0)
        for i, c in enumerate(self.name[:h - 2]):
            cv.text(x + 1, y + 1 + i, c, T.ink)
        cv.rect(x + 3, y * 2 + 3, w - 4, h * 2 - 6, T.ink, True)
        n = round(v * (h * 2 - 6))
        cv.rect(x + 3, (y + h) * 2 - 3 - n, w - 4, n, T.pale)


class Zone(Module):
    """The hatched edge, where wires leave for the hardware."""

    def fixed(self, cv, T, S):
        for r in range(self.y, self.y + self.h):
            cv.text(self.x, r, '╱' * self.w, T.grid)


def tag(cv, T, x, y, w, name, value, on):
    """An output: arrow, name, reading."""
    cv.text(x - 1, y, '▶', T.white if on else T.line)
    cv.blank(x, y, w)
    cv.rect(x, y * 2, w, 2, T.well)
    k = min(9, w // 2)
    cv.rect(x, y * 2, k, 2, T.slab if on else T.mid)
    cv.text(x + 1, y, name[:k - 1], T.ink if on else T.white)
    right(cv, x + w - 2, y, value[:w - k - 1], T.white if on else T.text)


def pill(cv, T, x, y, s, on):
    cv.text(x, y, '(' + s + ')', T.white if on else T.text)


class Storage(Module):
    """Memory, through each controller, to each drive."""

    def __init__(self, x, y, w, h, zone):
        super().__init__(x, y, w, h)
        self.zone = zone

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        groups = [(k, [d for d in S.drives if S.kind[d] == k])
                  for k in ('NVME', 'SATA', 'USB')]
        groups = [g for g in groups if g[1]]
        n = len(S.drives)
        step = 2 if h >= n * 2 + len(groups) - 1 else 1
        self.wires, self.rows, self.boxes = Wires(), [], []
        bx, bw = x + max(8, w * 22 // 100), 17
        self.cache = None
        if w > 104 and h >= 12:
            self.cache = x + 5, y + h // 2 - 4, 17, 6
            bx = max(bx, x + 32)
        self.tx = x + w - self.zone + 3
        r = y
        for gi, (kind, ds) in enumerate(groups):
            bh = max(3 if h < 18 else 4, min(5, len(ds) * step))
            first = r
            rows = []
            for d in ds:
                if r < y + h:
                    rows.append((d, r))
                r += step
            if not rows:
                break
            mid = (rows[0][1] + rows[-1][1]) // 2
            by = max(y, min(mid - bh // 2, y + h - bh))
            if self.boxes:
                by = max(by, self.boxes[-1][2] + self.boxes[-1][4])
            self.boxes.append((kind, bx, by, bw, bh, [d for d, _ in rows]))
            cy = by + bh // 2
            jog = bx - 5
            if self.cache:
                a, b, c, _ = self.cache
                self.wires.add(kind, (a + c, b + 3), (jog, b + 3), (jog, cy),
                               (bx - 1, cy))
            else:
                self.wires.add(kind, (x, cy), (bx - 1, cy))
            for i, (d, rr) in enumerate(rows):
                jx = bx + bw + 2 + (i % 3 if len(rows) > 3 and w > 90 else 0)
                self.wires.add(d, (bx + bw, cy), (jx, cy), (jx, rr),
                               (self.tx - 2, rr))
                self.rows.append((d, rr))
            r = max(r, by + bh) + (1 if step == 2 else 0)
        if self.cache:
            a, b, c, d = self.cache
            self.wires.add('ram', (x, b + 3), (a - 1, b + 3))
        self.wires.draw(cv, T.mid)
        if self.cache:
            box(cv, T, a, b, c, d, 'PAGE CACHE')
        for kind, a, b, c, d, _ in self.boxes:
            box(cv, T, a, b, c, d, kind + ' CONTROL')

    def live(self, cv, T, S, E):
        W = self.wires
        if self.cache:
            W.flow(cv, T, E.dt, 'ram',
                   logscale(sum(sum(v) for v in S.disks.values()), 1e10))
            a, b, c, _ = self.cache
            for i, (n, k) in enumerate((('HELD', 'Cached'), ('MAPPED', 'Mapped'),
                                        ('DIRTY', 'Dirty'),
                                        ('WRITING', 'Writeback'))):
                cv.text(a + 1, b + 1 + i, n, T.text)
                right(cv, a + c - 2, b + 1 + i,
                      size(S.meminfo.get(k, 0) * 1024), T.white)
        for kind, x, y, w, h, ds in self.boxes:
            rd = sum(S.disks.get(d, (0, 0))[0] for d in ds)
            wr = sum(S.disks.get(d, (0, 0))[1] for d in ds)
            W.flow(cv, T, E.dt, kind, logscale(rd, 1e10), True)
            W.flow(cv, T, E.dt, kind, logscale(wr, 1e10))
            if h >= 4:
                cv.text(x + 1, y + 1, 'READ', T.text)
                right(cv, x + w - 2, y + 1, rate(rd), T.white)
                cv.text(x + 1, y + 2, 'WRITE', T.text)
                right(cv, x + w - 2, y + 2, rate(wr), T.white)
            else:
                cv.text(x + 1, y + 1, 'R' + rate(rd), T.white)
                right(cv, x + w - 2, y + 1, 'W' + rate(wr), T.white)
        full = {}
        for _, used, total, disk in S.mounts:
            a = full.setdefault(disk, [0, 0])
            a[0] += used
            a[1] += total
        end = self.tx - 2
        roomy = self.w > 88
        for d, r in self.rows:
            rd, wr = S.disks.get(d, (0, 0))
            on = rd + wr > 0
            W.flow(cv, T, E.dt, d, logscale(rd, 1e10), True)
            W.flow(cv, T, E.dt, d, logscale(wr, 1e10))
            if roomy:
                pill(cv, T, end - 23, r, 'R ' + rate(rd).rjust(4), rd > 0)
            pill(cv, T, end - 11, r,
                 'W ' + rate(wr).rjust(4) if roomy else rate(rd + wr).rjust(4),
                 wr > 0)
            t = S.drive_temp.get(d.split('n1')[0])
            f = full.get(d)
            s = '%d%% FULL' % round(f[0] / f[1] * 100) if f else 'NO MOUNT'
            if t and self.zone >= 26:
                s = '%d° ' % t + s
            tag(cv, T, self.tx, r, self.zone - 4, short(d), s, on)


def ring(cv, cx, cy, r, v, T):
    """A round gauge in dots, centred on a cell."""
    n = int(r * 9)
    for k in range(n):
        a = math.tau * k / n
        on = k / n < v
        for q in ((r, r - 1) if on else (r,)):
            cv.dot(int(cx * 2 + 1 + math.sin(a) * q),
                   int(cy * 4 + 2 - math.cos(a) * q),
                   2 if on else 1, T.white if on else T.mid, on)


class Graphics(Module):
    """VRAM rail, core and memory gauges, video engines, outputs."""

    def __init__(self, x, y, w, h, zone):
        super().__init__(x, y, w, h)
        self.zone = zone

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        self.tx = x + w - self.zone + 3
        self.r = min(9, h * 2 - 3)
        cy = self.cy = y + h // 2
        k = self.r // 2 + 2
        self.c1, self.c2 = x + 4 + k, x + 4 + k * 3 + 3
        self.bx = self.c2 + k + 4
        self.bw = 20
        self.wires = Wires()
        self.wires.add('a', (x, cy), (self.c1 - k + 1, cy))
        self.wires.add('b', (self.c1 + k - 1, cy), (self.c2 - k + 1, cy))
        self.wires.add('c', (self.c2 + k - 1, cy), (self.bx - 1, cy))
        self.outs = [y + round(i * (h - 1) / 3) for i in range(4)]
        jx = self.bx + self.bw + 3
        for i, r in enumerate(self.outs):
            pts = [(self.bx + self.bw, cy), (jx, cy), (jx, r),
                   (self.tx - 2, r)]
            self.wires.add(i, *pts)
        self.wires.draw(cv, T.mid)
        box(cv, T, self.bx, cy - 2, self.bw, 5, 'VIDEO ENGINES')

    def live(self, cv, T, S, E):
        g = S.gpu
        load = E('gl', g.get('load') or 0)
        mem = E('gm', (g.get('membus') or 0) / 100)
        for k in ('a', 'b', 'c', 0, 1, 2, 3):
            self.wires.flow(cv, T, E.dt, k, load)
        for cx, v, name in ((self.c1, load, 'CORE'), (self.c2, mem, 'MEM')):
            ring(cv, cx, self.cy, self.r, v, T)
            if self.r >= 7:
                cv.text(cx - len(name) // 2, self.cy - 1, name, T.text)
            s = '%d%%' % round(v * 100)
            cv.text(cx - len(s) // 2, self.cy, s, T.white)
        for i, (name, k) in enumerate((('ENCODE', 'enc'), ('DECODE', 'dec'))):
            v = g.get(k)
            r = self.cy - 1 + i
            cv.text(self.bx + 1, r, name, T.text)
            right(cv, self.bx + self.bw - 2, r,
                  '--' if v is None else '%d%%' % v, T.white)
        name = g.get('name', 'NO GPU').upper().replace('NVIDIA GEFORCE ', '')
        cv.text(self.bx + 1, self.cy + 1, name[:self.bw - 2], T.white)
        f = lambda s, k: s % g[k] if g.get(k) is not None else '--'
        link = ('GEN%d X%d' % (g['gen'], g['width'])
                if g.get('gen') and g.get('width') else '--')
        on = load > 0.05
        for r, n, s in zip(self.outs, ('POWER', 'CLOCK', 'PCIE', 'FAN'),
                           (f('%d W', 'watts'), f('%d MHZ', 'clock'), link,
                            f('%d%%', 'fan'))):
            tag(cv, T, self.tx, r, self.zone - 4, n, s, on)


class Cores(Module):
    """Every thread as a cell, siblings stacked, then the network ports."""

    def __init__(self, x, y, w, h, zone):
        super().__init__(x, y, w, h)
        self.zone = zone

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        self.tx = x + w - self.zone + 3
        n = S.threads
        pairs = sorted(S.order[:n // 2]) if n > 1 else [0]
        mate = {S.order[i]: S.order[n - 1 - i] for i in range(n)}
        self.cols = [(t, mate[t]) for t in pairs]
        room = w - self.zone - 26
        self.cw = max(4, min(7, room // max(1, len(self.cols))))
        self.cols = self.cols[:max(1, room // self.cw)]
        self.ch = 3 if h >= 6 else 2
        self.gx = x + 4
        self.cy = y + self.ch
        self.wires = Wires()
        self.wires.add('in', (x, self.cy - 1), (self.gx - 1, self.cy - 1))
        self.bx = self.gx + self.cw * len(self.cols) + 3
        self.wires.add('mid', (self.bx - 3, self.cy - 1),
                       (self.bx - 1, self.cy - 1))
        self.nics = [k for k in S.nics] + [
            k for k in sorted(S.nets) if k not in S.nics and k != 'lo']
        self.nics = self.nics[:max(1, (h + 1) // 2)]
        jx = self.bx + 14
        self.outs = [y + i * 2 for i in range(len(self.nics))]
        for k, r in zip(self.nics, self.outs):
            self.wires.add(k, (self.bx + 12, self.cy - 1), (jx, self.cy - 1),
                           (jx, r), (self.tx - 2, r))
        self.wires.draw(cv, T.mid)
        box(cv, T, self.bx, self.cy - 2, 12, 4, 'NETWORK')

    def live(self, cv, T, S, E):
        W = self.wires
        W.flow(cv, T, E.dt, 'in', E('cpu3', S.cpu))
        W.flow(cv, T, E.dt, 'mid', logscale(S.rx + S.tx))
        for i, pair in enumerate(self.cols):
            for j, t in enumerate(pair):
                v = E(('cell', t), S.cores[t])
                x, y = self.gx + i * self.cw, self.y + j * self.ch
                cv.rect(x, y * 2, self.cw - 1, self.ch * 2 - 1,
                        mix(T.well, T.pale, v ** 0.7))
                cv.text(x + 1, y, '%d' % t, T.ink if v > 0.25 else T.text)
        cv.text(self.bx + 1, self.cy - 1, '▼' + rate(S.rx), T.white)
        cv.text(self.bx + 1, self.cy, '▲' + rate(S.tx), T.white)
        for k, r in zip(self.nics, self.outs):
            rx, tx = S.nets.get(k, (0, 0))
            W.flow(cv, T, E.dt, k, logscale(rx), True)
            W.flow(cv, T, E.dt, k, logscale(tx))
            tag(cv, T, self.tx, r, self.zone - 4, k.upper(), rate(rx + tx) + '/S',
                rx + tx > 0)


def schematic(X, Y, W, H, panel=None):
    zone = max(21, W * 21 // 100)
    vram = lambda S: ratio(S.gpu.get('used'), S.gpu.get('total'))
    body = H - 2
    b = 6
    if H < 30:
        return [Zone(X + W - zone, Y, zone, body),
                Bus(X, Y, b, body, 'MEMORY', lambda S: S.mem),
                Storage(X + b, Y, W - b, body, zone),
                Foot(X, Y + H - 1, W, 1)]
    c = 6 if H >= 40 else 5
    g = max(7, body * 22 // 100)
    s = body - c - g - 2
    y2, y3 = Y + s + 1, Y + s + g + 2
    return [
        Zone(X + W - zone, Y, zone, s),
        Bus(X, Y, b, s, 'MEMORY', lambda S: S.mem),
        Storage(X + b, Y, W - b, s, zone),
        Zone(X + W - zone, y2, zone, g),
        Bus(X, y2, b, g, 'VRAM', vram),
        Graphics(X + b, y2, W - b, g, zone),
        Zone(X + W - zone, y3, zone, c),
        Bus(X, y3, b, c, 'CPU', lambda S: S.cpu),
        Cores(X + b, y3, W - b, c, zone),
        Foot(X, Y + H - 1, W, 1),
    ]


# -- F4: tables --------------------------------------------------------------------

class Table(Module):
    """Pale name cells against dark readings."""
    title = ''
    names = 0.5

    def rows(self, S):
        return ()

    def limit(self, S):
        return 99

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        self.k = int(w * self.names)
        cv.text(x + 1, y, self.title, T.white)
        h = min(h, self.limit(S) + 1)
        cv.glows.append((x, y * 2 + 2, self.k, h * 2 - 2, T.glow, 8, 0.4))
        for r in range(y + 1, y + h):
            cv.rect(x, r * 2, self.k, 2,
                    T.pale if (r - y) % 2 else mix(T.pale, T.slab, 0.6), True)
            cv.rect(x + self.k, r * 2, w - self.k, 2,
                    T.well if (r - y) % 2 else T.bg, True)
            cv.text(x + w - 1, r, '▕', T.line)

    def live(self, cv, T, S, E):
        for r, (name, value) in zip(range(self.y + 1, self.y + self.h),
                                    self.rows(S)):
            cv.text(self.x + 1, r, name[:self.k - 1], T.ink)
            right(cv, self.x + self.w - 3, r, value, T.white)


class Programs(Table):
    title = 'PROGRAM RESIDENT MEMORY'
    names = 0.72

    def rows(self, S):
        n = self.k - 6
        return [(k.upper()[:n].ljust(n) + '%4d' % c, size(m))
                for m, c, k in S.programs]


class Kernel(Table):
    title = 'KERNEL'
    names = 0.58

    def rows(self, S):
        r = lambda k: count(S.rates.get(k, 0)) + '/S'
        m = lambda k: size(S.meminfo.get(k, 0) * 1024)
        return (('SWITCHES', r('ctxt')), ('INTERRUPTS', r('intr')),
                ('FORKS', r('processes')), ('PAGE FAULTS', r('pgfault')),
                ('MAJ FAULTS', r('pgmajfault')),
                ('RUNNING', str(S.running)), ('TASKS', str(S.tasks)),
                ('PROCESSES', str(S.nproc)),
                ('DIRTY', m('Dirty')), ('WRITEBACK', m('Writeback')),
                ('CACHED', m('Cached')), ('SHARED', m('Shmem')),
                ('ANON', m('AnonPages')), ('MAPPED', m('Mapped')),
                ('SLAB', m('Slab')), ('PAGETABLES', m('PageTables')),
                ('STACKS', m('KernelStack')), ('COMMITTED', m('Committed_AS')),
                ('SWAP USED', size((S.meminfo.get('SwapTotal', 0)
                                    - S.meminfo.get('SwapFree', 0)) * 1024)),
                ('AVAILABLE', m('MemAvailable')), ('FREE', m('MemFree')),
                ('ACTIVE', m('Active')), ('INACTIVE', m('Inactive')),
                ('BUFFERS', m('Buffers')), ('MLOCKED', m('Mlocked')),
                ('PER CPU', m('Percpu')), ('VMALLOC', m('VmallocUsed')))

    def limit(self, S):
        return 27


class Waves(Table):
    """Recent load of each thread, all on one scale, printed beside the title."""
    title = 'THREAD LOAD'
    names = 0.14

    def limit(self, S):
        return S.threads

    def live(self, cv, T, S, E):
        n = self.w - self.k - 6
        hist = list(S.core_hist)[-n:]
        most = max((max(h) for h in hist), default=0)
        top = next((s for s in (0.25, 0.5) if most <= s), 1)
        right(cv, self.x + self.w - 2, self.y, '0-%d%%' % (top * 100), T.text)
        x = self.x + self.k + n - len(hist)
        for r, t in zip(range(self.y + 1, self.y + self.h), range(S.threads)):
            col = T.white if S.cores[t] > 0.5 else T.line
            cv.text(self.x + 1, r, '%02d' % t, T.ink)
            cv.text(x, r, ''.join('▁▂▃▄▅▆▇█'[min(7, int(h[t] / top * 8))]
                                  for h in hist), col)
            right(cv, self.x + self.w - 2, r, '%3d' % round(S.cores[t] * 100),
                  T.white if S.cores[t] > 0.5 else T.text)


class Warm(Module):
    """The red block again, with the station's particulars under it."""

    def fixed(self, cv, T, S):
        self.n = max(4, min(len(S.temps) + 3, self.h - 12))
        x, y, w = self.x, self.y, self.w
        cv.slab(x, y * 2, w, self.n * 2, T.red, 4, glow=T.red, radius=6,
                power=0.25)
        if self.h - self.n >= 8:
            cv.frame(x, y + self.n + 1, w, self.h - self.n - 1, T.line)

    def live(self, cv, T, S, E):
        x, y, w = self.x, self.y, self.w
        cv.text(x + 1, y, 'WARMEST °C', T.ink)
        for i, (t, name) in enumerate(S.temps[:self.n - 3]):
            cv.text(x + 1, y + 1 + i, name[:w - 7], T.ink)
            cv.rect(x + w - 6, (y + 1 + i) * 2, 5, 2, T.ink)
            right(cv, x + w - 3, y + 1 + i, '%d' % t, T.white)
        if self.h - self.n >= 8:
            up = int(S.uptime)
            lines = (platform.system().upper(), platform.release().split('-')[0],
                     '', '%d THREADS' % S.threads,
                     '%s RAM' % size(S.meminfo.get('MemTotal', 0) * 1024),
                     '%d DRIVES' % len(S.drives), '',
                     'UP %dD %02dH' % (up // 86400, up // 3600 % 24))
            for i, l in enumerate(lines[:self.h - self.n - 3]):
                cv.text(x + max(1, (w - len(l)) // 2), y + self.n + 2 + i,
                        l[:w - 2], T.white if l[:2] != 'UP' else T.text)


class Flow(Module):
    """What the machine is moving: outside world, memory, processors."""

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        lw = self.lw = max(22, w * 21 // 100)
        rw = self.rw = max(20, w * 20 // 100)
        gap = max(0, (h - 12) // 2)
        self.ly = [y, y + 4 + gap, y + 8 + gap * 2]
        self.rx = x + w - rw
        n = len(S.dimms) or 0
        mid0, mid1 = x + lw, self.rx
        span = mid1 - mid0
        bw = self.bw = max(12, min(20, span * 26 // 100))
        self.cx = mid0 + (span - bw) // 3
        self.px = mid0 + (span - bw) * 2 // 3 + bw // 2 + 1
        if self.px + bw > mid1 - 4:
            self.px = mid1 - 4 - bw
        c = self.ly
        self.ram = (self.cx, c[1] - 1, bw, 5)
        self.cache = (self.cx, c[0], bw, 4)
        self.cpu = (self.px, c[1] - 1, bw, 5)
        W = self.wires = Wires()
        x0, cm = mid0 + 1, self.cx + bw // 2
        a, b = c[0] + 1, c[1]
        W.add('read', (x0, a), (self.cx - 1, a))
        W.add('write', (x0, a + 1), (self.cx - 1, a + 1))
        W.add('fill', (cm, c[0] + 4), (cm, c[1] - 2)) if c[1] - 2 > c[0] + 4 \
            else None
        W.add('down', (x0, b), (self.cx - 1, b))
        W.add('up', (x0, b + 2), (self.cx - 1, b + 2))
        s = c[2]
        j = mid0 + 4
        W.add('in', (x0, s), (cm - 2, s), (cm - 2, c[1] + 4))
        W.add('out', (x0, s + 2), (cm + 2, s + 2), (cm + 2, c[1] + 4))
        W.add('bus', (self.cx + bw, b + 1), (self.px - 1, b + 1))
        pm = self.px + bw
        g = pm + (mid1 - pm) // 2
        W.add('gpu', (pm, b + 1), (g, b + 1), (g, c[0] + 1), (mid1 - 1, c[0] + 1))
        W.add('pow', (pm, b + 1), (g, b + 1), (g, s + 1), (mid1 - 1, s + 1))
        W.draw(cv, T.mid)
        self.has_fill = 'fill' in W.runs
        box(cv, T, *self.ram, 'RAM')
        box(cv, T, *self.cache, 'PAGE CACHE')
        box(cv, T, *self.cpu, 'PROCESSORS')
        for yy in self.ly:
            self.pair_back(cv, T, x, yy, lw)
        self.pair_back(cv, T, self.rx, c[0], rw)
        self.pair_back(cv, T, self.rx, c[2], rw)

    def pair_back(self, cv, T, x, y, w):
        cv.slab(x, y * 2 - 1, w, 8, T.pale, glow=T.glow, radius=7, power=0.45)
        k = w // 2
        cv.rect(x + k, y * 2, w - k - 1, 2, T.ink, True)
        cv.rect(x + k, y * 2 + 4, w - k - 1, 2, T.ink, True)

    def pair(self, cv, T, x, y, w, rows):
        k = w // 2
        for i, (name, v) in enumerate(rows):
            r = y + i * 2
            cv.text(x + 1, r, name[:k - 1], T.ink)
            right(cv, x + w - 3, r, v, T.white)

    def live(self, cv, T, S, E):
        x, W, g = self.x, self.wires, S.gpu
        rd = sum(v[0] for v in S.disks.values())
        wr = sum(v[1] for v in S.disks.values())
        page = os.sysconf('SC_PAGE_SIZE')
        si = S.rates.get('pswpin', 0) * page
        so = S.rates.get('pswpout', 0) * page
        go = lambda k, v, back=False: W.flow(cv, T, E.dt, k, v, back)
        go('read', logscale(rd, 1e10))
        go('write', logscale(wr, 1e10), True)
        if self.has_fill:
            go('fill', logscale(rd + wr, 1e10))
        go('down', logscale(S.rx))
        go('up', logscale(S.tx), True)
        go('in', logscale(si, 1e10))
        go('out', logscale(so, 1e10), True)
        go('bus', S.cpu)
        go('gpu', g.get('load') or 0)
        go('pow', ratio(g.get('watts'), g.get('limit')) or 0)
        self.pair(cv, T, x, self.ly[0], self.lw,
                  (('DISK READ', rate(rd)), ('DISK WRITE', rate(wr))))
        self.pair(cv, T, x, self.ly[1], self.lw,
                  (('DOWNLINK', rate(S.rx)), ('UPLINK', rate(S.tx))))
        self.pair(cv, T, x, self.ly[2], self.lw,
                  (('SWAP IN', rate(si)), ('SWAP OUT', rate(so))))
        pct = lambda v: '--' if v is None else '%d%%' % round(v * 100)
        self.pair(cv, T, self.rx, self.ly[0], self.rw,
                  (('GPU', pct(g.get('load'))),
                   ('VRAM', pct(ratio(g.get('used'), g.get('total'))))))
        w = g.get('watts')
        f = g.get('fan')
        self.pair(cv, T, self.rx, self.ly[2], self.rw,
                  (('GPU POWER', '--' if w is None else '%dW' % w),
                   ('GPU FAN', '--' if f is None else '%d%%' % f)))
        m = S.meminfo
        for (bx, by, bw, bh), a, b, v in (
                (self.ram, 'USED', pct(S.mem), S.mem),
                (self.cache, 'HELD', size(m.get('Cached', 0) * 1024), None),
                (self.cpu, 'LOAD', pct(S.cpu), S.cpu)):
            cv.text(bx + 1, by + 1, a, T.text)
            right(cv, bx + bw - 2, by + 1, b, T.white)
            if v is None:
                cv.text(bx + 1, by + 2, 'DIRTY', T.text)
                right(cv, bx + bw - 2, by + 2,
                      size(m.get('Dirty', 0) * 1024), T.white)
            else:
                bar(cv, T, bx + 1, by + 2, bw - 2, E(('fl', a), v))
        self.sticks(cv, T, S, E)

    def sticks(self, cv, T, S, E):
        """Memory module temperatures, 20 to 80 °C, on the warm rack."""
        vals = [('%d' % (i + 1), t) for i, t in enumerate(S.dimms[:6])]
        if not vals:
            return
        y0 = self.ly[0] + 4
        y1 = self.ly[2] - 1
        if y1 - y0 < 5:
            return
        w = len(vals) * 4 + 3
        x = self.rx + (self.rw - w) // 2
        for r in range(y0, y1):
            cv.blank(x, r, w)
        cv.rect(x, y0 * 2, w, (y1 - y0) * 2, mix(T.bg, T.hot, 0.16))
        cv.frame(x, y0, w, y1 - y0, T.hot)
        cv.text(x + 1, y0, 'RAM TEMP °C'[:w - 2], T.hot)
        top, n = (y0 + 1) * 2, (y1 - y0 - 3) * 2
        for i, (name, t) in enumerate(vals):
            k = round(n * E(('dimm', i), max(0.05, min(1, (t - 20) / 60))))
            cx = x + 2 + i * 4
            cv.rect(cx, top, 3, n, mix(T.bg, T.hot, 0.35))
            cv.rect(cx, top + n - k, 3, k, T.red if t >= 80 else T.lamp)
            cv.text(cx, y1 - 2, '%2d' % t, T.hot)


def tables(X, Y, W, H, panel=None):
    if H < 32 or W < 92:
        a = W * 48 // 100
        b = W - a - 2 if W < 90 else W * 26 // 100
        out = [Programs(X, Y, a, H - 2), Kernel(X + a + 2, Y, b, H - 2)]
        if W >= 90:
            out.append(Waves(X + a + b + 4, Y, W - a - b - 4, H - 2))
        return out + [Foot(X, Y + H - 1, W, 1)]
    f = max(14, H * 40 // 100)
    t = H - f - 3
    a, b, d = W * 32 // 100, W * 21 // 100, max(16, W * 14 // 100)
    c = W - a - b - d - 6
    return [
        Programs(X, Y, a, t),
        Kernel(X + a + 2, Y, b, t),
        Waves(X + a + b + 4, Y, c, t),
        Warm(X + W - d, Y, d, t),
        Flow(X, Y + t + 1, W, f),
        Foot(X, Y + H - 1, W, 1),
    ]

