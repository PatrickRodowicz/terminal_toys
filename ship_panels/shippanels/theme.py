"""Colours, sampled by eye from the reference screens."""

BASE = {
    'hull': (10, 21, 30),        # the console face round the screen
    'seam': (24, 42, 52),
    'print': (120, 142, 142),   # lettering printed on the console
    'metal': (112, 136, 126),
    'metal2': (74, 94, 88),
    'bg': (7, 27, 45),          # the lit but empty screen
    'well': (9, 38, 56),        # recessed areas: bar tracks, card backs
    'grid': (36, 98, 112),
    'line': (104, 190, 194),
    'mid': (66, 146, 156),
    'text': (136, 214, 212),
    'white': (226, 255, 248),
    'slab': (138, 208, 200),
    'pale': (192, 252, 236),
    'ink': (10, 46, 62),
    'inkdim': (82, 150, 150),
    'glow': (22, 150, 168),
    'lamp': (255, 252, 232),
    'lampglow': (150, 132, 84),
    'hot': (255, 146, 40),
    'red': (255, 52, 66),
}

CREAM = {
    'bg': (35, 26, 25),
    'well': (52, 40, 37),
    'grid': (94, 74, 62),
    'line': (188, 160, 130),
    'mid': (146, 120, 98),
    'text': (216, 192, 160),
    'white': (255, 246, 224),
    'slab': (196, 173, 145),
    'pale': (234, 214, 183),
    'ink': (46, 33, 31),
    'inkdim': (132, 106, 88),
    'glow': (146, 98, 62),
    'red': (196, 66, 48),
}

# White-hot marks on the dark station, with an orange halo.
AMBER = {
    'bg': (17, 28, 38),
    'well': (40, 36, 36),
    'grid': (96, 76, 60),
    'line': (238, 210, 166),
    'mid': (170, 134, 98),
    'text': (242, 214, 172),
    'white': (255, 250, 228),
    'slab': (212, 194, 146),
    'pale': (240, 224, 178),
    'ink': (62, 42, 30),
    'inkdim': (142, 112, 76),
    'glow': (178, 92, 36),
}

# The plain screens. Green is on or normal, magenta is where things stand now.
NAVY = {
    'bg': (8, 27, 56),
    'well': (18, 48, 84),
    'grid': (40, 82, 124),
    'line': (120, 178, 204),
    'mid': (92, 146, 180),
    'text': (166, 214, 230),
    'white': (240, 252, 255),
    'slab': (150, 200, 216),
    'pale': (206, 238, 244),
    'ink': (8, 28, 54),
    'inkdim': (82, 122, 150),
    'glow': (40, 110, 190),
    'green': (58, 226, 96),
    'magenta': (255, 74, 214),
}


class Theme:
    def __init__(self, gain=1.0, colours=None):
        for k, c in (BASE | (colours or {})).items():
            g = 1.0 if k in ('hull', 'seam', 'print', 'metal', 'metal2',
                             'lamp', 'lampglow') else gain
            setattr(self, k, tuple(min(255, int(v * g)) for v in c))
