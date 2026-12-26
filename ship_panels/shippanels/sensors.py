"""Everything the panel shows, read from /proc, /sys and nvidia-smi.

Sampling runs on threads so a slow sensor never stalls the picture. A value
the machine cannot supply is None and is drawn as such, never made up.
"""
import os
import subprocess
import threading
import time
from collections import deque
from glob import glob

FAST, SLOW = 0.25, 1.5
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
        self.temps, self.cpu_temp = [], None
        self.procs, self.nproc, self.born = [], 0, 0
        self.uptime = 0.0
        self.core_hist = deque(maxlen=80)
        self.meminfo, self.rates, self.running = {}, {}, 0
        self.psi, self.nets, self.mounts, self.programs = {}, {}, [], []
        self.dimms, self.drive_temp = [], {}
        self.times, self.socks, self.files, self.fans = {}, {}, 0, []
        self.crowd, self.states, self.use, self.net_total = [], {}, {}, {}
        self.io_hist, self._iosum = deque(maxlen=240), None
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
        self._cpuv = None
        self._cpu0 = self._io0 = self._t0 = self._vm0 = None
        self._ticks = {}
        self._smi = None
        self._fast()
        self._slow()
        self.mounts = []
        for fn, dt in ((self._fast, FAST), (self._slow, SLOW),
                       (self._disks, 10)):
            threading.Thread(target=self._loop, args=(fn, dt),
                             daemon=True).start()
        threading.Thread(target=self._gpu, daemon=True).start()

    def close(self):
        self.stop.set()
        if self._smi:
            self._smi.terminate()

    def _loop(self, fn, dt):
        if fn == self._disks:       # may block on a sleeping drive
            fn()
        while not self.stop.wait(dt):
            fn()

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
        rx = sum(net[k][0] for k in self.nics if k in net)
        tx = sum(net[k][1] for k in self.nics if k in net)
        io = {}
        for l in read('/proc/diskstats').splitlines():
            v = l.split()
            if v[2] in self.drives:
                io[v[2]] = (int(v[5]) * 512, int(v[9]) * 512)
        if self._io0:
            dt = max(1e-3, now - self._t0)
            rx0, tx0, io0, net0 = self._io0
            self.rx = max(0, rx - rx0) / dt
            self.tx = max(0, tx - tx0) / dt
            self.nets = {k: ((v[0] - net0[k][0]) / dt, (v[1] - net0[k][1]) / dt)
                         for k, v in net.items() if k in net0}
            self.disks = {k: ((v[0] - io0[k][0]) / dt, (v[1] - io0[k][1]) / dt)
                          for k, v in io.items() if k in io0}
        self._io0, self._t0 = (rx, tx, io, net), now
        self.net_total = net
        tot = [sum(v[i] for v in io.values()) for i in (0, 1)]
        if self._iosum is None:
            self._iosum = now, tot
        elif now - self._iosum[0] >= 1:
            t0, old = self._iosum
            self.io_hist.append([max(0, a - b) / (now - t0)
                                 for a, b in zip(tot, old)])
            self._iosum = now, tot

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

    def _slow(self):
        temps, dimms, fans = [], [], []
        for h in glob('/sys/class/hwmon/hwmon*'):
            name = read(h + '/name').strip()
            for p in glob(h + '/fan*_input'):
                v = number(p)
                if v is not None:
                    fans.append((read(p[:-5] + 'label').strip().upper()
                                 or 'FAN', v))
            for p in glob(h + '/temp*_input'):
                t = number(p)
                if not t or t <= 0:
                    continue
                t /= 1000
                label = read(p[:-5] + 'label').strip()
                if name == 'k10temp' or name == 'coretemp':
                    if label in ('Tctl', 'Package id 0'):
                        self.cpu_temp = t
                    label = label.replace('Tccd', 'CCD') if (
                        label.startswith('Tccd')) else 'CPU'
                elif name == 'nvme':
                    label = os.path.basename(os.path.realpath(h + '/device'))
                    if p.endswith('temp1_input'):
                        self.drive_temp[label] = t
                elif name == 'jc42' or name.startswith('spd'):
                    label = 'RAM'
                    dimms.append(t)
                elif name.startswith('iwl'):
                    label = 'WIFI'
                temps.append((t, (label or name).upper()))
        if self.gpu.get('temp'):
            temps.append((self.gpu['temp'], 'GPU'))
        self.dimms, self.fans = dimms, fans
        socks = {}
        for l in read('/proc/net/sockstat').splitlines():
            k, v = l.split(':')
            v = v.split()
            socks.update({k + ' ' + a: int(b) for a, b in zip(v[::2], v[1::2])})
        tcp = [l.split() for l in read('/proc/net/snmp').splitlines()
               if l.startswith('Tcp:')]
        if len(tcp) == 2:
            socks.update({k: int(v) for k, v in zip(tcp[0][1:], tcp[1][1:])})
        self.socks = socks
        self.files = int((read('/proc/sys/fs/file-nr').split() or [0])[0])
        best = {}
        for t, name in sorted(temps):
            best[name] = t
        self.temps = sorted(((t, k) for k, t in best.items()), reverse=True)

        try:
            s = os.statvfs('/')
            self.root = 1 - s.f_bavail / s.f_blocks
        except OSError:
            pass

        page = os.sysconf('SC_PAGE_SIZE')
        rss, crowd, states = {}, [], {}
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
            r = rss.setdefault(s[a + 1:b], [0, 0])
            r[0] += int(v[21]) * page
            r[1] += 1
            states[v[0]] = states.get(v[0], 0) + 1
            if v[1] != '2' and pid != '2':      # not a kernel thread
                crowd.append((int(pid), v[0],
                              t > self._ticks.get((pid, v[19]), t)))
            if (pid, v[19]) in self._ticks:
                d = t - self._ticks[pid, v[19]]
                if d:
                    k = s[a + 1:b]
                    use[k] = use.get(k, 0) + d
        if self._ticks:
            dt = (now - self._tp) * os.sysconf('SC_CLK_TCK')
            self.procs = sorted(((d / dt, k) for k, d in use.items()),
                                reverse=True)[:40]
            self.born = len(ticks.keys() - self._ticks.keys())
            self.use = {k: d / dt for k, d in use.items()}
        self.nproc = len(ticks)
        self.crowd, self.states = sorted(crowd), states
        self.programs = sorted(((m, n, k) for k, (m, n) in rss.items()),
                               reverse=True)[:60]
        self._ticks, self._tp = ticks, now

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
                'fan', 'clock', 'membus', 'enc', 'dec', 'gen', 'width')
        try:
            self._smi = subprocess.Popen(
                ['nvidia-smi', '--query-gpu=name,utilization.gpu,memory.used,'
                 'memory.total,power.draw,power.limit,temperature.gpu,'
                 'fan.speed,clocks.gr,utilization.memory,'
                 'utilization.encoder,utilization.decoder,'
                 'pcie.link.gen.current,pcie.link.width.current', '--format=csv,noheader,nounits',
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
                    g[k] = float(x)
                except ValueError:
                    g[k] = None
            if g['load'] is not None:
                g['load'] /= 100
            self.gpu = g
            if self.stop.is_set():
                break
        self.gpu = {}
