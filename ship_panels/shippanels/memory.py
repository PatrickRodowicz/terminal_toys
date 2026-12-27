"""F6, memory: what is using RAM and swap."""
from .alerts import ram, swap, swap_full
from .parts import (Rack, Uprights, codename, digits, hold, logscale, rate,
                    size)
from .screen import Module


def levels(S):
    m = S.meminfo
    page = 4096
    si, so = (S.rates.get(k, 0) * page for k in ('pswpin', 'pswpout'))
    k = lambda a: m.get(a, 0) * 1024
    return (('RAM', S.mem, size(k('MemTotal') - k('MemAvailable')), ram(S)),
            ('SWAP', S.swap, size(k('SwapTotal') - k('SwapFree')),
             swap_full(S)),
            ('SWAP IN', logscale(si), rate(si), swap(S)[1]),
            ('SWAP OUT', logscale(so), rate(so), swap(S)[1]))


def makeup(S):
    """Where the RAM is, as shares of all of it."""
    m = S.meminfo
    k = lambda *a: sum(m.get(i, 0) for i in a)
    total = m.get('MemTotal', 1)
    rows = (('APPS', k('AnonPages')),
            ('CACHE', max(0, k('Cached', 'Buffers') - k('Shmem'))),
            ('SHARED', k('Shmem')),
            ('KERNEL', k('Slab', 'PageTables', 'KernelStack', 'Percpu')),
            ('FREE', k('MemFree')))
    return [(n, v / total, size(v * 1024)) for n, v in rows]


def waiting(S):
    v = S.psi.get('memory', (None,) * 3)
    return [(n, None if x is None else x / 100,
             '--' if x is None else '%.1f' % x)
            for n, x in zip(('10S', '60S', '5M'), v)]


class Bars(Module):
    """A framed set of bars, name above and figure below each."""

    def __init__(self, x, y, w, h, title, source):
        super().__init__(x, y, w, h)
        self.title, self.source = title, source

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        cv.text(x + (w - len(self.title)) // 2, y, self.title, T.white)
        cv.frame(x, y + 1, w, h - 2, T.line)
        cv.slab(x, y * 2 + 3, w, h * 2 - 6, T.bg, glow=T.glow, radius=8,
                power=0.5)
        self.n = h - 5
        self.top = y + 3
        for q in range(5):
            r = self.top + round((self.n - 1) * q / 4)
            cv.text(x + 1, r, '─' * (w - 2), T.grid)
            cv.text(x - 1, r, '━', T.line)

    def live(self, cv, T, S, E):
        rows = self.source(S)
        base = (self.top + self.n) * 2
        for i, (name, v, s) in enumerate(rows):
            a = self.x + 1 + (self.w - 2) * i // len(rows)
            p = self.x + 1 + (self.w - 2) * (i + 1) // len(rows) - a
            w = max(1, p - 3 if p > 5 else p - 2)
            x = a + (p - w) // 2
            cv.text(a + (p - len(name)) // 2, self.top - 1, name[:p if p > 6 else p - 1], T.text)
            cv.text(a + (p - len(s)) // 2, self.y + self.h - 1, s[:p], T.text)
            cv.rect(x, self.top * 2, w, self.n * 2, T.well)
            for r in range(self.top, self.top + self.n):
                cv.blank(x, r, w)
            if v is not None:
                k = round(E((self.title, name), min(1, v)) * self.n * 2)
                k = max(k, int(v > 0))
                cv.rect(x, base - k, w, k, T.white)


class Stock(Rack):
    """Two rows of cards: RAM above, swap below."""

    def fixed(self, cv, T, S):
        super().fixed(cv, T, S)
        n = self.cols
        self.groups = [('RAM', 'mem_by', list(range(n)))]
        if self.rows > 1:
            self.groups.append(('SWAP', 'swap_by', list(range(n, 2 * n))))
        self.held = [{} for _ in self.groups]
        for name, _, idx in self.groups:
            if idx:
                x, y, _, _ = self.spots[idx[0]]
                cv.text(x, y - 1, name + ' BY PROGRAM', T.white)

    def cards(self, S, n, slots, E):
        out = [None] * n
        for (name, key, idx), held in zip(self.groups, self.held):
            by = getattr(S, key)
            rank = sorted(by, key=lambda k: -by[k])
            for i, k in zip(idx, hold(held, len(idx), rank)):
                if k:
                    num, unit = digits(by[k])
                    out[i] = (codename(k), num, k.upper(), unit,
                              S.use.get(k, 0) > 0.01)
        return out

    def __init__(self, x, y, w, h):
        super().__init__(x, y, w, h, self.cards, foot='IN USE')


def layout(X, Y, W, H, panel):
    gap = 3 if panel.framed else 1
    rack = H - gap - 12
    rack = 7 if rack < 15 else 15 if rack < 19 or W < 180 else 19
    top = H - gap - rack - 1
    panel.gap = Y + top, gap
    if W >= 118:
        q, r = max(38, W * 25 // 100), max(17, W * 11 // 100)
    elif W >= 84:
        q, r = 32, 0
    else:
        q = r = 0
    ew = W - (q + 3 if q else 0) - (r + 3 if r else 0)
    out = [Uprights(X, Y, ew, top, levels)]
    if q:
        out.append(Bars(X + ew + 2, Y, q, top, 'RAM HOLDS', makeup))
    if r:
        out.append(Bars(X + W - r, Y, r, top, 'WAITING %', waiting))
    out.append(Stock(X, Y + top + gap + 1, W, rack))
    return out
