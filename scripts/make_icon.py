"""Draw the app icon (standard library only) into assets/icon.png and assets/icon.ico.

    python scripts/make_icon.py

Same design as ps4fpkg/webui/static/icon.svg: a blue-violet rounded square with
a white game controller. Shapes are signed-distance functions on a 64x64 canvas,
rendered with 4x4 supersampling so edges stay smooth at every size.
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"

TOP_LEFT = (0x4C, 0x7D, 0xFF)
BOTTOM_RIGHT = (0x8A, 0x5C, 0xFF)
WHITE = (255, 255, 255)
DETAIL = (0x5A, 0x6C, 0xFF)


def rounded_box(x, y, cx, cy, hw, hh, r):
    qx, qy = abs(x - cx) - hw + r, abs(y - cy) - hh + r
    return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r


def circle(x, y, cx, cy, r):
    return math.hypot(x - cx, y - cy) - r


def controller(x, y):
    body = rounded_box(x, y, 32, 29, 13.5, 8.5, 7)
    left = circle(x, y, 21.5, 37, 6.5)
    right = circle(x, y, 42.5, 37, 6.5)
    return min(body, left, right)


def details(x, y):
    dpad = min(rounded_box(x, y, 24.5, 29, 4, 1.3, 1), rounded_box(x, y, 24.5, 29, 1.3, 4, 1))
    buttons = min(circle(x, y, 39.5, 27, 2), circle(x, y, 43.5, 31, 2))
    return min(dpad, buttons)


def shade(x, y):
    """RGBA of one sample at canvas point (x, y) in 0..64."""
    if rounded_box(x, y, 32, 32, 32, 32, 15) > 0:
        return (0, 0, 0, 0)
    t = min(max((x + y) / 128, 0), 1)
    color = tuple(round(a + (b - a) * t) for a, b in zip(TOP_LEFT, BOTTOM_RIGHT))
    if controller(x, y) <= 0:
        color = DETAIL if details(x, y) <= 0 else WHITE
    return (*color, 255)


def render(size: int, samples: int = 4) -> bytes:
    rows = []
    step = 64 / size
    for py in range(size):
        row = bytearray([0])  # PNG filter: none
        for px in range(size):
            acc = [0, 0, 0, 0]
            for sy in range(samples):
                for sx in range(samples):
                    r, g, b, a = shade((px + (sx + 0.5) / samples) * step,
                                       (py + (sy + 0.5) / samples) * step)
                    acc[0] += r * a
                    acc[1] += g * a
                    acc[2] += b * a
                    acc[3] += a
            alpha = acc[3] / (samples * samples)
            rgb = [round(c / acc[3]) if acc[3] else 0 for c in acc[:3]]
            row += bytes((*rgb, round(alpha)))
        rows.append(bytes(row))
    return png(size, b"".join(rows))


def png(size: int, raw: bytes) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # 8-bit RGBA
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def ico(images: dict[int, bytes]) -> bytes:
    """An .ico holding PNG-compressed images (supported since Windows Vista)."""
    out = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    for size, data in images.items():
        out += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return out + b"".join(images.values())


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    images = {size: render(size) for size in (256, 48, 32, 16)}
    (ASSETS / "icon.png").write_bytes(render(512))
    (ASSETS / "icon.ico").write_bytes(ico(images))
    print(f"wrote {ASSETS / 'icon.png'} and {ASSETS / 'icon.ico'}")


if __name__ == "__main__":
    main()
