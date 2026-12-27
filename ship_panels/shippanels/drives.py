"""F3, drives: which one is busy, slow, full, hot or failing."""
from .alerts import (TONE, aged, bad, full, fullest, hot, short, slow)
from .overview import Busy
from .parts import (Bus, Foot, Grid, PairBars, Strip, Units, Wires, Zone, box,
                    count, logscale, pct, rate, right, size)
from .screen import Module


def tag(cv, T, x, y, w, name, value, on, tone=0):
    """An output: arrow, name, reading."""
    cv.text(x - 1, y, '▶', T.white if on else T.line)
    cv.blank(x, y, w)
    cv.rect(x, y * 2, w, 2, T.well)
    k = min(9, w // 2)
    cv.rect(x, y * 2, k, 2, T.slab if on else T.mid)
    cv.text(x + 1, y, name[:k - 1], T.ink if on else T.white)
    right(cv, x + w - 2, y, value[:w - k - 1], getattr(T, TONE[tone]) if tone
          else T.white if on else T.text)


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
        space = {}
        for _, used, total, disk in S.mounts:
            a = space.setdefault(disk, [0, 0, 0])
            a[0] += used
            a[1] += total
            a[2] = max(a[2], full(used / total))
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
            f = space.get(d)
            s = pct(f[0] / f[1]) if f else 'NO MOUNT'
            if f and self.zone >= 28:
                s = '%s FREE %s' % (size(f[1] - f[0]), s.rjust(4))
            tag(cv, T, self.tx, r, self.zone - 4, short(d), s, on,
                f[2] if f else 0)


class Health(Grid):
    """What the drives say about themselves, and how they are responding."""

    def __init__(self, x, y, w, h):
        self.last = {}
        super().__init__(x, y, w, h, 'DRIVE', (
            ('SIZE', 7, 5), ('IN USE', 8, 3), ('TEMP', 6, 2),
            ('BAD', 5, 6), ('WAIT', 8, 4), ('BUSY', 11, 1),
            ('HEALTH', 9, 0)), self.report, lambda S: len(S.drives), 14)

    def report(self, S):
        drives = S.drives
        if self.rows < len(drives):     # no room for all: trouble, then age
            drives = sorted(drives, key=lambda d: (
                S.health.get(d, {}).get('ok') is not False,
                -bad(S.health.get(d, {})), -aged(S.health.get(d, {}))))
        for d in drives:
            h, p = S.health.get(d, {}), S.perf.get(d, {})
            if p.get('wait') is not None:
                self.last[d] = p['wait']
            wait, hours = self.last.get(d, slow(S, d)[0]), h.get('hours')
            t, limit = S.temp_of(d) or (None, None)
            ok, worn = h.get('ok'), h.get('bad')
            yield (short(d).ljust(4) + ' ' + h.get('model', ''),
                   size(h['size']) if h.get('size') else '--',
                   '--' if hours is None else ('%.1f Y' % (hours / 8766),
                                               TONE[aged(h)]),
                   '--' if t is None else ('%d°' % t, TONE[hot(S, short(d), limit)]),
                   '--' if worn is None else (str(worn), TONE[bad(h)]),
                   '--' if wait is None else ('%.1f MS' % wait if wait < 100
                                              else '%.0f MS' % wait,
                                              TONE[slow(S, d)[1]]),
                   float(p.get('busy', 0)),
                   ('NO DATA', 'mid') if ok is None else
                   ('OK', 'white') if ok else ('FAILING', 'red'))


def users(S):
    rows = sorted(S.io_by.items(), key=lambda v: -sum(v[1]))
    return [(k, rate(r), rate(w)) for k, (r, w) in rows if r + w > 0]


def totals(S):
    used, room = sum(m[1] for m in S.mounts), sum(m[2] for m in S.mounts)
    top = fullest(S)
    old = max(((h['hours'], d) for d, h in S.health.items() if h.get('hours')),
              default=None)
    warm = max(((v[0] - v[1], v[0], d) for d in S.drives
                if (v := S.temp_of(d))), default=None)
    k = lambda a: size(S.meminfo.get(a, 0) * 1024)
    return [('FREE', '%s OF %s' % (size(room - used), size(room)), False),
            ('OLDEST', '--' if not old else '%s  %.1f Y' % (
                short(old[1]), old[0] / 8766),
             bool(old) and aged(S.health.get(old[1], {})) or False),
            ('HOTTEST', '--' if not warm else '%s  %d°' % (short(warm[2]),
                                                           warm[1]),
             bool(warm) and hot(S, short(warm[2]),
                               S.temp_of(warm[2])[1]) or False),
            ('OPERATIONS', count(sum(p['iops'] for p in S.perf.values()))
             + '/S', any(p['iops'] for p in S.perf.values())),
            ('YET TO WRITE', k('Dirty'), S.meminfo.get('Writeback', 0) > 0),
            ('FULLEST', '--' if not top else '%s  %s' % (
                top[1].upper()[:14], pct(top[0])),
             bool(top) and full(top[0]) or False)]


def note(S):
    w = S.psi.get('io', [None])[0]
    return '' if w is None else 'PROGRAMS WAITING ON DISK %.1f%%' % w


def layout(X, Y, W, H, panel):
    zone = max(21, W * 21 // 100)
    body = H - 2
    ram = lambda S: S.mem
    foot = Foot(X, Y + H - 1, W, 1, note)
    low = 15                    # the table under the wiring
    s = 26 if body >= 26 + 1 + low else body - low - 1
    if s < 14:
        s = body if body < 20 else 12
    out = [Zone(X + W - zone, Y, zone, s), Bus(X, Y, 6, s, 'MEMORY', ram),
           Storage(X + 6, Y, W - 6, s, zone)]
    h = body - s - 1
    if h < 6:
        return out + [foot]
    y2 = Y + s + 1
    if W < 120:
        return out + [Health(X, y2, W, h), foot]
    a, c = W * 52 // 100, max(28, W * 21 // 100)
    k = len(panel.S.drives) + 1
    if h - k - 1 >= 5:
        u = h - k - 1
        if u >= 18:             # tall windows: how busy each has been, too
            u = 8
            out.append(Busy(X, y2 + k + u + 2, a, h - k - u - 2))
        units = Units(X, y2 + k + 1, a, u, 'ALL DRIVES', 3, totals)
        out += [Health(X, y2, a, k),
                Strip(units.x, units.y, units.w, units.h, [units], 0), units]
    else:
        out.append(Health(X, y2, a, h))
    return out + [
        PairBars(X + a + 2, y2, W - a - c - 4, h, 'TRAFFIC', ('READ', 'WRITE'),
                 lambda S: S.io_hist, lambda v: logscale(v, 1e10),
                 ((6 / 7, '1G'), (3 / 7, '1M'), (0, '1K')), True),
        Grid(X + W - c, y2, c, h, 'USED BY', (('READ', 7, 1), ('WRITE', 7, 0)),
             users),
        foot]
