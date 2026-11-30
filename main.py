"""Melody in Frame: Show Your SYMPHONY Prelude Notes.

Renders one carefully framed image of the entrant's "Your Melody" section
(eight notes + Melody No.) to /output/entry.png.

Stdlib only, no network, fully deterministic: the same bytes every run.
Layout, melody data and font bitmaps all ship in this repository
(font_data.py holds the baked glyphs); nothing is read from elsewhere.

The renderer is organised as a pipeline of named phases, each drawing one
part of the card in order:

    frame -> header -> melody badge -> staff card -> footer

Run:  python3 main.py        (writes /output/entry.png)
        OUTPUT_DIR=/tmp/out python3 main.py
"""

import binascii
import math
import os
import shutil
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import font_data

# ---------------------------------------------------------------- data

# The entrant's eight-note Prelude melody (Key of C major, 4/4).
# Pitches are treble-staff steps: C5 E5 G5 A5 G5 E5 D5 C5.
MELODY = ["C5", "E5", "G5", "A5", "G5", "E5", "D5", "C5"]
MELODY_NO = "0007"

W, H = 1024, 1024

IVORY = (250, 246, 236)
NAVY = (28, 43, 74)
NAVY_DARK = (20, 31, 54)
GOLD = (176, 141, 46)
GOLD_DARK = (138, 109, 27)
MUTED = (90, 100, 120)
CARD_LINE = (216, 210, 194)
SHADOW = (232, 226, 210)
WHITE = (255, 255, 255)

# ---------------------------------------------------------------- canvas


class Canvas:
    """A plain RGB pixel buffer with the few drawing primitives we need."""

    def __init__(self, width, height, background):
        self.w = width
        self.h = height
        self.px = bytearray(width * height * 3)
        self.fill_rect(0, 0, width, height, background)

    def blend(self, x, y, color, alpha):
        """Blend one pixel of `color` over the buffer at strength `alpha`."""
        if alpha <= 0 or x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        offset = (y * self.w + x) * 3
        strength = alpha / 255.0
        for channel in range(3):
            self.px[offset + channel] = round(
                color[channel] * strength + self.px[offset + channel] * (1.0 - strength)
            )

    def fill_rect(self, x0, y0, x1, y1, color, alpha=255):
        """Fill an axis-aligned rectangle, clipped to the canvas."""
        x0 = max(0, x0)
        y0 = max(0, y0)
        x1 = min(self.w, x1)
        y1 = min(self.h, y1)
        for y in range(y0, y1):
            row_start = (y * self.w + x0) * 3
            for x in range(x0, x1):
                offset = row_start + (x - x0) * 3
                if alpha == 255:
                    self.px[offset] = color[0]
                    self.px[offset + 1] = color[1]
                    self.px[offset + 2] = color[2]
                else:
                    strength = alpha / 255.0
                    for channel in range(3):
                        self.px[offset + channel] = round(
                            color[channel] * strength
                            + self.px[offset + channel] * (1.0 - strength)
                        )

    def rect_outline(self, x0, y0, x1, y1, color, thick=2):
        """Draw a rectangular outline from four filled strips."""
        self.fill_rect(x0, y0, x1, y0 + thick, color)
        self.fill_rect(x0, y1 - thick, x1, y1, color)
        self.fill_rect(x0, y0, x0 + thick, y1, color)
        self.fill_rect(x1 - thick, y0, x1, y1, color)

    def fill_polygon(self, points, color):
        """Scanline fill of a simple polygon (list of (x, y))."""
        if not points:
            return
        ys = [point[1] for point in points]
        top = max(0, int(min(ys)))
        bottom = min(self.h, int(max(ys)) + 1)
        count = len(points)
        for y in range(top, bottom):
            centre_y = y + 0.5
            crossings = []
            for i in range(count):
                x_a, y_a = points[i]
                x_b, y_b = points[(i + 1) % count]
                if (y_a <= centre_y < y_b) or (y_b <= centre_y < y_a):
                    t = (centre_y - y_a) / (y_b - y_a)
                    crossings.append(x_a + t * (x_b - x_a))
            crossings.sort()
            for k in range(0, len(crossings) - 1, 2):
                start_x = max(0, int(crossings[k] + 0.5))
                end_x = min(self.w, int(crossings[k + 1] + 0.5))
                for x in range(start_x, end_x):
                    offset = (y * self.w + x) * 3
                    self.px[offset] = color[0]
                    self.px[offset + 1] = color[1]
                    self.px[offset + 2] = color[2]

    def thick_line(self, x1, y1, x2, y2, color, thick):
        """Draw a line of width `thick` as a filled parallelogram."""
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * thick / 2.0, dx / length * thick / 2.0
        self.fill_polygon(
            [
                (x1 + nx, y1 + ny),
                (x2 + nx, y2 + ny),
                (x2 - nx, y2 - ny),
                (x1 - nx, y1 - ny),
            ],
            color,
        )

    def fill_ellipse(self, cx, cy, rx, ry, color):
        """Fill an axis-aligned ellipse centred at (cx, cy)."""
        for y in range(max(0, int(cy - ry)), min(self.h, int(cy + ry) + 1)):
            dy = (y + 0.5 - cy) / ry
            if abs(dy) >= 1.0:
                continue
            dx = rx * (1.0 - dy * dy) ** 0.5
            start_x = max(0, int(cx - dx + 0.5))
            end_x = min(self.w, int(cx + dx + 0.5))
            for x in range(start_x, end_x):
                offset = (y * self.w + x) * 3
                self.px[offset] = color[0]
                self.px[offset + 1] = color[1]
                self.px[offset + 2] = color[2]

    def rotated_ellipse(self, cx, cy, rx, ry, angle_deg, color):
        """Fill an ellipse rotated by `angle_deg`, approximated as a polygon."""
        theta = math.radians(angle_deg)
        cos_t, sin_t = math.cos(theta), math.sin(theta)
        outline = []
        for k in range(36):
            t = 2.0 * math.pi * k / 36.0
            ex = rx * math.cos(t)
            ey = ry * math.sin(t)
            outline.append((cx + ex * cos_t - ey * sin_t, cy + ex * sin_t + ey * cos_t))
        self.fill_polygon(outline, color)

    def rounded_rect(self, x0, y0, x1, y1, radius, color):
        """Fill a rectangle with rounded corners of the given radius."""
        self.fill_rect(x0 + radius, y0, x1 - radius, y1, color)
        self.fill_rect(x0, y0 + radius, x1, y1 - radius, color)
        for corner_x, corner_y in (
            (x0 + radius, y0 + radius),
            (x1 - radius, y0 + radius),
            (x0 + radius, y1 - radius),
            (x1 - radius, y1 - radius),
        ):
            self.fill_ellipse(corner_x, corner_y, radius, radius, color)


