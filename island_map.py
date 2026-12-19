"""Canvas presentation for the lightweight, 2D ocean map."""
from functools import lru_cache
import math
import random

from island_appearance import CATALOG_MEADOW, CATALOG_STONE, CATALOG_PATH


@lru_cache(maxsize=256)
def terrain_points(note_id, count):
    rng = random.Random(note_id)
    return tuple((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.random())
                 for _ in range(count))


def paint_island(canvas, sx, sy, radius, note, sand, selected, plants):
    r = radius
    catalog = note.get('kind') == 'catalog'
    identity = note['id']

    def oval(x1, y1, x2, y2, **style):
        return canvas.create_oval(sx + x1*r, sy + y1*r, sx + x2*r, sy + y2*r, **style)

    def path(coords, **style):
        pixels = [v for x, y in coords for v in (sx + x*r, sy + y*r)]
        return canvas.create_polygon(*pixels, **style)

    if selected:
        oval(-1.22, -.82, 1.22, .82, outline='#f2c14e', width=2)
    if catalog:
        coast = [(-1., .07), (-.91, -.29), (-.60, -.50), (-.40, -.54),
                 (-.10, -.68), (.22, -.60), (.50, -.56), (.76, -.39),
                 (.94, -.18), (1., .18), (.70, .44), (.37, .49),
                 (.14, .63), (-.18, .57), (-.40, .49), (-.72, .46)]
        path(coast, fill=CATALOG_STONE, outline='#273d3f')
        path([(x*.96, y*.91-.035) for x, y in coast], fill=sand)
        path([(x*.78, y*.66-.08) for x, y in coast], fill=CATALOG_MEADOW,
             outline='#435c51')
        path([(-.18, .47), (-.19, .23), (.06, .13), (.26, -.12), (.36, -.05),
              (.13, .22), (-.07, .28), (-.07, .50)], fill=CATALOG_PATH)
        if r > 20:
            for x, y, a in terrain_points(identity, 32):
                if x*x + y*y > .94 or abs(x) < .20:
                    continue
                x, y, dot = x*.75, y*.45-.05, max(.010, .025*a)
                oval(x-dot, y-dot*.7, x+dot, y+dot*.7, fill=('#779678' if a>.45 else '#4b715e'),
                     outline='')
    else:
        oval(-1., -.58, 1., .60, fill=sand, outline='#b98d4f')
        oval(-.63, -.38, .63, .28, fill='#4e8359', outline='#2f694f')
    if r > 16:
        for i, (x, y, variance) in enumerate(terrain_points(identity, plants)):
            if x*x + y*y > 1:
                x, y = x*.70, y*.70
            if catalog:
                x = math.copysign(.32 + .39 * abs(x), x)
            else:
                x *= .56
            y *= .28 if catalog else .20
            h = .07 + variance*.09
            canvas.create_line(sx+x*r, sy+y*r, sx+x*r, sy+(y-h)*r,
                               fill='#5c4c37', width=max(1, int(r*.025)))
            oval(x-h*.50, y-h*1.35, x+h*.50, y-h*.45,
                 fill=('#38694e' if i % 2 else '#4d8c64'), outline='')
    if catalog and r > 12:
        paint_landmark(canvas, sx, sy - .08*r, r, note.get('structure', 'none'))


def paint_landmark(canvas, cx, cy, r, kind):
    """Simple architectural silhouettes legible at map zoom."""
    def polygon(points, fill, outline='#37433e'):
        canvas.create_polygon(*(v for x, y in points for v in (cx+x*r, cy+y*r)),
                              fill=fill, outline=outline)

    def box(a, b, c, d, fill, outline='#37433e'):
        canvas.create_rectangle(cx+a*r, cy+b*r, cx+c*r, cy+d*r, fill=fill, outline=outline)

    def roof(left, right, y, high, color):
        polygon([(left, y), ((left+right)/2, high), (right, y)], color)

    def windows(xs, ys, size=.045, color='#f4deb2'):
        for x in xs:
            for y in ys:
                box(x, y, x+size, y+size, color, '')

    if kind == 'manor':
        box(-.29, -.19, .29, .20, '#d2ba92')
        roof(-.34, .34, -.16, -.34, '#7b544b')
        box(-.10, -.23, .10, .20, '#f0dbc2')
        roof(-.14, .14, -.23, -.37, '#764f48')
        windows((-.23, -.04, .18), (-.11, .0))
    elif kind == 'izba':
        box(-.23, -.14, .23, .19, '#a27855')
        box(.12, -.37, .18, -.19, '#77685a')
        roof(-.27, .27, -.12, -.38, '#715447')
        for level in (.01, .08, .15):
            canvas.create_line(cx-.22*r, cy+level*r, cx+.22*r, cy+level*r, fill='#79543c')
        windows((-.14, .07), (-.07,), .075)
    elif kind == 'castle':
        box(-.24, -.14, .24, .20, '#bdb09d')
        for x in (-.26, -.08, .10):
            box(x, -.28, x+.16, .19, '#9d9f9a')
            for offset in (0, .065, .13):
                box(x+offset, -.33, x+offset+.031, -.28, '#9d9f9a', '')
        box(-.044, .07, .044, .20, '#4d5b55')
    elif kind == 'tower':
        box(-.09, -.43, .09, .20, '#d5c6a9')
        box(-.13, -.44, .13, -.34, '#c3b9a2')
        roof(-.15, .15, -.43, -.65, '#657d74')
        windows((-.025,), (-.37, -.24, -.10), .05, '#3f524f')
    elif kind == 'skyscraper':
        box(-.17, -.44, .17, .20, '#537d88')
        box(-.11, -.57, .11, -.44, '#6d9199')
        box(-.022, -.67, .022, -.57, '#8eaaa9')
        windows((-.12, -.035, .05), (-.38, -.27, -.16, -.05, .06), .056, '#a4d5d9')
    elif kind == 'statue' or kind == 'lenin':
        box(-.18, .10, .18, .21, '#858b84')
        box(-.11, -.03, .11, .12, '#a8a99d')
        polygon([(-.09, -.04), (-.08, -.34), (-.03, -.40), (.045, -.41),
                 (.13, -.35), (.27, -.39), (.29, -.34), (.10, -.24),
                 (.06, -.06)], '#858f88')
        canvas.create_oval(cx-.047*r, cy-.52*r, cx+.065*r, cy-.38*r,
                           fill='#a4a79a', outline='#535d56')
