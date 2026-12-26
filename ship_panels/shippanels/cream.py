"""The cream screens: the four-strip console, and the two-screen station."""
import re

from .canvas import HALFTONE, mix
from .font import SMALL, word
from .pages import GB, count, ratio, right, size
from .screen import Module, bar, logscale, rate, status

MB = 1024 ** 2


def pct(v):
    return '--' if v is None else '%d%%' % round(v * 100)


def columns(x, w, specs):
    """Side by side modules. specs are (min width, weight, make); the last
    ones listed as least important go first when there is no room."""
    keep = list(specs)
    while len(keep) > 1 and sum(s[0] + 1 for s in keep) - 1 > w:
        keep.remove(max(keep, key=lambda s: s[2]))
    spare = w - sum(s[0] + 1 for s in keep) + 1
    total = sum(s[1] for s in keep) or 1
    out, used, seen = [], 0, 0
    for low, weight, _, make in keep:
        seen += weight
        extra = spare * seen // total - used
        used += extra
        out.append(make(x, low + extra))
        x += low + extra + 1
    return out


# -- parts ---------------------------------------------------------------------

class Strip(Module):
    """One lit band. Sections are ruled off on it."""

    def __init__(self, x, y, w, h, parts):
        super().__init__(x, y, w, h)
        self.parts = parts

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        cv.slab(x, y * 2, w, h * 2, T.slab, 0 if isinstance(self.parts[-1], Red)
                else 4, glow=T.glow, radius=8, power=0.2)
        for m in self.parts[1:]:
            for r in range(y, y + h):
                cv.text(m.x - 1, r, '│', T.ink)


def unit(cv, T, x, y, w, name, value, on=False, rows=2):
    """A dark module with its name and reading."""
    cv.rect(x, y * 2, w, rows * 2, T.ink, True)
    if rows > 1:
        cv.rect(x, y * 2, 1, rows * 2, T.white if on else T.mid)
        cv.text(x + 2, y, name[:w - 2], T.text)
        right(cv, x + w - 2, y + rows - 1, value[:w - 2], T.white)
    else:
        cv.text(x + 1, y, name[:w - len(value) - 2], T.text)
        right(cv, x + w - 2, y, value, T.white)