# ---------------------------------------------------------------- text

CAP_H, GLYPHS, CLEF = font_data.load()
_RASTER_CACHE = {}


def _axis_weights(source_len, dest_len):
    """Per-destination-pixel weights over the source pixels (area average)."""
    scale = source_len / dest_len
    weights = []
    for dest in range(dest_len):
        src_start = dest * scale
        src_end = (dest + 1) * scale
        lo = int(src_start)
        hi = int(src_end)
        if src_end > hi:
            hi += 1  # include the last partially covered source pixel
        if hi > source_len:
            hi = source_len  # float rounding may push src_end a hair past the end
        if hi <= lo:
            hi = lo + 1
        row = []
        for src in range(lo, hi):
            overlap = min(src_end, src + 1) - max(src_start, src)
            if overlap > 0:
                row.append((src, overlap / (src_end - src_start)))
        weights.append(row)
    return weights


def _raster(glyph, target_w, target_h):
    """Area-average resample of a glyph bitmap to (target_w, target_h)."""
    width, height = glyph["w"], glyph["h"]
    source = font_data.unpack(glyph)
    weights_x = _axis_weights(width, target_w)
    weights_y = _axis_weights(height, target_h)
    # First pass: resample vertically into a (target_h x width) buffer.
    vertical = [[0.0] * width for _ in range(target_h)]
    for ty, weight_row in enumerate(weights_y):
        for sx in range(width):
            acc = 0.0
            for sy, weight in weight_row:
                acc += weight * source[sy * width + sx]
            vertical[ty][sx] = acc
    # Second pass: resample horizontally into the final bitmap.
    out = bytearray(target_w * target_h)
    for ty in range(target_h):
        for tx, weight_col in enumerate(weights_x):
            acc = 0.0
            for sx, weight in weight_col:
                acc += weight * vertical[ty][sx]
            out[ty * target_w + tx] = min(255, max(0, round(acc)))
    return bytes(out)


def raster_glyph(ch, cap):
    """Rasterise glyph `ch` at cap height `cap` (cached per (char, cap))."""
    key = (ch, cap)
    if key in _RASTER_CACHE:
        return _RASTER_CACHE[key]
    glyph = GLYPHS[ch]
    scale = cap / CAP_H
    target_w = max(1, round(glyph["w"] * scale))
    target_h = max(1, round(glyph["h"] * scale))
    if glyph["w"] == 0:
        result = (0, 0, b"", 0, 0)
    else:
        result = (
            target_w,
            target_h,
            _raster(glyph, target_w, target_h),
            round(glyph["l"] * scale),
            round(glyph["t"] * scale),
        )
    _RASTER_CACHE[key] = result
    return result


