"""F4, network: which programs are using it, over what, and how well it runs."""
import os
import socket

from .alerts import resent, signal
from .parts import (TONES, Chart, Foot, Grid, Readout, Wires, bar, box, count, hold,
                    logscale, rate, right, size, smooth)
from .screen import Module

PORTS = {443: 'HTTPS', 80: 'HTTP', 22: 'SSH', 53: 'DNS', 853: 'DNS',
         993: 'IMAP', 8009: 'CAST'}


def service(port):
    if port not in PORTS:
        try:
            PORTS[port] = socket.getservbyport(port, 'tcp').upper()
        except OSError:
            PORTS[port] = str(port)
    return PORTS[port]


def rest(S):
    """Traffic on the ports that no TCP connection accounts for."""
    seen = list(S.net_hist)[-3:]        # the span the connections are read over
    return [max(0, sum(v[i] for v in seen) / max(1, len(seen))
                - sum(v[i] for v in S.net_by.values())) for i in (0, 1)]


def users(S):
    """Busiest now, then most moved since the panel opened."""
    names = set(S.net_by) | set(S.net_sum)
    rows = []
    for k in names:
        d, u, n = S.net_by.get(k, (0, 0, 0))
        total = sum(S.net_sum.get(k, (0, 0)))
        rows.append((d + u, total, k, d, u, n))
    rows.sort(reverse=True)
    out = [(k, rate(d), rate(u), str(n), size(t)) for _, t, k, d, u, n in rows]
    if S.net0 and S.net_total:
        d, u = rest(S)
        dim = lambda s: (s, 'text')
        moved = sum(sum(S.net_total.get(k, (0, 0))) for k in S.nics)
        t = max(0, moved - sum(S.net0) - sum(r[1] for r in rows))
        at = sum((r[0], r[1]) > (d + u, t) for r in rows)
        out.insert(at, ('unattributed', dim(rate(d)), dim(rate(u)), '',
                        dim(size(t))))
    return out


def peers(S):
    out = []
    for r, _, name, host, port, rtt in S.conns:
        out.append((host, service(port), name.upper()[:11],
                    '--' if rtt is None else '%.0f MS' % rtt,
                    rate(r)))
    return out


def traffic(S):
    f = lambda i: [logscale(v[i]) for v in S.net_hist]
    return [('DOWN', 'white', f(0)), ('UP', 'mid', f(1))]


def faults(S):
    e = [sum(S.net_err.get(k, (0,) * 4)[i] for k in S.nics) for i in range(4)]
    t = lambda k: count(S.tcp.get(k, 0)) + '/S'
    return [('RESENT', t('RetransSegs'), resent(S)),
            ('RESETS', t('OutRsts'), 0), ('FAILED', t('AttemptFails'), 0),
            ('', '', 0), ('SINCE BOOT', '', 0),
            ('IN ERRORS', count(e[0]), 0), ('IN DROPS', count(e[1]), 0),
            ('OUT ERRORS', count(e[2]), 0), ('OUT DROPS', count(e[3]), 0)]


class Port(Module):
    """The port that carries the traffic, and its signal."""

    def fixed(self, cv, T, S):
        cv.frame(self.x, self.y, self.w, self.h, T.line)

    def live(self, cv, T, S, E):
        x, y, w = self.x + 2, self.y + 1, self.w - 4
        lines = [(os.uname().nodename.upper(), ''), ('', '')]
        if S.wifi:
            lines += [('SIGNAL', '%d' % S.wifi[1]), None, ('', '')]
        lines += [('TCP', '%d' % S.socks.get('CurrEstab', 0)),
                  ('UDP', '%d' % S.socks.get('UDP inuse', 0)),
                  ('WAITING', '%d' % S.socks.get('TCP tw', 0))]
        for i, l in enumerate(lines[:self.h - 2]):
            if l is None:           # -90 dBm is unusable, -40 beside the router
                bar(cv, T, x, y + i, w, E('sig', max(0, min(1, (
                    S.wifi[1] + 90) / 50))),
                    getattr(T, TONES[signal(S)]) if signal(S) else None)
                continue
            cv.text(x, y + i, l[0][:w], T.text if l[1] else T.white)
            right(cv, x + w - 1, y + i, l[1], T.white)


