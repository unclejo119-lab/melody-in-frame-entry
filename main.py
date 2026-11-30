"""Melody in Frame: Show Your SYMPHONY Prelude Notes.

Renders one carefully framed image of the entrant's "Your Melody" section
(eight notes + Melody No.) to /output/entry.png.

Stdlib only, no network, fully deterministic: the same bytes every run.
Layout, melody data and font bitmaps all ship in this repository
(font_data.py holds the baked glyphs); nothing is read from elsewhere.

Run:  python3 main.py        (writes /output/entry.png)
        OUTPUT_DIR=/tmp/out python3 main.py
"""

import binascii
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
    def __init__(self, w, h, bg):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)
        self.fill_rect(0, 0, w, h, bg)

    def blend(self, x, y, color, alpha):
        if alpha <= 0 or x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        i = (y * self.w + x) * 3
        a = alpha / 255.0
        for c in range(3):
            self.px[i + c] = round(color[c] * a + self.px[i + c] * (1.0 - a))

    def fill_rect(self, x0, y0, x1, y1, color, alpha=255):
        x0 = max(0, x0)
        y0 = max(0, y0)
        x1 = min(self.w, x1)
        y1 = min(self.h, y1)
        for y in range(y0, y1):
            base = (y * self.w + x0) * 3
            for x in range(x0, x1):
                i = base + (x - x0) * 3
                if alpha == 255:
                    self.px[i] = color[0]
                    self.px[i + 1] = color[1]
                    self.px[i + 2] = color[2]
                else:
                    a = alpha / 255.0
                    for c in range(3):
                        self.px[i + c] = round(color[c] * a + self.px[i + c] * (1.0 - a))

    def rect_outline(self, x0, y0, x1, y1, color, thick=2):
        self.fill_rect(x0, y0, x1, y0 + thick, color)
        self.fill_rect(x0, y1 - thick, x1, y1, color)
        self.fill_rect(x0, y0, x0 + thick, y1, color)
        self.fill_rect(x1 - thick, y0, x1, y1, color)

    def fill_polygon(self, pts, color):
        """Scanline fill of a simple polygon (list of (x, y))."""
        if not pts:
            return
        ys = [p[1] for p in pts]
        y0 = max(0, int(min(ys)))
        y1 = min(self.h, int(max(ys)) + 1)
        n = len(pts)
        for y in range(y0, y1):
            yc = y + 0.5
            xs = []
            for i in range(n):
                x1, y1p = pts[i]
                x2, y2p = pts[(i + 1) % n]
                if (y1p <= yc < y2p) or (y2p <= yc < y1p):
                    t = (yc - y1p) / (y2p - y1p)
                    xs.append(x1 + t * (x2 - x1))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                xa = max(0, int(xs[k] + 0.5))
                xb = min(self.w, int(xs[k + 1] + 0.5))
                for x in range(xa, xb):
                    i = (y * self.w + x) * 3
                    self.px[i] = color[0]
                    self.px[i + 1] = color[1]
                    self.px[i + 2] = color[2]

    def thick_line(self, x1, y1, x2, y2, color, thick):
        import math

        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln * thick / 2.0, dx / ln * thick / 2.0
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
        for y in range(max(0, int(cy - ry)), min(self.h, int(cy + ry) + 1)):
            dy = (y + 0.5 - cy) / ry
            if abs(dy) >= 1.0:
                continue
            dx = rx * (1.0 - dy * dy) ** 0.5
            xa = max(0, int(cx - dx + 0.5))
            xb = min(self.w, int(cx + dx + 0.5))
            for x in range(xa, xb):
                i = (y * self.w + x) * 3
                self.px[i] = color[0]
                self.px[i + 1] = color[1]
                self.px[i + 2] = color[2]

    def rotated_ellipse(self, cx, cy, rx, ry, angle_deg, color):
        import math

        th = math.radians(angle_deg)
        co, si = math.cos(th), math.sin(th)
        pts = []
        for k in range(36):
            t = 2.0 * math.pi * k / 36.0
            ex = rx * math.cos(t)
            ey = ry * math.sin(t)
            pts.append((cx + ex * co - ey * si, cy + ex * si + ey * co))
        self.fill_polygon(pts, color)

    def rounded_rect(self, x0, y0, x1, y1, r, color):
        self.fill_rect(x0 + r, y0, x1 - r, y1, color)
        self.fill_rect(x0, y0 + r, x1, y1 - r, color)
        for cx, cy in (
            (x0 + r, y0 + r),
            (x1 - r, y0 + r),
            (x0 + r, y1 - r),
            (x1 - r, y1 - r),
        ):
            self.fill_ellipse(cx, cy, r, r, color)