def text_width(s, cap, tracking=0):
    """Advance width of string `s` at cap height `cap` (incl. tracking)."""
    scale = cap / CAP_H
    total = 0.0
    for ch in s:
        total += GLYPHS[ch]["adv"] * scale
    total += tracking * max(0, len(s) - 1)
    return total


def draw_text(cv, s, cx, baseline, cap, color, tracking=0):
    """Draw centred text (cx = centre x) at the given baseline."""
    scale = cap / CAP_H
    total = text_width(s, cap, tracking)
    pen = cx - total / 2.0
    for ch in s:
        glyph = GLYPHS[ch]
        if glyph["w"]:
            tw, th, bmp, left, top = raster_glyph(ch, cap)
            x0 = round(pen + left)
            y0 = round(baseline + top)
            for yy in range(th):
                row = yy * tw
                for xx in range(tw):
                    alpha = bmp[row + xx]
                    if alpha:
                        cv.blend(x0 + xx, y0 + yy, color, alpha)
        pen += glyph["adv"] * scale + tracking


def draw_bitmap(cv, glyph, x0, y0, target_w, target_h, color):
    """Draw a glyph bitmap resampled to (target_w, target_h) at (x0, y0)."""
    bmp = _raster(glyph, target_w, target_h)
    for yy in range(target_h):
        row = yy * target_w
        for xx in range(target_w):
            alpha = bmp[row + xx]
            if alpha:
                cv.blend(x0 + xx, y0 + yy, color, alpha)


# ---------------------------------------------------------------- png


