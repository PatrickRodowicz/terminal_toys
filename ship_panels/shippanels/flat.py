"""The plain screens: a header, ruled sections and a row of tabs, edge to edge.

Every section belongs to a subject or two. When something in it needs
attention, the whole section lights.
"""
import math
import os
from functools import lru_cache
from types import SimpleNamespace

from .alerts import TONE, worst
from .canvas import Canvas, mix
from .font import BIG, SMALL, word
from .parts import pct, polyline, right
from .screen import Module

SHORT = {'OVERVIEW': 'MAIN', 'NETWORK': 'NET', 'DRIVES': 'DRV',
         'MEMORY': 'MEM', 'SYSTEMS': 'SYS', 'TARGETS': 'TGT', 'FLIGHT': 'FLT'}


class Flat:
    """Stands in for screen.Panel."""

    framed = False

    def __init__(self, W, H, layout, names, page, sensors):
        self.W, self.H, self.S = W, H, sensors
        self.names, self.page = names, page
        self.tabs = Tabs(2, H - 1, W - 4, names, page)
        self.modules = [self.tabs] + layout(2, 2, W - 4, H - 4, self)

    def build(self, T, S, upto=None):
        cv = Canvas(self.W, self.H, T.bg)
        x, w = 2, self.W - 4
        host, name = os.uname().nodename.upper(), self.names[self.page]
        cv.rect(x, 0, w, 1, T.pale)
        cv.rect(x + w - len(name) - 2, 0, len(name) + 2, 2, T.pale)
        cv.text(x + w - len(name) - 1, 0, name, T.ink)
        c = x + (w - len(host)) // 2 - 2
        cv.rect(c, 0, len(host) + 4, 2, T.bg)
        cv.text(c, 0, '◤ %s ◥' % host, T.pale)
        for m in self.modules[:upto]:
            m.fixed(cv, T, S)
        return cv

    def lamps(self, cv, T, pressed, page=0):
        for i in pressed:
            if i < len(self.names):
                x, w = self.tabs.cell(i)
                cv.rect(x, self.tabs.y * 2, w, 2, T.white)


