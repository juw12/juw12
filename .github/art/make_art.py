
"""Draws the header and the hardware tiles of the profile as SVG, in a light and a dark theme.

Lines come from projected CAD (the JSON that project_cad.py writes). Letters are drawn as outlines, so no
reader needs the font. Needs: pip install fonttools uharfbuzz shapely, and IBM Plex from github.com/google/fonts
saved as PlexCond-Bold.ttf, PlexMono-Regular.ttf, PlexMono-Medium.ttf and PlexSans-Var.ttf.
Usage: python make_art.py <views.json> <fonts folder> <out folder>
"""
import json
import math
import sys
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from shapely.geometry import LineString

THEMES = {
    # Trunnion Workshop and Tolstack Blueprint, from github.com/juw12/themes
    "light": {
        "bg": "#f3f4f5", "part": "#ffffff", "part2": "#e9ecef", "ink": "#15181c", "muted": "#5b6570",
        "grid": "#e7eaed", "line": "#c9cfd5", "accent": "#b3460e", "accent_fill": "#c9571b", "accent_line": "#4a1a03",
        "board": "#dfe9e4", "cell": "#e4e7ea", "soft": "#8a949e",
    },
    "dark": {
        "bg": "#0c1a2b", "part": "#13294a", "part2": "#183257", "ink": "#e5eef8", "muted": "#9db1c7",
        "grid": "#13263c", "line": "#2b4767", "accent": "#f0865a", "accent_fill": "#c2410c", "accent_line": "#ffe3d6",
        "board": "#14403f", "cell": "#1d3557", "soft": "#6f8aa6",
    },
}


class Face:
    def __init__(self, path, weight=None):
        font = TTFont(path)
        if weight:
            font = instancer.instantiateVariableFont(font, {"wght": weight, "wdth": 100}, inplace=False)
            path = Path(path).with_name(f"static-{weight}.ttf")
            font.save(path)
            font = TTFont(path)
        self.glyphs, self.order, self.units = font.getGlyphSet(), font.getGlyphOrder(), font["head"].unitsPerEm
        self.shaper = hb.Font(hb.Face(Path(path).read_bytes()))

    def text(self, words, x, y, size, spacing=0.0, anchor="start"):
        """(path data, width) of one line of text with kerning."""
        buffer = hb.Buffer()
        buffer.add_str(words)
        buffer.guess_segment_properties()
        hb.shape(self.shaper, buffer, {"kern": True, "liga": False})
        scale = size / self.units
        width = sum(position.x_advance * scale + spacing for position in buffer.glyph_positions) - spacing
        cursor = {"start": x, "middle": x - width / 2, "end": x - width}[anchor]
        data = []
        for info, position in zip(buffer.glyph_infos, buffer.glyph_positions):
            pen = SVGPathPen(self.glyphs, ntos=lambda value: f"{value:.2f}".rstrip("0").rstrip("."))
            shifted = TransformPen(pen, (scale, 0, 0, -scale, cursor + position.x_offset * scale, y))
            self.glyphs[self.order[info.codepoint]].draw(shifted)
            data.append(pen.getCommands())
            cursor += position.x_advance * scale + spacing
        return "".join(data), width


def number(value):
    return f"{value:.1f}".rstrip("0").rstrip(".") or "0"


def points_path(points, place, close=False):
    """Relative path with one decimal: small files, and no drift because every step is taken from the rounded point."""
    data, last = "", None
    placed = [place(point) for point in points]
    if len(placed) > 2:
        placed = list(LineString(placed).simplify(0.06, preserve_topology=False).coords)
    for x, y in placed:
        rounded = (round(x, 1), round(y, 1))
        if last is None:
            data = f"M{number(rounded[0])} {number(rounded[1])}"
        elif rounded != last:
            data += f"l{number(rounded[0] - last[0])} {number(rounded[1] - last[1])}"
        last = rounded
    return data + ("z" if close else "")