class NetFlow(Module):
    """Outside, through each port, to the programs. Pulses go the way the data
    does, faster for more of it."""

    def fixed(self, cv, T, S):
        x, y, w, h = self.x, self.y, self.w, self.h
        lw = self.lw = max(20, w * 15 // 100)
        bw = self.bw = 18
        rw = self.rw = max(34, w * 27 // 100)
        up = [k for k in S.nics if k != 'lo'] + sorted(
            k for k in S.nets if k not in S.nics and k != 'lo')
        self.ports = up[:max(1, (h + 1) // 6)]
        n = self.n = max(2, (h + 1) // 2)
        self.slots = {}
        mid = y + h // 2
        gap = (w - lw - bw * 2 - rw) // 3
        self.px, self.kx = x + lw + gap, x + lw + gap * 2 + bw
        self.rx = x + w - rw
        W = self.wires = Wires()
        k = len(self.ports)
        if k > 1:
            self.py = [y + round((h - 5) * i / (k - 1)) for i in range(k)]
        else:
            self.py = [mid - 2]
        j0, j1 = x + lw + gap // 2, self.px + bw + gap // 2
        for p, py in zip(self.ports, self.py):
            c = py + 2
            W.add(('a', p), (x + lw, mid), (j0, mid), (j0, c), (self.px - 1, c))
            W.add(('b', p), (self.px + bw, c), (j1, c), (j1, mid),
                  (self.kx - 1, mid))
        j2 = self.kx + bw + gap // 2
        self.rows = [y + i * 2 for i in range(n)]
        for i, r in enumerate(self.rows):
            W.add(i, (self.kx + bw, mid), (j2, mid), (j2, r), (self.rx - 2, r))
        W.draw(cv, T.mid)
        cv.slab(x, y * 2, lw, h * 2, T.slab, 6 if h > 9 else 4, glow=T.glow)
        cv.text(x + 1, y, 'OUTSIDE', T.ink)
        for p, py in zip(self.ports, self.py):
            box(cv, T, self.px, py, bw, 5, p.upper())
        box(cv, T, self.kx, mid - 3, bw, 7, 'CONNECTIONS')
        self.mid = mid

    def live(self, cv, T, S, E):
        x, y, h, lw, bw, W = (self.x, self.y, self.h, self.lw, self.bw,
                              self.wires)
        total = [sum(S.net_total.get(k, (0, 0))[i] for k in S.nics)
                 - (S.net0 or (0, 0))[i] for i in (0, 1)]
        rows = (('DOWN', rate(S.rx) + '/S', logscale(S.rx)),
                ('UP', rate(S.tx) + '/S', logscale(S.tx)),
                ('DOWN SINCE OPENED', size(max(0, total[0])), None),
                ('UP SINCE OPENED', size(max(0, total[1])), None))
        step = max(3, (h - 3) // 4)
        for i, (name, s, v) in enumerate(rows):
            r = y + 2 + i * step
            if r + 1 > y + h - 2:
                break
            cv.text(x + 1, r, name[:lw - 2], T.ink)
            if v is None:
                cv.rect(x + 1, r * 2 + 2, lw - 2, 2, T.pale)
                right(cv, x + lw - 3, r + 1, s, T.ink)
            else:
                right(cv, x + lw - 2, r, s, T.ink)
                bar(cv, T, x + 1, r + 1, lw - 2, E(('o', name), v))

        def flow(key, d, u):
            W.flow(cv, T, E.dt, key, logscale(d) if d > 20 else 0)
            W.flow(cv, T, E.dt, key, logscale(u) if u > 20 else 0, True)

        for p, py in zip(self.ports, self.py):
            d, u = S.nets.get(p, (0, 0))
            for k in 'ab':
                flow((k, p), d, u)
            cv.text(self.px + 1, py + 1, 'DOWN', T.text)
            right(cv, self.px + bw - 2, py + 1, rate(d), T.white)
            cv.text(self.px + 1, py + 2, 'UP', T.text)
            right(cv, self.px + bw - 2, py + 2, rate(u), T.white)
            cv.text(self.px + 1, py + 3, 'TOTAL', T.text)
            right(cv, self.px + bw - 2, py + 3,
                  size(sum(S.net_total.get(p, (0, 0)))), T.white)
        rtt = sorted(c[5] for c in S.conns if c[5] is not None)
        for i, (n, s) in enumerate((
                ('OUTSIDE', '%d' % len(S.conns)),
                ('PROGRAMS', '%d' % len(S.net_by)),
                ('REPLY', '%.0f MS' % rtt[len(rtt) // 2] if rtt else '--'),
                ('SLOWEST', '%.0f MS' % rtt[-1] if rtt else '--'),
                ('SEGMENTS', count(S.tcp.get('InSegs', 0)) + '/S'))):
            cv.text(self.kx + 1, self.mid - 2 + i, n, T.text)
            right(cv, self.kx + bw - 2, self.mid - 2 + i, s, T.white)

        avg = smooth(E, 'net', {k: v[0] + v[1] for k, v in S.net_by.items()})
        rank = sorted(avg, key=lambda k: (-avg[k], -sum(S.net_sum.get(k, (0,)))))
        names = hold(self.slots, self.n - 1, rank)
        for i, (r, k) in enumerate(zip(self.rows, names + ['unattributed'])):
            if k is None:
                d = u = 0
            else:
                d, u = rest(S) if i == self.n - 1 else S.net_by.get(
                    k, (0, 0, 0))[:2]
            flow(i, d, u)
            self.tag(cv, T, r, k, d, u)

    def tag(self, cv, T, r, name, d, u):
        x, w = self.rx, self.rw
        on = d + u > 20
        cv.text(x - 1, r, '▶', T.white if on else T.line)
        k = w - 18
        cv.rect(x, r * 2, w, 2, T.well)
        cv.rect(x, r * 2, k, 2, T.pale if on else T.mid)
        cv.text(x + 1, r, (name or '').upper()[:k - 2],
                T.ink if on else T.white)
        for at, a, v in ((k + 1, '▼', d), (k + 10, '▲', u)):
            cv.text(x + at, r, a, T.text)
            right(cv, x + at + 6, r, rate(v), T.white if v > 0 else T.text)


def note(S):
    return 'DOWN %s/S UP %s/S' % (rate(S.rx), rate(S.tx))


USERS = (('DOWN', 7, 0), ('UP', 7, 1), ('CONN', 6, 3), ('MOVED', 7, 2))
PEERS = (('PORT', 7, 3), ('PROGRAM', 13, 1), ('REPLY', 8, 2), ('RATE', 7, 0))


def layout(X, Y, W, H, panel):
    foot = Foot(X, Y + H - 1, W, 1, note)
    if H < 32 or W < 92:
        if W < 84:
            t = (H - 2) * 60 // 100
            return [Grid(X, Y, W, t, 'PROGRAM', USERS, users),
                    Grid(X, Y + t + 1, W, H - t - 3, 'CONNECTED TO', PEERS,
                         peers), foot]
        a = W * 46 // 100
        return [Grid(X, Y, a, H - 2, 'PROGRAM', USERS, users),
                Grid(X + a + 2, Y, W - a - 2, H - 2, 'CONNECTED TO', PEERS,
                     peers), foot]
    f = max(13, H * 42 // 100)
    t = H - f - 3
    d = max(18, W * 13 // 100)
    k = min(12, t - 9)
    side = [Readout(X + W - d, Y, d, k, 'FAULTS', faults),
            Port(X + W - d, Y + k + 1, d, t - k - 1)]
    a = W * 28 // 100
    if W < 130:
        a = (W - d - 4) * 45 // 100
        mid = [Grid(X + a + 2, Y, W - a - d - 4, t, 'CONNECTED TO', PEERS,
                    peers)]
    else:
        c = W * 21 // 100
        b = W - a - c - d - 6
        mid = [Grid(X + a + 2, Y, b, t, 'CONNECTED TO', PEERS, peers,
                    least=17),
               Chart(X + a + b + 4, Y, c, t, 'TRAFFIC', traffic,
                     ('1G', '30M', '1M', '30K', '1K'))]
    return [Grid(X, Y, a, t, 'PROGRAM', USERS, users)] + mid + side + [
        NetFlow(X, Y + t + 1, W, f), foot]