class Units(Module):
    """A titled grid of dark modules."""

    def __init__(self, x, y, w, h, title, cols, source, least=10):
        super().__init__(x, y, w, h)
        self.title, self.source = title, source
        self.cols = max(1, min(cols, (w - 1) // (least + 1)))

    def live(self, cv, T, S, E):
        items = self.source(S)
        x, y, w = self.x + 1, self.y, self.w - 1
        cv.text(x, y, self.title[:w], T.ink)
        c = self.cols
        rows, pitch = 2, 3
        if self.h // 3 * c < len(items) and w // c >= 13:
            rows, pitch = 1, 2
        else:                   # taller modules where there is height to fill
            pitch = max(3, min(6, self.h // max(1, -(-len(items) // c))))
            rows = pitch - 1
        n = self.h // pitch
        for i, (name, value, on) in enumerate(items[:n * c]):
            a, b = x + w * (i % c) // c, x + w * (i % c + 1) // c
            unit(cv, T, a, y + 1 + i // c * pitch, b - a - 1, name, value, on,
                 rows)


class Rails(Module):
    """Pale rows, each a name, a bar and a figure."""

    def __init__(self, x, y, w, h, title, source):
        super().__init__(x, y, w, h)
        self.title, self.source = title, source

    def live(self, cv, T, S, E):
        x, y, w = self.x + 1, self.y, self.w - 2
        cv.text(x, y, self.title[:w], T.ink)
        for i, (name, v, value) in enumerate(self.source(S)[:self.h - 1]):
            r = y + 1 + i
            cv.rect(x, r * 2, w, 2, T.pale if i % 2 == 0 else T.slab, True)
            cv.text(x + 1, r, name[:8], T.ink)
            right(cv, x + w - 2, r, value, T.ink)
            n = w - 17
            if n >= 3 and v is not None:
                bar(cv, T, x + 9, r, n, E((self.title, name), v), T.white)
                if i % 2:       # or the tracks run together
                    cv.rect(x + 9, r * 2, n, 2, mix(T.ink, T.inkdim, 0.25))


class Red(Module):
    """The busiest programs, in % of one core."""

    def fixed(self, cv, T, S):
        cv.slab(self.x, self.y * 2, self.w, self.h * 2, T.red, 4)

    def live(self, cv, T, S, E):
        x, y, w = self.x + 1, self.y, self.w - 2
        cv.text(x, y, 'BUSIEST %'[:w], T.ink)
        for i, (use, name) in enumerate(S.procs[:self.h - 3]):
            r = y + 1 + i
            cv.text(x, r, name.upper()[:w - 6], T.ink)
            cv.rect(x + w - 5, r * 2, 5, 2, T.ink)
            right(cv, x + w - 2, r, '%d' % round(use * 100), T.white)


class Tall(Module):
    """Three white columns and their figures."""

    def live(self, cv, T, S, E):
        x, y, w, h = self.x, self.y, self.w, self.h
        n = 3
        for i, (name, v) in enumerate((('CPU', S.cpu), ('GPU', S.gpu.get('load')),
                                       ('RAM', S.mem))):
            a = x + 1 + (w - 1) * i // n
            b = x + (w - 1) * (i + 1) // n
            k = b - a
            top, ph = y * 2 + 1, h * 2 - 5
            cv.rect(a, top, k, ph, T.ink, True)
            lit = round((E(('tall', name), v) or 0) * ph)
            cv.rect(a, top + ph - lit, k, lit, T.white)
            cv.text(a, y + h - 2, name, T.ink)
            right(cv, b - 1, y + h - 1, pct(v), T.ink)


class Crowd(Module):
    """One mark per program instance, oldest first. Solid while it runs."""

    def live(self, cv, T, S, E):
        x, y, w, h = self.x + 1, self.y, self.w - 2, self.h
        people = S.crowd
        cv.text(x, y, 'PROCESSES', T.ink)
        rows = h - 2
        step = 2 if (w + 1) // 2 * rows >= len(people) else 1
        cols = (w + step - 1) // step
        shown = people[-cols * rows:]
        drop = max(1, min(2, rows // max(1, -(-len(shown) // cols))))
        note = '%d' % len(people)
        if len(shown) < len(people):
            note = 'NEWEST %d OF %s' % (len(shown), note)
        right(cv, x + w - 1, y, note[:w - 10], T.ink)
        for i, (pid, state, busy) in enumerate(shown):
            g = E(('p', pid), 1.0 if busy else 0.0, 0.3)
            cx, cy = x + i % cols * step, y + 1 + i // cols * drop
            if state in 'DZ':
                cv.text(cx, cy, '■', T.red)
            elif g > 0.15:
                cv.text(cx, cy, '■', mix(T.slab, T.white, min(1, g * 1.5)))
            else:
                cv.text(cx, cy, '▪', T.inkdim)
        # forget the dead, or the easing table grows for ever
        if len(E.v) > 4000:
            for k in [k for k in E.v if isinstance(k, tuple) and k[0] == 'p']:
                del E.v[k]


class Tube(Module):
    """One dark upright: swap."""

    def live(self, cv, T, S, E):
        x, y, w, h = self.x + 1, self.y, self.w - 2, self.h
        cv.text(x, y, 'SWAP'[:w], T.ink)
        cv.rect(x, y * 2 + 2, w, h * 2 - 6, T.ink, True)
        n = h * 2 - 8
        k = round(n * (E('tube', S.swap) or 0))
        cv.rect(x + 1, y * 2 + 3 + n - k, w - 2, k, T.white)
        cv.text(x, y + h - 2, pct(S.swap), T.ink)


class Traffic(Module):
    """Disk traffic, a pair of bars a second, on a log scale."""
    TOP = 1e10

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        cv.rect(x + 1, y * 2 + 2, w - 1, h * 2 - 4, T.ink, True)
        cv.text(x + 1, y, 'DISK TRAFFIC', T.ink)
        self.base, self.n = (y + h - 1) * 2, h * 2 - 5
        for v, s in ((1e9, '1G'), (1e6, '1M'), (1e3, '1K')):
            r = (self.base - 1 - round(logscale(v, self.TOP) * self.n)) // 2
            cv.text(x + 2, r, s, T.mid)
            cv.text(x + 5, r, '┈' * (w - 6), T.grid)
        if w > 34:
            cv.text(x + w - 16, y, '■', T.white)
            cv.text(x + w - 14, y, 'READ', T.ink)
            cv.text(x + w - 8, y, '■', T.inkdim)
            cv.text(x + w - 6, y, 'WRITE', T.ink)

    def live(self, cv, T, S, E):
        x, w = self.x, self.w
        n = (w - 6) // 3
        hist = list(S.io_hist)[-n:]
        x0 = x + w - 1 - len(hist) * 3
        for i, pair in enumerate(hist):
            for j, (v, col) in enumerate(zip(pair, (T.white, T.mid))):
                k = round(logscale(v, self.TOP) * self.n)
                if v > 0:
                    k = max(1, k)
                cx = x0 + i * 3 + j
                if k:
                    for r in range((self.base - k) // 2, self.base // 2):
                        cv.blank(cx, r)
                    cv.rect(cx, self.base - k, 1, k, col)
        cv.text(x + 1, self.y + self.h - 1, '%ds AGO' % n, T.ink)
        right(cv, x + w - 2, self.y + self.h - 1, 'NOW', T.ink)


class Buttons(Module):
    """Status lamps along the foot, white when lit."""

    def live(self, cv, T, S, E):
        items = status(S)
        x = self.x + 1
        w = self.w - 4         # clear of the cut corner
        for i, (name, on, alarm) in enumerate(items):
            a = x + w * i // len(items)
            k = x + w * (i + 1) // len(items) - a - 1
            g = E(('btn', name), 1.0 if on else 0.0, 0.12)
            cv.rect(a, self.y * 2, k, 3, mix(T.ink, T.red if alarm else T.white,
                                             g), True)
            cv.text(a + max(0, (k - len(name)) // 2), self.y, name[:k],
                    mix(T.text, T.white if alarm else T.ink, g))


class Cards(Module):
    """A rack of numbered cards: code, four digits, and a line of print."""

    def __init__(self, x, y, w, h, source, edge=8, foot=''):
        super().__init__(x, y, w, h)
        self.source, self.edge, self.foot = source, edge, foot
        self.slots = {}

    def place(self):
        w = self.w - self.edge
        self.cols = max(1, min(8, w // 18))
        self.rows = max(1, min(2, (self.h + 1) // 8))
        ch = (self.h + 1) // self.rows - 1
        return [(self.x + w * c // self.cols, self.y + r * (ch + 1),
                 w * (c + 1) // self.cols - w * c // self.cols - 1, ch)
                for r in range(self.rows) for c in range(self.cols)]

    def fixed(self, cv, T, S):
        self.spots = self.place()
        x = self.x + self.w - self.edge
        for a, b, w, h in self.spots:
            cv.slab(a, b * 2, w, h * 2, T.pale, glow=T.glow, radius=8,
                    power=0.2)
        end = self.spots[-1]
        h = end[1] + end[3] - self.y
        cv.slab(x, self.y * 2, self.edge, h * 2, T.slab, 6 if h > 8 else 4,
                glow=T.glow, radius=8, power=0.3)
        for r in range(self.y + 2, self.y + h - 3):
            cv.text(x, r, HALFTONE * self.edge, T.inkdim)
        cv.text(x + 1, self.y, self.foot[:self.edge - 1], T.ink)
        cv.text(x + 1, self.y + h - 2, '✕', T.ink)

    def live(self, cv, T, S, E):
        cards = self.source(S, len(self.spots), self.slots)
        for i, (x, y, w, h) in enumerate(self.spots):
            card = cards[i] if i < len(cards) else None
            code, num, left, edge, on = card or ('----', '0000', '', '', False)
            faded = card is None or num == '----'
            g = E(('card', i), 1.0 if on else 0.0, 0.2)
            face = mix(T.pale, T.white, g) if not faded else mix(
                T.pale, T.slab, 0.7)
            ink = T.inkdim if faded else T.ink
            if card is None:
                ink = mix(T.slab, T.inkdim, 0.45)
            cv.rect(x, y * 2, w, h * 2, face)
            room = (h * 2 - 5) // 2
            a, b = word(code, w - 2, room), word(num, w - 2, room)
            pad = max(1, (h * 2 - 2 - len(a) * 2 - 1) // 2)
            cx = x + max(1, (w - len(a[0])) // 2)
            cv.bitmap(cx, y * 2 + pad, a, ink)
            cv.bitmap(cx, y * 2 + pad + len(a) + 1, b, ink)
            if card:
                r = y + h - 1
                bg = T.white if g > 0.5 else T.slab
                cv.rect(x, r * 2, w, 2, mix(bg, T.inkdim, 0.25))
                cv.text(x + 1, r, left[:w - len(edge) - 3], T.ink)
                right(cv, x + w - 2, r, edge, T.ink)


# -- F5: console ----------------------------------------------------------------

def cpu_time(S):
    return [(n, S.times.get(k), '%.1f' % (S.times.get(k, 0) * 100))
            for n, k in (('USER', 'user'), ('SYSTEM', 'system'),
                         ('NICE', 'nice'), ('WAIT', 'iowait'), ('IRQ', 'irq'),
                         ('SOFTIRQ', 'softirq'), ('STEAL', 'steal'),
                         ('IDLE', 'idle'))]


def sockets(S):
    g = lambda k: '%d' % S.socks[k] if k in S.socks else '--'
    return [('TCP OPEN', g('CurrEstab'), S.rx + S.tx > 2e4),
            ('UDP', g('UDP inuse'), False), ('ALL', g('sockets used'), False)]


def kernel(S):
    r = lambda k: count(S.rates.get(k, 0)) + '/S'
    fan = S.fans[0] if S.fans else ('FAN', None)
    return [('SWITCHES', r('ctxt'), True), ('INTERRUPTS', r('intr'), True),
            ('FAULTS', r('pgfault'), S.rates.get('pgfault', 0) > 0),
            ('FORKS', r('processes'), S.rates.get('processes', 0) > 0),
            ('OPEN FILES', count(S.files), False),
            ('THREADS', '%d' % S.tasks, False),
            ('CACHE', size(S.meminfo.get('Cached', 0) * 1024), False),
            ('DIRTY', size(S.meminfo.get('Dirty', 0) * 1024),
             S.meminfo.get('Writeback', 0) > 0),
            (fan[0][:7] + (' FAN' if fan[0] != 'FAN' else ''),
             '--' if fan[1] is None else '%d RPM' % fan[1], bool(fan[1]))]


def graphics(S):
    g = S.gpu
    f = lambda k: g[k] / 100 if g.get(k) is not None else None
    rows = (('CORE', g.get('load')), ('MEM BUS', f('membus')),
            ('VRAM', ratio(g.get('used'), g.get('total'))),
            ('POWER', ratio(g.get('watts'), g.get('limit'))),
            ('FAN', f('fan')), ('ENCODE', f('enc')), ('DECODE', f('dec')))
    return [(n, v, pct(v)) for n, v in rows]


def states(S):
    g = lambda *k: sum(S.states.get(i, 0) for i in k)
    return [('RUNNING', '%d' % g('R'), True),
            ('SLEEPING', '%d' % g('S', 'I'), False),
            ('BLOCKED', '%d' % g('D'), g('D') > 0),
            ('ZOMBIE', '%d' % g('Z'), g('Z') > 0)]


def gpu_units(S):
    g = S.gpu
    f = lambda s, k: s % g[k] if g.get(k) is not None else '--'
    link = ('GEN%d X%d' % (g['gen'], g['width'])
            if g.get('gen') and g.get('width') else '--')
    used = g.get('used')
    return [('GPU CLOCK', f('%d MHZ', 'clock'), (g.get('load') or 0) > 0.05),
            ('GPU POWER', f('%d W', 'watts'), (g.get('load') or 0) > 0.05),
            ('GPU TEMP', f('%d°C', 'temp'), False),
            ('VRAM', '--' if used is None else size(used * MB), False),
            ('PCIE', link, False),
            ('CPU TEMP', '--' if S.cpu_temp is None else '%d°C' % S.cpu_temp,
             False)]


def moving(S):
    rd = sum(v[0] for v in S.disks.values())
    wr = sum(v[1] for v in S.disks.values())
    f = [x for x in S.freq if x]
    return [('DISK READ', rate(rd), rd > 0), ('DISK WRITE', rate(wr), wr > 0),
            ('CPU CLOCK', '%.2f GHZ' % max(f) if f else '--', True),
            ('DOWNLINK', rate(S.rx), S.rx > 0), ('UPLINK', rate(S.tx), S.tx > 0),
            ('LOAD', '%.2f' % S.load[0], S.load[0] > S.threads)]


def digits(b):
    """Bytes as four digits and their unit."""
    for unit, k in (('MB', MB), ('GB', GB), ('TB', GB * 1024)):
        if b / k < 9999.5 or unit == 'TB':
            return '%04d' % min(9999, round(b / k)), unit


def codename(s):
    s = ''.join(c for c in s.upper() if c in SMALL and c not in ' -')
    return s[:4].ljust(4, '-')


def stores(S, n, slots):
    """A card per drive, free space on it, then the network ports."""
    full = {}
    for _, used, total, disk in S.mounts:
        a = full.setdefault(disk, [0, 0])
        a[0] += used
        a[1] += total
    out = []
    for d in S.drives:
        m = re.fullmatch(r'(sd|vd|hd)([a-z])|(nvme)(\d)n1', d)
        code = codename(d)
        if m:
            code = ('NV-' + m[4] if m[3] else m[1] + '-' + m[2]).upper()
        on = sum(S.disks.get(d, (0, 0))) > 0
        if d in full:
            u, t = full[d]
            num = '%04d' % min(9999, (t - u) // GB)
            out.append((code, num, 'GB FREE', '%d%%' % round(u / t * 100), on))
        else:
            out.append((code, '----', 'NO MOUNT', '', on))
    for k in S.nics:
        num, unit = digits(S.net_total.get(k, (0, 0))[0])
        out.append((codename(k), num, unit + ' IN', '',
                    sum(S.nets.get(k, (0, 0))) > 0))
    return out[:n]


FLOOR = {'a': 8, 'b': 9, 'c': 9, 'd': 7}


def console(X, Y, W, H, panel=None):
    for keep in ('abcd', 'bcd', 'cd', 'd'):
        if sum(FLOOR[k] + 1 for k in keep) - 1 <= H:
            break
    h = {k: FLOOR[k] for k in keep}
    spare = H - sum(h.values()) - len(keep) + 1
    # The rack wants two rows of cards first, then the others fill out.
    want = [('d', 15), ('a', 10), ('b', 10), ('c', 10), ('b', 13), ('c', 13),
            ('d', 19), ('b', 21), ('c', 99)]
    if 'c' not in h:
        want.append(('d', 99))
    for k, top in want:
        if k in h:
            if (k, top) == ('d', 15) and h['d'] + spare < 15:
                continue
            n = max(0, min(spare, top - h[k]))
            h[k] += n
            spare -= n
    y, out = Y, []

    def strip(n, specs):
        parts = columns(X, W, specs(y, n))
        flat = [m for p in parts for m in (p if isinstance(p, list) else [p])]
        heads = [p[0] if isinstance(p, list) else p for p in parts]
        return [Strip(X, y, W, n, heads)] + flat

    make = {
        'a': lambda y, n: [
            (26, 2, 0, lambda x, w: Rails(x, y, w, n, 'CPU TIME %', cpu_time)),
            (14, 0, 4, lambda x, w: Units(x, y, w, n, 'SOCKETS', 1, sockets)),
            (28, 5, 1, lambda x, w: Units(x, y, w, n, 'KERNEL', 3, kernel,
                                          14 if w > 47 else 11)),
            (25, 2, 3, lambda x, w: Rails(x, y, w, n, 'GRAPHICS', graphics)),
            (20, 1, 2, lambda x, w: Red(x, y, w, n))],
        'b': lambda y, n: [
            (13, 1, 3, lambda x, w: Units(x, y, w, n, 'STATE',
                                          2 if w > 23 else 1, states)),
            (19, 1, 1, lambda x, w: Tall(x, y, w, n)),
            (24, 6, 0, lambda x, w: Crowd(x, y, w, n)),
            (27, 2, 2, lambda x, w: Units(x, y, w, n, 'READINGS', 2,
                                          gpu_units)),
            (7, 0, 4, lambda x, w: Tube(x, y, w, n))],
        'c': lambda y, n: [
            (30, 5, 0, lambda x, w: Traffic(x, y, w, n)),
            (29, 4, 1, lambda x, w: [
                Units(x, y, w, n - 3, 'TRANSFER', 3, moving, 11),
                Buttons(x, y + n - 2, w, 2)])],
    }
    for k in keep:
        if k == 'd':
            out.append(Cards(X, y, W, h[k], stores, foot='STORES'))
        else:
            out += strip(h[k], make[k])
        y += h[k] + 1
    return out


# -- F6: station -----------------------------------------------------------------

class Engines(Module):
    """Upright gauges. The flag marks the recent peak, the foot is now."""

    def read(self, S):
        rd = sum(v[0] for v in S.disks.values())
        wr = sum(v[1] for v in S.disks.values())
        g = S.gpu.get('load')
        flow = lambda v: (logscale(v), rate(v))
        return (('CPU', S.cpu, pct(S.cpu)), ('GPU', g, pct(g)),
                ('READ',) + flow(rd), ('WRITE',) + flow(wr),
                ('DOWN',) + flow(S.rx), ('UP',) + flow(S.tx))

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        n = min(6, max(2, w // 15))
        self.peak = {}
        self.top, self.n = y + 2, h - 4         # rows inside a tube
        self.tubes = []
        for i in range(n):
            a = x + w * i // n
            k = w * (i + 1) // n - w * i // n
            tw = max(5, min(9, k - 9))
            tx = a + max(3, (k - tw - 3) // 2)
            self.tubes.append((tx, tw))
            cv.frame(tx, self.top - 1, tw, self.n + 2, T.line)
            cv.slab(tx, self.top * 2 - 1, tw, self.n * 2 + 2, T.bg,
                    glow=T.glow, radius=8, power=0.5)
            for j in range(self.n):
                major = self.major(j)
                cv.text(tx - 2 + (not major), self.top + j,
                        '━━' if major else '─', T.line if major else T.mid)
            cv.text(tx + 1, self.top, HALFTONE * (tw - 2), T.mid)

    def major(self, j):
        n = self.n - 1
        return any(round(n * q / 4) == j for q in range(5))

    def live(self, cv, T, S, E):
        for (x, w), (name, v, s) in zip(self.tubes, self.read(S)):
            cv.text(x + (w - len(name)) // 2, self.y, name, T.white)
            foot = self.top + self.n + 1
            cv.text(x + (w - len(s)) // 2, foot, s, T.text)
            if v is None:
                continue
            g = E(('eng', name), max(0, min(1, v)))
            n = self.n * 2
            k = round(g * n)
            base = (self.top + self.n) * 2
            for r in range((base - k) // 2, base // 2):
                cv.blank(x + 2, r, w - 4)
            cv.rect(x + 2, base - k, w - 4, k, T.white, False)
            # highest reading of the last 30 s
            seen = [(t + E.dt, a, b) for t, a, b in self.peak.get(name, ())
                    if t < 30 and a > v]
            self.peak[name] = seen = seen + [(0, min(1, v), s)]
            _, p, text = seen[0]
            r = self.top + self.n - 1 - round(p * (self.n - 1))
            cv.text(x + w, r, '◀', T.white)
            cv.rect(x + w + 1, r * 2, len(text), 2, T.line)
            cv.text(x + w + 1, r, text, T.ink)


class Quad(Module):
    """The physical cores that share a cache, one bar each."""

    def __init__(self, x, y, w, h, index):
        super().__init__(x, y, w, h)
        self.index = index

    def cores(self, S):
        if self.index < len(S.clusters):
            return S.clusters[self.index]
        return []

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        cores = self.cores(S)
        if not cores:
            return
        s = 'CORES %d-%d' % (cores[0][0], cores[-1][0])
        cv.text(x + (w - len(s)) // 2, y, s, T.white)
        cv.frame(x, y + 1, w, h - 2, T.line)
        cv.slab(x, y * 2 + 3, w, h * 2 - 6, T.bg, glow=T.glow, radius=8,
                power=0.5)
        self.n = h - 4
        for q in range(5):
            r = y + 2 + round((self.n - 1) * q / 4)
            cv.text(x + 1, r, '─' * (w - 2), T.grid)
            cv.text(x - 1, r, '━', T.line)
        self.pitch = max(2, (w - 2) // len(cores))
        self.cores_shown = cores[:(w - 2) // self.pitch]
        self.x0 = x + 1 + (w - 2 - self.pitch * len(self.cores_shown)) // 2

    def live(self, cv, T, S, E):
        if not self.cores(S):
            return
        base = (self.y + 2 + self.n) * 2
        for i, sib in enumerate(self.cores_shown):
            v = max(S.cores[t] for t in sib)
            k = round(E(('quad', sib[0]), v) * self.n * 2)
            w = max(1, self.pitch - 1 - (self.pitch > 5))
            x = self.x0 + i * self.pitch + (self.pitch - w) // 2
            cv.rect(x, (self.y + 2) * 2, w, self.n * 2, T.well)
            for r in range(self.y + 2, self.y + 2 + self.n):
                cv.blank(x, r, w)
            cv.rect(x, base - k, w, k, T.white)
            s = '%d' % sib[0]
            cv.text(x + max(0, (w - len(s)) // 2), self.y + self.h - 1, s,
                    T.text)


def programs(S, n, slots):
    """Largest programs by memory. Each keeps its slot while it stays in."""
    top = {k: (m, c) for m, c, k in S.programs[:n]}
    for i in [i for i, k in slots.items() if k not in top or i >= n]:
        del slots[i]
    held = set(slots.values())
    free = (i for i in range(n) if i not in slots)
    for i, k in zip(free, [k for k in top if k not in held]):
        slots[i] = k
    out = [None] * n
    for i, k in slots.items():
        m, c = top[k]
        num, unit = digits(m)
        out[i] = (codename(k), num, k.upper(), unit, S.use.get(k, 0) > 0.01)
    return out


def station(X, Y, W, H, panel=None):
    framed = panel is not None and panel.framed
    gap = 6 if framed else 1
    rack = H - gap - 11
    rack = 7 if rack < 15 else 15 if rack < 19 or W < 180 else 19
    top = H - gap - rack
    if panel is not None:
        panel.gap = Y + top, gap
    n = 2 if W >= 120 else 1 if W >= 90 else 0
    q = max(20, W * 15 // 100)
    ew = W - n * (q + 3)
    out = [Engines(X, Y, ew, top)]
    for i in range(n):
        out.append(Quad(X + ew + 2 + i * (q + 3), Y, q, top, i))
    out.append(Cards(X, Y + top + gap, W, rack, programs, foot='MEMORY'))
    return out
