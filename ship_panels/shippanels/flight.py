"""F10, flight: what is moving, and which programs move it."""
import math

from .canvas import mix
from .flat import Section, Trace, arc, tag, tape
from .parts import hold, logscale, pct, rate, right

MARKS = '1G', '30M', '1M', '30K', '1K'
scale = logscale


def recent(hist):
    """Mean of the last three seconds: disks are written in bursts."""
    v = list(hist)[-3:]
    return [sum(c) / len(v) for c in zip(*v)] if v else [0, 0]


class Ball(Section):
    """Its cross sits left for data coming in, right for data going out, up for
    writing to disk and down for reading. Everything on the left of it comes
    in and everything on the right goes out."""

    title = 'NOW'

    def live(self, cv, T, S, E):
        self.shell(cv, T)
        x, y, w, h = self.x + 1, self.y + 1, self.w - 2, self.h - 2
        n = 3 if w >= 98 else 2 if w >= 72 else 1
        c = x + w // 2
        r = max(6, min((w - 22 * n) - 8, (h - 4) * 2 - 6))
        f = lambda k, v: E(('f', k), scale(v))
        g = S.gpu.get('load')
        self.flow = rx, tx, rd, wr = *recent(S.net_hist), *recent(S.io_hist)
        left = [('DOWN', f('d', rx), rate(rx)),
                ('READ', f('r', rd), rate(rd)),
                ('CPU', E('f-cpu', S.cpu), pct(S.cpu))][:n]
        rest = [('UP', f('u', tx), rate(tx)),
                ('WRITE', f('w', wr), rate(wr)),
                ('GPU', E('f-gpu', g), pct(g))][:n]
        gap = r // 2 + 5
        pitch = min(20, max(11, (w // 2 - gap) // n))
        for i in range(n):
            tape(cv, T, c - gap - pitch * i - 11, y, h, *left[i])
            tape(cv, T, c + gap + pitch * i, y, h, *rest[i])
        self.ball(cv, T, S, E, c * 2 + 1, y * 4 + h * 2, r)

    def ball(self, cv, T, S, E, cx, cy, r):
        disc = mix(T.bg, T.mid, 0.4)
        for j in range(-r // 2, r // 2 + 1):
            k = int(math.sqrt(max(0, (r / 2) ** 2 - j * j)))
            if k:
                cv.rect(cx // 2 - k, cy // 2 + j, 2 * k + 1, 1, disc)
        n = 4 if r > 30 else 3
        for k in range(1, n):
            arc(cv, cx, cy, r * k // n, 0, 1, 1, T.mid, 1)
        arc(cv, cx, cy, r, 0, 1, 3, T.white, 1 + r // 30)
        for i in range(12 if r > 30 else 8):
            a = i * math.tau / (12 if r > 30 else 8)
            cv.line(cx + r / n * math.sin(a), cy - r / n * math.cos(a),
                    cx + r * math.sin(a), cy - r * math.cos(a), 1, T.mid)
        for i in range(36):
            a = i * math.tau / 36
            for d in (3, 4, 5) if i % 3 == 0 else (3,):
                cv.dot(round(cx + (r + d) * math.sin(a)),
                       round(cy - (r + d) * math.cos(a)), 2, T.line)
        rx, tx, rd, wr = map(scale, self.flow)
        dx, dy = E('fx', tx - rx, 0.6), E('fy', wr - rd, 0.6)
        k = max(1.0, math.hypot(dx, dy)) / 0.9
        px, py = cx + dx / k * r, cy - dy / k * r
        a = int(math.sqrt(max(0, r * r - (py - cy) ** 2)))
        b = int(math.sqrt(max(0, r * r - (px - cx) ** 2)))
        cv.line(cx - a, py, cx + a, py, 4, T.magenta)
        cv.line(px, cy - b, px, cy + b, 4, T.magenta)
        for s in (0, 0.25, 0.5, 0.75):
            arc(cv, cx, cy, r + 5, s - 0.05, s + 0.05, 4, T.magenta, 2)
        q = 3 + r // 16
        for j in range(-q, q + 1):
            for i in range(abs(j) - q, q + 1 - abs(j)):
                cv.dot(round(px) + i, round(py) + j, 8, T.white)
        c, m = cx // 2, cy // 4
        cv.text(c - 2, m - (r + 6) // 4 - 1, 'WRITE', T.text)
        cv.text(c - 2, m + (r + 6) // 4 + 1, 'READ', T.text)
        for s, at in (('IN', c - r // 2 - 4), ('OUT', c + r // 2 + 4)):
            for i, ch in enumerate(s):
                cv.text(at, m - len(s) // 2 + i, ch, T.text)


class Movers(Section):
    """Programs by one measure. source(S) gives {name: value}."""

    def __init__(self, x, y, w, h, title, source, show, floor):
        super().__init__(x, y, w, h)
        self.title, self.source, self.show = title, source, show
        self.floor, self.slots = floor, {}

    def live(self, cv, T, S, E):
        p = self.shell(cv, T)
        x, y, w, h = self.x + 3, self.y + 1, self.w - 5, self.h - 2
        v = self.source(S)
        rows = sorted((k for k in v if v[k] > 0), key=lambda k: -v[k])
        step = 2 if h >= 9 else 1
        n = -(-h // step)
        shown = sorted(hold(self.slots, n, rows), key=lambda k: k is None)
        for i, k in enumerate(shown):
            r = y + i * step
            if k is None:
                cv.text(x, r, '--', p.grid)
                continue
            a = v.get(k, 0)
            on = a >= self.floor
            cv.text(x, r, k.upper()[:w - 13], p.white if on else p.text)
            right(cv, x + w - 7, r, self.show(a), p.white if on else p.text)
            if on:
                tag(cv, T, x + w - 5, r, 'RUN', T.green)


moved = lambda by: {k: v[0] + v[1] for k, v in by.items()}


def layout(X, Y, W, H, panel):
    net = lambda S: [(n, [scale(v[i]) for v in S.net_hist])
                     for i, n in enumerate(('DOWN', 'UP'))]
    disk = lambda S: [(n, [scale(v[i]) for v in S.io_hist])
                      for i, n in enumerate(('READ', 'WRITE'))]
    load = lambda S: [(n, [v[i] for v in S.hist])
                      for i, n in ((1, 'CPU'), (2, 'GPU'))]
    who = lambda x, y, w, h: (
        lambda k: [Movers(x, y, w, k[0], 'NETWORK', lambda S: moved(S.net_by),
                          rate, 1024),
                   Movers(x, y + k[0], w, k[1], 'DISK',
                          lambda S: moved(S.io_by), rate, 1024),
                   Movers(x, y + k[0] + k[1], w, h - k[0] - k[1], 'CPU',
                          lambda S: S.use, pct, 0.05)])(
                              (h // 3, h // 3))
    if W < 90 or H < 24:
        a = W * 58 // 100
        return [Ball(X, Y, a, H)] + who(X + a, Y, W - a, H)
    side = max(34, W * 22 // 100)
    b = W - side
    t = H if H < 34 else H * 68 // 100
    out = [Ball(X, Y, b, t)] + who(X + b, Y, side, H)
    if t < H:
        n = 3 if b >= 100 else 2
        for i, (title, src, marks) in enumerate((
                ('NETWORK', net, MARKS), ('DISK', disk, MARKS),
                ('PROCESSORS', load, ('100', '50', '0')))[:n]):
            a = b * i // n
            out.append(Trace(X + a, Y + t, b * (i + 1) // n - a, H - t, title,
                             src, marks))
    return out
