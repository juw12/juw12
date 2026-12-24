"""Turns a screenshot into a Featured picture: 846 x 444 px, round corners, a thin frame, clear space below.

Take the screenshot of the real app in a window about 480 px wide (scale 3), once light and once dark, and cut
out the one thing worth seeing. Needs: pip install pillow
Usage: python card.py <screenshot> <name> <light|dark> [left top right bottom]
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

WIDTH, HEIGHT, FOOT, RADIUS = 846, 444, 30, 12
FRAME = {"light": "#c9cfd5", "dark": "#2b4767"}


def main() -> None:
    source, name, theme, *box = sys.argv[1:]
    shot = Image.open(source).convert("RGB")
    if box:
        shot = shot.crop(tuple(int(value) for value in box))
    shot = ImageOps.fit(shot, (WIDTH, HEIGHT), Image.LANCZOS, centering=(0.5, 0.0))
    ImageDraw.Draw(shot).rounded_rectangle((0, 0, WIDTH - 1, HEIGHT - 1), RADIUS, outline=FRAME[theme], width=2)
    mask = Image.new("L", shot.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, WIDTH - 1, HEIGHT - 1), RADIUS, fill=255)
    card = Image.new("RGBA", (WIDTH, HEIGHT + FOOT), (0, 0, 0, 0))
    card.paste(shot, (0, 0), mask)
    target = Path(__file__).resolve().parents[2] / "media" / "cards" / f"{name}-{theme}.webp"
    card.save(target, quality=88, method=6)
    print(target)


if __name__ == "__main__":
    main()