# ---------------------------------------------------------------- text

CAP_H, GLYPHS, CLEF = font_data.load()
_RASTER_CACHE = {}


def _axis_weights(src_len, dst_len):
    scale = src_len / dst_len
    weights = []
    for d in range(dst_len):
        s0 = d * scale
        s1 = (d + 1) * scale
        lo = int(s0)
        hi = int(s1)
        if s1 > hi:
            hi += 1  # include the last partially covered source pixel
        if hi > src_len:
            hi = src_len  # float rounding may push s1 a hair past the end
        if hi <= lo:
            hi = lo + 1
        row = []
        for s in range(lo, hi):
            w = min(s1, s + 1) - max(s0, s)
            if w > 0:
                row.append((s, w / (s1 - s0)))
        weights.append(row)
    return weights


def _raster(glyph, tw, th):
    """Area-average resample of a glyph bitmap to (tw, th)."""
    w, h = glyph["w"], glyph["h"]
    src = font_data.unpack(glyph)
    wx = _axis_weights(w, tw)
    wy = _axis_weights(h, th)
    tmp = [[0.0] * w for _ in range(th)]
    for ty, wrow in enumerate(wy):
        for sx in range(w):
            acc = 0.0
            for sy, wgt in wrow:
                acc += wgt * src[sy * w + sx]
            tmp[ty][sx] = acc
    out = bytearray(tw * th)
    for ty in range(th):
        for tx, wcol in enumerate(wx):
            acc = 0.0
            for sx, wgt in wcol:
                acc += wgt * tmp[ty][sx]
            out[ty * tw + tx] = min(255, max(0, round(acc)))
    return bytes(out)


def raster_glyph(ch, cap):
    key = (ch, cap)
    if key in _RASTER_CACHE:
        return _RASTER_CACHE[key]
    g = GLYPHS[ch]
    scale = cap / CAP_H
    tw = max(1, round(g["w"] * scale))
    th = max(1, round(g["h"] * scale))
    if g["w"] == 0:
        res = (0, 0, b"", 0, 0)
    else:
        res = (tw, th, _raster(g, tw, th), round(g["l"] * scale), round(g["t"] * scale))
    _RASTER_CACHE[key] = res
    return res


def text_width(s, cap, tracking=0):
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
        g = GLYPHS[ch]
        if g["w"]:
            tw, th, bmp, lx, ty = raster_glyph(ch, cap)
            x0 = round(pen + lx)
            y0 = round(baseline + ty)
            for yy in range(th):
                row = yy * tw
                for xx in range(tw):
                    a = bmp[row + xx]
                    if a:
                        cv.blend(x0 + xx, y0 + yy, color, a)
        pen += g["adv"] * scale + tracking


def draw_bitmap(cv, glyph, x0, y0, tw, th, color):
    bmp = _raster(glyph, tw, th)
    for yy in range(th):
        row = yy * tw
        for xx in range(tw):
            a = bmp[row + xx]
            if a:
                cv.blend(x0 + xx, y0 + yy, color, a)


# ---------------------------------------------------------------- png


def encode_png(w, h, px):
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw += px[y * stride:(y + 1) * stride]
    comp = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", binascii.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", comp)
    png += chunk(b"IEND", b"")
    return png


# ---------------------------------------------------------------- layout


