"""F7, heat: what is hot, how close that is to its limit, and the cooling."""
from .alerts import TONE, hot, tightest
from .parts import (Chart, Foot, Grid, Meters, Strip, Units, polyline)
from .screen import Module

PARTS = (('CPU', 'CPU'), ('GPU', 'GPU'), ('DRIVE', 'DRIVES'), ('RAM', 'RAM'),
         ('BOARD', 'BOARD'))


def hottest(S, part):
    """A part's sensor that is lit, or has least room, or is the hottest."""
    v = [(hot(S, k, l), t - (l or 200), t, l, k) for p, k, t, l in S.heat if p == part]
    return max(v, key=lambda r: r[:3])[2:] if v else (None, None, '')


def sensors(S):
    for part, k, t, limit in S.heat:
        a, b = S.heat_range.get(k, (t, t))
        tone = TONE[hot(S, k, limit)]
        yield (k,
               ('%d°' % t, tone), '--' if not limit else '%d°' % limit,
               '--' if not limit else ('%d°' % (limit - t), tone),
               max(0.0, min(1.0, t / limit)) if limit else '',
               '%d-%d' % (a, b), list(S.heat_log.get(k, ())))


def ranked(S):
    """For windows too short for every sensor: least room first."""
    heat, rows = list(S.heat), list(sensors(S))
    order = sorted(range(min(len(rows), len(heat))), key=lambda i: (
        (heat[i][3] or 500) - heat[i][2]))
    return [rows[i] for i in order]


def levels(S):
    out = []
    for part, name in PARTS:
        t, limit, k = hottest(S, part)
        out.append((name, None if t is None else t / 100,
                    '--' if t is None else '%d°C' % t, hot(S, k, limit)))
    return out


class Phase(Module):
    """CPU load against CPU temperature, leaving a trail."""

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        cv.frame(x, y, w, h, T.line)
        cv.line((x + 1) * 2, (y + h - 1) * 4 - 1, (x + w - 1) * 2 - 1,
                (y + 1) * 4, 1, T.grid)
        cv.text(x + 2, y, ' CPU TEMP ', T.white)
        cv.text(x + w - 7, y + h - 1, ' LOAD ', T.white)

    def live(self, cv, T, S, E):
        x, y, w, h = self.x, self.y, self.w, self.h
        if S.cpu_temp is None:
            cv.text(x + 2, y + h // 2, 'NO SIGNAL'[:w - 3], T.mid)
            return
        dw, dh = (w - 2) * 2 - 1, (h - 2) * 4 - 1

        def at(load, temp):
            t = max(0.0, min(1.0, (temp - 30) / 65))
            return (x + 1) * 2 + load * dw, (y + 1) * 4 + (1 - t) * dh

        hist = [r for r in S.hist if r[3] is not None][-160:]
        sm, st, pts = None, None, []
        for r in hist:
            sm = r[1] if sm is None else sm + (r[1] - sm) * 0.25
            st = r[3] if st is None else st + (r[3] - st) * 0.12
            pts.append(at(sm, st))
        polyline(cv, pts[:-40], 2, T.mid)
        polyline(cv, pts[-41:], 3, T.text, True)
        if not pts:
            return
        px, py = (E('phx', pts[-1][0], 0.2, None),
                  E('phy', pts[-1][1], 0.2, None))
        cx, cy = int(px) >> 1, int(py) >> 2
        for i in range(1, w - 1):
            if abs(x + i - cx) in (2, 3):
                cv.text(x + i, cy, '─', T.white)
        for d in (-1, 1):
            if y < cy + d < y + h - 1:
                cv.text(cx, cy + d, '│', T.white)
        cv.text(cx, cy, '■', T.white)
        cv.text(x + 2, y + 1, '%d°C' % S.cpu_temp, T.text)


def history(S):
    def past(part):
        logs = [list(S.heat_log.get(k, ())) for p, k, _, _ in S.heat
                if p == part]
        n = max(map(len, logs), default=0)
        logs = [[None] * (n - len(v)) + v for v in logs]
        return [max((x for x in col if x is not None), default=20) / 80 - 0.25
                for col in zip(*logs)]
    return [('CPU', 'white', past('CPU')), ('GPU', 'line', past('GPU')),
            ('DRIVES', 'mid', past('DRIVE'))]


def cooling(S):
    g, top = S.gpu, tightest(S)
    out = [('GPU FAN', '--' if g.get('fan') is None else '%d%%' % g['fan'],
            bool(g.get('fan')))]
    for name, v in S.fans[:3]:
        out.append((name + ('' if 'FAN' in name else ' FAN'), '%d RPM' % v,
                    v > 0))
    if top:
        out.append(('LEAST ROOM', '%s %d°' % (top[1], top[0]),
                    top[4] or False))
    log = S.heat_log.get('CPU')
    if log:
        out.append(('CPU AVERAGE', '%d°C' % (sum(log) / len(log)), False))
    for k in ('CPU', 'GPU'):
        if k in S.heat_range:
            out.append((k + ' PEAK', '%d°C' % S.heat_range[k][1], False))
    return out


def note(S):
    top = tightest(S)
    return '' if not top else '%s HAS LEAST ROOM, %d° BELOW ITS LIMIT' % (
        top[1], top[0])


COLS = (('NOW', 6, 0), ('LIMIT', 7, 3), ('ROOM', 6, 1), ('USED', 14, 4),
        ('RANGE', 9, 5), ('TREND', 17, 6))


def layout(X, Y, W, H, panel):
    foot = Foot(X, Y + H - 1, W, 1, note)
    if H < 34 or W < 92:
        a = W * 46 // 100
        return [Grid(X, Y, a, H - 2, 'SENSOR', COLS, ranked),
                Meters(X + a + 1, Y, W - a - 1, H - 1, 'TEMPERATURE °C',
                       levels), foot]
    t = min(max(22, len(panel.S.heat)) + 1, H - 17)
    a = W * 55 // 100
    y2, h2 = Y + t + 1, H - t - 3
    f, g = W * 25 // 100, max(24, W * 21 // 100)
    units = Units(X + W - g, y2, g, h2, 'COOLING', 2 if g >= 27 else 1, cooling)
    return [
        Grid(X, Y, a, t, 'SENSOR', COLS,
             lambda S: sensors(S) if len(S.heat) < t else ranked(S)),
        Chart(X + a + 2, Y, W - a - 2, t, 'TEMPERATURE °C', history,
              ('100', '80', '60', '40', '20'), 1.5),
        Meters(X, y2, W - f - g - 2, h2, 'HOTTEST OF EACH °C', levels),
        Phase(X + W - f - g - 1, y2, f, h2),
        Strip(units.x, units.y, units.w, units.h, [units], 0), units,
        foot,
    ]
