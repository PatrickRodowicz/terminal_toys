# ship_panels

Ten console screens in the style of *Starfield*'s ship panels, each about one
subject, where every gauge is a real reading from the machine it runs on. Pure
Python 3.14 standard library, no root.

```
./run.sh
```

| Key | Screen | Answers |
|---|---|---|
| `F1` | Overview | Is anything wrong, and which screen says more? |
| `F2` | GPU | What is using it, and what is limiting it? |
| `F3` | Drives | Which one is busy, slow, full, hot, old or failing? |
| `F4` | Network | Which programs are using it, to where, and how well does it run? |
| `F5` | CPU | What is using it, on which threads, is anything stuck? |
| `F6` | Memory | What is using RAM and swap? |
| `F7` | Heat | What is hot, and how close is it to its limit? |
| `F8` | Systems | How much is left of everything that can run out? |
| `F9` | Targets | Is anything wrong, from across the room? |
| `F10` | Flight | What is moving, and which programs move it? |
| `+` `-` | | brighter, dimmer |
| `?` | | controls |
| `q` | | quit |

`1`–`9` and `0` work as the F keys. Pressing the current screen's key replays its
power-on.

## Orange and red

Orange means look, red means act, and nothing else is ever drawn in either. The
rules are in `alerts.py`. Whatever is lit on any screen is also lit under
**Checks** on the overview, beside the key of the screen that says more:

| | Orange | Red |
|---|---|---|
| Video RAM | 92% | 98% |
| GPU clock held down | | by heat or a hardware fault |
| Drive health | bad sectors | drive reports failing |
| Drive age | 5 years powered on | |
| Fullest filesystem | 90% | 97% |
| Drive's mean wait, busy for most of 10 s | 200 ms | 2 s |
| Wi-Fi signal | below -70 dBm | below -80 dBm |
| TCP segments resent | 20/s | 200/s |
| Time waiting for CPU | 25% | 60% |
| Process stuck on a drive or device | | 10 s |
| Zombie processes | 20 | |
| RAM | 88% | 95% |
| Swap in use | 90% | 97% |
| Swapping | 5 MB/s | 100 MB/s |
| Any sensor, for 10 s | within 5° of its limit | at its limit |

Limits come from the part where it reports one: NVMe drives and the GPU do.
Otherwise they are 90 or 95 °C for a Ryzen depending on the model, 85 for RAM,
70 for SATA flash and 60 for spinning disks. Chipset, board and Wi-Fi sensors
have no known limit and never light.

## Overview

The only screen meant to repeat readings from the others.

The round plot is load per thread, at its number, sibling threads mirrored. The
outline is smoothed across neighbours; single petals are the six busiest.

## GPU

VIDEO is the encoder and decoder. HELD BACK counts the time the clock has been
held down since the panel opened; meeting the power limit is ordinary under
full load.

## Drives

Pulses travel the way the data does, faster for more of it. In the table, WAIT
is the average time an operation took when the drive was last used, BUSY the
share of the last second it was working. IN USE is powered-on time. Health comes from udisks, which reads it from the drives every few
minutes; drives behind some USB adapters report nothing. USED BY covers your
own programs, since others' figures need root.

## Network

Per-program traffic is TCP, from the byte counts the kernel keeps for each
connection. UDP has no such counts, so video calls, games and much of what
browsers do show as UNATTRIBUTED: port traffic less TCP. MOVED is since the
panel opened. REPLY is the round trip. Addresses are shown as they are; nothing
is looked up.

## CPU

Each mark under PROCESSES is one process, oldest first, solid while it runs. Cards are in % of one thread.

## Memory

A program's RAM is its own pages plus its largest shared part, counted once.
Flags on the gauges mark the highest reading of the last 30 s. Swap traffic is
on a log scale, 1 KB/s to 1 GB/s.

Helper processes count towards the program that started them, if they run the
same executable. White cards are running now, and a card keeps its place while
its program stays near the top.

## Heat

ROOM is degrees left before the limit. RANGE and TREND are since the panel
opened. Only fans that report a speed are listed.

## Systems

Everything here is against its limit, with what is left beside it: storage
fullest first, heat nearest its limit first. WAITING FOR is the share of the
last 10 s in which some program was held up for want of it. The section
something is wrong in lights up whole, or its dial does.

## Targets

Empty while nothing is wrong. Whatever is lit under Checks appears as a target,
always in the same place for one subject, with the key of the screen that says
more.

## Flight

What comes in is on the left of the ball and what goes out is on the right. The
cross sits left for downloads and right for uploads, up for writing to disk and
down for reading. Rates are the mean of three seconds, on a log scale from
1 KB/s to 1 GB/s. RUN marks programs doing more than a trickle: 1 KB/s, or 5% of
a thread. NETWORK and DISK by program have the limits given under those screens.

A sensor the machine lacks reads NO SIGNAL, N/A or `--`. Nothing is invented.

## Size

The full console needs 104×40. Below that the frame goes and fewer modules are
shown, down to 64×20.

## Sources

`/proc` and `/sys`, plus these if present: `nvidia-smi` (GPU, video memory),
`ss` (connections), `busctl` to udisks (drive health).

## Layout

| | |
|---|---|
| `overview.py` `gpu.py` `drives.py` `network.py` `processor.py` `memory.py` `heat.py` `systems.py` `targets.py` `flight.py` | One screen each |
| `alerts.py` | What turns orange or red, and when |
| `flat.py` | The plain screens' header, tabs and sections, used by the last three |
| `parts.py` | Pieces the screens share: tables, charts, racks, wiring |
| `screen.py` | The console round a screen, and the base of every module |
| `canvas.py` | Pixel, glyph and dot layers, glow, and the emitter that sends only changed cells |
| `sensors.py` | Sampling, on its own threads |
| `theme.py`, `font.py` | Colours, pixel lettering |
| `app.py` | Order of the F keys, frame loop, keys, terminal setup and restore |

Curves use Unicode 16 octant blocks in Konsole and braille elsewhere. Braille
depends on the font, and some fonts draw the empty dots as hollow rings.
