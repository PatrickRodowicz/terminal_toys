"""The frame loop, the keys, and leaving the terminal as it was found."""
import os
import select
import shutil
import signal
import sys
import termios
import time
import tty

from . import (drives, flight, gpu, heat, memory, network, overview, processor,
               systems, targets)
from .canvas import emit
from .flat import Flat
from .screen import MIN_H, MIN_W, Ease, Panel
from .sensors import Sensors
from .theme import AMBER, CREAM, NAVY, Theme

# In key order: name, layout, tag on the hull, colours. The plain screens have
# no hull.
PAGES = (('OVERVIEW', overview.layout, '7C', None),
         ('GPU', gpu.layout, '1F', None),
         ('DRIVES', drives.layout, '7D', None),
         ('NETWORK', network.layout, '6A', None),
         ('CPU', processor.layout, '6E', CREAM),
         ('MEMORY', memory.layout, '7E', AMBER),
         ('HEAT', heat.layout, '3F', None),
         ('SYSTEMS', systems.layout, None, NAVY),
         ('TARGETS', targets.layout, None, NAVY),
         ('FLIGHT', flight.layout, None, NAVY))
FPS = 20
ENTER = '\x1b[?1049h\x1b[?25l\x1b[2J'
LEAVE = '\x1b[0m\x1b[?25h\x1b[?1049l'
FKEYS = {'\x1bOP': 1, '\x1bOQ': 2, '\x1bOR': 3, '\x1bOS': 4,
         '\x1b[11~': 1, '\x1b[12~': 2, '\x1b[13~': 3, '\x1b[14~': 4,
         '\x1b[15~': 5, '\x1b[17~': 6, '\x1b[18~': 7,
         '\x1b[19~': 8, '\x1b[20~': 9, '\x1b[21~': 10, '0': 10}
HELP = tuple('F%-4d%s' % (i + 1, p[0]) for i, p in enumerate(PAGES)) + (
        '+    brighter', '-    dimmer', '?    this',
        'Q    quit')
GAINS = (0.55, 0.7, 0.85, 1.0, 1.15, 1.3)
STAGGER, FLASH = 0.09, 0.35


class Show:
    """The panel as a function of time. Knows nothing about the terminal."""

    def __init__(self, sensors):
        self.S = sensors
        self.gain = 3
        self.help = False
        self.pressed = {}
        self.E = Ease()
        self.size = None
        self.t = None
        self.page = 0

    def restart(self, now):
        self.t0 = now
        self.lit = -1
        self.E = Ease()

    def key(self, k, now):
        n = FKEYS.get(k) or (int(k) if k in tuple('123456789') else 0)
        if n:
            self.pressed[n - 1] = now + 0.18
        if 1 <= n <= len(PAGES):
            self.page = n - 1
            if self.size:
                self.open()
            self.restart(now)
        elif k in '+=-_':
            step = 1 if k in '+=' else -1
            self.gain = max(0, min(len(GAINS) - 1, self.gain + step))
            self.lit = -1
        elif k == '?':
            self.help = not self.help

    def open(self):
        self.lit = -1
        _, layout, tag, self.colours = PAGES[self.page]
        names = [p[0] for p in PAGES]
        self.panel = (Panel(*self.size, layout, tag, names, self.page, self.S)
                      if tag else
                      Flat(*self.size, layout, names, self.page, self.S))

    def frame(self, W, H, now):
        if (W, H) != self.size:
            first = self.size is None
            self.size = W, H
            self.open()
            if first:
                self.restart(now)
        P, S = self.panel, self.S
        self.E.dt = min(0.2, now - self.t) if self.t else 0.05
        self.t = now
        age = now - self.t0 - 0.25
        on = max(0, min(len(P.modules), int(age / STAGGER) + 1))
        if on != self.lit:
            self.T = Theme(GAINS[self.gain], self.colours)
            self.still = P.build(self.T, S, on)
            self.lit = on
        T = self.T
        cv = self.still.copy()
        for i, m in enumerate(P.modules[:on]):
            m.live(cv, T, S, self.E)
        cv.bloom(T.glow)
        for i, m in enumerate(P.modules[:on]):
            f = 1 - (age - i * STAGGER) / FLASH
            if f > 0:
                cv.tint(m.x, m.y, m.w, m.h, T.white, 0.75 * f * f)
        self.pressed = {k: t for k, t in self.pressed.items() if t > now}
        if self.pressed:
            P.lamps(cv, T, self.pressed)
        if self.help:
            w, h = 26, len(HELP) + 4
            x, y = (W - w) // 2, (H - h) // 2
            for r in range(y, y + h):
                cv.blank(x, r, w)
            cv.rect(x, y * 2, w, h * 2, T.pale)
            cv.rect(x, y * 2, w, 2, T.ink)
            cv.text(x + 2, y, 'CONTROLS', T.white)
            for i, l in enumerate(HELP):
                cv.text(x + 3, y + 2 + i, l.upper(), T.ink)
        return cv


def keys(fd):
    out = []
    while select.select([fd], [], [], 0)[0]:
        s = os.read(fd, 64).decode('utf-8', 'ignore')
        if not s:
            return ['q']
        while s:
            if s[0] == '\x1b' and len(s) > 2 and s[1] in '[O':
                j = 2
                while j < len(s) - 1 and not '\x40' <= s[j] <= '\x7e':
                    j += 1
                out.append(s[:j + 1])
                s = s[j + 1:]
            else:
                out.append(s[0])
                s = s[1:]
    return out


def quit_now(*_):
    raise SystemExit(0)


def main():
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print('ship_panels needs a terminal', file=sys.stderr)
        return 1
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(s, quit_now)
    out = sys.stdout
    sensors = Sensors()
    try:
        tty.setcbreak(fd)
        out.write(ENTER)
        show, prev = Show(sensors), None
        while True:
            now = time.monotonic()
            for k in keys(fd):
                if k in ('q', 'Q', '\x1b'):
                    return 0
                show.key(k, now)
            W, H = shutil.get_terminal_size()
            if W < MIN_W or H < MIN_H:
                out.write('\x1b[0m\x1b[2J\x1b[HWINDOW TOO SMALL\n%dx%d, NEEDS '
                          '%dx%d' % (W, H, MIN_W, MIN_H))
                out.flush()
                prev = None
                time.sleep(0.2)
                continue
            cv = show.frame(W, H, now)
            if prev is not None and (prev.w, prev.h) != (W, H):
                prev = None
            data = emit(cv, prev)
            if data:
                out.write('\x1b[?2026h' + data + '\x1b[?2026l')
                out.flush()
            prev = cv
            time.sleep(max(0.0, 1 / FPS - (time.monotonic() - now)))
    finally:
        sensors.close()
        try:
            out.write(LEAVE)
            out.flush()
        except OSError:
            pass
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        for e in list(sensors.errors.values()):
            print(e, file=sys.stderr)
