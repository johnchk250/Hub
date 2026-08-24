#!/usr/bin/env python3
"""Generate assets/hub.ico - the Hub app icon.

Dependency-free (stdlib only). Renders a teal rounded tile carrying a white
hub-and-spoke network motif (a "control center" - the project's whole point)
and packs it into a multi-resolution Windows .ico (16..256 px).

Run:  python tools/make_icon.py
Output: assets/hub.ico

The csc build embeds this into HubGui.exe via /win32icon, so the icon shows
up in Explorer, the taskbar, the window title bar, Alt-Tab, and any .lnk that
points at the executable.
"""

import math
import os
import struct

# --- design ----------------------------------------------------------------

# Tile + hub geometry are expressed in normalized [0,1] coordinates so the
# same vector design renders crisply at every size.
TILE_INSET = 0.08          # gap from the image edge to the tile
TILE_RADIUS = 0.18         # rounded-corner radius (fraction of width)
HUB_RADIUS = 0.30          # center -> satellite distance
HUB_CORE = 0.085           # central node radius
HUB_NODE = 0.062           # satellite node radius
HUB_SPoke = 0.030          # connecting line half-thickness

# Teal gradient taken from the app's accent (Theme.Accent = 78,213,178).
TOP = (86, 221, 193)       # lighter teal at the top
BOT = (15, 128, 113)       # deeper teal at the bottom
WHITE = (252, 253, 251)

SIZES = [16, 24, 32, 48, 64, 128, 256]

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "assets", "hub.ico")


# --- signed distance fields ------------------------------------------------

def _lerp(a, b, t):
    return a + (b - a) * t


def _cover(d_px):
    """Convert a signed distance (in pixels, negative = inside) to 0..1."""
    return max(0.0, min(1.0, 0.5 - d_px))


def _sd_round_box(x, y, cx, cy, hw, hh, r):
    qx = abs(x - cx) - (hw - r)
    qy = abs(y - cy) - (hh - r)
    ax = max(qx, 0.0)
    ay = max(qy, 0.0)
    outside = math.hypot(ax, ay)
    inside = min(max(qx, qy), 0.0)
    return outside + inside - r


def _sd_circle(x, y, cx, cy, r):
    return math.hypot(x - cx, y - cy) - r


def _sd_seg(x, y, ax, ay, bx, by, th):
    dx = bx - ax
    dy = by - ay
    l2 = dx * dx + dy * dy
    if l2 == 0.0:
        t = 0.0
    else:
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / l2))
    ex = ax + t * dx
    ey = ay + t * dy
    return math.hypot(x - ex, y - ey) - th


def _satellites(cx, cy):
    out = []
    for deg in range(-90, 360, 60):
        a = deg * math.pi / 180.0
        out.append((cx + HUB_RADIUS * math.cos(a), cy + HUB_RADIUS * math.sin(a)))
    return out


def render(size):
    """Render one size as RGBA bytes, row 0 = top of image."""
    cx = cy = 0.5
    hw = hh = 0.5 - TILE_INSET
    sats = _satellites(cx, cy)
    buf = bytearray(size * size * 4)
    for py in range(size):
        ny = py / size
        for px in range(size):
            nx = px / size
            # tile coverage
            td = _sd_round_box(nx, ny, cx, cy, hw, hh, TILE_RADIUS)
            a_tile = _cover(td * size)
            if a_tile <= 0.0:
                idx = (py * size + px) * 4
                # fully transparent
                buf[idx:idx + 4] = b"\x00\x00\x00\x00"
                continue
            # hub coverage (union of core, nodes, spokes)
            hub = _sd_circle(nx, ny, cx, cy, HUB_CORE)
            for (sx, sy) in sats:
                hub = min(hub, _sd_circle(nx, ny, sx, sy, HUB_NODE))
                hub = min(hub, _sd_seg(nx, ny, cx, cy, sx, sy, HUB_SPoke))
            a_fg = _cover(hub * size)
            # vertical gradient
            r = _lerp(TOP[0], BOT[0], ny)
            g = _lerp(TOP[1], BOT[1], ny)
            b = _lerp(TOP[2], BOT[2], ny)
            # overlay white hub
            r = _lerp(r, WHITE[0], a_fg)
            g = _lerp(g, WHITE[1], a_fg)
            b = _lerp(b, WHITE[2], a_fg)
            a = a_tile * 255.0
            idx = (py * size + px) * 4
            buf[idx] = int(round(r))
            buf[idx + 1] = int(round(g))
            buf[idx + 2] = int(round(b))
            buf[idx + 3] = int(round(a))
    return bytes(buf)


def _pack_ico(images):
    parts = []
    for size in SIZES:
        rgba = images[size]
        # bottom-up BGRA color data
        color = bytearray()
        for py in reversed(range(size)):
            row = rgba[py * size * 4:(py + 1) * size * 4]
            for j in range(size):
                o = j * 4
                r, g, b, a = row[o], row[o + 1], row[o + 2], row[o + 3]
                color += bytes((b, g, r, a))
        # 1-bit AND mask (all transparent -> all zeros)
        maskw = ((size + 31) // 32) * 4
        mask = bytes(maskw * size)
        color_bytes = len(color)
        mask_bytes = len(mask)
        dib = struct.pack(
            "<IiiHHIIiiII",
            40,            # biSize
            size,          # biWidth
            size * 2,      # biHeight (XOR + AND)
            1,             # biPlanes
            32,            # biBitCount
            0,             # biCompression
            color_bytes + mask_bytes,
            2835, 2835,    # pixels per meter (~72 dpi)
            0, 0,          # clr used, important
        )
        parts.append(bytes(dib) + bytes(color) + mask)

    count = len(SIZES)
    icondir = struct.pack("<HHH", 0, 1, count)
    entries = bytearray()
    offset = 6 + 16 * count
    for i, size in enumerate(SIZES):
        data = parts[i]
        bw = size if size < 256 else 0
        entries += struct.pack(
            "<BBBBHHII",
            bw, bw, 0, 0, 1, 32, len(data), offset,
        )
        offset += len(data)
    return icondir + bytes(entries) + b"".join(parts)


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    images = {s: render(s) for s in SIZES}
    data = _pack_ico(images)
    with open(OUT, "wb") as f:
        f.write(data)
    print("wrote %s (%d bytes, sizes %s)" % (os.path.abspath(OUT), len(data), SIZES))


if __name__ == "__main__":
    main()
