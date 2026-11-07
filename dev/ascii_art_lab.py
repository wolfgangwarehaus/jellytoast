#!/usr/bin/env python3
"""Contact sheet + timings for jellytoast/ascii_art.py, from covers on disk.

    dev/ascii_art_lab.py OUT.png [--covers a.png b.png ...] [--count 6]
                         [--seed 7] [--px 320] [--cols N] [--styles shape,tint]

Without --covers it samples your local cover cache (read-only). The sheet holds
your real album art, so keep it out of the repo.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from jellytoast import ascii_art  # noqa: E402

CACHE = Path.home() / ".cache/jellytoast/jellytoast/covers"


def pick_covers(count: int, seed: int) -> list[Path]:
    """Square, decently sized, colourful covers: a grey one says little."""
    files = sorted(CACHE.glob("raw_*.png"))
    random.Random(seed).shuffle(files)
    out: list[Path] = []
    for f in files:
        img = QImage(str(f))
        if img.isNull() or img.width() < 300 or abs(img.width() - img.height()) > 4:
            continue
        small = img.scaled(16, 16).convertToFormat(QImage.Format.Format_RGB32)
        sat = sum(small.pixelColor(x, y).hsvSaturationF() for x in range(16) for y in range(16))
        if sat / 256 > 0.25:
            out.append(f)
            if len(out) == count:
                break
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--covers", nargs="*")
    ap.add_argument("--count", type=int, default=6)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--px", type=int, default=320)
    ap.add_argument("--cols", type=int)
    ap.add_argument("--styles", default=",".join(ascii_art.STYLES))
    args = ap.parse_args()

    QApplication(sys.argv)
    covers = [Path(c) for c in args.covers] if args.covers else pick_covers(args.count, args.seed)
    if not covers:
        sys.exit("no covers found")
    styles = args.styles.split(",")

    px, gap, head = args.px, 6, 24
    cols = len(styles) + 1
    sheet = QImage(
        cols * (px + gap) + gap, head + len(covers) * (px + gap) + gap, QImage.Format.Format_RGB32
    )
    sheet.fill(QColor("#120d0a"))
    p = QPainter(sheet)
    font = QFont("monospace")
    font.setPixelSize(14)
    p.setFont(font)
    p.setPen(QColor("#e8d6bd"))
    for x, name in enumerate(["original", *styles]):
        p.drawText(gap + x * (px + gap), 17, name)

    timings: dict[str, list[float]] = {s: [] for s in styles}
    for y, path in enumerate(covers):
        src = QImage(str(path))
        top = head + y * (px + gap)
        scaled = src.scaled(
            px,
            px,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        p.drawImage(gap, top, scaled)
        for x, style in enumerate(styles, start=1):
            start = time.perf_counter()
            art = ascii_art.render(src, px=px, style=style, cols=args.cols)
            timings[style].append((time.perf_counter() - start) * 1000)
            p.drawImage(gap + x * (px + gap), top, art)
    p.end()
    sheet.save(args.out)

    print(f"{args.out}: {len(covers)} covers at {px} px")
    for style, ms in timings.items():
        # The first run for a style includes building its atlas.
        rest = ms[1:] or ms
        print(f"  {style:8} first {ms[0]:6.1f} ms   then {sum(rest) / len(rest):6.1f} ms")


if __name__ == "__main__":
    main()
