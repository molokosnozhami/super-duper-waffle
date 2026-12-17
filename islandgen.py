"""Генерация геометрии острова (песчаный холм + скала + пальмы).

Возвращает список мешей: [(vertices, normals, colors), ...] — всё в локальных координатах,
основание на y=0. Никаких внешних зависимостей, только numpy.
"""
from __future__ import annotations

import math

import numpy as np


def _shade(base_rgb: np.ndarray, factor: float) -> np.ndarray:
    c = base_rgb * factor
    return np.clip(c, 0.0, 1.0)


def _hex(h: str) -> np.ndarray:
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)]) / 255.0


def _mesh_from_fn(fn, nu: int, nv: int, color_fn, closed_bottom: bool = False):
    """Построить треугольную сетку параметрической поверхности fn(u,v).

    u in [0,1] (обход), v in [0,1] (вдоль «стержня»). Возвращает (V, N, C) flat-arrays.
    """
    grid = np.zeros((nv + 1, nu + 1, 3), dtype=np.float64)
    for j in range(nv + 1):
        v = j / nv
        for i in range(nu + 1):
            u = i / nu
            grid[j, i] = fn(u, v)

    verts, norms, cols = [], [], []

    def tri(p0, p1, p2, c):
        n = np.cross(p1 - p0, p2 - p0)
        ln = np.linalg.norm(n)
        if ln < 1e-12:
            return
        n = n / ln
        verts.extend([p0, p1, p2])
        norms.extend([n, n, n])
        cols.extend([c, c, c])

    for j in range(nv):
        for i in range(nu):
            a = grid[j, i]
            b = grid[j, i + 1]
            cc = grid[j + 1, i + 1]
            d = grid[j + 1, i]
            cu = (i + 0.5) / nu
            cv = (j + 0.5) / nv
            col = color_fn(cu, cv)
            tri(a, cc, b, col)
            tri(a, d, cc, col)

    V = np.asarray(verts, dtype=np.float32)
    N = np.asarray(norms, dtype=np.float32)
    C = np.asarray(cols, dtype=np.float32)
    return V, N, C


