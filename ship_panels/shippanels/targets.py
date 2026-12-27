"""F9, targets: empty while nothing is wrong.

Whatever alerts.py lights appears as a target, always in the same place for one
subject, with the key of the screen that says more.
"""
import math
import time

from .alerts import TONE, checks
from .canvas import mix
from .flat import arc, digits
from .parts import right
from .screen import Module

SPOTS = {'F2': (0, 0), 'F3': (1, 0), 'F4': (2, 0),
         'F5': (0, 2), 'F6': (1, 2), 'F7': (2, 2)}


class Scope(Module):
    def __init__(self, x, y, w, h, names):
        super().__init__(x, y, w, h)
        self.names = names

    def spot(self, c, r):
        return (self.x + round(self.w * (1 + 2 * c) / 6),
                self.y + 1 + round((self.h - 1) * (1 + 2 * r) / 6))

    def fixed(self, cv, T, S):
        k = 2 + self.h // 24
        for c in range(3):
            for r in range(3):
                if (c, r) != (1, 1):
                    x, y = self.spot(c, r)
                    cv.text(x - 2 * k, y, '─' * (2 * k - 1), T.mid)
                    cv.text(x + 2, y, '─' * (2 * k - 1), T.mid)
                    for i in range(1, k):
                        cv.text(x, y - i, '│', T.mid)
                        cv.text(x, y + i, '│', T.mid)

    def live(self, cv, T, S, E):
        x, y, w, h = self.x, self.y, self.w, self.h
        rows, lit = checks(S), {}
        for key, name, value, level in rows:
            if level:
                lit.setdefault(key, []).append((level, name, value))
        cv.text(x + 1, y, '%d CHECKS' % len(rows), T.text)
        right(cv, x + w - 2, y, time.strftime('%H:%M:%S'), T.white)
        for i, (n, s, tone) in enumerate((
                (sum(v[3] == 1 for v in rows), 'LOOK', T.hot),
                (sum(v[3] == 2 for v in rows), 'ACT', T.red))):
            a = x + 1 if i == 0 else x + w - 12
            b = self.spot(0, 1)[1] if w >= 120 else y + h - 2
            for r in (b - 1, b, b + 1):
                cv.text(a, r, '╱' * 10, tone if n else T.grid)
            cv.rect(a + 1, b * 2, 8, 2, tone if n else T.bg)
            cv.text(a + 1, b, ('%s %d' % (s, n)).center(8),
                    T.ink if n else T.text)
        self.pointer(cv, T, E, lit)
        for key in SPOTS:
            if key in lit:
                self.target(cv, T, E, key, sorted(lit[key], key=lambda v: -v[0]))
            else:
                E.v.pop(('lock', key), None)

    def pointer(self, cv, T, E, lit):
        x, y = self.spot(1, 1)
        cx, cy = x * 2 + 1, y * 4 + 2
        r = max(5, min(26, self.h * 4 // 10))
        most = max((v[0] for items in lit.values() for v in items), default=0)
        col = getattr(T, TONE[most]) if most else T.line
        arc(cv, cx, cy, r, 0, 1, 3, col, 1 + r // 14)
        k = int(r * 0.7)
        for s in (-1, 1):
            cv.line(cx - k, cy - k * s, cx + k, cy + k * s, 2, T.mid)
        p = E.v['march'] = (E.v.get('march', 0) + E.dt * 14) % 8
        for key, items in lit.items():
            a, b = self.spot(*SPOTS[key])
            a, b = a * 2 + 1, b * 4 + 2
            d = math.hypot(a - cx, b - cy)
            tone = mix(T.bg, getattr(T, TONE[max(v[0] for v in items)]), 0.6)
            for i in range(r + 3, int(d)):
                if (i - p) % 8 < 4:
                    cv.dot(round(cx + (a - cx) * i / d),
                           round(cy + (b - cy) * i / d), 2, tone)
        if not lit:
            cv.text(x - 4, y + r // 4 + 2, 'ALL CLEAR', T.text)

    def target(self, cv, T, E, key, items):
        x, y = self.spot(*SPOTS[key])
        level = items[0][0]
        tone = getattr(T, TONE[level])
        room, tall = self.w // 3 - 6, self.h // 3 - 2
        head = '%s %s' % (key, self.names[int(key[1]) - 1])
        # The first in pixel lettering if it fits, the rest a line each.
        big = 7 if tall >= 9 and len(items[0][2]) * 5 + 3 <= room and all(
            c.isalnum() or c in ' .-%°/' for c in items[0][2]) else 0
        items = items[:max(1, tall - 1 - (5 if big else 0))]
        w = max([len(head) + 2] + [len(a) + len(b) + 5 for _, a, b in items]
                + ([len(items[0][2]) * 5 + 3] if big else []))
        w = min(room, w)
        h = 1 + len(items) + (5 if big else 0)
        a, b = x - w // 2, y - h // 2
        for r in range(min(b, y - 4), max(b + h, y + 5)):   # and the crosshair
            if self.y < r < self.y + self.h:
                cv.blank(min(a, x - 8), r, max(w, 17))
        cv.rect(a, b * 2, w, h * 2, mix(T.bg, tone, 0.16))
        cv.rect(a, b * 2, w, 2, tone)
        cv.text(a + 1, b, head[:w - 2], T.ink)
        r = b + 1
        for i, (lv, name, value) in enumerate(items):
            col = getattr(T, TONE[lv])
            if big and i == 0:
                cv.text(a + 1, r, name[:w - 2], col)
                digits(cv, a + w // 2, r * 2 + 3, value, w - 2, big, T.white)
                r += 6
                continue
            cv.text(a + 1, r, name[:max(0, w - 3 - len(value))], col)
            right(cv, a + w - 2, r, value[:w - 2], T.white)
            r += 1
        # Brackets close in on it, and keep a slow beat while it is red.
        g = round(E(('lock', key), 0.0, 0.35, 9.0))
        g += level == 2 and time.monotonic() % 1 < 0.5
        for sx, sy, s in ((-1, -1, '┏━'), (1, -1, '━┓'), (-1, 1, '┗━'),
                          (1, 1, '━┛')):
            c = a - 1 - g if sx < 0 else a + w - 1 + g
            q = b - 1 - g // 2 if sy < 0 else b + h + g // 2
            if self.y < q < self.y + self.h and self.x <= c \
                    and c + 2 <= self.x + self.w:
                cv.text(c, q, s, tone)


def layout(X, Y, W, H, panel):
    return [Scope(X, Y, W, H, panel.names)]