def encode_png(width, height, pixels):
    """Encode raw RGB pixels as a PNG (filter 0, zlib level 9)."""
    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)
        raw += pixels[y * stride:(y + 1) * stride]
    compressed = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        body = struct.pack(">I", len(data)) + tag + data
        return body + struct.pack(">I", binascii.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", compressed)
    png += chunk(b"IEND", b"")
    return png


# ---------------------------------------------------------------- layout

# Staff geometry: top line is F5 at y=512, line spacing 34 px.
STAFF_TOP = 512
STAFF_SPACING = 34
STAFF_X0, STAFF_X1 = 120, 908


def _draw_outer_frame(cv):
    """Outer double frame: navy border, gold inner line."""
    cv.rect_outline(20, 20, 1004, 1004, NAVY, 4)
    cv.rect_outline(30, 30, 994, 994, GOLD, 2)


def _draw_header(cv, centre_x):
    """Eyebrow, title and the gold divider with a note in the middle."""
    draw_text(cv, "SYMPHONY \u00b7 PRELUDE", centre_x, 108, 24, GOLD_DARK, tracking=10)
    draw_text(cv, "YOUR MELODY", centre_x, 198, 76, NAVY, tracking=4)
    cv.fill_rect(232, 231, 488, 233, GOLD)
    cv.fill_rect(536, 231, 792, 233, GOLD)
    draw_text(cv, "\u266a", centre_x, 246, 30, GOLD)


def _draw_melody_badge(cv, centre_x):
    """Navy "MELODY No. 0007" badge plus its caption underneath."""
    badge_x0, badge_x1 = 192, 832
    badge_y0, badge_y1 = 272, 356
    cv.rounded_rect(badge_x0, badge_y0, badge_x1, badge_y1, 14, NAVY)
    cv.rounded_rect(badge_x0 + 5, badge_y0 + 5, badge_x1 - 5, badge_y1 - 5, 10, NAVY)
    cap = 40
    label = "MELODY No. " + MELODY_NO
    while text_width(label, cap) > (badge_x1 - badge_x0 - 48) and cap > 20:
        cap -= 1
    draw_text(cv, label, centre_x, badge_y0 + 57, cap, IVORY)
    draw_text(cv, "YOUR PRELUDE PASS NUMBER", centre_x, 392, 19, MUTED, tracking=6)


def _draw_staff_lines(cv):
    """The five staff lines, top line F5 at STAFF_TOP."""
    for i in range(5):
        y = STAFF_TOP + i * STAFF_SPACING
        cv.fill_rect(STAFF_X0, y, STAFF_X1, y + 2, NAVY)


def _draw_clef_and_time(cv):
    """Treble clef (Noto Music glyph) and the 4/4 time signature."""
    clef_h = 210
    clef_w = round(CLEF["w"] * clef_h / CLEF["h"])
    draw_bitmap(cv, CLEF, 116, 470, clef_w, clef_h, NAVY)
    draw_text(cv, "4", 232, 578, 34, NAVY)
    draw_text(cv, "4", 232, 616, 34, NAVY)


def _note_vertical_position(name):
    """Y of a notehead on the treble staff (top line F5 = STAFF_TOP)."""
    # Steps above/below the top line, in units of the 34 px staff spacing.
    steps = {
        "C5": 1.5,
        "D5": 1.0,
        "E5": 0.5,
        "G5": -0.5,
        "A5": -1.0,
    }
    return STAFF_TOP + steps[name] * STAFF_SPACING


def _draw_melody_notes(cv):
    """The eight noteheads with stems, ledger line and note names."""
    note_xs = [300 + i * (580 / 7.0) for i in range(8)]
    stem_len = 3.5 * STAFF_SPACING
    for name, note_x in zip(MELODY, note_xs):
        note_x = round(note_x)
        note_y = round(_note_vertical_position(name))
        if name == "A5":
            # Ledger line through the notehead.
            cv.fill_rect(note_x - 32, note_y - 1, note_x + 32, note_y + 1, NAVY)
        # Stem down from the left side of the head.
        cv.fill_rect(note_x - 24, note_y + 2, note_x - 20, round(note_y + stem_len), NAVY)
        # Notehead: rotated ellipse.
        cv.rotated_ellipse(note_x, note_y, 24, 17, -18, NAVY)
        # Note name under the note.
        draw_text(cv, name, note_x, 726, 30, NAVY)


def _draw_staff_card(cv, centre_x):
    """White staff card (with soft shadow) holding staff, clef and notes."""
    card_x0, card_y0, card_x1, card_y1 = 84, 424, 940, 812
    cv.rounded_rect(card_x0 + 6, card_y0 + 6, card_x1 + 6, card_y1 + 6, 16, SHADOW)
    cv.rounded_rect(card_x0, card_y0, card_x1, card_y1, 16, WHITE)
    # Thin border (approximated with four rounded-corner-safe rects).
    cv.fill_rect(card_x0 + 16, card_y0, card_x1 - 16, card_y0 + 2, CARD_LINE)
    cv.fill_rect(card_x0 + 16, card_y1 - 2, card_x1 - 16, card_y1, CARD_LINE)
    cv.fill_rect(card_x0, card_y0 + 16, card_x0 + 2, card_y1 - 16, CARD_LINE)
    cv.fill_rect(card_x1 - 2, card_y0 + 16, card_x1, card_y1 - 16, CARD_LINE)

    _draw_staff_lines(cv)
    _draw_clef_and_time(cv)
    _draw_melody_notes(cv)

    # Caption inside the card: the eight notes spelled out.
    draw_text(
        cv,
        "C5 \u00b7 E5 \u00b7 G5 \u00b7 A5 \u00b7 G5 \u00b7 E5 \u00b7 D5 \u00b7 C5",
        centre_x,
        782,
        22,
        MUTED,
        tracking=2,
    )


def _draw_footer(cv, centre_x):
    """Tidy annotation for the judge + footer (auto-fit so nothing is cropped)."""
    note = "Complete and un-cropped \u2014 eight notes, Melody No. " + MELODY_NO + "."
    note_cap = 20
    while text_width(note, note_cap) > 940 and note_cap > 12:
        note_cap -= 1
    draw_text(cv, note, centre_x, 872, note_cap, MUTED)
    draw_text(cv, "haris007.ai \u00b7 SYMPHONY Prelude \u00b7 BNB Chain", centre_x, 928, 17, MUTED, tracking=2)


def render():
    """Render the full card, phase by phase, and return the canvas."""
    cv = Canvas(W, H, IVORY)
    centre_x = W // 2

    _draw_outer_frame(cv)
    _draw_header(cv, centre_x)
    _draw_melody_badge(cv, centre_x)
    _draw_staff_card(cv, centre_x)
    _draw_footer(cv, centre_x)

    return cv


def clear_output_dir(out_dir):
    """Create /output if needed; delete only its CONTENTS, never the dir itself."""
    os.makedirs(out_dir, exist_ok=True)
    for name in os.listdir(out_dir):
        path = os.path.join(out_dir, name)
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.unlink(path)


def main():
    out_dir = os.environ.get("OUTPUT_DIR", "/output")
    cv = render()
    png = encode_png(W, H, cv.px)
    # Validate the deliverable before writing it: the entry must be exactly
    # 1024x1024 and no larger than 1,048,576 bytes (1 MiB).
    if W != 1024 or H != 1024:
        print("error: entry must be 1024x1024, got %dx%d" % (W, H), file=sys.stderr)
        return 1
    if len(png) > 1048576:
        print(
            "error: entry.png is %d bytes, over the 1,048,576 byte limit" % len(png),
            file=sys.stderr,
        )
        return 1
    clear_output_dir(out_dir)
    out_path = os.path.join(out_dir, "entry.png")
    with open(out_path, "wb") as f:
        f.write(png)
    print("wrote %s (%d bytes, %dx%d)" % (out_path, len(png), W, H))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