def _box(cx, cz, y0, w, d, h, color, roof_color=None):
    """Simple axis-aligned box, optionally with a roof cap."""
    x0, x1 = cx - w / 2, cx + w / 2
    z0, z1 = cz - d / 2, cz + d / 2
    y1 = y0 + h
    faces = [
        # front
        ((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), (0, 0, 1)),
        # back
        ((x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (0, 0, -1)),
        # left
        ((x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0), (-1, 0, 0)),
        # right
        ((x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (1, 0, 0)),
        # top
        ((x0, y1, z1), (x1, y1, z1), (x1, y1, z0), (x0, y1, z0), (0, 1, 0)),
    ]
    verts, norms, cols = [], [], []
    for a, b, c, d, n in faces:
        n = np.array(n, dtype=np.float32)
        col = np.asarray(color, dtype=np.float32)
        for p in (a, b, c, a, c, d):
            verts.append(p)
            norms.append(n)
            cols.append(col)
    if roof_color is not None:
        top = y1 + min(w, d) * 0.55
        rc = np.asarray(roof_color, dtype=np.float32)
        apex_f = (cx, top, cz)
        apex_b = (cx, top, cz)
        roof_faces = [
            ((x0, y1, z1), (x1, y1, z1), (cx, top, cz)),
            ((x1, y1, z0), (x0, y1, z0), (cx, top, cz)),
            ((x0, y1, z0), (x0, y1, z1), (cx, top, cz)),
            ((x1, y1, z1), (x1, y1, z0), (cx, top, cz)),
        ]
        for a, b, c in roof_faces:
            n = np.cross(np.array(b) - np.array(a), np.array(c) - np.array(a))
            ln = np.linalg.norm(n)
            if ln < 1e-9:
                continue
            n = (n / ln).astype(np.float32)
            for p in (a, b, c):
                verts.append(p)
                norms.append(n)
                cols.append(rc)
    return (np.asarray(verts, dtype=np.float32),
            np.asarray(norms, dtype=np.float32),
            np.asarray(cols, dtype=np.float32))


def _cylinder(cx, cz, y0, radius, height, color, segments=16):
    verts, norms, cols = [], [], []
    col = np.asarray(color, dtype=np.float32)
    for i in range(segments):
        a0 = 2 * math.pi * i / segments
        a1 = 2 * math.pi * (i + 1) / segments
        p0 = (cx + math.cos(a0) * radius, y0, cz + math.sin(a0) * radius)
        p1 = (cx + math.cos(a1) * radius, y0, cz + math.sin(a1) * radius)
        p2 = (cx + math.cos(a1) * radius, y0 + height, cz + math.sin(a1) * radius)
        p3 = (cx + math.cos(a0) * radius, y0 + height, cz + math.sin(a0) * radius)
        n = np.array([math.cos((a0 + a1) / 2), 0.0, math.sin((a0 + a1) / 2)], dtype=np.float32)
        for p in (p0, p1, p2, p0, p2, p3):
            verts.append(p); norms.append(n); cols.append(col)
        # top cap
        top_n = np.array([0, 1, 0], dtype=np.float32)
        center = (cx, y0 + height, cz)
        for p in (p3, p2, center):
            verts.append(p); norms.append(top_n); cols.append(col)
    return (np.asarray(verts, dtype=np.float32),
            np.asarray(norms, dtype=np.float32),
            np.asarray(cols, dtype=np.float32))


def _sphere(cx, cy, cz, radius, color, lat=8, lon=12):
    verts, norms, cols = [], [], []
    col = np.asarray(color, dtype=np.float32)
    for i in range(lat):
        t0 = math.pi * i / lat
        t1 = math.pi * (i + 1) / lat
        for j in range(lon):
            p0 = 2 * math.pi * j / lon
            p1 = 2 * math.pi * (j + 1) / lon
            pts = []
            for t, p in ((t0, p0), (t1, p0), (t1, p1), (t0, p1)):
                n = np.array([math.sin(t) * math.cos(p), math.cos(t), math.sin(t) * math.sin(p)], dtype=np.float32)
                v = np.array([cx, cy, cz], dtype=np.float32) + n * radius
                pts.append((v, n))
            for a, b, c in ((0, 1, 2), (0, 2, 3)):
                for idx in (a, b, c):
                    verts.append(pts[idx][0]); norms.append(pts[idx][1]); cols.append(col)
    return (np.asarray(verts, dtype=np.float32),
            np.asarray(norms, dtype=np.float32),
            np.asarray(cols, dtype=np.float32))


def _add(meshes, mesh):
    V, N, C = mesh
    if len(V):
        meshes.append((V, N, C))


def _structure_meshes(kind: str, base_y: float, scale: float, richness: float):
    meshes = []
    stone = np.array([0.72, 0.70, 0.66])
    dark = np.array([0.35, 0.33, 0.32])
    wood = np.array([0.48, 0.33, 0.20])
    warm = np.array([0.86, 0.78, 0.62])
    roof = np.array([0.52, 0.22, 0.20])
    glass = np.array([0.55, 0.78, 0.86])
    red = np.array([0.72, 0.18, 0.16])
    gold = np.array([0.90, 0.74, 0.35])
    s = scale
    extra = max(0, int(round(richness)))

    if kind == 'manor':
        _add(meshes, _box(0, 0, base_y, 0.72*s, 0.52*s, 0.34*s, warm, roof))
        _add(meshes, _box(-0.30*s, 0.0, base_y, 0.18*s, 0.24*s, 0.48*s, warm, roof))
        for i in range(2 + extra):
            x = (-0.18 + i * 0.18) * s
            _add(meshes, _box(x, 0.27*s, base_y, 0.05*s, 0.02*s, 0.18*s, wood))
    elif kind == 'izba':
        _add(meshes, _box(0, 0, base_y, 0.58*s, 0.48*s, 0.28*s, wood, roof))
        _add(meshes, _box(0.26*s, 0.08*s, base_y, 0.10*s, 0.10*s, 0.42*s, dark))
        for i in range(2 + min(extra, 2)):
            _add(meshes, _box((-0.12 + i*0.12)*s, 0.25*s, base_y + 0.08*s, 0.07*s, 0.02*s, 0.07*s, glass))
    elif kind == 'castle':
        _add(meshes, _box(0, 0, base_y, 0.78*s, 0.62*s, 0.30*s, stone))
        for dx, dz in ((-1,-1),(1,-1),(1,1),(-1,1)):
            _add(meshes, _cylinder(dx*0.34*s, dz*0.26*s, base_y, 0.10*s, 0.52*s, stone, 10))
            _add(meshes, _cylinder(dx*0.34*s, dz*0.26*s, base_y + 0.52*s, 0.13*s, 0.08*s, dark, 10))
        _add(meshes, _box(0, 0.32*s, base_y, 0.18*s, 0.06*s, 0.26*s, stone, roof))
        for i in range(3 + extra):
            _add(meshes, _box((-0.24 + i*0.16)*s, 0.31*s, base_y + 0.30*s, 0.06*s, 0.03*s, 0.08*s, stone))
    elif kind == 'tower':
        _add(meshes, _cylinder(0, 0, base_y, 0.20*s, 0.78*s, stone, 14))
        _add(meshes, _cylinder(0, 0, base_y + 0.78*s, 0.26*s, 0.10*s, dark, 14))
        _add(meshes, _cylinder(0, 0, base_y + 0.88*s, 0.04*s, 0.22*s, roof, 10))
        for i in range(3 + min(extra, 3)):
            y = base_y + (0.18 + i*0.16) * s
            _add(meshes, _box(0, 0.20*s, y, 0.07*s, 0.02*s, 0.08*s, glass))
    elif kind == 'skyscraper':
        h = 1.0 * s + extra * 0.08 * s
        _add(meshes, _box(0, 0, base_y, 0.42*s, 0.32*s, h, np.array([0.50,0.58,0.64])))
        for row in range(4 + extra * 2):
            for col in range(3):
                y = base_y + 0.10*s + row * 0.12*s
                if y > base_y + h - 0.10*s:
                    break
                x = (-0.10 + col*0.10) * s
                _add(meshes, _box(x, 0.165*s, y, 0.05*s, 0.01*s, 0.06*s, glass))
        _add(meshes, _box(0, 0, base_y + h, 0.10*s, 0.10*s, 0.10*s, dark))
    elif kind == 'lenin':
        # Stylized stone monument: pedestal + body + head + raised arm.
        pedestal_h = 0.22 * s
        _add(meshes, _box(0, 0, base_y, 0.46*s, 0.40*s, pedestal_h, stone))
        _add(meshes, _box(0, 0, base_y + pedestal_h, 0.34*s, 0.30*s, 0.08*s, stone * 0.92))
        body_y = base_y + pedestal_h + 0.08*s
        _add(meshes, _box(0, 0, body_y, 0.20*s, 0.14*s, 0.34*s, stone * 0.95))  # coat
        _add(meshes, _box(0.02*s, 0.02*s, body_y + 0.24*s, 0.18*s, 0.10*s, 0.08*s, stone * 0.98))  # shoulders
        _add(meshes, _sphere(0.02*s, body_y + 0.40*s, 0.02*s, 0.075*s, stone * 1.02, lat=7, lon=10))  # head
        _add(meshes, _box(0.02*s, -0.02*s, body_y + 0.42*s, 0.12*s, 0.14*s, 0.03*s, stone * 0.85))  # cap
        # raised arm
        _add(meshes, _box(0.16*s, 0.0, body_y + 0.20*s, 0.07*s, 0.07*s, 0.24*s, stone * 0.96))
        _add(meshes, _box(0.22*s, 0.0, body_y + 0.38*s, 0.06*s, 0.06*s, 0.10*s, stone * 0.96))
        # banner/plinth accent
        _add(meshes, _box(-0.16*s, 0.21*s, base_y + 0.04*s, 0.08*s, 0.01*s, 0.12*s, red))
        _add(meshes, _box(-0.16*s, 0.215*s, base_y + 0.10*s, 0.05*s, 0.01*s, 0.02*s, gold))
    return meshes


def island_growth(content_len: int) -> float:
    """Linear growth: every 1,000 Unicode characters add 5 percent."""
    return 1.0 + 0.05 * max(0, int(content_len)) / 1000.0


def island_scale(content_len: int, kind: str = 'note', base: float = 1.15) -> float:
    """Shared world-scale formula for all island and catalog renderers."""
    multiplier = 2.5 if kind == 'catalog' else 1.0
    return base * island_growth(content_len) * multiplier


def island_meshes(color_hex: str, seed: int = 0, kind: str = 'note',
                  structure: str = 'none', content_len: int = 0):
    """Вернуть список [(V,N,C)] для одного острова."""
    rng = np.random.default_rng(seed)
    sand = _hex(color_hex) * .72 + _hex("#f8db9e") * .28
    wet_sand = sand * 0.72
    rock = np.array([0.42, 0.44, 0.48])
    trunk = np.array([0.45, 0.32, 0.20])
    leaf = np.array([0.13, 0.52, 0.30])
    leaf_dark = np.array([0.09, 0.40, 0.24])

    growth = island_growth(content_len)
    richness = max(0.0, content_len / 1000.0)

    meshes = []

    # ---------- песчаный купол ----------
    # Geometry grows by the same continuous multiplier used by both renderers.
    R = 0.90 * growth
    H = 0.31 * growth

    def dome(u, v):
        ang = u * 2 * np.pi
        r = R * (1.0 - v) ** 0.65
        y = H * np.sin(np.pi * 0.5 * v) ** 1.2
        wob = 1.0 + (0.13 if kind != 'catalog' else 0.09) * np.sin(3 * ang) + 0.07 * np.cos(5 * ang)
        x = np.cos(ang) * r * wob
        z = np.sin(ang) * r * wob
        return np.array([x, max(y, 0.0), z])

    def dome_color(u, v):
        t = min(v * 3.0, 1.0)
        c = wet_sand + (sand - wet_sand) * t
        f = 0.85 + 0.15 * (1.0 - v)
        return _shade(c, f)

    V, N, C = _mesh_from_fn(dome, nu=72 if kind == 'catalog' else 64, nv=22, color_fn=dome_color)
    meshes.append((V, N, C))

    # ---------- скала на вершине ----------
    rx = 0.31 * growth

    def rockfn(u, v):
        ang = u * 2 * np.pi
        rr = rx * (1.0 - v * v) * (1.0 + 0.25 * np.sin(5 * ang + seed))
        y = H - 0.11 * growth + 0.52 * growth * v
        return np.array([np.cos(ang) * rr, y, np.sin(ang) * rr])

    def rock_color(u, v):
        f = 0.75 + 0.35 * np.sin(4 * u * 2 * np.pi) * 0.2 + 0.15 * v
        return _shade(rock, f)

    V, N, C = _mesh_from_fn(rockfn, nu=28, nv=8, color_fn=rock_color)
    meshes.append((V, N, C))

    # ---------- каталожная постройка ----------
    if kind == 'catalog' and structure and structure != 'none':
        for m in _structure_meshes(structure, base_y=H * 0.72, scale=0.85 * growth, richness=richness):
            _add(meshes, m)

    # ---------- пальмы / зелень ----------
    base_palms = 5 if kind == 'catalog' else 4
    n_palms = int(np.clip(round(base_palms + growth * 1.2 + (2 if kind == 'catalog' else 0)), 3, 12))
    for pi in range(n_palms):
        ang = (pi + rng.uniform(-.22, .22)) * 2 * np.pi / max(n_palms, 1)
        radius_min = 0.52 if kind == 'catalog' else 0.26
        radius_max = 0.86 if kind == 'catalog' else 0.64
        base_r = rng.uniform(radius_min, radius_max) * R
        bx = np.cos(ang) * base_r
        bz = np.sin(ang) * base_r
        by = H * np.cos(np.pi * 0.5 * min(base_r / max(R, 0.001), 0.999) ** (1 / .65)) ** 1.2 - .02
        height = rng.uniform(0.7, 1.05) * growth
        lean = rng.uniform(-0.25, 0.25)

        def trunk_fn(u, v, bx=bx, bz=bz, by=by, height=height, lean=lean):
            a2 = u * 2 * np.pi
            rad = 0.035 * (1.0 - 0.5 * v)
            cx = bx + lean * v * v
            cz = bz + 0.1 * np.sin(v * 3.0) * lean
            y = by + height * v
            return np.array([cx + np.cos(a2) * rad, y, cz + np.sin(a2) * rad])

        def trunk_color(u, v):
            return _shade(trunk, 0.7 + 0.3 * v)

        V, N, C = _mesh_from_fn(trunk_fn, nu=10, nv=8, color_fn=trunk_color)
        meshes.append((V, N, C))

        top_x = bx + lean
        top_z = bz + 0.1 * np.sin(3.0) * lean
        top_y = by + height
        n_leaves = 6
        for li in range(n_leaves):
            la = li / n_leaves * 2 * np.pi + rng.uniform(-0.2, 0.2)
            L = rng.uniform(0.45, 0.65) * growth
            droop = rng.uniform(0.25, 0.4)

            def leaf_fn(u, v, la=la, L=L, droop=droop, top_x=top_x, top_y=top_y, top_z=top_z):
                w = 0.075 * np.sin(np.pi * u) ** 0.7
                dx = np.cos(la) * L * u
                dz = np.sin(la) * L * u
                dy = 0.12 * np.sin(u * np.pi * 0.8) - droop * u * u
                side = (v - 0.5) * 2.0
                nx = -np.sin(la) * w * side
                nz = np.cos(la) * w * side
                return np.array([top_x + dx + nx, top_y + dy, top_z + dz + nz])

            def leaf_color(u, v):
                mix = u
                c = leaf + (leaf_dark - leaf) * mix
                return _shade(c, 0.8 + 0.2 * (1.0 - u))

            V, N, C = _mesh_from_fn(leaf_fn, nu=8, nv=4, color_fn=leaf_color)
            if len(V):
                meshes.append((V, N, C))

    return meshes
