"""F2, GPU: what is using it, and what is limiting it."""
from .alerts import held, hot, vram
from .canvas import mix
from .parts import (MB, TONES, Chart, Foot, Grid, Meters, PairBars, Readout,
                    logscale, pct, ratio, right, size)
from .screen import Module


def users(S):
    rows = sorted(S.gpu_by.items(), key=lambda v: (-v[1][0], -v[1][2]))
    return [(k, pct(a) if a else '--', pct(b) if b else '--', size(m))
            for k, (a, b, m) in rows]


def tiles(S):
    """(name, line, line, lit, or an alert level)"""
    g = S.gpu
    f = lambda s, k: s % g[k] if g.get(k) is not None else '--'
    busy = (g.get('load') or 0) > 0.05
    t, spare = g.get('temp'), g.get('spare')
    warm = hot(S, 'GPU', None if spare is None else t + spare)
    used, total = g.get('used'), g.get('total')
    return [('CORE', f('%d MHZ', 'clock'), f('OF %d', 'maxclock'), busy),
            ('MEMORY', '--' if used is None else size(used * MB),
             '' if not total else 'OF %s' % size(total * MB),
             vram(S) or busy),
            ('POWER', f('%d W', 'watts'), f('OF %d W', 'limit'), busy),
            ('TEMPERATURE', f('%d°C', 'temp'), f('%d° TO LIMIT', 'spare'),
             warm or False),
            ('MEM CLOCK', f('%d MHZ', 'memclock'), '', busy),
            ('FAN', f('%d%%', 'fan'), '', (g.get('fan') or 0) > 0),
            ('ENCODER', f('%d%%', 'enc'), '', (g.get('enc') or 0) > 0),
            ('DECODER', f('%d%%', 'dec'), '', (g.get('dec') or 0) > 0),
            ('PCIE', f('GEN %d', 'gen'),
             f('X%d', 'width') + f(' OF X%d', 'lanes'), False)]


class Tiles(Module):
    """A tile per part of the card, filled while it is working."""

    def fixed(self, cv, T, S):
        x, y, w = self.x, self.y, self.w
        cv.rect(x, y * 2, w, 2, T.slab, True)
        name = S.gpu.get('name', 'NO GPU').upper().replace('NVIDIA ', '')
        cv.text(x + 1, y, name[:w - 2], T.ink)
        n, cols = 9, 3
        th = max(3, min(7, (self.h - 1) // 3))
        self.cells = []
        for i in range(n):
            c, r = i % cols, i // cols
            x0, x1 = x + w * c // cols, x + w * (c + 1) // cols
            if y + 1 + (r + 1) * th <= y + self.h:
                self.cells.append((x0, y + 1 + r * th,
                                   x1 - x0 - (c < cols - 1), th))

    def live(self, cv, T, S, E):
        for (x, y, w, h), (name, a, b, on) in zip(self.cells, tiles(S)):
            level = on if type(on) is int else 0
            g = E(('tile', name), 1.0 if on else 0.0, 0.15)
            face = getattr(T, TONES[level]) if level else T.slab
            cv.rect(x, y * 2, w, h * 2 - 1, mix(T.bg, face, g))
            lit = g > 0.5
            if not lit:
                cv.frame(x, y, w, h, T.line)
            if h < 4:
                cv.text(x + 1, y + 1, name[:w - 2 - len(a) - 1],
                        T.ink if lit else T.white)
                right(cv, x + w - 2, y + 1, a, T.ink if lit else T.white)
                continue
            cv.text(x + 1, y + 1, name[:w - 2], T.ink if lit else T.text)
            cv.text(x + 1, y + 2, a[:w - 2], T.ink if lit else T.white)
            if h >= 5:
                cv.text(x + 1, y + 3, b[:w - 2], T.ink if lit else T.text)


def levels(S):
    g = S.gpu
    f = lambda k: g[k] / 100 if g.get(k) is not None else None
    v = (('LOAD', g.get('load'), 0),
         ('CLOCK', ratio(g.get('clock'), g.get('maxclock')), 0),
         ('POWER', ratio(g.get('watts'), g.get('limit')), 0),
         ('MEMORY', ratio(g.get('used'), g.get('total')), vram(S)),
         ('MEM BUS', f('membus'), 0), ('FAN', f('fan'), 0))
    return [(n, x, pct(x), level) for n, x, level in v]


def limits(S):
    """Time the clock has been held down since the panel opened."""
    why, level = held(S)
    out = [('NOW', why, level), ('', '', 0)]
    now = [S.gpu.get(k) for k in ('us_power', 'us_soft', 'us_heat', 'us_brake')]
    for i, n in enumerate(('POWER LIMIT', 'WARM', 'TOO HOT', 'POWER BRAKE')):
        a, b = now[i], (S.held0 or [None] * 4)[i]
        out.append((n, '--' if a is None or b is None else
                    '%.1f S' % ((a - b) / 1e6), 0))
    return out


def history(*names):
    keys = {'LOAD': 0, 'CLOCK': 1, 'POWER': 2, 'MEMORY': 3}
    return lambda S: [(n, c, [v[keys[n]] for v in S.gpu_hist])
                      for n, c in zip(names, ('white', 'mid'))]


def note(S):
    v = S.link_hist[-1] if S.link_hist else None
    return '' if not v else 'TO CARD %s/S FROM CARD %s/S' % tuple(map(size, v))


USERS = (('LOAD', 6, 1), ('VIDEO', 7, 2), ('MEMORY', 8, 0))
SCALE = '100', '75', '50', '25', '0'


def layout(X, Y, W, H, panel):
    foot = Foot(X, Y + H - 1, W, 1, note)
    if H < 32 or W < 92:
        a = W * 42 // 100
        return [Grid(X, Y, a, H - 2, 'PROGRAM', USERS, users, least=10),
                Meters(X + a + 1, Y, W - a - 1, H - 1, 'GPU %', levels), foot]
    t = max(17, H * 44 // 100)
    a, c = max(32, W * 27 // 100), max(22, W * 19 // 100)
    b = W - a - c - 3
    e = W * 46 // 100
    y2, h2 = Y + t + 1, H - t - 3
    k = h2 // 2
    x2, f = X + W - e, e // 2
    return [
        Grid(X, Y, a, t, 'PROGRAM', USERS, users),
        Tiles(X + a + 2, Y, b, t),
        Readout(X + W - c, Y, c, t, 'HELD BACK', limits),
        Meters(X, y2, W - e - 1, h2, 'GPU %', levels),
        Chart(x2, y2, e, k, 'LOAD AND CLOCK %', history('LOAD', 'CLOCK'),
              SCALE, 0.5),
        Chart(x2, y2 + k, f - 1, h2 - k, 'POWER %', history('POWER'),
              ('100', '50', '0'), 0.5),
        PairBars(x2 + f, y2 + k, e - f, h2 - k, 'PCIE', ('TO', 'FROM'),
                 lambda S: S.link_hist, lambda v: logscale(v, 3.2e10),
                 ((logscale(1e9, 3.2e10), '1G'), (logscale(1e6, 3.2e10), '1M'),
                  (0, '1K')), True, 2),
        foot,
    ]