class Tabs(Module):
    """The screens, each in the colour of the worst thing on it."""

    def __init__(self, x, y, w, names, page):
        super().__init__(x, y, w, 1)
        self.names, self.page = names, page

    def cell(self, i):
        n = len(self.names)
        a, b = self.w * i // n, self.w * (i + 1) // n
        return self.x + a, b - a - 1

    def live(self, cv, T, S, E):
        v = worst(S)
        room = self.w // len(self.names) - 1
        long = all(len(n) + 4 <= room for n in self.names)
        for i, name in enumerate(self.names):
            x, w = self.cell(i)
            level = v.get('F%d' % (i + 1), 0)
            on = i == self.page
            cv.rect(x, self.y * 2, w, 2, getattr(T, TONE[level]) if level else
                    T.pale if on else T.well)
            s = 'F%d' % (i + 1)
            if room >= 7:
                s += ' ' + (name if long else SHORT.get(name, name))
            cv.text(x + max(0, (w - len(s)) // 2), self.y, s[:w],
                    T.ink if on or level else T.text)


class Section(Module):
    """A ruled area. shell() draws it and returns the colours to use in it."""

    title = ''

    def shell(self, cv, T, level=0):
        x, y, w, h = self.x, self.y, self.w, self.h
        if level:
            tone = getattr(T, TONE[level])
            cv.rect(x, y * 2, w, h * 2, tone)
            p = SimpleNamespace(line=T.ink, text=T.ink, white=T.ink, mid=T.ink,
                                grid=mix(tone, T.ink, 0.35), bg=tone, lit=T.ink)
        else:
            p = SimpleNamespace(line=T.line, text=T.text, white=T.white,
                                mid=T.mid, grid=T.grid, bg=T.bg, lit=T.pale)
        cv.frame(x, y, w, h, p.line)
        cv.rect(x, y * 2 + 1, 1, h * 2 - 2, p.lit)
        for r in range(y, y + h):
            cv.blank(x, r)
        s = ' ' + self.title + ' '
        cv.text(x + (w - len(s)) // 2, y, s, p.white)
        return p


def tag(cv, T, x, y, s, col):
    cv.rect(x, y * 2, len(s) + 2, 2, col)
    cv.text(x + 1, y, s, T.ink)


def digits(cv, cx, y, s, w, h, col):
    """s in pixel lettering centred on cell cx, top at half-row y. Returns its
    height in half-rows, or 0 if it has no room or a character is missing."""
    if any(c not in SMALL or c not in BIG for c in s) \
            or len(s) * 4 - 1 > w or h < 5:
        return 0
    rows = word(s, w, h)
    cv.bitmap(cx - len(rows[0]) // 2, y, rows, col)
    return len(rows)


def line(cv, p, x, y, w, v, col=None):
    """A thin level: a rule, lit as far as v, with a marker at the end."""
    cv.text(x, y, '━' * w, p.grid)
    if v is not None:
        n = round(max(0, min(1, v)) * w)
        cv.text(x, y, '━' * n, col or p.lit)
        cv.text(x + min(w - 1, n), y, '◆', col or p.white)


@lru_cache(64)
def ring(r, thick):
    """Dots of a ring as (dx, dy, turn from the top)."""
    return [(x, y, math.atan2(x, -y) / math.tau % 1)
            for y in range(-r - 1, r + 2) for x in range(-r - 1, r + 2)
            if r - thick + 0.5 <= math.hypot(x, y) < r + 0.5]


def arc(cv, cx, cy, r, a, b, level, col, thick=2):
    """Clockwise from a to b, in turns from the top. All in dots."""
    for x, y, t in ring(r, thick):
        if a <= t <= b or a <= t - 1 <= b:
            cv.dot(cx + x, cy + y, level, col)


class Dials(Section):
    """source(S) gives (name, 0..1 or None, a line under it, alert level)."""

    def __init__(self, x, y, w, h, title, n, source):
        super().__init__(x, y, w, h)
        self.title, self.n, self.source = title, n, source

    def live(self, cv, T, S, E):
        p = self.shell(cv, T)
        step = (self.w - 3) / self.n
        r = max(4, min(int(step) - 3, (self.h - 5) * 2 - 1))
        k = max(2, r // 5)
        for i, (name, v, note, level) in enumerate(self.source(S)):
            c = round(self.x + 2 + step * (i + 0.5))
            m = self.y + 1 + (self.h - 4) // 2
            cx, cy = c * 2 + 1, m * 4 + 2
            col = getattr(T, TONE[level])
            arc(cv, cx, cy, r, 0.125, 0.875, 2, T.grid, k)
            if v is not None:
                v = max(0, min(1, E(('dial', name), v)))
                arc(cv, cx, cy, r, 0.125, 0.125 + 0.75 * max(0.01, v), 3, col, k)
            s = pct(v)
            tall = 7 if r > 18 else 5 if r > 13 else 0
            if not any(digits(cv, c, m * 2 - 2, a, r - k - 3, tall, col)
                       for a in (s, s.strip('%'))):
                cv.text(c - len(s) // 2, m, s, col)
            y = min(self.y + self.h - 3, (cy + r) // 4 + 1)
            cv.text(c - len(name) // 2, y, name, col if level else p.white)
            note = note[:int(step) - 1]
            cv.text(c - len(note) // 2, y + 1, note, p.text)


class Trace(Section):
    """source(S) gives [(name, values)], brightest first, each 0 to 1."""

    def __init__(self, x, y, w, h, title, source, marks):
        super().__init__(x, y, w, h)
        self.title, self.source, self.marks = title, source, marks

    def live(self, cv, T, S, E):
        p = self.shell(cv, T)
        x, y = self.x + 2, self.y + 2
        k = max(map(len, self.marks))
        w, h = self.w - k - 5, self.h - 3
        n = len(self.marks)
        for i, s in enumerate(self.marks):
            r = y * 4 + (h * 4 - 1) * i // (n - 1)
            for c in range(x * 2, (x + w) * 2, 3):
                cv.dot(c, r, 1, p.grid)
            right(cv, self.x + self.w - 3, r // 4, s, p.mid)
        at = x
        for j, (name, v) in enumerate(self.source(S)):
            col = (p.white, p.mid)[j]
            cv.text(at, y - 1, name, col)
            at += len(name) + 2
            v = v[-(w * 2 // 3):]
            polyline(cv, [None if a is None else
                          ((x + w) * 2 - 1 - (len(v) - 1 - i) * 3,
                           y * 4 + (1 - max(0, min(1, a))) * (h * 4 - 1))
                          for i, a in enumerate(v)], 3 - j, col, False, not j)


def tape(cv, T, x, y, h, name, v, s):
    """An upright scale with a pointer. 11 cells wide."""
    cv.text(x + 5 - len(name) // 2, y, name, T.text)
    a, n = y + 1, h - 2
    cv.rect(x + 4, a * 2, 3, n * 2, mix(T.bg, T.mid, 0.4))
    for j in range(n):
        cv.text(x + 3, a + j, '┤' if j % 4 == 0 else '╴' if j % 2 == 0 else ' ',
                T.line)
    if v is not None:
        k = round((1 - max(0, min(1, v))) * (n * 2 - 1))
        cv.rect(x + 4, a * 2 + k, 3, n * 2 - k, mix(T.bg, T.slab, 0.75))
        cv.rect(x + 4, a * 2 + k, 3, 1, T.white)
        cv.text(x + 3, a + k // 2, '▶', T.white)
        cv.text(x + 7, a + k // 2, '◀', T.white)
    cv.text(x + 5 - len(s) // 2, y + h - 1, s, T.white)
