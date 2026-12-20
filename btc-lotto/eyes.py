"""Dockie's eyes: two solid, shape-changing eyes (drawn, not text), used by the e-ink screen.
The web page draws the same shapes as SVG (see svg_eyes below - no extra packages needed there).

Moods (from moods.mood): work, happy, proud, lucky, party, hot, sleepy, lost, grumpy, glum.
look: -1 (glance left) .. 0 .. 1 (glance right); shut: True for the blink frame."""
import math

# eye centres in screen pixels (the face area is the left half: x 4..126, y 18..104)
EYE_C = [(36, 60), (92, 60)]
EW, EH = 34, 52          # normal eye size


def _star(r, cx, cy):
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.42
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


def shapes(mood, look=0.0, shut=False):
    """The eyes as a list of simple shapes, so the screen (PIL) and the web page (SVG) match.
    Each item: (kind, data). kinds: rrect [x0,y0,x1,y1,radius], poly [pts], white_poly [pts],
    ellipse [x0,y0,x1,y1], white_ellipse, arc [x0,y0,x1,y1,start,end,width], line [x0,y0,x1,y1,width],
    text [x,y,size,str]."""
    if mood != "work":
        look = 0                             # only the plain eyes glance about; the emotes stay put
    out = []
    for i, (bx, cy) in enumerate(EYE_C):
        cx = bx + look * 15                  # glance: both eyes slide well over to that side
        # the eye on the far side of the glance looks a little smaller (turning the head)
        far = (look < 0 and i == 1) or (look > 0 and i == 0)
        sq = 0.86 if (look and far) else 1.0
        if mood == "happy":
            out.append(("arc", [cx - 21, cy - 6, cx + 21, cy + 34, 200, 340, 9]))
            continue
        if mood == "sleepy" or shut:
            out.append(("rrect", [cx - 19, cy + 4, cx + 19, cy + 11, 3]))
            continue
        if mood == "lost":
            out.append(("line", [cx - 16, cy - 16, cx + 16, cy + 16, 8]))
            out.append(("line", [cx - 16, cy + 16, cx + 16, cy - 16, 8]))
            continue
        if mood in ("lucky", "proud"):
            out.append(("poly", _star(26, cx, cy)))
            continue
        if mood == "party":
            s = 23
            out += [("ellipse", [cx - s, cy - s * 0.85, cx, cy + s * 0.15]),
                    ("ellipse", [cx, cy - s * 0.85, cx + s, cy + s * 0.15]),
                    ("poly", [(cx - s * 0.97, cy - 0.15 * s), (cx + s * 0.97, cy - 0.15 * s), (cx, cy + s)])]
            continue
        h = (30 if mood == "hot" else EH) * sq
        ew = EW * (0.9 if look else 1.0) * sq
        out.append(("rrect", [cx - ew / 2, cy - h / 2, cx + ew / 2, cy + h / 2, 14 if h > 30 else 7]))
        t, l, r = cy - h / 2 - 2, cx - ew / 2 - 2, cx + ew / 2 + 2
        inner_left = (i == 1)                # the side nearest the middle of the face
        if mood == "grumpy":                 # slanted top, low on the inside: a frown
            out.append(("white_poly", [(l, t), (r, t), (l, cy - 4) if inner_left else (r, cy - 4)]))
        elif mood == "glum":                 # slanted top, low on the outside: sad
            out.append(("white_poly", [(l, t), (r, t), (r, cy - 4) if inner_left else (l, cy - 4)]))
        else:                                # shine, on the side it's looking towards
            sx = cx + (-ew / 2 + 4 if look < 0 else ew / 2 - 12 if look > 0 else 4)
            out.append(("white_ellipse", [sx, cy - h / 2 + 6, sx + 8, cy - h / 2 + 14]))
    # a small mouth for some moods
    mx, my = 64 + look * 15, 96
    if mood in ("happy", "party", "proud", "lucky"):          # smile
        out.append(("arc", [mx - 13, my - 12, mx + 13, my + 5, 25, 155, 4]))
    elif mood in ("grumpy", "glum"):                         # frown
        out.append(("arc", [mx - 12, my - 2, mx + 12, my + 13, 205, 335, 4]))
    elif mood == "hot":                                      # wobbly
        out.append(("wave", [(mx - 14 + k * 4, my + (3 if k % 2 else -2)) for k in range(8)]))
    elif mood == "lost":                                     # "o"
        out.append(("ring", [mx - 6, my - 6, mx + 6, my + 8]))
    if mood == "hot":                        # sweat drop
        out += [("ellipse", [114, 36, 123, 46]), ("poly", [(114, 40), (123, 40), (118.5, 29)])]
    if mood == "sleepy":
        out += [("text", [100, 46, 12, "z"]), ("text", [109, 38, 18, "Z"])]
    return out


