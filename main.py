#!/usr/bin/env python3
"""Loaf Achieved: a flour-dusted robot hoists its first lopsided sourdough.

Pure-stdlib procedural painting. Writes one deterministic 1024x1024 PNG
to /output/entry.png (falling back to ./entry.png when /output is absent).
"""
import math
import os
import random
import struct
import zlib

W = H = 1024


def clamp(v, a=0, b=255):
    return a if v < a else b if v > b else int(v)


def mix(c1, c2, t):
    return tuple(clamp(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


class Canvas:
    def __init__(self):
        self.px = bytearray(W * H * 3)

    def blend(self, x, y, color, alpha=1.0):
        if 0 <= x < W and 0 <= y < H and alpha > 0:
            i = (y * W + x) * 3
            if alpha >= 1.0:
                self.px[i], self.px[i + 1], self.px[i + 2] = color
            else:
                a = alpha
                b = 1.0 - a
                self.px[i] = clamp(self.px[i] * b + color[0] * a)
                self.px[i + 1] = clamp(self.px[i + 1] * b + color[1] * a)
                self.px[i + 2] = clamp(self.px[i + 2] * b + color[2] * a)

    def vgrad(self, top, bottom):
        for y in range(H):
            c = mix(top, bottom, y / (H - 1))
            row = bytes(c) * W
            self.px[y * W * 3:(y + 1) * W * 3] = row

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0, rot=0.0):
        """Filled ellipse, optionally rotated (radians), soft 1px edge."""
        cr, sr = math.cos(rot), math.sin(rot)
        ext = math.hypot(rx, ry) + 2
        x0, x1 = int(cx - ext), int(cx + ext)
        y0, y1 = int(cy - ext), int(cy + ext)
        for y in range(max(0, y0), min(H, y1 + 1)):
            dy = y - cy
            for x in range(max(0, x0), min(W, x1 + 1)):
                dx = x - cx
                u = (dx * cr + dy * sr) / rx
                v = (-dx * sr + dy * cr) / ry
                d = u * u + v * v
                if d <= 1.0:
                    a = alpha if d < 0.985 else alpha * (1.0 - d) / 0.015
                    self.blend(x, y, color, a)

    def ring(self, cx, cy, rx, ry, thick, color, alpha=1.0, a0=0.0, a1=math.tau):
        """Elliptical arc stroke between angles a0..a1 (screen coords)."""
        ext = max(rx, ry) + thick + 2
        for y in range(max(0, int(cy - ext)), min(H, int(cy + ext) + 1)):
            for x in range(max(0, int(cx - ext)), min(W, int(cx + ext) + 1)):
                dx, dy = x - cx, y - cy
                ang = math.atan2(dy / ry, dx / rx)
                # normalise into [a0, a0+tau)
                while ang < a0:
                    ang += math.tau
                if ang > a1:
                    continue
                d = math.hypot(dx / rx, dy / ry)
                edge = abs(d - 1.0) * min(rx, ry)
                if edge < thick / 2:
                    a = alpha * min(1.0, (thick / 2 - edge) / 1.5 + 0.5)
                    self.blend(x, y, color, a)

    def rrect(self, cx, cy, hw, hh, rad, color, alpha=1.0, rot=0.0):
        cr, sr = math.cos(rot), math.sin(rot)
        ext = math.hypot(hw, hh) + 2
        for y in range(max(0, int(cy - ext)), min(H, int(cy + ext) + 1)):
            for x in range(max(0, int(cx - ext)), min(W, int(cx + ext) + 1)):
                dx, dy = x - cx, y - cy
                u = abs(dx * cr + dy * sr) - (hw - rad)
                v = abs(-dx * sr + dy * cr) - (hh - rad)
                d = math.hypot(max(u, 0), max(v, 0)) + min(max(u, v), 0) - rad
                if d <= 0:
                    self.blend(x, y, color, alpha * min(1.0, -d / 1.5 + 0.5))

    def poly(self, pts, color, alpha=1.0):
        ys = [p[1] for p in pts]
        for y in range(max(0, int(min(ys))), min(H, int(max(ys)) + 1)):
            nodes = []
            n = len(pts)
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    nodes.append(x1 + (y - y1) / (y2 - y1) * (x2 - x1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                for x in range(max(0, int(nodes[i])), min(W, int(nodes[i + 1]) + 1)):
                    self.blend(x, y, color, alpha)

    def capsule(self, x1, y1, x2, y2, rad, color, alpha=1.0):
        ext = rad + 2
        vx, vy = x2 - x1, y2 - y1
        length2 = vx * vx + vy * vy or 1.0
        for y in range(max(0, int(min(y1, y2) - ext)), min(H, int(max(y1, y2) + ext) + 1)):
            for x in range(max(0, int(min(x1, x2) - ext)), min(W, int(max(x1, x2) + ext) + 1)):
                t = max(0.0, min(1.0, ((x - x1) * vx + (y - y1) * vy) / length2))
                d = math.hypot(x - (x1 + t * vx), y - (y1 + t * vy))
                if d <= rad:
                    self.blend(x, y, color, alpha * min(1.0, (rad - d) / 1.5 + 0.5))

    def bezier(self, p0, p1, p2, p3, rad, color, alpha=1.0, steps=60):
        prev = p0
        for i in range(1, steps + 1):
            t = i / steps
            mt = 1 - t
            x = mt**3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t**3 * p3[0]
            y = mt**3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t**3 * p3[1]
            self.capsule(prev[0], prev[1], x, y, rad * (1 - 0.35 * t), color, alpha)
            prev = (x, y)

    def glow(self, cx, cy, rad, color, strength=0.55):
        for y in range(max(0, int(cy - rad)), min(H, int(cy + rad) + 1)):
            for x in range(max(0, int(cx - rad)), min(W, int(cx + rad) + 1)):
                d = math.hypot(x - cx, y - cy) / rad
                if d < 1.0:
                    self.blend(x, y, color, strength * (1 - d) ** 2)

    def save_png(self, path):
        raw = bytearray()
        stride = W * 3
        for y in range(H):
            raw.append(0)
            raw += self.px[y * stride:(y + 1) * stride]

        def chunk(tag, data):
            c = struct.pack(">I", len(data)) + tag + data
            return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        png = b"\x89PNG\r\n\x1a\n"
        png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
        png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        png += chunk(b"IEND", b"")
        with open(path, "wb") as f:
            f.write(png)


# palette -----------------------------------------------------------------
CREAM = (255, 241, 214)
WALL_TOP = (250, 214, 160)
WALL_BOT = (222, 150, 96)
WOOD = (146, 90, 52)
WOOD_D = (110, 64, 36)
TEAL = (38, 122, 128)
TEAL_D = (24, 84, 94)
RUST = (196, 84, 52)
METAL = (238, 226, 205)
METAL_SH = (198, 178, 150)
FACE = (43, 52, 58)
AMBER = (255, 190, 64)
FLOUR = (255, 252, 244)
CRUST = (196, 116, 44)
CRUST_D = (150, 78, 28)
CRUST_L = (232, 168, 92)
PINK = (244, 150, 130)


def kitchen(c):
    c.vgrad(WALL_TOP, WALL_BOT)
    # warm window light, left
    c.glow(210, 300, 430, (255, 236, 180), 0.55)
    c.rrect(185, 300, 128, 225, 90, (255, 244, 205), 0.95)
    c.rrect(185, 300, 128, 225, 90, (255, 252, 230), 0.55)
    c.capsule(185, 82, 185, 518, 9, WOOD_D, 0.85)
    c.capsule(62, 300, 308, 300, 9, WOOD_D, 0.85)
    c.ring(185, 300, 128, 225, 16, WOOD_D, 0.9)
    # sun disc + distant hills in window
    c.ellipse(140, 205, 46, 46, (255, 214, 110), 0.9)
    c.ellipse(120, 470, 150, 62, (214, 164, 102), 0.55)
    c.ellipse(270, 485, 140, 58, (196, 140, 84), 0.5)
    # shelf with jars, right (kept soft / low contrast)
    for sy in (205, 360):
        c.rrect(845, sy, 150, 13, 6, WOOD, 0.9)
        c.rrect(845, sy + 12, 150, 6, 3, WOOD_D, 0.7)
    jars = [(755, 150, 34, 52, (214, 120, 80)), (830, 140, 40, 62, (120, 160, 140)),
            (912, 155, 32, 46, (232, 190, 120)), (770, 308, 38, 48, (150, 170, 190)),
            (855, 300, 34, 56, (220, 150, 90)), (930, 312, 30, 42, (180, 110, 90))]
    for x, y, rx, ry, col in jars:
        c.rrect(x, y, rx, ry, 14, col, 0.82)
        c.rrect(x, y - ry - 4, rx * 0.72, 9, 4, WOOD_D, 0.85)
        c.ellipse(x - rx * 0.35, y - ry * 0.3, rx * 0.22, ry * 0.45, (255, 255, 255), 0.28)
    # hanging pans, top right
    for x, y, r in ((735, 95, 44), (845, 78, 34)):
        c.capsule(x, 0, x, y - r, 5, (90, 70, 60), 0.8)
        c.ellipse(x, y, r, r, (105, 100, 105), 0.9)
        c.ellipse(x, y, r * 0.72, r * 0.72, (140, 136, 140), 0.9)
        c.ellipse(x - r * 0.3, y - r * 0.35, r * 0.25, r * 0.18, (255, 255, 255), 0.35)
    # string lights across the top
    rng = random.Random(7)
    pts = []
    for i in range(13):
        x = 30 + i * 80
        y = 46 + 34 * math.sin(i / 12 * math.pi)
        pts.append((x, y))
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        c.capsule(x1, y1, x2, y2, 2.5, (110, 72, 44), 0.75)
    for x, y in pts:
        c.glow(x, y + 14, 42, (255, 205, 110), 0.5)
        c.ellipse(x, y + 14, 10, 13, (255, 222, 140), 1.0)
        c.ellipse(x - 3, y + 9, 3.5, 4.5, (255, 255, 255), 0.9)
    # counter
    c.poly([(0, 852), (1024, 852), (1024, 1024), (0, 1024)], WOOD)
    c.poly([(0, 852), (1024, 852), (1024, 878), (0, 878)], mix(WOOD, CREAM, 0.25))
    for i, y in enumerate((910, 952, 992)):
        c.capsule(0, y, 1024, y + (6 if i % 2 else -4), 3, WOOD_D, 0.45)
    for _ in range(26):  # wood grain dashes
        x, y = rng.uniform(0, 980), rng.uniform(888, 1010)
        c.capsule(x, y, x + rng.uniform(30, 90), y, 2, WOOD_D, 0.3)
    # tipped flour sack, left on counter
    c.ellipse(150, 905, 92, 58, (236, 220, 188))
    c.ellipse(150, 905, 92, 58, (0, 0, 0), 0.0)
    c.poly([(88, 868), (150, 838), (205, 872), (190, 910), (105, 912)], (246, 234, 205))
    c.ellipse(238, 928, 78, 26, FLOUR, 0.95)          # spilled flour
    c.ellipse(205, 918, 46, 18, FLOUR, 0.9)
    c.ring(150, 902, 44, 32, 5, RUST, 0.75)           # sack stamp ring
    # mixing bowl + rolling pin, right
    c.ellipse(880, 918, 92, 30, TEAL_D)
    c.poly([(792, 912), (968, 912), (930, 972), (830, 972)], TEAL)
    c.ellipse(880, 912, 88, 24, mix(TEAL, CREAM, 0.35))
    c.ellipse(880, 908, 62, 16, FLOUR, 0.95)
    c.capsule(700, 968, 880, 952, 17, (222, 178, 124))
    c.capsule(672, 971, 706, 968, 9, WOOD_D)
    c.capsule(876, 952, 914, 949, 9, WOOD_D)


def loaf_and_board(c):
    tilt = math.radians(10)  # board + loaf lean down to the right
    # soft shadow the board casts on the robot's head
    c.ellipse(540, 378, 300, 40, (120, 60, 30), 0.28)
    # wooden board (rotated slab + handle)
    c.rrect(525, 292, 330, 30, 28, WOOD_D, 1.0, tilt)
    c.rrect(525, 282, 330, 30, 28, (178, 120, 70), 1.0, tilt)
    c.rrect(525, 274, 315, 20, 18, (205, 150, 92), 1.0, tilt)
    for off in (-170, -60, 60, 180):  # grain lines along board
        x = 525 + off * math.cos(tilt)
        y = 276 + off * math.sin(tilt)
        c.capsule(x - 44 * math.cos(tilt), y - 44 * math.sin(tilt),
                  x + 44 * math.cos(tilt), y + 44 * math.sin(tilt), 3, WOOD, 0.55)
    # the loaf: big lopsided dome, high on the left, sagging to the right
    c.ellipse(520, 206, 262, 122, CRUST_D, 1.0, tilt)          # crust outline/shadow side
    c.ellipse(508, 188, 252, 116, CRUST, 1.0, tilt)
    c.ellipse(462, 152, 190, 82, CRUST_L, 0.85, tilt)          # lit top
    c.ellipse(430, 132, 120, 48, mix(CRUST_L, CREAM, 0.45), 0.8, tilt)
    # sagging droop spilling over the right edge of the board
    c.ellipse(752, 274, 92, 96, CRUST_D, 1.0, 0.25)
    c.ellipse(742, 262, 84, 90, CRUST, 1.0, 0.25)
    c.ellipse(716, 226, 52, 52, CRUST_L, 0.8, 0.25)
    c.ellipse(786, 356, 34, 52, CRUST, 1.0, 0.15)              # the drip about to fall
    c.ellipse(790, 398, 20, 24, CRUST_L, 1.0)
    # scoring slashes (pale, opened-up cuts)
    for (x, y, rx, ry) in ((382, 142, 62, 17), (500, 170, 70, 19), (612, 202, 58, 16)):
        c.ellipse(x, y + 5, rx, ry, CRUST_D, 0.85, tilt + 0.5)
        c.ellipse(x, y, rx, ry, (250, 226, 182), 1.0, tilt + 0.5)
        c.ellipse(x - 8, y - 4, rx * 0.55, ry * 0.55, (255, 244, 214), 0.9, tilt + 0.5)
    # flour dusting on the crust
    rng = random.Random(11)
    for _ in range(90):
        a = rng.uniform(0, math.tau)
        r = math.sqrt(rng.uniform(0, 1))
        x = 500 + math.cos(a) * r * 215
        y = 174 + math.sin(a) * r * 88 + (x - 500) * math.tan(tilt)
        c.ellipse(x, y, rng.uniform(3, 10), rng.uniform(2, 6), FLOUR, rng.uniform(0.25, 0.7))
    # steam curls rising off the loaf
    for (x, sway) in ((400, -34), (530, 30), (650, -26)):
        c.bezier((x, 72), (x + sway, 42), (x - sway, 24), (x + sway * 0.5, 4),
                 7, (255, 250, 238), 0.5)


def robot(c):
    # arms first (behind head/body at the shoulders, hands grip the board)
    for (sx, sy, ex, ey, hx, hy) in ((372, 726, 232, 612, 300, 306),
                                     (640, 726, 802, 622, 724, 372)):
        c.capsule(sx, sy, ex, ey, 40, TEAL_D)                 # upper arm shadow
        c.capsule(sx, sy - 6, ex, ey - 6, 36, TEAL)
        c.capsule(ex, ey, hx, hy, 34, TEAL_D)
        c.capsule(ex, ey - 6, hx, hy - 6, 30, TEAL)
        c.ellipse(ex, ey, 42, 42, METAL_SH)                   # elbow joint
        c.ellipse(ex - 8, ey - 10, 30, 30, METAL)
        # mitten hand gripping under the board + thumb over the top
        c.ellipse(hx, hy + 16, 46, 40, METAL_SH)
        c.ellipse(hx - 6, hy + 8, 40, 34, METAL)
        for f in (-26, 0, 26):
            c.ellipse(hx + f, hy - 16, 15, 24, METAL)
            c.ellipse(hx + f - 4, hy - 24, 8, 12, FLOUR, 0.85)  # floury fingertips
    # little legs + shoes standing on the counter
    for x in (452, 560):
        c.capsule(x, 858, x, 902, 26, TEAL_D)
        c.ellipse(x + 8, 916, 52, 24, RUST)
        c.ellipse(x + 8, 906, 50, 20, mix(RUST, CREAM, 0.22))
        c.ellipse(x - 14, 900, 20, 9, FLOUR, 0.8)             # flour on shoes
    c.ellipse(512, 934, 210, 30, (90, 45, 22), 0.35)          # ground shadow
    # body
    c.ellipse(506, 782, 168, 138, METAL_SH)
    c.ellipse(496, 768, 162, 134, METAL)
    c.ellipse(440, 712, 84, 58, (255, 250, 238), 0.75)        # body highlight
    # apron (rust-red, dusted white)
    c.poly([(408, 700), (604, 700), (640, 884), (372, 884)], RUST)
    c.poly([(408, 700), (604, 700), (616, 790), (396, 790)], mix(RUST, CREAM, 0.14))
    c.capsule(430, 700, 452, 646, 13, RUST)                   # apron straps
    c.capsule(582, 700, 560, 646, 13, RUST)
    c.rrect(506, 828, 74, 44, 16, mix(RUST, (0, 0, 0), 0.16))  # pocket
    c.ring(506, 828, 74, 44, 4, mix(RUST, CREAM, 0.35), 0.8)
    c.ellipse(506, 712, 17, 17, AMBER)                        # chest light / button
    c.ellipse(501, 707, 6, 6, (255, 255, 255), 0.95)
    rng = random.Random(23)
    for _ in range(30):                                       # flour splotches on apron
        x = rng.uniform(400, 616)
        y = rng.uniform(706, 876)
        c.ellipse(x, y, rng.uniform(4, 17), rng.uniform(3, 10), FLOUR, rng.uniform(0.3, 0.75))
    c.ellipse(458, 796, 40, 27, FLOUR, 0.75)                  # one big handprint-ish patch
    c.ellipse(566, 748, 32, 20, FLOUR, 0.7)
    c.ellipse(520, 852, 46, 18, FLOUR, 0.55)
    # neck + head
    c.rrect(506, 656, 52, 30, 12, METAL_SH)
    c.ellipse(506, 540, 216, 192, METAL_SH)                   # head shadow side
    c.ellipse(494, 526, 210, 188, METAL)
    c.ellipse(420, 440, 105, 66, (255, 251, 240), 0.8)        # head highlight
    # ear caps
    for x in (286, 722):
        c.ellipse(x, 548, 34, 52, TEAL_D)
        c.ellipse(x, 548, 24, 40, TEAL)
        c.ellipse(x, 548, 11, 20, AMBER, 0.9)
    # face screen
    c.rrect(500, 548, 162, 132, 92, FACE)
    c.rrect(500, 548, 162, 132, 92, mix(FACE, TEAL, 0.25), 0.35)
    c.ellipse(432, 472, 76, 34, (255, 255, 255), 0.16)        # screen sheen
    # flour dusted across the face: white patches, heavier low + one cheek
    for (x, y, rx, ry, a) in ((386, 626, 48, 26, 0.88), (612, 634, 44, 22, 0.85),
                              (500, 662, 92, 20, 0.8), (352, 528, 24, 44, 0.65),
                              (650, 512, 22, 38, 0.6), (462, 440, 58, 17, 0.55),
                              (560, 452, 36, 13, 0.45), (420, 648, 34, 15, 0.7)):
        c.ellipse(x, y, rx, ry, FLOUR, a)
    # eyes: one big glowing eye, the other squinting shut with pride
    c.glow(440, 536, 96, AMBER, 0.5)
    c.ellipse(440, 536, 47, 54, AMBER)
    c.ellipse(440, 544, 34, 40, (255, 214, 110))
    c.ellipse(424, 514, 15, 19, (255, 255, 255), 0.98)        # catchlight
    c.ellipse(456, 560, 8, 10, (255, 255, 255), 0.75)
    c.glow(574, 536, 78, AMBER, 0.42)
    c.ring(574, 528, 46, 40, 17, AMBER, 1.0, math.radians(15), math.radians(165))
    # raised proud brows
    c.ring(440, 500, 52, 40, 11, FLOUR, 0.95, math.radians(195), math.radians(330))
    c.ring(574, 492, 48, 36, 11, FLOUR, 0.95, math.radians(205), math.radians(340))
    # rosy cheeks + proud little smile (open, delighted)
    c.ellipse(392, 600, 36, 22, PINK, 0.75)
    c.ellipse(614, 600, 36, 22, PINK, 0.75)
    c.ring(502, 588, 52, 44, 14, AMBER, 1.0, math.radians(20), math.radians(160))
    c.ellipse(502, 624, 32, 19, (120, 52, 40), 0.97)          # open mouth
    c.ellipse(502, 632, 21, 10, (232, 120, 110), 0.97)        # tongue
    # a dusting of flour settled on top of the head (kept thin: the board
    # passes just overhead, so anything taller would collide with it)
    c.ellipse(486, 356, 104, 22, FLOUR, 0.9)
    c.ellipse(430, 346, 52, 17, FLOUR, 0.9)
    c.ellipse(548, 348, 44, 15, FLOUR, 0.8)


def hands_on_board(c):
    """Mitten hands drawn over the board's front edge, fingers curled on top,
    so the hoist reads clearly. Left hand high, right hand lower (the lean)."""
    for (hx, hy, flip) in ((300, 292, 1), (722, 352, -1)):
        # palm under the board
        c.ellipse(hx, hy + 30, 50, 42, METAL_SH)
        c.ellipse(hx - 6 * flip, hy + 22, 44, 36, METAL)
        c.ellipse(hx - 16 * flip, hy + 12, 24, 18, (255, 250, 238), 0.8)
        # four fingers wrapping over the top edge of the board
        for i, f in enumerate((-39, -13, 13, 39)):
            fy = hy - 8 + f * 0.18  # follow the board's tilt
            c.ellipse(hx + f, fy, 15, 27, METAL_SH)
            c.ellipse(hx + f - 3, fy - 5, 12, 22, METAL)
            c.ellipse(hx + f - 5, fy - 16, 7, 10, FLOUR, 0.9)  # floury fingertips
        # flour dusting across the palm
        c.ellipse(hx + 10 * flip, hy + 34, 30, 17, FLOUR, 0.75)
        c.ellipse(hx - 22 * flip, hy + 44, 18, 11, FLOUR, 0.65)


def atmosphere(c):
    rng = random.Random(41)
    # flour cloud puffs drifting around the robot
    for (x, y, r, a) in ((222, 478, 62, 0.32), (196, 668, 54, 0.3), (806, 566, 58, 0.3),
                         (760, 748, 48, 0.27), (168, 778, 56, 0.27), (872, 716, 50, 0.25),
                         (846, 436, 46, 0.26), (150, 360, 44, 0.24)):
        for dx, dy, rr in ((0, 0, r), (-r * 0.55, r * 0.25, r * 0.62), (r * 0.55, r * 0.2, r * 0.66)):
            c.ellipse(x + dx, y + dy, rr, rr * 0.72, FLOUR, a)
    # floating flour motes catching the light
    for _ in range(240):
        x, y = rng.uniform(20, 1004), rng.uniform(30, 900)
        r = rng.uniform(1.2, 4.2)
        c.ellipse(x, y, r, r, (255, 252, 240), rng.uniform(0.25, 0.85))
    # sparkles of triumph near the loaf
    for (x, y, s) in ((238, 150, 26), (856, 168, 30), (788, 470, 20), (196, 352, 18)):
        c.poly([(x, y - s), (x + s * 0.24, y - s * 0.24), (x + s, y), (x + s * 0.24, y + s * 0.24),
                (x, y + s), (x - s * 0.24, y + s * 0.24), (x - s, y), (x - s * 0.24, y - s * 0.24)],
               (255, 226, 140), 0.95)
        c.glow(x, y, s * 1.7, (255, 214, 120), 0.35)
    # warm vignette
    for y in range(H):
        for x in range(W):
            d = math.hypot(x - 512, y - 470) / 760
            if d > 0.62:
                c.blend(x, y, (96, 44, 24), min(0.42, (d - 0.62) * 0.85))


def main():
    c = Canvas()
    kitchen(c)
    robot(c)          # arms + body + head (hands under the board)
    loaf_and_board(c)  # board + loaf over the fingertips
    hands_on_board(c)  # gripping fingers back over the board's edge
    atmosphere(c)
    out = "/output/entry.png" if os.path.isdir("/output") else "entry.png"
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    c.save_png(out)
    print("wrote", out)


if __name__ == "__main__":
    main()