def draw_group(group, place, fill, line, width, tints=None):
    """One part group: its filled outline, coloured sub-parts, then its visible edges."""
    out = f'<path d="{"".join(points_path(ring, place, True) for ring in group["fill"])}" fill="{fill}" fill-rule="evenodd"/>'
    for part, colour in (tints or {}).items():
        for name, rings in group["parts"].items():
            if name.startswith(part):
                out += f'<path d="{"".join(points_path(ring, place, True) for ring in rings)}" fill="{colour}" fill-rule="evenodd"/>'
    for kind, factor in (("smooth", 0.45), ("sharp", 1.0), ("outline", 1.25)):
        lines = "".join(points_path(points, place) for points in group["lines"][kind])
        if lines:
            opacity = ' opacity=".45"' if kind == "smooth" else ""
            out += f'<path d="{lines}" fill="none" stroke="{line}" stroke-width="{width * factor:.2f}"{opacity}/>'
    return out


def sheet(width, height, colours, inset=11):
    """Drafting paper: panel, grid and the frame of a drawing sheet."""
    lines = "".join(f"M{x} {inset}V{height - inset}" for x in range(inset + 12, width - inset, 12))
    lines += "".join(f"M{inset} {y}H{width - inset}" for y in range(inset + 12, height - inset, 12))
    return (
        f'<rect x=".5" y=".5" width="{width - 1}" height="{height - 1}" rx="6" fill="{colours["bg"]}" stroke="{colours["line"]}"/>'
        f'<path d="{lines}" stroke="{colours["grid"]}" fill="none"/>'
        f'<rect x="{inset}" y="{inset}" width="{width - 2 * inset}" height="{height - 2 * inset}" fill="none" stroke="{colours["line"]}"/>'
    )


def exploded(view, offsets, box, colours, stroke):
    """(svg of the parts, {part: (left, top, right, bottom)}). `offsets`: millimetres along the assembly axis."""
    axis = view["axis"]
    moved = []
    for group, offset in zip(view["groups"], offsets):
        points = [(x + axis[0] * offset, y + axis[1] * offset) for ring in group["fill"] for x, y in ring]
        moved.append((min(x for x, _ in points), min(y for _, y in points), max(x for x, _ in points), max(y for _, y in points)))
    left, low = min(b[0] for b in moved), min(b[1] for b in moved)
    right, high = max(b[2] for b in moved), max(b[3] for b in moved)
    scale = min(box[2] / (right - left), box[3] / (high - low))
    x0 = box[0] + (box[2] - scale * (right - left)) / 2 - scale * left
    y0 = box[1] + (box[3] - scale * (high - low)) / 2 + scale * high
    styles = {
        "cradle": (colours["accent_fill"], colours["accent_line"], {}),
        "board": (colours["board"], colours["ink"], {"haptic": colours["part2"], "soc": colours["part2"]}),
        "cell": (colours["cell"], colours["ink"], {}),
        "window": (colours["part2"], colours["ink"], {}),
    }
    out, boxes = "", {}
    middle = sum(offsets) / len(offsets)
    for index, (group, offset, bounds) in enumerate(zip(view["groups"], offsets, moved)):
        place = lambda point, offset=offset: (x0 + scale * (point[0] + axis[0] * offset), y0 - scale * (point[1] + axis[1] * offset))
        fill, line, tints = styles.get(group["name"], (colours["part"], colours["ink"], {}))
        closed = (-(offset - middle) * axis[0] * scale, (offset - middle) * axis[1] * scale)
        out += f'<g class="part" style="--x:{closed[0]:.1f}px;--y:{closed[1]:.1f}px">{draw_group(group, place, fill, line, stroke, tints)}</g>'
        boxes[group["name"]] = (x0 + scale * bounds[0], y0 - scale * bounds[3], x0 + scale * bounds[2], y0 - scale * bounds[1])
    return out, boxes


MOTION = (
    "<style>"
    ".part{animation:open 1.7s .5s cubic-bezier(.22,.9,.24,1) both}"
    ".note{animation:show .6s 1.9s ease-out both}"
    "@keyframes open{from{transform:translate(var(--x),var(--y))}to{transform:none}}"
    "@keyframes show{from{opacity:0}to{opacity:1}}"
    "@media (prefers-reduced-motion:reduce){.part,.note{animation:none}}"
    "</style>"
)
LABELS = {
    "cradle": "band cradle", "window": "optics", "lower_shell": "lower shell",
    "board": "main board", "cell": "cell", "upper_shell": "upper shell",
}
HEADER_ALT = (
    "Juwen Lie, R&amp;D mechanical engineer in Batam, Indonesia. Cameras by day, my own products after work. "
    "Beside the name: an exploded line drawing of Thrum, an open health band design, projected from its CAD file."
)