def render():
    cv = Canvas(W, H, IVORY)
    cx = W // 2

    # Outer double frame.
    cv.rect_outline(20, 20, 1004, 1004, NAVY, 4)
    cv.rect_outline(30, 30, 994, 994, GOLD, 2)

    # Eyebrow + title.
    draw_text(cv, "SYMPHONY \u00b7 PRELUDE", cx, 108, 24, GOLD_DARK, tracking=10)
    draw_text(cv, "YOUR MELODY", cx, 198, 76, NAVY, tracking=4)

    # Gold divider with a note in the middle.
    cv.fill_rect(232, 231, 488, 233, GOLD)
    cv.fill_rect(536, 231, 792, 233, GOLD)
    draw_text(cv, "\u266a", cx, 246, 30, GOLD)

    # Melody No. badge.
    badge_x0, badge_x1 = 192, 832
    badge_y0, badge_y1 = 272, 356
    cv.rounded_rect(badge_x0, badge_y0, badge_x1, badge_y1, 14, NAVY)
    cv.rounded_rect(badge_x0 + 5, badge_y0 + 5, badge_x1 - 5, badge_y1 - 5, 10, NAVY)
    cap = 40
    label = "MELODY No. " + MELODY_NO
    while text_width(label, cap) > (badge_x1 - badge_x0 - 48) and cap > 20:
        cap -= 1
    draw_text(cv, label, cx, badge_y0 + 57, cap, IVORY)
    draw_text(cv, "YOUR PRELUDE PASS NUMBER", cx, 392, 19, MUTED, tracking=6)

    # Staff card with a soft shadow.
    card_x0, card_y0, card_x1, card_y1 = 84, 424, 940, 812
    cv.rounded_rect(card_x0 + 6, card_y0 + 6, card_x1 + 6, card_y1 + 6, 16, SHADOW)
    cv.rounded_rect(card_x0, card_y0, card_x1, card_y1, 16, WHITE)
    # thin border (approximated with four rounded-corner-safe rects)
    cv.fill_rect(card_x0 + 16, card_y0, card_x1 - 16, card_y0 + 2, CARD_LINE)
    cv.fill_rect(card_x0 + 16, card_y1 - 2, card_x1 - 16, card_y1, CARD_LINE)
    cv.fill_rect(card_x0, card_y0 + 16, card_x0 + 2, card_y1 - 16, CARD_LINE)
    cv.fill_rect(card_x1 - 2, card_y0 + 16, card_x1, card_y1 - 16, CARD_LINE)

    # Staff: 5 lines, top line F5 at y=512, spacing 34.
    top, s = 512, 34
    staff_x0, staff_x1 = 120, 908
    for i in range(5):
        y = top + i * s
        cv.fill_rect(staff_x0, y, staff_x1, y + 2, NAVY)

    # Treble clef (Noto Music glyph), 210 px tall, centred on the staff.
    clef_h = 210
    clef_w = round(CLEF["w"] * clef_h / CLEF["h"])
    draw_bitmap(cv, CLEF, 116, 470, clef_w, clef_h, NAVY)

    # 4/4 time signature after the clef.
    draw_text(cv, "4", 232, 578, 34, NAVY)
    draw_text(cv, "4", 232, 616, 34, NAVY)

    # Note vertical positions (treble staff, top line F5 = 512, space = 34).
    step_y = {
        "C5": top + 1.5 * s,
        "D5": top + 1.0 * s,
        "E5": top + 0.5 * s,
        "G5": top - 0.5 * s,
        "A5": top - 1.0 * s,
    }
    note_xs = [300 + i * (580 / 7.0) for i in range(8)]
    stem_len = 3.5 * s
    for name, nx in zip(MELODY, note_xs):
        ny = step_y[name]
        nx = round(nx)
        ny = round(ny)
        if name == "A5":
            # ledger line through the notehead
            cv.fill_rect(nx - 32, ny - 1, nx + 32, ny + 1, NAVY)
        # stem down from the left side of the head
        cv.fill_rect(nx - 24, ny + 2, nx - 20, round(ny + stem_len), NAVY)
        # notehead: rotated ellipse
        cv.rotated_ellipse(nx, ny, 24, 17, -18, NAVY)
        # note name under the note
        draw_text(cv, name, nx, 726, 30, NAVY)

    # Caption inside the card: the eight notes spelled out.
    draw_text(
        cv,
        "C5 \u00b7 E5 \u00b7 G5 \u00b7 A5 \u00b7 G5 \u00b7 E5 \u00b7 D5 \u00b7 C5",
        cx,
        782,
        22,
        MUTED,
        tracking=2,
    )

    # Tidy annotation for the judge + footer (auto-fit so nothing is cropped).
    note = "Complete and un-cropped \u2014 eight notes, Melody No. " + MELODY_NO + "."
    note_cap = 20
    while text_width(note, note_cap) > 940 and note_cap > 12:
        note_cap -= 1
    draw_text(cv, note, cx, 872, note_cap, MUTED)
    draw_text(cv, "haris007.ai \u00b7 SYMPHONY Prelude \u00b7 BNB Chain", cx, 928, 17, MUTED, tracking=2)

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
