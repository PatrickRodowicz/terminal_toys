"""Everything the panel shows, read from /proc, /sys, nvidia-smi, ss and
udisks. None of it needs root, and none of it leaves the machine.

Sampling runs on threads so a slow sensor never stalls the picture. A value
the machine cannot supply is None and is drawn as such, never made up.
"""
import json
import os
import re
import subprocess
import threading
import time
import traceback
from collections import deque
from glob import glob

FAST, SLOW, WIRE = 0.25, 1.5, 2
HISTORY = 90            # seconds
TIMES = ('user', 'nice', 'system', 'idle', 'iowait', 'irq', 'softirq', 'steal')


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ''


def number(path):
    try:
        return float(read(path))
    except ValueError:
        return None


class Sensors:
    def __init__(self):
        self.stop = threading.Event()
        self.threads = len([l for l in read('/proc/stat').splitlines()
                            if l[:3] == 'cpu' and l[3] != ' '])
        n = self.threads
        self.order = self._pairs(n)
        self.fmax = (number('/sys/devices/system/cpu/cpu0/cpufreq/'
                            'cpuinfo_max_freq') or 0) / 1e6
        self.cpu, self.cores = 0.0, [0.0] * n
        self.freq = [None] * n
        self.freqs = deque(maxlen=int(5 / FAST))
        self.mem = self.swap = self.root = None
        self.load, self.tasks = (0.0, 0.0, 0.0), 0
        self.rx = self.tx = self.rd = self.wr = 0.0
        self.disks = {}
        self.gpu = {}
        self.cpu_temp = None
        self.nproc, self.born = 0, 0
        self.use, self.mem_by, self.swap_by, self.io_by = {}, {}, {}, {}
        self.count, self.stuck = {}, {}
        self.names, self._named = {}, {}
        self.health, self.perf, self.busy_hist = {}, {}, deque(maxlen=60)
        self.net_by, self.net_sum, self.conns = {}, {}, []
        self.net_hist, self.net_err = deque(maxlen=240), {}
        self.net0, self.wifi, self.tcp = None, None, {}
        self.cpu_hist, self._sec = deque(maxlen=240), None
        # (part, name, now, limit or None), and the past of each by name
        self.heat, self.heat_log, self.heat_range = [], {}, {}
        self.gpu_hist, self.link_hist = deque(maxlen=240), deque(maxlen=120)
        self.gpu_by, self.held0 = {}, None
        self.swap_hist, self.waits = deque(maxlen=5), deque(maxlen=10)
        self._since = {}
        self.cpu_limit = self._cpu_limit()
        self.uptime = 0.0
        self.core_hist = deque(maxlen=80)
        self.meminfo, self.rates, self.running = {}, {}, 0
        self.psi, self.nets, self.mounts = {}, {}, []
        self.drive_temp = {}
        self.times, self.socks, self.files, self.fans = {}, {}, 0, []
        self.crowd, self.states, self.net_total = [], {}, {}
        self.io_hist = deque(maxlen=240)
        self.clusters = self._clusters(n)
        self.hist = deque(maxlen=int(HISTORY / FAST))
        self.nics = [os.path.basename(os.path.dirname(p))
                     for p in glob('/sys/class/net/*/device')]
        self.drives = sorted(
            os.path.basename(os.path.dirname(p))
            for p in glob('/sys/block/*/device')
            if number(os.path.dirname(p) + '/size'))
        self.kind = {}
        for d in self.drives:
            p = os.path.realpath('/sys/block/' + d)
            self.kind[d] = ('USB' if '/usb' in p else
                            'NVME' if '/nvme' in p else 'SATA')
        self.errors = {}        # the last from each reader
        self._cpuv = None
        self._cpu0 = self._io0 = self._t0 = self._vm0 = None
        self._ticks = {}
        self._smi = self._io_old = self._ss0 = self._tcp0 = None
        self._pass = 0
        self._fast()
        self._slow()
        self.mounts = []
        for fn, dt in ((self._fast, FAST), (self._slow, SLOW),
                       (self._disks, 10), (self._health, 60),
                       (self._wire, WIRE), (self._card, WIRE),
                       (self._gpu, 10)):    # returns only if nvidia-smi ends
            threading.Thread(target=self._loop, args=(fn, dt),
                             daemon=True).start()

    def close(self):
        self.stop.set()
        if self._smi:
            self._smi.terminate()

    def _loop(self, fn, dt):
        # those not run by __init__, since they may block, start at once
        wait = 0 if dt > SLOW else dt
        while not self.stop.wait(wait):
            wait = dt
            try:
                fn()
            except Exception:   # try again next time; shown on the way out
                self.errors[fn.__name__] = traceback.format_exc()

    @staticmethod
    def _pairs(n):
        """Slot order round the polar plot. Sibling threads face each other
        across the vertical axis, so a busy core draws a matched pair."""
        first, second = [], []
        for i in range(n):
            s = read('/sys/devices/system/cpu/cpu%d/topology/'
                     'thread_siblings_list' % i).strip()
            sib = s.replace('-', ',').split(',')
            if len(sib) == 2 and int(sib[1]) == i:
                second.append((int(sib[0]), i))
            else:
                first.append(i)
        if len(first) != len(second):
            return list(range(n))
        return first + [i for _, i in sorted(second, reverse=True)]

    @staticmethod
    def _cpu_limit():
        """Where the CPU slows itself, in °C. Intel reports it; AMD publishes
        it, 90 for most of the 5000 desktop line and 95 for the rest."""
        for p in glob('/sys/class/hwmon/hwmon*/name'):
            if read(p).strip() == 'coretemp':
                v = number(p[:-4] + 'temp1_crit')
                if v:
                    return v / 1000
        name = re.search(r'model name\s*: (.*)', read('/proc/cpuinfo'))
        return 90 if name and re.search(r'Ryzen [79] (58|59)\d\dX\b',
                                        name[1]) else 95

    def _clusters(self, n):
        """Physical cores, as sibling lists, grouped by the L3 they share."""
        out, seen = {}, set()
        for i in range(n):
            if i in seen:
                continue
            p = '/sys/devices/system/cpu/cpu%d/' % i
            sib = []
            for part in read(p + 'topology/thread_siblings_list').split(','):
                a, _, b = part.strip().partition('-')
                if a:
                    sib += range(int(a), int(b or a) + 1)
            sib = [s for s in sib if s < n] or [i]
            seen.update(sib)
            out.setdefault(read(p + 'cache/index3/shared_cpu_list'),
                           []).append(sib)
        return list(out.values())

    def _fast(self):
        now = time.monotonic()
        rows = []
        for l in read('/proc/stat').splitlines():
            if l[:3] != 'cpu':
                break
            v = [int(x) for x in l.split()[1:9]]
            if not rows:
                if self._cpuv and sum(v) > sum(self._cpuv):
                    d = [max(0, a - b) for a, b in zip(v, self._cpuv)]
                    self.times = dict(zip(TIMES, (x / sum(d) for x in d)))
                self._cpuv = v
            rows.append((sum(v), v[3] + v[4]))
        if self._cpu0 and len(rows) == len(self._cpu0):
            use = [min(1.0, max(0.0, 1 - (i - i0) / (t - t0))) if t > t0 else 0.0
                   for (t, i), (t0, i0) in zip(rows, self._cpu0)]
            self.cpu, self.cores = use[0], use[1:]
            self.core_hist.append(self.cores)
        self._cpu0 = rows

        m = {}
        for l in read('/proc/meminfo').splitlines():
            k, v = l.split(':')
            m[k] = int(v.split()[0])
        self.meminfo = m
        self.mem = 1 - m['MemAvailable'] / m['MemTotal']
        self.swap = (1 - m['SwapFree'] / m['SwapTotal']
                     if m.get('SwapTotal') else None)

        net = {}
        for l in read('/proc/net/dev').splitlines()[2:]:
            k, v = l.split(':')
            v = v.split()
            net[k.strip()] = (int(v[0]), int(v[8]))
            self.net_err[k.strip()] = [int(v[i]) for i in (2, 3, 10, 11)]
        rx = sum(net[k][0] for k in self.nics if k in net)
        tx = sum(net[k][1] for k in self.nics if k in net)
        io, perf = {}, {}
        for l in read('/proc/diskstats').splitlines():
            v = l.split()
            if v[2] in self.drives:
                io[v[2]] = (int(v[5]) * 512, int(v[9]) * 512)
                # operations, ms spent on them, ms with anything in flight
                perf[v[2]] = (int(v[3]) + int(v[7]), int(v[6]) + int(v[10]),
                              int(v[12]))
        if self._io0:
            dt = max(1e-3, now - self._t0)
            io0 = self._io0
            self.disks = {k: ((v[0] - io0[k][0]) / dt, (v[1] - io0[k][1]) / dt)
                          for k, v in io.items() if k in io0}
        self._io0, self._t0 = io, now
        self.net_total = net
        if self.net0 is None:
            self.net0 = rx, tx
        self._second(now, [sum(v[i] for v in io.values()) for i in (0, 1)],
                     (rx, tx), perf, net)

        vm = {}
        for l in read('/proc/vmstat').splitlines():
            k, v = l.split()
            vm[k] = int(v)
        for l in read('/proc/stat').splitlines():
            k, v = l.split()[:2]
            if k in ('ctxt', 'intr', 'processes'):
                vm[k] = int(v)
            elif k == 'procs_running':
                self.running = int(v)
        if self._vm0:
            t0, old = self._vm0
            dt = max(1e-3, now - t0)
            self.rates = {k: max(0, v - old.get(k, v)) / dt
                          for k, v in vm.items()}
        # a one-second base: rare events flicker on a quarter-second one
        if not self._vm0 or now - self._vm0[0] >= 1:
            self._vm0 = now, vm
        for k in ('cpu', 'memory', 'io'):
            l = read('/proc/pressure/' + k).splitlines()
            if l:
                self.psi[k] = [float(x.split('=')[1]) for x in l[0].split()[1:4]]

        f = [number('/sys/devices/system/cpu/cpu%d/cpufreq/scaling_cur_freq'
                    % i) for i in range(self.threads)]
        self.freq = [x / 1e6 if x else None for x in f]
        self.freqs.append(self.freq)

        v = read('/proc/loadavg').split()
        self.load = tuple(float(x) for x in v[:3])
        self.tasks = int(v[3].split('/')[1])
        self.uptime = float(read('/proc/uptime').split()[0])
        self.hist.append((now, self.cpu, self.gpu.get('load'), self.cpu_temp))

    def _second(self, now, disk, net, perf, ports):
        """Histories and rates that are only meaningful over a whole second."""
        if self._sec is None:
            self._sec = now, disk, net, perf, [], ports
        t0, disk0, net0, perf0, cpu, ports0 = self._sec
        if self.times:
            t = self.times
            cpu.append((t['user'] + t['nice'], t['system'] + t['irq']
                        + t['softirq']))
        dt = now - t0
        if dt < 1:
            return
        self.io_hist.append([max(0, a - b) / dt for a, b in zip(disk, disk0)])
        self.net_hist.append([max(0, a - b) / dt for a, b in zip(net, net0)])
        self.rx, self.tx = self.net_hist[-1]
        self.nets = {k: [max(0, a - b) / dt for a, b in zip(v, ports0[k])]
                     for k, v in ports.items() if k in ports0}
        if cpu:
            self.cpu_hist.append([sum(c[i] for c in cpu) / len(cpu)
                                  for i in (0, 1)])
        out = {}
        for d, (n, ms, busy) in perf.items():
            n0, ms0, busy0 = perf0.get(d, (n, ms, busy))
            out[d] = {'iops': (n - n0) / dt,
                      'wait': (ms - ms0) / (n - n0) if n > n0 else None,
                      'busy': max(0, min(1, (busy - busy0) / dt / 1000))}
        self.perf = out
        self.waits.append({d: p['wait'] for d, p in out.items()
                           if p['wait'] is not None})
        self.swap_hist.append(4096 * sum(self.rates.get(k, 0) for k in (
            'pswpin', 'pswpout')))
        self.busy_hist.append({d: p['busy'] for d, p in out.items()})
        self._sec = now, disk, net, perf, [], ports

    def _name(self, pid, start, comm, ppid):
        """Programs, not processes: a helper goes by the name of the topmost
        parent running the same executable, so Firefox is one entry."""
        key = pid, start, comm
        if key not in self._named:
            try:
                exe = os.readlink('/proc/%s/exe' % pid)
                up = ppid
                while up not in ('0', '1') and (
                        os.readlink('/proc/%s/exe' % up) == exe):
                    s = read('/proc/%s/stat' % up)
                    comm = s[s.index('(') + 1:s.rindex(')')]
                    up = s[s.rindex(')') + 2:].split()[1]
            except (OSError, ValueError, IndexError):
                pass
            if comm[:1].isdigit():      # some set theirs to a version number
                arg = read('/proc/%s/cmdline' % pid).split('\0')[0]
                comm = os.path.basename(arg) or comm
            self._named[key] = comm
        return self._named[key]

    def _slow(self):
        heat, dimms, fans, chips = [], [], [], []
        g = lambda p: (number(p) or 0) / 1000
        for h in glob('/sys/class/hwmon/hwmon*'):
            name = read(h + '/name').strip()
            for p in glob(h + '/fan*_input'):
                v = number(p)
                if v is not None:
                    fans.append((read(p[:-5] + 'label').strip().upper()
                                 or 'FAN', v))
            for p in sorted(glob(h + '/temp*_input')):
                t = g(p)
                if not 0 < t < 150:
                    continue
                label = read(p[:-5] + 'label').strip()
                if name in ('k10temp', 'coretemp'):
                    if label in ('Tctl', 'Package id 0'):
                        self.cpu_temp = t
                        heat.append(('CPU', 'CPU', t, self.cpu_limit))
                    elif label.startswith('Tccd'):
                        heat.append(('CPU', label.upper().replace('T', '', 1),
                                     t, self.cpu_limit))
                elif name == 'nvme':
                    if p.endswith('temp1_input'):   # the one its limits are for
                        d = os.path.basename(os.path.realpath(h + '/device'))
                        top = g(p[:-5] + 'max')
                        self.drive_temp[d] = t, top if 40 < top < 150 else 80
                elif name == 'jc42' or name.startswith('spd'):
                    dimms.append((h, t))
                elif name.startswith('iwl'):
                    chips.append(('BOARD', 'WIFI', t, None))
                elif label.upper() != 'CPU':
                    s = (label or name).upper()
                    chips.append(('BOARD', 'BOARD' if s == 'MOTHERBOARD' else s,
                                  t, None))
        if self.gpu.get('temp'):
            t, spare = self.gpu['temp'], self.gpu.get('spare')
            heat.append(('GPU', 'GPU', t, None if spare is None else t + spare))
        for d in self.drives:
            v = self.temp_of(d)
            if v:
                heat.append(('DRIVE', d.upper().replace('NVME', 'NV').replace(
                    'N1', ''), *v))
        for i, (_, t) in enumerate(sorted(dimms)):
            heat.append(('RAM', 'RAM%d' % (i + 1), t, 85))
        self.heat, self.fans = heat + chips, fans
        for _, k, t, _ in self.heat:
            a, b = self.heat_range.get(k, (t, t))
            self.heat_range[k] = min(a, t), max(b, t)
            self.heat_log.setdefault(k, deque(maxlen=200)).append(t)
        socks = {}
        for l in read('/proc/net/sockstat').splitlines():
            k, v = l.split(':')
            v = v.split()
            socks.update({k + ' ' + a: int(b) for a, b in zip(v[::2], v[1::2])})
        tcp = [l.split() for l in read('/proc/net/snmp').splitlines()
               if l.startswith('Tcp:')]
        if len(tcp) == 2:
            t = {k: int(v) for k, v in zip(tcp[0][1:], tcp[1][1:])}
            socks.update(t)
            now = time.monotonic()
            if self._tcp0:
                t0, old = self._tcp0
                self.tcp = {k: max(0, v - old.get(k, v)) / (now - t0)
                            for k, v in t.items()}
            self._tcp0 = now, t
        for l in read('/proc/net/wireless').splitlines()[2:]:
            v = l.replace('.', ' ').split()
            self.wifi = v[0].rstrip(':'), int(v[3])
        self.socks = socks
        self.files = int((read('/proc/sys/fs/file-nr').split() or [0])[0])
        try:
            s = os.statvfs('/')
            self.root = 1 - s.f_bavail / s.f_blocks
        except OSError:
            pass

        crowd, states, names, count, stuck = [], {}, {}, {}, {}
        now, ticks, use = time.monotonic(), {}, {}
        for pid in os.listdir('/proc'):
            if not pid.isdigit():
                continue
            s = read('/proc/%s/stat' % pid)
            if not s:
                continue
            a, b = s.index('('), s.rindex(')')
            v = s[b + 2:].split()
            ticks[pid, v[19]] = t = int(v[11]) + int(v[12])
            k = names[pid] = self._name(pid, v[19], s[a + 1:b], v[1])
            count[k] = count.get(k, 0) + 1
            if v[0] == 'D' and v[1] != '2':     # a moment of it is normal
                since = self._since.setdefault((pid, v[19]), time.monotonic())
                if time.monotonic() - since >= 10:
                    stuck[int(pid)] = k
            else:
                self._since.pop((pid, v[19]), None)
            states[v[0]] = states.get(v[0], 0) + 1
            if v[1] != '2' and pid != '2':      # not a kernel thread
                crowd.append((int(pid), v[0],
                              t > self._ticks.get((pid, v[19]), t)))
            if (pid, v[19]) in self._ticks:
                d = t - self._ticks[pid, v[19]]
                if d:
                    use[k] = use.get(k, 0) + d
        if self._ticks:
            dt = (now - self._tp) * os.sysconf('SC_CLK_TCK')
            self.born = len(ticks.keys() - self._ticks.keys())
            self.use = {k: d / dt for k, d in use.items()}
        self.nproc = len(ticks)
        self.crowd, self.states = sorted(crowd), states
        self.names, self.count, self.stuck = names, count, stuck
        self._since = {k: v for k, v in self._since.items() if k in ticks}
        self._named = {k: v for k, v in self._named.items()
                       if (k[0], k[1]) in ticks}
        self._ticks, self._tp = ticks, now
        self._pass += 1
        if self._pass % 2:
            self._holdings(names)

    def temp_of(self, d):
        """A drive's temperature and limit. SATA drives do not say what theirs
        is: 70 is usual for flash, 60 for a spinning disk."""
        v = self.drive_temp.get(d.split('n1')[0])
        h = self.health.get(d, {})
        if v or not h.get('temp'):
            return v
        return h['temp'], 60 if h.get('spins') else 70

    def _holdings(self, names):
        """Memory, swap and disk traffic of each program. File-backed pages are
        mostly shared inside a program, so the largest share counts, once."""
        own, shared, swap, io = {}, {}, {}, {}
        for pid, k in names.items():
            m = dict(re.findall(r'(RssAnon|RssFile|RssShmem|VmSwap):\s+(\d+)',
                                read('/proc/%s/status' % pid)))
            if m:
                own[k] = own.get(k, 0) + int(m.get('RssAnon', 0)) * 1024
                shared[k] = max(shared.get(k, 0), 1024 * (
                    int(m.get('RssFile', 0)) + int(m.get('RssShmem', 0))))
                swap[k] = swap.get(k, 0) + int(m.get('VmSwap', 0)) * 1024
            v = re.findall(r'^(?:read|write)_bytes: (\d+)',
                           read('/proc/%s/io' % pid), re.M)
            if len(v) == 2:
                io[pid] = int(v[0]), int(v[1]), k
        self.mem_by = {k: v + shared[k] for k, v in own.items()}
        self.swap_by = {k: v for k, v in swap.items() if v}
        now = time.monotonic()
        if self._io_old:
            t0, old = self._io_old
            by = {}
            for pid, (r, w, k) in io.items():
                if pid in old and old[pid][2] == k:
                    a = by.setdefault(k, [0, 0])
                    a[0] += max(0, r - old[pid][0]) / (now - t0)
                    a[1] += max(0, w - old[pid][1]) / (now - t0)
            self.io_by = by
        self._io_old = now, io

    @staticmethod
    def _ask(*cmd):
        try:
            return subprocess.run(cmd, stdin=subprocess.DEVNULL, timeout=10,
                                  stdout=subprocess.PIPE, text=True,
                                  stderr=subprocess.DEVNULL).stdout
        except (OSError, subprocess.SubprocessError):
            return ''

    def _wire(self):
        """TCP traffic by program, from the byte counts the kernel keeps for
        each connection. UDP has none, so it can only show as a remainder."""
        text = self._ask('ss', '-tinpHO', 'state', 'established')
        now = time.monotonic()
        local = {'127.0.0.1', '::1'}
        seen, by, conns = {}, {}, []
        t0, old = self._ss0 or (now - WIRE, None)
        for l in text.splitlines():
            v = l.split(None, 4)
            if len(v) < 4:
                continue
            here, there = v[2], v[3]
            host, _, port = there.rpartition(':')
            host = host.strip('[]').removeprefix('::ffff:')
            if host in local or host.startswith('127.') or (
                    host == here.rpartition(':')[0].strip('[]')
                    .removeprefix('::ffff:')):
                continue
            who = re.search(r'pid=(\d+)', l)
            # one just started is not in the table of names yet
            name = who and (self.names.get(who[1])
                            or read('/proc/%s/comm' % who[1]).strip())
            num = dict(re.findall(r'\b(bytes_sent|bytes_received|rtt):([\d.]+)',
                                  l))
            down = int(num.get('bytes_received', 0))
            up = int(num.get('bytes_sent', 0))
            seen[here, there] = down, up
            # a connection first met now is all new, unless we have just begun
            d0, u0 = (old or {}).get((here, there), (0, 0) if old is not None
                                     else (down, up))
            d, u = max(0, down - d0), max(0, up - u0)
            name = name or 'system'
            a = by.setdefault(name, [0, 0, 0])
            a[0] += d / (now - t0)
            a[1] += u / (now - t0)
            a[2] += 1
            s = self.net_sum.setdefault(name, [0, 0])
            s[0] += d
            s[1] += u
            conns.append(((d + u) / (now - t0), down + up, name, host,
                          int(port) if port.isdigit() else 0,
                          float(num['rtt']) if 'rtt' in num else None))
        self._ss0 = now, seen
        self.net_by = by
        # the busiest first; the reply time may be None, so is never compared
        self.conns = sorted(conns, key=lambda c: c[:5], reverse=True)

    def _card(self):
        """The GPU by program, and what crosses its PCIe link."""
        by = {}
        for l in self._ask('nvidia-smi', 'pmon', '-s', 'um', '-c',
                           '1').splitlines():
            v = l.split()
            if l[:1] == '#':
                if 'pid' in v:
                    cols = [c for c in v if c != '#']
                continue
            if len(v) < len(cols) or not v[1].isdigit():
                continue
            row = dict(zip(cols, v))
            f = lambda k: float(row[k]) if row.get(k, '-').isdigit() else 0.0
            a = by.setdefault(self.names.get(v[1]) or row['command'],
                              [0.0, 0.0, 0.0])
            a[0] += f('sm') / 100
            a[1] += (f('enc') + f('dec')) / 100
            a[2] += f('fb') * 1024 ** 2
        self.gpu_by = by
        for l in self._ask('nvidia-smi', 'dmon', '-s', 't', '-c',
                           '1').splitlines():
            v = l.split()
            if len(v) == 3 and v[1].isdigit() and v[2].isdigit():
                self.link_hist.append([int(x) * 1024 ** 2 for x in v[1:]])
                break

    def _health(self):
        """SMART as udisks last read it. Asking does not wake a drive."""
        text = self._ask('busctl', '--system', '--json=short', 'call',
                         'org.freedesktop.UDisks2', '/org/freedesktop/UDisks2',
                         'org.freedesktop.DBus.ObjectManager',
                         'GetManagedObjects')
        try:
            objs = json.loads(text)['data'][0]
        except (ValueError, LookupError):
            return
        U = 'org.freedesktop.UDisks2.'
        out = {}
        for path, o in objs.items():
            d = path.rsplit('/', 1)[1]
            if d not in self.drives or U + 'Block' not in o:
                continue
            drive = objs.get(o[U + 'Block']['Drive']['data'], {})
            g = lambda i, k: drive.get(U + i, {}).get(k, {}).get('data')
            h = {'model': (g('Drive', 'Model') or '').strip(),
                 'size': g('Drive', 'Size'), 'ok': None, 'hours': None,
                 'temp': None, 'bad': None,
                 'spins': (g('Drive', 'RotationRate') or 0) > 0}
            if g('Drive.Ata', 'SmartUpdated'):
                h.update(ok=not g('Drive.Ata', 'SmartFailing'),
                         hours=(g('Drive.Ata', 'SmartPowerOnSeconds') or 0)
                         // 3600, bad=g('Drive.Ata', 'SmartNumBadSectors'),
                         temp=g('Drive.Ata', 'SmartTemperature'))
            elif g('NVMe.Controller', 'SmartUpdated'):
                h.update(ok=not g('NVMe.Controller', 'SmartCriticalWarning'),
                         hours=g('NVMe.Controller', 'SmartPowerOnHours'),
                         temp=g('NVMe.Controller', 'SmartTemperature'))
            if h['temp']:
                h['temp'] -= 273.15
            out[d] = h
        self.health = out


    def _disks(self):
        out, seen = [], set()
        for l in read('/proc/mounts').splitlines():
            src, path = l.split()[:2]
            if not src.startswith('/dev/') or src in seen:
                continue
            seen.add(src)
            path = path.encode().decode('unicode_escape')
            node = os.path.realpath('/sys/class/block/'
                                    + os.path.basename(os.path.realpath(src)))
            disk = next((d for d in self.drives if '/%s' % d in node), None)
            try:
                s = os.statvfs(path)
            except OSError:
                continue
            if s.f_blocks:
                out.append((os.path.basename(path) or 'root',
                            (s.f_blocks - s.f_bavail) * s.f_frsize,
                            s.f_blocks * s.f_frsize, disk))
        self.mounts = sorted(out, key=lambda m: -m[2])

    def _gpu(self):
        keys = ('name', 'load', 'used', 'total', 'watts', 'limit', 'temp',
                'fan', 'clock', 'membus', 'enc', 'dec', 'gen', 'width',
                'memclock', 'maxclock', 'spare', 'held', 'lanes',
                'us_power', 'us_soft', 'us_heat', 'us_brake')
        if self._smi:       # left over from a pass that failed
            self._smi.terminate()
        try:
            self._smi = subprocess.Popen(
                ['nvidia-smi', '--query-gpu=name,utilization.gpu,memory.used,'
                 'memory.total,power.draw,power.limit,temperature.gpu,'
                 'fan.speed,clocks.gr,utilization.memory,'
                 'utilization.encoder,utilization.decoder,'
                 'pcie.link.gen.current,pcie.link.width.current,clocks.mem,'
                 'clocks.max.gr,temperature.gpu.tlimit,'
                 'clocks_event_reasons.active,pcie.link.width.max,'
                 + ','.join('clocks_event_reasons_counters.' + c for c in (
                     'sw_power_cap', 'sw_thermal_slowdown',
                     'hw_thermal_slowdown', 'hw_power_brake_slowdown')),
                 '--format=csv,noheader,nounits',
                 '-lms', '500'], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        except OSError:
            return
        for line in self._smi.stdout:
            v = [x.strip() for x in line.split(',')]
            if len(v) != len(keys):
                continue
            g = {'name': v[0]}
            for k, x in zip(keys[1:], v[1:]):
                try:
                    g[k] = int(x, 16) if x[:2] == '0x' else float(x)
                except ValueError:
                    g[k] = None
            if g['load'] is not None:
                g['load'] /= 100
            self.gpu = g
            held = [g['us_power'], g['us_soft'], g['us_heat'], g['us_brake']]
            if self.held0 is None:
                self.held0 = held
            f = lambda a, b: g[a] / g[b] if g.get(a) is not None and g.get(
                b) else None
            self.gpu_hist.append((g['load'], f('clock', 'maxclock'),
                                  f('watts', 'limit'), f('used', 'total')))
            if self.stop.is_set():
                break
        self.gpu = {}