def fill_path(data, colour, extra=""):
    return f'<path d="{data}" fill="{colour}"{extra}/>'


def header_wide(view, colours, faces):
    width, height = 846, 300
    out = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="{HEADER_ALT}">'
    out += MOTION + sheet(width, height, colours)
    drawing, boxes = exploded(view, (-60, -37.5, -16.5, 6.5, 27.5, 55), (352, 30, 466, 190), colours, 0.85)
    out += f'<g stroke-linecap="round" stroke-linejoin="round">{drawing}</g>'
    base = 243
    notes = ""
    for name, words in LABELS.items():
        left, _, right, bottom = boxes[name]
        centre = (left + right) / 2
        data, _ = faces["mono"].text(words, centre, base, 9.2, 0.1, "middle")
        notes += f'<path d="M{centre:.1f} {bottom + 5:.1f}V{base - 11}" stroke="{colours["soft"]}" stroke-width=".8"/>' + fill_path(data, colours["muted"])
    out += f'<g class="note">{notes}</g>'
    x = 38
    out += fill_path(faces["mono_bold"].text("R&D MECHANICAL ENGINEER", x + 2, 66, 11.5, 1.5)[0], colours["accent"])
    out += fill_path(faces["display"].text("Juwen Lie", x, 130, 70, -0.6)[0], colours["ink"])
    out += fill_path(faces["body"].text("Cameras by day,", x + 2, 166, 21)[0], colours["ink"])
    out += fill_path(faces["body"].text("my own products after work.", x + 2, 193, 21)[0], colours["ink"])
    # the title block of the sheet
    top, bottom = 256, height - 11
    cells = [
        (11, "BASE", "Batam, Indonesia"), (163, "FIELD", "Cameras, EVT to mass production"),
        (384, "DEGREE", "Aerospace Engineering"), (550, "DRAWING", "Thrum, my open design, from its STEP file"),
    ]
    out += f'<rect x="11" y="{top}" width="{width - 22}" height="{bottom - top}" fill="{colours["bg"]}" stroke="{colours["line"]}"/>'
    for left, label, value in cells:
        if left > 11:
            out += f'<path d="M{left} {top}V{bottom}" stroke="{colours["line"]}"/>'
        out += fill_path(faces["mono"].text(label, left + 11, top + 12.5, 7.4, 0.8)[0], colours["muted"])
        out += fill_path(faces["mono_bold"].text(value, left + 11, top + 26, 10.2)[0], colours["ink"])
    return out + "</svg>"


def header_phone(view, colours, faces):
    width, height = 340, 330
    out = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="{HEADER_ALT}">'
    out += MOTION + sheet(width, height, colours, 9)
    out += fill_path(faces["mono_bold"].text("R&D MECHANICAL ENGINEER", 25, 41, 11.4, 1.2)[0], colours["accent"])
    out += fill_path(faces["display"].text("Juwen Lie", 23, 94, 58, -0.5)[0], colours["ink"])
    out += fill_path(faces["body"].text("Cameras by day,", 25, 124, 19)[0], colours["ink"])
    out += fill_path(faces["body"].text("my own products after work.", 25, 148, 19)[0], colours["ink"])
    drawing, _ = exploded(view, (-52, -33, -14.5, 6, 24, 48), (20, 160, 300, 124), colours, 0.7)
    out += f'<g stroke-linecap="round" stroke-linejoin="round">{drawing}</g>'
    out += f'<rect x="9" y="293" width="{width - 18}" height="28" fill="{colours["bg"]}" stroke="{colours["line"]}"/>'
    out += fill_path(faces["mono_bold"].text("Batam, Indonesia", 25, 311, 11)[0], colours["ink"])
    out += fill_path(faces["mono"].text("Thrum, open design", width - 25, 311, 11, 0, "end")[0], colours["muted"])
    return out + "</svg>"


