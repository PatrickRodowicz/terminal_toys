"""F1, overview: is anything wrong, and which screen says more.

The only screen that repeats readings. Everything else has one home.
"""
import math
import platform

from .canvas import mix
from .font import pinwheel, word
from .alerts import (checks, full, hot, ram, short, swap_full, tightest, vram,
                     worst)
from .parts import (TONES, Chart, Deck, Foot, Lamps, bar, card, logscale,
                    polyline, rate, right)
from .screen import Module


class Checks(Module):
    """A row for each check, grouped by the screen that says more."""

    def fixed(self, cv, T, S):
        cv.frame(self.x, self.y, self.w, self.h, T.line)
        cv.text(self.x + 2, self.y, ' CHECKS ', T.white)
        for r in range(self.y + 1, self.y + self.h - 1):
            cv.text(self.x + 5, r, '│', T.grid)

    def live(self, cv, T, S, E):
        x, y, w = self.x, self.y + 1, self.w
        room = self.h - 2
        rows = checks(S)
        if len(rows) > room:            # keep the worst, in order
            top = sorted(rows, key=lambda c: -c[3])[:room]
            rows = [c for c in rows if c in top]
        groups = len({c[0] for c in rows}) - 1
        gap = len(rows) + groups <= room
        wide = gap and len(rows) * 2 - 1 <= room
        last = None
        for key, name, value, level in rows:
            if last and gap and (wide or key != last):
                cv.text(x + 1, y, '─' * (w - 2), T.grid if key == last
                        else T.mid)
                cv.text(x + 5, y, '┼', T.grid if key == last else T.mid)
                y += 1
            if key != last:
                cv.text(x + 2, y, key, T.white)
            last = key
            if level:           # the whole row, so it cannot be missed
                cv.rect(x + 6, y * 2, w - 8, 2, getattr(T, TONES[level]))
            else:
                cv.rect(x + w - 4, y * 2, 2, 2, T.slab)
            cv.text(x + 7, y, name, T.ink if level else T.text)
            right(cv, x + w - 6, y, value[:w - 13 - len(name)],
                  T.ink if level else T.white)
            y += 1


def subjects(S):
    """A lamp for each screen: lit, orange or red."""
    v = worst(S)
    return [(n, True, v.get(k, 0)) for k, n in (
        ('F2', 'GPU'), ('F3', 'DRIVES'), ('F4', 'NETWORK'), ('F5', 'CPU'),
        ('F6', 'MEMORY'), ('F7', 'HEAT'))]


def drives(S):
    return [(short(k), sum(S.disks.get(k, (0, 0))) > 0, 0) for k in S.drives]


class Banks(Module):
    """Two banks of four gauges on a tall slab."""

    def rows(self, S):
        """(name, 0..1, alert level). Being busy is not a fault; being full is."""
        g = S.gpu
        ratio = lambda a, b: g[a] / g[b] if g.get(a) and g.get(b) else None
        fan = g.get('fan')
        return (('GPU', g.get('load'), 0),
                ('VRAM', ratio('used', 'total'), vram(S)),
                ('PWR', ratio('watts', 'limit'), 0),
                ('FAN', fan / 100 if fan is not None else None, 0),
                ('CPU', S.cpu, 0), ('RAM', S.mem, ram(S)),
                ('SWAP', S.swap, swap_full(S)), ('ROOT', S.root, full(S.root)))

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
        for r, (name, v, level) in zip(rows, self.rows(S)):
            v = E(name, v)
            cv.text(x + 2, r, name, T.white)
            bar(cv, T, x + 8, r, w - 14, v,
                getattr(T, TONES[level]) if level else None)
            if v is not None:
                cv.text(x + w - 5, r, '%3d%%' % round(v * 100), T.ink)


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


