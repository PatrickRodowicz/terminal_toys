"""What deserves attention, in one place.

Orange and red are kept for this: 0 is fine and drawn in the screen's own
colours, 1 is orange, look, 2 is red, act. A screen may only light a reading
that is also a row in checks(), so whatever is lit anywhere shows on F1.
"""
from .parts import pct, rate, ratio

TONE = 'white', 'hot', 'red'
OLD = 5 * 8766          # powered-on hours at which a drive wants replacing


def short(k):
    return k.upper().replace('NVME', 'NV').replace('N1', '')


def step(v, look, act):
    return 0 if v is None or v < look else 1 if v < act else 2


def hot(S, k, limit):
    """Judged on the coolest of the last 10 s: a processor jumps 20 degrees for
    a moment whenever it boosts, and that is nothing to look at."""
    log = list(S.heat_log.get(k, ()))[-7:]
    return 0 if limit is None or len(log) < 7 else step(min(log) - limit, -5, 0)


def full(v):
    return step(v, 0.9, 0.97)


def ram(S):
    return step(S.mem, 0.88, 0.95)


def swap(S):
    """Mean rate over a few seconds, and how much it matters."""
    v = sum(S.swap_hist) / len(S.swap_hist) if S.swap_hist else 0
    return v, step(v, 5e6, 1e8)


def swap_full(S):
    return step(S.swap, 0.9, 0.97)


def vram(S):
    return step(ratio(S.gpu.get('used'), S.gpu.get('total')), 0.92, 0.98)


def held(S):
    """What keeps the GPU clock down. Meeting its power limit is ordinary."""
    b = S.gpu.get('held')
    if b is None:
        return '--', 0
    return (('HEAT', 2) if b & 0x60 else ('HARDWARE', 2) if b & 0x88 else
            ('POWER', 0) if b & 0x04 else ('NOTHING', 0))


def slow(S, d):
    """A drive's mean wait in ms, if it has been busy for most of 10 s."""
    v = [w[d] for w in S.waits if d in w]
    mean = sum(v) / len(v) if len(v) >= 6 else None
    return mean, step(mean, 200, 2000)


def aged(h):
    return int((h.get('hours') or 0) >= OLD)


def bad(h):
    return int(bool(h.get('bad')))


def cpu_wait(v):
    return step(v, 25, 60)


def zombies(S):
    return step(S.states.get('Z', 0), 20, 1e9)


def stuck(S):
    return 2 if S.stuck else 0


def resent(S):
    return step(S.tcp.get('RetransSegs'), 20, 200)


def signal(S):
    return step(-S.wifi[1], 70, 80) if S.wifi else 0


def fullest(S):
    """By filesystem: a drive with room can still have a full partition."""
    return max(((m[1] / m[2], m[0]) for m in S.mounts), default=None)


def tightest(S):
    """The sensor with least room below its limit, any that is lit first:
    (room, name, now, limit, level)"""
    return min(((l - t, k, t, l, hot(S, k, l)) for _, k, t, l in S.heat if l),
               key=lambda v: (-v[4], v[0]), default=None)


def checks(S):
    """(key, name, reading, level)"""
    out = []
    add = lambda *a: out.append(a)
    if S.gpu:
        v = ratio(S.gpu.get('used'), S.gpu.get('total'))
        add('F2', 'VIDEO RAM', pct(v), vram(S))
        add('F2', 'HELD BY', *held(S))
    fail = [short(d) for d, h in S.health.items() if h['ok'] is False]
    known = sum(h['ok'] is not None for h in S.health.values())
    add('F3', 'HEALTH', ' '.join(fail) or ('%d OK' % known if known else '--'),
        2 if fail else 0)
    worn = [short(d) for d, h in S.health.items() if bad(h)]
    if worn:
        add('F3', 'BAD SECTORS', ' '.join(worn), 1)
    old = max(((h['hours'], d) for d, h in S.health.items() if h['hours']),
              default=None)
    if old:
        add('F3', 'OLDEST', '%s %.1fY' % (short(old[1]), old[0] / 8766),
            int(old[0] >= OLD))
    top = fullest(S)
    if top:
        add('F3', 'FULLEST', '%s %s' % (top[1].upper()[:6], pct(top[0])),
            full(top[0]))
    lag = max(((slow(S, d)[0] or 0, d) for d in S.drives), default=(0, ''))
    add('F3', 'SLOWEST', '%s %.0fMS' % (short(lag[1]), lag[0]) if lag[0] else
        '--', slow(S, lag[1])[1] if lag[0] else 0)
    if S.wifi:
        add('F4', 'WIFI', '%d DBM' % S.wifi[1], signal(S))
    v = S.tcp.get('RetransSegs')
    add('F4', 'RESENT', '--' if v is None else '%.0f/S' % v, resent(S))
    v = S.psi.get('cpu', [None])[0]
    add('F5', 'WAITING', '--' if v is None else '%.0f%%' % v, cpu_wait(v))
    add('F5', 'STUCK', '%d' % len(S.stuck), stuck(S))
    if zombies(S):
        add('F5', 'ZOMBIES', '%d' % S.states['Z'], zombies(S))
    add('F6', 'RAM', pct(S.mem), ram(S))
    add('F6', 'SWAP', pct(S.swap), swap_full(S))
    v, level = swap(S)
    add('F6', 'SWAPPING', rate(v) + '/S', level)
    top = tightest(S)
    if top:
        add('F7', 'LEAST ROOM', '%s %d°' % (top[1], top[0]), top[4])
    return out


def worst(S):
    out = {}
    for key, _, _, level in checks(S):
        out[key] = max(out.get(key, 0), level)
    return out
