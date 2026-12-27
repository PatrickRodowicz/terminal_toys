"""F8, systems: how much is left of everything that can run out."""
from .alerts import (cpu_wait, full, held, hot, ram, swap_full, tightest, vram)
from .flat import Dials, Section, line, tag
from .parts import MB, pct, ratio, right, size


def loads(S):
    g = S.gpu
    idle = sum(v < 0.1 for v in S.cores)
    f = lambda a, b: g[b] - g[a] if g.get(a) is not None and g.get(b) else None
    spare = f('watts', 'limit')
    return [('CPU', S.cpu, '%d OF %d IDLE' % (idle, len(S.cores)), 0),
            ('GPU', g.get('load'),
             '' if spare is None else '%d W LEFT' % max(0, spare), 0)]


def stores(S):
    k = lambda n: S.meminfo.get(n, 0) * 1024
    used, total = S.gpu.get('used'), S.gpu.get('total')
    left = lambda v: '%s LEFT' % size(v)
    return [('RAM', S.mem, left(k('MemAvailable')), ram(S)),
            ('VIDEO', ratio(used, total),
             '' if not total else left((total - (used or 0)) * MB), vram(S)),
            ('SWAP', S.swap, left(k('SwapFree')), swap_full(S))]


class Storage(Section):
    """Fullest first. Two lines each where there is height for it."""

    title = 'STORAGE'

    def live(self, cv, T, S, E):
        rows = sorted(S.mounts, key=lambda m: -m[1] / m[2])
        level = max((full(u / t) for _, u, t, _ in rows), default=0)
        p = self.shell(cv, T, level)
        x, y, w, h = self.x + 3, self.y + 1, self.w - 5, self.h - 2
        step = max(1, min(3, (h + 1) // max(1, len(rows))))
        name = min(14, w // 4)
        for i, (k, used, total, _) in enumerate(rows[:-(-h // step)]):
            r, v = y + i * step, used / total
            mark = full(v)
            cv.text(x, r, k.upper()[:name], p.white if mark else p.text)
            right(cv, x + w - 1, r, '%s LEFT' % size(total - used), p.white)
            right(cv, x + w - 12, r, pct(v), p.text)
            line(cv, p, x + name + 1, r, w - name - 18, v)


class Room(Section):
    """Degrees left before each sensor's limit, least first."""

    title = 'HEAT'

    def live(self, cv, T, S, E):
        top = tightest(S)
        level = max((hot(S, k, l) for _, k, _, l in S.heat), default=0)
        p = self.shell(cv, T, level)
        x, y, w, h = self.x + 3, self.y + 1, self.w - 5, self.h - 2
        rows = sorted(((l - t, k, t, l) for _, k, t, l in S.heat if l))
        if top and not level:
            tag(cv, T, x + w - 8, y, 'NORMAL', T.green)
            cv.text(x, y, 'LEAST LEFT', p.text)
            cv.text(x + 11, y, '%s, %d°' % (top[1], top[0]), p.white)
        elif top:
            cv.text(x, y, 'TOO HOT', p.white)
            cv.text(x + 11, y, top[1], p.white)
        y, h = y + 2, h - 2
        cols = 2 if w >= 56 else 1
        step = 2 if len(rows) / cols * 2 <= h + 1 else 1
        n = min(-(-h // step), -(-len(rows) // cols))
        cw = (w - 3 * (cols - 1)) // cols
        for i, (room, k, t, l) in enumerate(rows[:n * cols]):
            c, r = x + i // n * (cw + 3), y + i % n * step
            cv.text(c, r, k[:6], p.text)
            line(cv, p, c + 7, r, cw - 17, t / l)
            right(cv, c + cw - 1, r, '%d° LEFT' % room, p.white)


class Waits(Section):
    """What programs are being kept waiting for: the sign of having run out."""

    title = 'WAITING FOR'

    def live(self, cv, T, S, E):
        why, stop = held(S)
        now = {k: S.psi.get(k, [None])[0] for k in ('cpu', 'memory', 'io')}
        level = max(stop, cpu_wait(now['cpu']))
        p = self.shell(cv, T, level)
        x, y, w, h = self.x + 3, self.y + 1, self.w - 5, self.h - 2
        rows = [(n, now[k]) for n, k in (('CPU', 'cpu'), ('MEMORY', 'memory'),
                                         ('DISK', 'io'))]
        step = max(1, min(4, h // 5))
        for i, (name, v) in enumerate(rows[:h]):
            r = y + i * step
            cv.text(x, r, name, p.text)
            right(cv, x + w - 1, r, '--' if v is None else '%.0f%%' % v, p.white)
            line(cv, p, x + 8, r, w - 14, None if v is None else
                 E(('wait', name), v / 100))
        r = y + 3 * step
        for name, s in (('GPU HELD BY', why),
                        ('GPU LIMIT', '--' if not S.gpu.get('limit') else
                         '%d OF %d W' % (S.gpu.get('watts') or 0,
                                         S.gpu['limit']))):
            if r < y + h and len(name) + len(s) < w:
                cv.text(x, r, name, p.text)
                right(cv, x + w - 1, r, s, p.white)
            r += step


def layout(X, Y, W, H, panel):
    t = H // 2
    if W < 100:
        five = lambda S: loads(S) + stores(S)
        a = W * 54 // 100
        return [Dials(X, Y, W, t, 'IN USE', 5, five),
                Storage(X, Y + t, a, H - t), Room(X + a, Y + t, W - a, H - t)]
    a = W * 2 // 5
    b, c = W * 38 // 100, W * 40 // 100
    y, h = Y + t, H - t
    return [Dials(X, Y, a, t, 'PROCESSORS', 2, loads),
            Dials(X + a, Y, W - a, t, 'MEMORY', 3, stores),
            Storage(X, y, b, h), Room(X + b, y, c, h),
            Waits(X + b + c, y, W - b - c, h)]