class Load(Deck):
    def fixed(self, cv, T, S):
        self.base(cv, T, 'LOAD AVERAGE', '1M 5M 15M')

    def live(self, cv, T, S, E):
        top, _ = self.split()
        v = S.load[0] / S.threads
        self.gauge(cv, T, self.y + max(0, (top - 1) // 2), 'CAPACITY', E('la', v),
                   '%d%%' % round(v * 100))
        self.rack(cv, T, 'ABC', [('%.2f' % l, m) for l, m in
                                 zip(S.load, ('1M', '5M', '15M'))])


class Gpu(Deck):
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


class Link(Deck):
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


class Busy(Module):
    """How busy each drive is: range over a minute, bright at now."""

    def cols(self, n):
        iw = self.w - 7
        return [self.x + 5 + int((i + 0.5) * iw / max(1, n)) for i in range(n)]

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        cv.frame(x, y, w, h, T.line)
        n = 4 if (h - 5) % 4 == 0 else 2
        for i in range(n + 1):
            r = y + 2 + round((h - 5) * i / n)
            cv.text(x + 5, r, '─' * (w - 7), T.line if i in (0, n) else T.grid)
            cv.text(x + 1, r, '%3d' % (100 - 100 * i // n), T.text)
        cols = self.cols(len(S.drives))
        gap = cols[1] - cols[0] if len(cols) > 1 else 9
        for i, (c, d) in enumerate(zip(cols, S.drives)):
            for r in range(y + 2, y + h - 2):
                cv.text(c, r, '┼' if cv.ch[r][c] == '─' else '│', T.grid)
            if gap >= 4 or i % 2 == 0:
                cv.text(c - 1, y + h - 2, short(d), T.text)
        cv.rect(x + 1, y * 2, 10, 2, T.pale, True)
        cv.text(x + 1, y, '  DRIVES  ', T.ink)
        cv.text(x + w - 9, y + 1 if h > 9 else y, 'BUSY %', T.white)

    def live(self, cv, T, S, E):
        y0, span = (self.y + 2) * 2, (self.h - 5) * 2
        hist = list(S.busy_hist)
        row = lambda f: y0 + round((1 - f) * span)
        for c, d in zip(self.cols(len(S.drives)), S.drives):
            v = [h[d] for h in hist if d in h]
            if not v:
                continue
            a, b = row(max(v)), row(min(v))
            now = max(a, min(b, round(E(('busy', d), row(v[-1]), 0.2, None))))
            for r in range(min(a, now - 1) // 2, (max(b, now) + 1) // 2 + 1):
                cv.blank(c, r)
            cv.rect(c, a, 1, b - a + 1, T.mid)
            cv.rect(c, now - 1, 1, 2, T.white)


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
        """The sensor nearest its limit. Lit only when that is too near."""
        x, y, w = self.x + 1, self.y + 1, 12
        top = tightest(S)
        if top:
            room, name, t, limit, level = top
            col = getattr(T, TONES[level]) if level else T.slab
            h = min(8, self.h - 6)
            for r in range(y + 6, y + h):
                cv.text(x, r, '╱' * w, T.ink)
            cv.rect(x, y * 2, w, h * 2, col)
            cv.slab(x, (y + h) * 2 - 4, w, 4, col, 4, T.bg)
            cv.text(x + 1, y, name, T.ink)
            right(cv, x + w - 2, y, 'NOW', T.ink)
            rows = word('%d' % t, 9, 7)
            cv.bitmap(x + 1, y * 2 + 3, rows, T.ink)
            cv.text(x + w - 3, y + 5, '°C', T.ink)
            cv.text(x + 1, y + 5, 'MAX %d' % limit, T.ink)
            rest = sorted((l - v, k, v, l) for _, k, v, l in S.heat if l)[1:5]
            for i, (_, k, v, l) in enumerate(rest):
                r = y + h + 1 + i
                if r < self.y + self.h - 5 and self.side:
                    level = hot(S, k, l)
                    cv.text(x, r, '%-8s%3d' % (k[:8], v),
                            getattr(T, TONES[level]) if level else T.text)
        cv.text(x, self.y + self.h - 3, 'CPU THREADS', T.white)
        cv.text(x, self.y + self.h - 2, 'RANGE', T.mid)
        cv.text(x + 6, self.y + self.h - 2, '%d%%' % (want * 100), T.white)


def traffic(S):
    f = lambda i: [logscale(v[i]) for v in S.net_hist]
    return [('DOWN', 'white', f(0)), ('UP', 'mid', f(1))]


def note(S):
    return 'DISK R %s W %s' % (rate(sum(v[0] for v in S.disks.values())),
                               rate(sum(v[1] for v in S.disks.values())))


def layout(X, Y, W, H, panel):
    if not panel.framed:
        return compact(X, Y, W, H)
    a = max(24, W * 23 // 100)
    b = max(20, W * 20 // 100)
    c = max(9, W * 65 // 1000)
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
        Chart(xb, y2, b, t2, 'NETWORK', traffic, ('1G', '1M', '1K')),
        Lamps(xc, y2, c, t2, subjects),
        Busy(xd, y2, wd, t2),
        Link(X, y3, a, Y + H - y3),
        Checks(xb, y3, b, h3 + 1),
        Lamps(xc, y3, c, h3, drives),
        Lobes(xd, y3, wd, h3 + 1),
        Foot(xb, Y + H - 1, X + W - xb, 1, note),
    ]


def compact(X, Y, W, H):
    a = 28
    r = min(W - a - 1, max(30, (H - 1) * 2))
    m = W - a - r - 2
    hb = min(H, 12 if H < 30 else 20)
    out = [Banks(X, Y, a, hb)]
    if H - hb >= 6:
        out.append(Checks(X, Y + hb, a, H - hb))
    if m >= 24:
        t = (H - 1) // 2
        out += [Trend(X + a + 1, Y, m, t), Busy(X + a + 1, Y + t, m, H - 1 - t)]
    else:
        r = W - a - 1
    out += [Lobes(X + W - r, Y, r, H - 1),
            Foot(X + a + 1, Y + H - 1, W - a - 1, 1, note)]
    return out