PRODUCTS = {
    # part group (or single part) -> fill; the first match wins. Drawn from the back to the front.
    "thrum": {
        "alt": "Thrum: line drawing of the closed health band pod in its cradle", "view": "thrum_tile",
        "light": {"cradle": "#c9571b", "upper_shell": "#2f3f52", "lower_shell": "#2f3f52"},
        "dark": {"cradle": "#c2410c", "upper_shell": "#2a4468", "lower_shell": "#2a4468"},
        "ink": {"light": "#15181c", "dark": "#dbe7f5"}, "skip": ("window", "board", "cell"),
    },
    "clink": {
        "alt": "Clink: line drawing of the cat-shaped pocket pet with two bright eyes on its screen", "view": "clink_tile",
        "light": {"tub": "#e7b43a", "lid": "#d38a2c", "screen": "#101820"},
        "dark": {"tub": "#d9a531", "lid": "#b97522", "screen": "#0b1118"},
        "ink": {"light": "#2a1c05", "dark": "#2a1c05"}, "skip": ("battery", "boards"),
    },
    "earshot": {
        "alt": "Earshot: line drawing of the sound tag with its screen, light and level bars", "view": "earshot_tile",
        "light": {"tub": "#8ccabd", "lid": "#5fa899", "parts": "#22343a"},
        "dark": {"tub": "#7dbfb1", "lid": "#4d9486", "parts": "#132227"},
        "ink": {"light": "#0f2a26", "dark": "#0f2a26"}, "skip": (), "roll": 58,
    },
}


def device_tile(name, views, theme, colours):
    """One closed device on a small drawing sheet."""
    product, width, height = PRODUCTS[name], 276, 176
    view = views[product["view"]]
    groups = [group for group in view["groups"] if group["name"] not in product["skip"]]
    if view["towards"] < 0:
        groups = groups[::-1]
    turn = math.radians(product.get("roll", 0))
    lean = lambda point: (point[0] * math.cos(turn) - point[1] * math.sin(turn), point[0] * math.sin(turn) + point[1] * math.cos(turn))
    points = [lean(point) for group in groups for ring in group["fill"] for point in ring]
    left, right = min(x for x, _ in points), max(x for x, _ in points)
    low, high = min(y for _, y in points), max(y for _, y in points)
    scale = min((width - 56) / (right - left), (height - 40) / (high - low))
    x0 = width / 2 - scale * (left + right) / 2
    y0 = height / 2 + scale * (low + high) / 2
    place = lambda point: (x0 + scale * lean(point)[0], y0 - scale * lean(point)[1])
    out = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="{product["alt"]}">'
    out += sheet(width, height, colours, 8) + '<g stroke-linecap="round" stroke-linejoin="round">'
    for group in groups:
        fill = product[theme].get(group["name"], colours["part"])
        tints = {"led_chip": "#f2b13d", "led": "#f2b13d"} if name == "earshot" and group["name"] == "parts" else None
        out += draw_group(group, place, fill, product["ink"][theme], 0.9, tints)
        if name == "clink" and group["name"] == "screen":
            image_x, image_y = view["image_x"], view["image_y"]
            for side in (-5.2, 5.2):
                ring = []
                for step in range(37):
                    angle = 2 * math.pi * step / 36
                    model = (side + 2.5 * math.cos(angle), 2.0 + 3.7 * math.sin(angle), 1.6)
                    ring.append((sum(a * b for a, b in zip(model, image_x)), sum(a * b for a, b in zip(model, image_y))))
                out += f'<path d="{points_path(ring, place, True)}" fill="#7ff0ff"/>'
    return out + "</g></svg>"


def main():
    views = {view["id"]: view for view in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))}
    fonts, target = Path(sys.argv[2]), Path(sys.argv[3])
    target.mkdir(parents=True, exist_ok=True)
    faces = {
        "display": Face(fonts / "PlexCond-Bold.ttf"), "mono": Face(fonts / "PlexMono-Regular.ttf"),
        "mono_bold": Face(fonts / "PlexMono-Medium.ttf"), "body": Face(fonts / "PlexSans-Var.ttf", 500),
    }
    for theme, colours in THEMES.items():
        for name in PRODUCTS:
            text = device_tile(name, views, theme, colours)
            (target / f"{name}-{theme}.svg").write_text(text, encoding="utf-8", newline="\n")
            print(f"{name}-{theme}.svg", f"{len(text) / 1024:.0f} KB")
        files = {f"header-{theme}.svg": header_wide(views["header"], colours, faces), f"header-phone-{theme}.svg": header_phone(views["header"], colours, faces)}
        for name, text in files.items():
            (target / name).write_text(text, encoding="utf-8", newline="\n")
            print(name, f"{len(text) / 1024:.0f} KB")


if __name__ == "__main__":
    main()
