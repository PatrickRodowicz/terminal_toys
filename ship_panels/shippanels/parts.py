"""Pieces the screens are built from."""
import math
import platform
import time

from .canvas import HALFTONE, mix
from .font import SMALL, word
from .screen import Module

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


def polyline(cv, pts, level, col, glow=False, thick=False):
    last = None
    for p in pts:
        if p is not None and last is not None:
            cv.line(last[0], last[1], p[0], p[1], level, col, glow, thick)
        last = p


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


class Deck(Module):
    """Two-tone slab: a gauge on top, a title strip, then a rack of cards."""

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
GB, MB = 1024 ** 3, 1024 ** 2
TONES = 'white', 'hot', 'red'       # by alert level: fine, look, act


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


class Strip(Module):
    """One lit band. Sections are ruled off on it."""

    def __init__(self, x, y, w, h, parts, cut=4):
        super().__init__(x, y, w, h)
        self.parts, self.cut = parts, cut

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        cv.slab(x, y * 2, w, h * 2, T.slab, 0 if isinstance(self.parts[-1], PairBars)
                else self.cut, glow=T.glow, radius=8, power=0.2)
        for m in self.parts[1:]:
            for r in range(y, y + h):
                cv.text(m.x - 1, r, '│', T.ink)


def unit(cv, T, x, y, w, name, value, on=False, rows=2):
    """A dark module with its name and reading. `on` lights its tick; an
    alert level, 1 or 2 as an int, colours the whole of it."""
    tone = on if type(on) is int else 0
    face = getattr(T, TONES[tone]) if tone else T.ink
    ink, name_ink = (T.ink, T.ink) if tone else (T.white, T.text)
    cv.rect(x, y * 2, w, rows * 2, face, True)
    if rows > 1:
        cv.rect(x, y * 2, 1, rows * 2, T.white if on else T.mid)
        cv.text(x + 2, y, name[:w - 2], name_ink)
        right(cv, x + w - 2, y + rows - 1, value[:w - 2], ink)
    else:
        cv.text(x + 1, y, name[:w - len(value) - 2], name_ink)
        right(cv, x + w - 2, y, value, ink)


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
            pitch = max(3, min(6, (self.h - 1) // max(1, -(-len(items) // c))))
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
            cv.text(x + 1, r, name[:9], T.ink)
            right(cv, x + w - 2, r, value, T.ink)
            n = w - 19
            if n >= 3 and v is not None:
                bar(cv, T, x + 11, r, n, E((self.title, name), v), T.white)
                if i % 2:       # or the tracks run together
                    cv.rect(x + 11, r * 2, n, 2, mix(T.ink, T.inkdim, 0.25))


class Rack(Module):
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
        cards = self.source(S, len(self.spots), self.slots, E)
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


def digits(b):
    """Bytes as four digits and their unit."""
    for unit, k in (('MB', MB), ('GB', GB), ('TB', GB * 1024)):
        if b / k < 9999.5 or unit == 'TB':
            return '%04d' % min(9999, round(b / k)), unit


def codename(s):
    s = ''.join(c for c in s.upper() if c in SMALL and c not in ' -')
    return s[:4].ljust(4, '-')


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
                col = mix(T.bg, (T.slab, T.hot, T.red)[alarm], g)
                cv.rect(self.x, y * 2, self.w, 3 if step == 3 else 2, col)
            fg = mix(T.mid, T.white if alarm == 2 else T.ink, min(1, g * 1.4))
            cv.text(self.x + max(0, (self.w - len(name)) // 2), y,
                    name[:self.w], fg)


class Foot(Module):
    """The strip along the bottom: date and time, and one line of the
    screen's own from note(S)."""

    def __init__(self, x, y, w, h, note=None):
        super().__init__(x, y, w, h)
        self.note = note

    def live(self, cv, T, S, E):
        x, y = self.x, self.y
        note = self.note(S) if self.note else ''
        for t in (time.strftime('%Y-%m-%d'), time.strftime('%H:%M:%S'),
                  'LINUX ' + platform.release().split('-')[0]):
            if x + len(t) + 6 > self.x + self.w - len(note):
                break
            cv.rect(x, y * 2, len(t) + 2, 2, T.slab)
            cv.text(x + 1, y, t, T.ink)
            x += len(t) + 3
        right(cv, self.x + self.w - 4, y, note, T.text)
        cv.text(self.x + self.w - 1, y, '✕', T.white)


class Readout(Module):
    """Names against figures. source(S) gives (name, figure, level); a row
    with a level lights up, and nothing else here has any colour."""

    def __init__(self, x, y, w, h, title, source, slab=True):
        super().__init__(x, y, w, h)
        self.title, self.source, self.slab = title, source, slab

    def fixed(self, cv, T, S):
        if self.slab:
            cv.slab(self.x, self.y * 2, self.w, self.h * 2, T.slab, 4,
                    glow=T.glow, radius=8, power=0.4)

    def live(self, cv, T, S, E):
        x, y, w = self.x + 1, self.y, self.w - 2
        cv.text(x, y, self.title[:w], T.ink)
        rows = self.source(S)
        room = self.h - 3
        step = 2 if len(rows) * 2 <= room else 1
        k = max((len(v) for _, v, _ in rows if v), default=3) + 2
        for i, (name, v, level) in enumerate(rows[:room // step]):
            r = y + 1 + i * step
            if not name:
                continue
            if level:
                cv.rect(x - 1, r * 2, w + 1, 2, getattr(T, TONES[level]))
            cv.text(x, r, name[:w - k - 1 if v else w], T.ink)
            if v:
                cv.rect(x + w - k, r * 2, k, 2, T.ink)
                right(cv, x + w - 2, r, v, T.white)


class Meters(Module):
    """Tall stacked meters. source(S) gives (name, 0..1 or None, figure, alert
    level); the pointer on the scale is the recent peak."""

    def __init__(self, x, y, w, h, title, source, top=100):
        super().__init__(x, y, w, h)
        self.title, self.source, self.top_mark = title, source, top

    def slots(self):
        n = self.count
        return [(self.x + 2 + (self.w - 3) * i // n, (self.w - 3) // n)
                for i in range(n)]

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        self.count = max(1, min(len(self.source(S)), (w - 3) // 9))
        cv.frame(x, y, w, h, T.line)
        cv.text(x + 2, y, ' ' + self.title + ' ', T.white)
        self.top, self.n = y + 3, h - 6
        marks = {round(self.n * i / 4): self.top_mark * (4 - i) // 4
                 for i in range(5)}
        for sx, _ in self.slots():
            for j in range(self.n + 1):
                cv.text(sx + 3, self.top + j, '├' if j in marks else '│', T.line)
                if j in marks:
                    cv.text(sx, self.top + j, '%3d' % marks[j], T.mid)

    def live(self, cv, T, S, E):
        base, n = self.top + self.n, (self.n + 1) * 2
        for (sx, sw), (name, v, s, level) in zip(self.slots(), self.source(S)):
            x, w = sx + 5, max(3, sw - 7)
            col = getattr(T, TONES[level]) if level else T.pale
            cv.text(x, self.y + 1, name[:sw - 5], col if level else T.white)
            cv.text(x, base + 1, s[:sw - 5], col if level else T.text)
            if v is None:
                continue
            v = max(0.0, min(1.0, E(('m', name), v)))
            lit = round(v * n)
            for j in range(n // 2):
                cv.rect(x, (base - j) * 2 + 1, w, 1,
                        col if j * 2 < lit else mix(T.bg, T.pale, 0.13))
            pk = max(v, E.v.get(('pk', name), 0) - E.dt * 0.03)
            E.v['pk', name] = pk
            cv.text(sx + 4, base - round(pk * self.n), '◀', T.white)


class Chart(Module):
    """Lines over time. series(S) gives (name, colour, values), newest last,
    a value every `dt` seconds; marks are the scale, top first."""

    def __init__(self, x, y, w, h, title, series, marks, dt=1.0):
        super().__init__(x, y, w, h)
        self.title, self.series, self.marks = title, series, marks
        self.dt = dt
        self.edge = max(len(m) for m in marks) + 1

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w - self.edge, self.h
        cv.frame(x, y, w, h, T.line)
        n = len(self.marks) - 1
        for i in range(1, 4):
            for j in range(1, h - 1):
                cv.text(x + w * i // 4, y + j, '│', T.grid, 0)
        for i, m in enumerate(self.marks):
            r = y + round((h - 1) * i / n)
            cv.text(x + w + 1, r, m, T.text)
            if 0 < i < n:
                cv.text(x + 1, r, '─' * (w - 2), T.grid, 0)
                for j in range(1, 4):
                    cv.text(x + w * j // 4, r, '┼', T.grid, 0)
        cv.text(x + 2, y, ' ' + self.title + ' ', T.white)

    def live(self, cv, T, S, E):
        x, y, w, h = self.x, self.y, self.w - self.edge, self.h
        at = x + w - 1
        dw, dh = (w - 2) * 2 - 1, (h - 2) * 4 - 2
        rows = self.series(S)
        most = max((len(v) for _, _, v in rows), default=0)
        n = max(8, min(120, most))
        for i, (name, col, vals) in enumerate(rows):
            vals = vals[-n:]
            pts, s = [], None
            for j, v in enumerate(vals):
                if v is None:
                    pts.append(None)
                    continue
                s = v if s is None else s + (v - s) * 0.6
                back = (len(vals) - 1 - j) / (n - 1)
                pts.append(((x + 1) * 2 + (1 - back) * dw, (y + 1) * 4
                            + (1 - max(0.0, min(1.0, s))) * dh))
            polyline(cv, pts, 3 if i == 0 else 2, getattr(T, col), i == 0,
                     True)
            if w - len(self.title) > 12 + 9 * len(rows):
                at -= len(name) + 4
                cv.text(at, y, ' ' + name + ' ', T.white)
                cv.text(at + len(name) + 2, y, '━', getattr(T, col))
        span = n * self.dt
        s = '%ds' % span if span < 120 else '%dm' % (span // 60)
        cv.text(x + 1, y + h - 1, '-' + s, T.text)


class PairBars(Module):
    """Two bars a second on a dark field let into a slab."""

    def __init__(self, x, y, w, h, title, names, source, scale, marks,
                 slab=False, dt=1):
        super().__init__(x, y, w, h)
        self.title, self.names, self.source = title, names, source
        self.scale, self.marks, self.slab, self.dt = scale, marks, slab, dt

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        if self.slab:
            cv.slab(x, y * 2, w, h * 2, T.slab, glow=T.glow, radius=7,
                    power=0.35)
        cv.rect(x + 1, y * 2 + 2, w - 2, h * 2 - 4, T.ink, True)
        cv.text(x + 1, y, self.title, T.ink)
        self.base, self.n = (y + h - 1) * 2, h * 2 - 5
        for v, s in self.marks:
            r = (self.base - 1 - round(v * self.n)) // 2
            cv.text(x + 2, r, s, T.mid)
            cv.text(x + 6, r, '┈' * (w - 8), T.grid)
        a, b = self.names
        if w > len(self.title) + len(a + b) + 9:
            at = x + w - 1 - len(a + b) - 6
            cv.text(at, y, '■', T.white)
            cv.text(at + 2, y, a, T.ink)
            cv.text(at + 3 + len(a), y, '■', T.inkdim)
            cv.text(at + 5 + len(a), y, b, T.ink)

    def live(self, cv, T, S, E):
        x, w = self.x, self.w - 1
        n = (w - 7) // 3
        hist = list(self.source(S))[-n:]
        x0 = x + w - 1 - len(hist) * 3
        for i, pair in enumerate(hist):
            for j, (v, col) in enumerate(zip(pair, (T.white, T.mid))):
                k = round(self.scale(v) * self.n)
                if v > 0:
                    k = max(1, k)
                cx = x0 + i * 3 + j
                if k:
                    for r in range((self.base - k) // 2, self.base // 2):
                        cv.blank(cx, r)
                    cv.rect(cx, self.base - k, 1, k, col)
        cv.text(x + 1, self.y + self.h - 1, '%ds AGO' % (n * self.dt), T.ink)
        right(cv, x + w - 2, self.y + self.h - 1, 'NOW', T.ink)


class Grid(Module):
    """A table: pale names, then dark cells. cols are (heading, width, rank);
    the highest ranks go first when there is no room. A cell is text, text
    with a colour, a number from 0 to 1, drawn as a bar, or a list, drawn as
    a trace."""

    def __init__(self, x, y, w, h, title, cols, source, limit=None, least=12):
        super().__init__(x, y, w, h)
        self.title, self.source, self.limit = title, source, limit
        keep = list(range(len(cols)))
        while keep and sum(cols[i][1] for i in keep) + least > w:
            keep.remove(max(keep, key=lambda i: cols[i][2]))
        self.keep, self.cols = keep, cols
        self.k = w - sum(cols[i][1] for i in keep)

    def fixed(self, cv, T, S):
        x, y, w = self.x, self.y, self.w
        rows = self.h - 1
        if self.limit:
            rows = min(rows, self.limit(S))
        self.rows = rows
        cv.text(x + 1, y, self.title[:self.k - 1], T.white)
        at = x + self.k
        for i in self.keep:
            name, cw, _ = self.cols[i]
            right(cv, at + cw - 2, y, name, T.text)
            at += cw
        cv.glows.append((x, y * 2 + 2, self.k, rows * 2, T.glow, 8, 0.4))
        for r in range(y + 1, y + 1 + rows):
            odd = (r - y) % 2
            cv.rect(x, r * 2, self.k, 2,
                    mix(T.bg, T.slab, 0.34 if odd else 0.26), True)
            cv.rect(x + self.k, r * 2, w - self.k, 2,
                    T.well if odd else T.bg, True)
            cv.text(x + w - 1, r, '▕', T.line)

    def live(self, cv, T, S, E):
        for r, row in zip(range(self.y + 1, self.y + 1 + self.rows),
                          self.source(S)):
            cv.rect(self.x, r * 2, self.k, 2, T.pale if (r - self.y) % 2
                    else mix(T.pale, T.slab, 0.6))
            cv.text(self.x + 1, r, row[0].upper()[:self.k - 2], T.ink)
            at = self.x + self.k
            for i in self.keep:
                cw, cell = self.cols[i][1], row[i + 1]
                if isinstance(cell, list):      # its past, as a trace
                    n = cw - 3
                    v = cell[-n * 4:][::-4][::-1]
                    low = min(v, default=0)
                    top = max(8, max(v, default=0) - low)
                    right(cv, at + cw - 2, r, ''.join('▁▂▃▄▅▆▇█'[min(7, int(
                        (a - low) / top * 8))] for a in v), T.line)
                elif isinstance(cell, float):
                    bar(cv, T, at + 1, r, cw - 2,
                        E((self.title, row[0], i), cell))
                else:
                    s, col = cell if isinstance(cell, tuple) else (cell, 'white')
                    right(cv, at + cw - 2, r, s, getattr(T, col))
                at += cw


class Uprights(Module):
    """Upright gauges. The flag marks the highest reading of the last 30 s,
    the foot is now. source(S) gives (name, 0..1 or None, text,
    alert level)."""

    def __init__(self, x, y, w, h, source):
        super().__init__(x, y, w, h)
        self.source = source

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        n = min(len(self.source(S)), max(2, w // 15))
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
        for (x, w), (name, v, s, level) in zip(self.tubes, self.source(S)):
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
            cv.rect(x + 2, base - k, w - 4, k, getattr(T, TONES[level]))
            # highest reading of the last 30 s
            seen = [(t + E.dt, a, b) for t, a, b in self.peak.get(name, ())
                    if t < 30 and a > v]
            self.peak[name] = seen = seen + [(0, min(1, v), s)]
            _, p, text = seen[0]
            r = self.top + self.n - 1 - round(p * (self.n - 1))
            cv.text(x + w, r, '◀', T.white)
            cv.rect(x + w + 1, r * 2, len(text), 2, T.line)
            cv.text(x + w + 1, r, text, T.ink)


def hold(slots, n, ranked):
    """Which name each of n places shows. A name keeps its place while it
    ranks near enough, so a rack does not shuffle under the reader."""
    pos = {k: i for i, k in enumerate(ranked)}
    for i in [i for i, k in slots.items() if i >= n or pos.get(k, n + 4) >= n + 4]:
        del slots[i]
    held = set(slots.values())
    for k in ranked[:n]:
        if k in held:
            continue
        free = next((i for i in range(n) if i not in slots), None)
        if free is None:
            if pos[k] >= n // 2:
                break
            free = max(slots, key=lambda i: pos[slots[i]])
        slots[free] = k
        held.add(k)
    return [slots.get(i) for i in range(n)]


def smooth(E, tag, now, tau=3.0):
    """Eased copy of {name: value}, names that dropped out falling to 0."""
    names = E.v.setdefault(('names', tag), set())
    names.update(now)
    out = {}
    for k in list(names):
        out[k] = E((tag, k), now.get(k, 0.0), tau)
        if k not in now and out[k] < 1e-4:
            names.discard(k)
    return out
