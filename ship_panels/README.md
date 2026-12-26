# ship_panels

Six console screens in the style of *Starfield*'s ship panels, where every gauge
is a real reading from the machine it runs on. Pure Python 3.14 standard
library; `nvidia-smi` supplies the GPU figures if it is there.

```
./run.sh
```

| Key | |
|---|---|
| `F1` | main |
| `F2` | meters |
| `F3` | schematic |
| `F4` | tables |
| `F5` | console, in cream |
| `F6` | station, in cream |
| `F7` `F8` | brighter, dimmer |
| `?` | controls |
| `q` | quit |

`1`–`8` work as the F keys. Pressing the current screen's key replays its
power-on.

## Main

| Module | Reading |
|---|---|
| Bank 100 / 200 | GPU load, memory, power, fan / CPU, RAM, swap, root disk. Orange above 92%. |
| Load % | CPU and GPU, up to the last 90 s. The axis tops out at 25, 50 or 100. |
| Cards A B C | 1, 5 and 15 minute load average. Capacity is the first over the thread count. |
| Temp / Load | CPU temperature (30–95 °C) against load, with its trail. |
| Clocks | Each thread: range over 5 s, bright at the current clock. |
| Buttons | Lit while active. The lower column is one lamp per physical drive. |
| Data link | Traffic on physical network ports, log scale, 1 KB/s to 1 GB/s. |
| Process | Busiest programs, % of one core. Red tiles from four cores up. |
| Antenna plot | Load per thread at its number, sibling threads mirrored. The bright outline is smoothed across neighbours; single petals are the six busiest. Range is 10, 25, 50 or 100%. |
| Hottest | The hottest sensor in the machine. Red from 85 °C. |

## Meters

Every temperature; a tile per drive, filled while it moves data; where the RAM
is; and the share of time spent waiting on CPU, memory and I/O over 10 s, 60 s
and 5 min. The pointer beside a level is its recent peak. The last column is
the hottest sensor, red from 85 °C. Dials show how full the largest filesystems
are.

## Schematic

Memory through the page cache and each controller to each drive, then the GPU,
then the threads and network ports. Pulses travel the way the data does, faster
for more of it, and stop when nothing moves. On the GPU wires they follow core
load, since the card does not report traffic.

## Tables

Programs by resident memory with their process count (shared pages are counted
once per process), kernel counters, and the last few seconds of every thread.
Below, traffic between disks, network, swap, memory and processors, and the
temperature of each RAM stick.

## Console

CPU time by kind; open sockets; kernel counters; GPU; the busiest programs in %
of one core. Then process states, and a mark for every program instance, oldest
first, solid while it runs. Disk traffic is a pair of bars a second on a log
scale, 1 KB/s to 10 GB/s. A lit tick on a dark module means it is active.

Each card in the rack is a drive with its free space, white while it moves
data, faded if nothing on it is mounted. Network ports follow, with what they
have received since boot.

## Station

Upright gauges for load and traffic (log scale, 1 KB/s to 1 GB/s). The flag is
the highest reading of the last 30 s. Beside them, the physical cores that
share a cache, each at its busier thread. Below, a card per program, largest by
resident memory, white while it runs. A program keeps its slot while it stays
in the rack.

A sensor the machine lacks reads NO SIGNAL, N/A or `--`. Nothing is invented.

## Size

The full console needs 104×40. Below that the frame goes and fewer modules are
shown, down to 64×20.

## Layout

| | |
|---|---|
| `canvas.py` | Pixel, glyph and dot layers, glow, and the emitter that sends only changed cells |
| `screen.py` | The main screen, the console round it, and the shared parts |
| `pages.py` | The other cyan screens |
| `cream.py` | The cream screens |
| `sensors.py` | Sampling, on its own threads |
| `theme.py`, `font.py` | Colours, pixel lettering |
| `app.py` | Order of the F keys, frame loop, keys, terminal setup and restore |

Curves use Unicode 16 octant blocks in Konsole and braille elsewhere. Braille
depends on the font, and some fonts draw the empty dots as hollow rings.
