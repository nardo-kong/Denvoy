"""Generate simple PNG app icons without third-party imaging libraries."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

TEAL = (13, 92, 85, 255)
WHITE = (255, 255, 255, 255)


def write_png(path: Path, pixels: list[list[tuple[int, int, int, int]]]) -> None:
    height = len(pixels)
    width = len(pixels[0])
    raw = b"".join(b"\x00" + b"".join(bytes(px) for px in row) for row in pixels)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9))
    png += chunk(b"IEND", b"")
    path.write_bytes(png)


def rounded_rect(x: float, y: float, x0: float, y0: float, x1: float, y1: float, r: float) -> bool:
    if x < x0 or x > x1 or y < y0 or y > y1:
        return False
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def make_icon(size: int, maskable: bool) -> list[list[tuple[int, int, int, int]]]:
    scale = size / 512
    margin = 72 * scale if maskable else 0
    content = size - margin * 2
    bubble = (
        margin + content * 0.14,
        margin + content * 0.20,
        margin + content * 0.86,
        margin + content * 0.68,
        44 * scale,
    )
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            px = TEAL
            if rounded_rect(x, y, *bubble):
                px = WHITE
            # Bubble tail (triangle) below-left of the bubble.
            tailx = bubble[0] + content * 0.16
            taily = bubble[3]
            if tailx <= x <= tailx + content * 0.16 and taily <= y <= taily + content * 0.13:
                if (x - tailx) / (content * 0.16) + (y - taily) / (content * 0.13) <= 1.0:
                    px = WHITE
            # Three teal dots inside the bubble.
            for i in range(3):
                cx = bubble[0] + content * (0.22 + i * 0.17)
                cy = bubble[1] + content * 0.21
                if (x - cx) ** 2 + (y - cy) ** 2 <= (10 * scale) ** 2:
                    px = TEAL
            row.append(px)
        rows.append(row)
    return rows


def main() -> None:
    out = Path(__file__).resolve().parents[2] / "frontend" / "public" / "icons"
    out.mkdir(parents=True, exist_ok=True)
    for size, name, maskable in (
        (192, "icon-192.png", False),
        (512, "icon-512.png", False),
        (512, "icon-maskable-512.png", True),
    ):
        write_png(out / name, make_icon(size, maskable))
        print("wrote", out / name)


if __name__ == "__main__":
    main()
