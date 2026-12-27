"""F5, processor: what is using it, on which threads, and is anything stuck."""
from .alerts import cpu_wait, stuck, zombies
from .canvas import mix
from .parts import (PairBars, Rack, Readout, Rails, Strip, Units, codename,
                    columns, count, hold, pct, right, smooth)
from .screen import Module


def clock(S):
    f = [x for x in S.freq if x]
    return max(f) / S.fmax if f and S.fmax else None


class Tall(Module):
    """All threads together, the busiest one, and clock against its limit."""

    def live(self, cv, T, S, E):
        x, y, w, h = self.x, self.y, self.w, self.h
        n = 3
        for i, (name, v) in enumerate((('ALL', S.cpu), ('TOP', max(S.cores)),
                                       ('CLK', clock(S)))):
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
            if pid in S.stuck:
                cv.text(cx, cy, '■', T.red)
            elif g > 0.15:
                cv.text(cx, cy, '■', mix(T.slab, T.white, min(1, g * 1.5)))
            else:
                cv.text(cx, cy, '▪', T.inkdim)
        # forget the dead, or the easing table grows for ever
        if len(E.v) > 4000:
            for k in [k for k in E.v if isinstance(k, tuple) and k[0] == 'p']:
                del E.v[k]


class Threads(Module):
    """Each thread: bright is now, dim is its average over 20 s."""

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        cv.rect(x + 1, y * 2 + 2, w - 1, h * 2 - 4, T.ink, True)
        cv.text(x + 1, y, 'THREADS', T.ink)
        self.base, self.n = (y + h - 1) * 2, h * 2 - 5
        for v, s in ((1, '100'), (0.5, ' 50')):
            r = (self.base - 1 - round(v * self.n)) // 2
            cv.text(x + 2, r, s, T.mid)
            cv.text(x + 6, r, '┈' * (w - 7), T.grid)
        n = S.threads
        self.pitch = max(1, (w - 7) // n)
        self.x0 = x + 6 + (w - 7 - self.pitch * n) // 2
        step = 1 if self.pitch >= 3 else 2 if self.pitch == 2 else 4
        for i in range(0, n, step):
            s = '%d' % i
            at = self.x0 + i * self.pitch
            if at + len(s) < x + w:
                cv.text(at, y + h - 1, s, T.ink)
        if w > 36:
            cv.text(x + w - 18, y, '■', T.white)
            cv.text(x + w - 16, y, 'NOW', T.ink)
            cv.text(x + w - 12, y, '■', T.inkdim)
            cv.text(x + w - 10, y, 'AVERAGE', T.ink)

    def live(self, cv, T, S, E):
        hist = list(S.core_hist)
        if not hist:
            return
        for i in range(S.threads):
            avg = sum(h[i] for h in hist) / len(hist)
            now = E(('th', i), S.cores[i], 0.3)
            at = self.x0 + i * self.pitch
            wide = max(1, self.pitch - 1)
            split = wide > 1
            for j, (v, col) in enumerate(((now, T.white), (avg, T.mid))):
                if j and not split:
                    break
                k = max(1, round(v * self.n))
                cw = wide - wide // 2 if j == 0 else wide // 2
                cx = at + j * (wide - wide // 2)
                for r in range((self.base - k) // 2, self.base // 2):
                    cv.blank(cx, r, cw)
                cv.rect(cx, self.base - k, cw, k, col)


def cpu_time(S):
    return [(n, S.times.get(k), '%.1f' % (S.times.get(k, 0) * 100))
            for n, k in (('PROGRAMS', 'user'), ('KERNEL', 'system'),
                         ('LOW PRIO', 'nice'), ('ON DISK', 'iowait'),
                         ('DEVICES', 'irq'), ('NETWORK', 'softirq'),
                         ('VM HOST', 'steal'), ('IDLE', 'idle'))]


def load(S):
    out = [('%s MIN' % n, v / S.threads, '%.2f' % v)
           for n, v in zip(('1', '5', '15'), S.load)]
    return out + [('RUNNING', S.running / S.threads, '%d' % S.running)]


def groups(S):
    """Load of each set of cores that shares a cache."""
    out = load(S)
    for c in S.clusters[:4]:
        t = [i for sib in c for i in sib]
        v = sum(S.cores[i] for i in t) / len(t)
        out.append(('CORE %d-%d' % (c[0][0], c[-1][0]), v, pct(v)))
    return out


def kernel(S):
    r = lambda k: count(S.rates.get(k, 0)) + '/S'
    f = [x for x in S.freq if x]
    g = lambda v: '%.2f GHZ' % v if f else '--'
    return [('SWITCHES', r('ctxt'), True), ('INTERRUPTS', r('intr'), True),
            ('NEW PROCESSES', r('processes'), S.rates.get('processes', 0) > 0),
            ('FASTEST', g(max(f, default=0)), True),
            ('AVERAGE', g(sum(f) / max(1, len(f))), False),
            ('SLOWEST', g(min(f, default=0)), False)]


def states(S):
    g = lambda *k: sum(S.states.get(i, 0) for i in k)
    return [('RUNNING', '%d' % g('R'), True),
            ('SLEEPING', '%d' % g('S', 'I'), False),
            ('STUCK', '%d' % len(S.stuck), stuck(S) or False),
            ('ZOMBIE', '%d' % g('Z'), zombies(S) or False)]


def totals(S):
    top = max(range(S.threads), key=lambda i: S.cores[i])
    return [('BUSIEST THREAD', '%d' % top, S.cores[top] > 0.5),
            ('KERNEL TASKS', '%d' % max(0, S.nproc - len(S.crowd)), False),
            ('PROCESSES', '%d' % S.nproc, False),
            ('THREADS', '%d' % S.tasks, False),
            ('PROGRAMS', '%d' % len(S.mem_by), False),
            ('OPEN FILES', count(S.files), False)]


def waiting(S):
    v = S.psi.get('cpu', (None,) * 3)
    f = lambda x: '--' if x is None else '%.1f' % x
    out = [('LAST %s' % n, f(x), 0 if i else cpu_wait(x)) for i, (n, x) in
           enumerate(zip(('10 S', '60 S', '5 MIN'), v))]
    return out + [('', '', 0),
                  ('STUCK NOW', '' if S.stuck else 'NONE', 0)] + [
        (k.upper(), '', 2) for k in S.stuck.values()]


def busiest(S, n, slots, E):
    """A card per program, in % of one thread."""
    avg = smooth(E, 'use', S.use)
    names = hold(slots, n, sorted(avg, key=lambda k: -avg[k]))
    out = []
    for k in names:
        v = avg.get(k, 0)
        out.append(k and (codename(k), '%04d' % min(9999, round(v * 100)),
                          k.upper(), '%', v > 0.05))
    return out


FLOOR = {'a': 8, 'b': 9, 'c': 9, 'd': 7}


def layout(X, Y, W, H, panel):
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

    linear = lambda v: v
    make = {
        'a': lambda y, n: [
            (26, 3, 0, lambda x, w: Rails(x, y, w, n, 'CPU TIME %', cpu_time)),
            (26, 2, 2, lambda x, w: Rails(x, y, w, n, 'LOAD', groups)),
            (28, 4, 1, lambda x, w: Units(x, y, w, n, 'KERNEL AND CLOCKS',
                                          3 if w > 47 else 2, kernel)),
            (21, 2, 3, lambda x, w: Readout(x, y, w, n, 'WAITING FOR CPU %',
                                            waiting, False))],
        'b': lambda y, n: [
            (13, 1, 3, lambda x, w: Units(x, y, w, n, 'STATE',
                                          2 if w > 23 else 1, states)),
            (19, 1, 1, lambda x, w: Tall(x, y, w, n)),
            (24, 6, 0, lambda x, w: Crowd(x, y, w, n)),
            (27, 2, 2, lambda x, w: Units(x, y, w, n, 'TOTALS', 2, totals))],
        'c': lambda y, n: [
            (56 if W > 90 else 34, 5, 0, lambda x, w: Threads(x, y, w, n)),
            (30, 4, 1, lambda x, w: PairBars(
                x, y, w, n, 'HISTORY %', ('PROGRAMS', 'KERNEL'),
                lambda S: S.cpu_hist, linear,
                ((1, '100'), (0.5, ' 50'))))],
    }
    for k in keep:
        if k == 'd':
            out.append(Rack(X, y, W, h[k], busiest, foot='% CPU'))
        else:
            out += strip(h[k], make[k])
        y += h[k] + 1
    return out