def draw(d, mood, look=0.0, shut=False, font_for=None):
    """Draw the eyes with PIL onto ImageDraw d (1-bit: 0 = black, 255 = white)."""
    for kind, a in shapes(mood, look, shut):
        if kind == "rrect":
            d.rounded_rectangle(a[:4], a[4], fill=0)
        elif kind == "poly":
            d.polygon(a, fill=0)
        elif kind == "white_poly":
            d.polygon(a, fill=255)
        elif kind == "ellipse":
            d.ellipse(a, fill=0)
        elif kind == "white_ellipse":
            d.ellipse(a, fill=255)
        elif kind == "arc":
            d.arc(a[:4], a[4], a[5], fill=0, width=a[6])
        elif kind == "line":
            d.line(a[:4], fill=0, width=a[4])
        elif kind == "wave":
            d.line(a, fill=0, width=3)
        elif kind == "ring":
            d.ellipse(a, outline=0, width=3)
        elif kind == "text" and font_for:
            d.text((a[0], a[1] - a[2]), a[3], font=font_for(a[2]), fill=0)


def svg_eyes(mood, look=0.0, shut=False):
    """The same eyes as an inline SVG (for the web page)."""
    x0, y0, w, h = 4, 18, 122, 86
    parts = []
    for kind, a in shapes(mood, look, shut):
        if kind == "rrect":
            parts.append(f'<rect x="{a[0]:.1f}" y="{a[1]:.1f}" width="{a[2]-a[0]:.1f}" height="{a[3]-a[1]:.1f}" rx="{a[4]}"/>')
        elif kind in ("poly", "white_poly"):
            pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in a)
            parts.append(f'<polygon points="{pts}"' + (' class="w"' if kind == "white_poly" else "") + "/>")
        elif kind in ("ellipse", "white_ellipse"):
            parts.append(f'<ellipse cx="{(a[0]+a[2])/2:.1f}" cy="{(a[1]+a[3])/2:.1f}" rx="{(a[2]-a[0])/2:.1f}" '
                         f'ry="{(a[3]-a[1])/2:.1f}"' + (' class="w"' if kind == "white_ellipse" else "") + "/>")
        elif kind == "arc":
            cx, cy, rx, ry = (a[0]+a[2])/2, (a[1]+a[3])/2, (a[2]-a[0])/2, (a[3]-a[1])/2
            p = lambda deg: (cx + rx * math.cos(math.radians(deg)), cy + ry * math.sin(math.radians(deg)))
            (sx, sy), (ex, ey) = p(a[4]), p(a[5])
            parts.append(f'<path d="M{sx:.1f},{sy:.1f} A{rx:.1f},{ry:.1f} 0 0 1 {ex:.1f},{ey:.1f}" '
                         f'fill="none" stroke="currentColor" stroke-width="{a[6]}" stroke-linecap="round"/>')
        elif kind == "line":
            parts.append(f'<line x1="{a[0]}" y1="{a[1]}" x2="{a[2]}" y2="{a[3]}" stroke="currentColor" '
                         f'stroke-width="{a[4]}" stroke-linecap="round"/>')
        elif kind == "wave":
            pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in a)
            parts.append(f'<polyline points="{pts}" fill="none" stroke="currentColor" stroke-width="3" stroke-linejoin="round"/>')
        elif kind == "ring":
            parts.append(f'<ellipse cx="{(a[0]+a[2])/2:.1f}" cy="{(a[1]+a[3])/2:.1f}" rx="{(a[2]-a[0])/2:.1f}" '
                         f'ry="{(a[3]-a[1])/2:.1f}" fill="none" stroke="currentColor" stroke-width="3"/>')
        elif kind == "text":
            parts.append(f'<text x="{a[0]}" y="{a[1]}" font-size="{a[2]}" font-weight="700">{a[3]}</text>')
    return (f'<svg class="eyes" viewBox="{x0} {y0} {w} {h}" role="img" aria-label="Dockie\'s eyes">'
            + "".join(parts) + "</svg>")
