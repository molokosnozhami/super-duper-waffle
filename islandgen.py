"""Deterministic island terrain, masonry and vegetation in local coordinates.

Mesh zero contains the ground and its paved areas for the renderer's terrain
material. Later (vertices, normals, colors) triples contain physical props.
"""
from __future__ import annotations

import math

import numpy as np

from island_appearance import (CATALOG_MEADOW, CATALOG_STONE,
                               landmark_detail, vegetation_count)
from landmarks import make_structure



def _shade(base_rgb: np.ndarray, factor: float) -> np.ndarray:
    c = base_rgb * factor
    return np.clip(c, 0.0, 1.0)


def _hex(h: str) -> np.ndarray:
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)]) / 255.0


def _mesh_from_fn(fn, nu: int, nv: int, color_fn):
    """Sample a parametric surface and batch its triangle construction."""
    grid = np.array([[fn(i/nu, j/nv) for i in range(nu+1)] for j in range(nv+1)])
    a, b = grid[:-1,:-1], grid[:-1,1:]
    c, d = grid[1:,1:], grid[1:,:-1]
    first = np.stack((a,c,b), axis=-2)
    second = np.stack((a,d,c), axis=-2)
    triangles = np.stack((first,second), axis=2).reshape(-1,3,3)
    normals = np.cross(triangles[:,1]-triangles[:,0], triangles[:,2]-triangles[:,0])
    length = np.linalg.norm(normals, axis=1)
    intact = length >= 1e-12
    palette = np.array([color_fn((i+.5)/nu,(j+.5)/nv)
                        for j in range(nv) for i in range(nu)])
    surface_normals = np.repeat(normals[intact]/length[intact,None], 3, axis=0)
    colors = np.repeat(np.repeat(palette,2,axis=0)[intact],3,axis=0)
    return tuple(np.asarray(x,dtype=np.float32)
                 for x in (triangles[intact].reshape(-1,3), surface_normals, colors))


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
        for p in (p0, p2, p1, p0, p3, p2):
            verts.append(p); norms.append(n); cols.append(col)
        # top cap
        top_n = np.array([0, 1, 0], dtype=np.float32)
        center = (cx, y0 + height, cz)
        for p in (p3, center, p2):
            verts.append(p); norms.append(top_n); cols.append(col)
    return (np.asarray(verts, dtype=np.float32),
            np.asarray(norms, dtype=np.float32),
            np.asarray(cols, dtype=np.float32))


def _add(meshes, mesh):
    V, N, C = mesh
    if len(V):
        meshes.append((V, N, C))




def _smooth(lo, hi, value):
    t = min(1.0, max(0.0, (value-lo)/(hi-lo)))
    return t*t*(3-2*t)


def _blend(a, b, weight):
    return a + (b-a)*weight


def _paving(ground, phase):
    """Octagonal plaza with cut-stone courses, plus its shore-facing road."""
    pavers = [_hex(c) for c in ('#b9ad92', '#c4b397', '#d2c4aa', '#b6aa97',
                              '#d9cdb5', '#c3b39f', '#aa9e8c')]
    seam = _hex('#766f61')
    trim = _hex('#d4c19e')
    vertices, triangles = [], []

    def xz_poly(coords, color, lift):
        points = [(x, ground(x, z)+lift, z) for x, z in coords]
        for i in range(1, len(points)-1):
            # Points are counter-clockwise in the x/z plane, viewed from below.
            vertices.extend((points[0], points[i+1], points[i]))
            triangles.extend((color, color, color))

    def rectangle(x0, z0, x1, z1, color, lift):
        xz_poly([(x0,z0), (x1,z0), (x1,z1), (x0,z1)], color, lift)

    def cut_corner(x, z):
        return abs(x)+abs(z) <= .835

    # Border is a genuine stepped edging, not a radial color stripe.
    for margin, corner, color, lift in ((.484, .344, seam, .004),
                                        (.478, .344, trim, .009),
                                        (.451, .356, seam, .011)):
        xz_poly([(-corner,-margin),(corner,-margin),(margin,-corner),
                 (margin,corner),(corner,margin),(-corner,margin),
                 (-margin,corner),(-margin,-corner)], color, lift)
    step = .071
    for row in range(-6, 6):
        for col in range(-6, 7):
            x0 = (col - .5 + .5*(row & 1))*step
            z0 = row*step
            x1, z1 = x0+step, z0+step
            if (max(abs(x0), abs(x1)) > .450 or
                    not all(cut_corner(x,z) for x,z in ((x0,z0),(x1,z0),(x1,z1),(x0,z1)))):
                continue
            tex = (row*13 + col*17 + int(phase*100)) % len(pavers)
            rectangle(x0+.0014, z0+.0014, x1-.0014, z1-.0014, pavers[tex], .015)

    for row in range(12):
        z0 = .465 + row*.036
        z1 = z0+.036
        # Road bends lightly from the civic axis toward the sandy cove.
        shift0 = .052*((z0-.46)/.44)**2
        shift1 = .052*((z1-.46)/.44)**2
        width = .087 - .025*row/11
        xz_poly([(shift0-width,z0), (shift0+width,z0),
                  (shift1+width,z1), (shift1-width,z1)], seam, .006)
        for col in range(3):
            a, b = (-1 + 2*col/3)*width+.002, (-1 + 2*(col+1)/3)*width-.002
            xz_poly([(shift0+a,z0+.0018), (shift0+b,z0+.0018),
                     (shift1+b,z1-.0018), (shift1+a,z1-.0018)],
                    pavers[(row*3 + col*5) % len(pavers)], .010)

    v = np.asarray(vertices, dtype=np.float32)
    t = v.reshape(-1,3,3)
    normals = np.cross(t[:,1]-t[:,0], t[:,2]-t[:,0])
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    return v, np.repeat(normals,3,axis=0), np.asarray(triangles,dtype=np.float32)


def island_meshes(color_hex: str, seed: int = 0, kind: str = 'note',
                  structure: str = 'none', content_len: int = 0):
    """Produce the unit island; the renderer applies size growth once."""
    rng = np.random.default_rng(seed)
    sand = _blend(_hex(color_hex), _hex('#e8c488'), .34)
    wet_sand = _blend(sand, _hex('#657e76'), .56)
    rock = _hex('#526574')
    clay = _hex('#827163')
    tidal_rock = _hex('#415b60')
    trunk = _hex('#795331')
    leaf = _hex('#378557')
    leaf_dark = _hex('#175d42')
    fern = _hex('#869f5a')

    is_catalog = kind == 'catalog'
    detail = landmark_detail(content_len)
    meadow = _blend(_hex(CATALOG_MEADOW), _hex('#3d6445'), .53)
    slate = _blend(_hex(CATALOG_STONE), rock, .60)
    phase = (seed % 1009) / 1009 * 2 * math.pi
    pi = math.pi
    radius = .982 if is_catalog else .91
    exponent = .74 if is_catalog else .69
    summit = .340
    meshes = []

    def wobble(ang):
        # Three headlands, smaller erosion and a wide calm cove to the south.
        shape = (1 + .132*math.cos(3*ang+phase) + .065*math.sin(5*ang-phase)
                 + .024*math.cos(9*ang+1.6*phase))
        if is_catalog and math.sin(ang) > .86:
            shape = _blend(shape, .93 + .07*math.sin(ang), _smooth(.86,.99,math.sin(ang)))
        return shape

    def surface(ang, v, r):
        if is_catalog:
            # One gently sloping beach, a distinctive steep bluff, then a
            # second low shelf tapering into an engineered level summit.
            y = float(np.interp(v, (0,.055,.14,.21,.25,.32,.38,.55,1),
                                 (-.026,.018,.060,.094,.193,.227,.268,summit,summit)))
            relief = math.sin(4*ang+phase)*.021 + math.cos(8*ang+v*12)*.009
            y += relief * math.sin(pi*v)**.66 * (1-_smooth(.36,.63,v))
            return _blend(summit, y, _smooth(.575,.71,r))
        y = float(np.interp(v, (0,.060,.19,.25,.32,.42,.55,.72,1),
                             (-.023,.019,.070,.105,.164,.210,.275,.308,.365)))
        hills = .031*math.sin(3*ang-2*phase+2*v)+.023*math.cos(6*ang+v*16)
        return y + hills*math.sin(pi*v)**1.05

    def ground(x, z):
        a = math.atan2(z,x)
        r = math.hypot(x,z)
        radial = min(1.0, r/(radius*wobble(a)))
        return surface(a,1-radial**(1/exponent),r)

    def dome(u, v):
        a = u*2*pi
        r = radius*(1-v)**exponent*wobble(a)
        return np.array([math.cos(a)*r,surface(a,v,r),math.sin(a)*r])

    def dome_color(u, v):
        a = u*2*pi
        contour = (v + .016*math.sin(5*a+phase) + .010*math.cos(9*a-v*8))
        grit = .032*math.sin(14*a+v*88+phase) + .023*math.cos(29*a-51*v)
        if contour < .072:
            return _shade(_blend(tidal_rock, wet_sand, _smooth(.01,.072,contour)),1+grit)
        if contour < .183:
            beach = _blend(wet_sand,sand,_smooth(.075,.145,contour))
            # Broken shells/small stones in a narrow high-water line.
            return _shade(beach,1+grit + .05*math.cos(61*a+90*v))
        if contour < .363:
            # Clearly separated rock strata, jagged interrupted seams.
            band = v*73 + .33*math.sin(3*a+phase) + .24*math.cos(10*a)
            layer = .5+.5*math.sin(band)
            color = _blend(slate if is_catalog else rock,clay, .18+.42*layer)
            cove = _smooth(.76,.97, math.sin(a)) if is_catalog else 0
            return _shade(_blend(color, sand*.83, cove*.55), .94 + .11*math.cos(band*2)+grit)
        shrubs = .49 + .26*math.sin(6*a+v*19+phase) + .18*math.cos(10*a-v*26)
        grassy = _blend(meadow*.78, fern,shrubs*.58)
        if is_catalog:
            return _shade(grassy,.99+grit)
        dirt = _blend(sand*.77,rock*.85,_smooth(.47,.87,v))
        return _shade(_blend(dirt,grassy,.39+.47*shrubs),1+grit)

    land = _mesh_from_fn(dome, nu=100 if is_catalog else 68,
                         nv=36 if is_catalog else 26, color_fn=dome_color)
    if is_catalog:
        paved = _paving(ground,phase)
        land = tuple(np.concatenate((a,b),axis=0) for a,b in zip(land,paved))
    _add(meshes,land)

    # Uneven boulders sit on the coast. Keep the centre and the cove clear.
    for i in range(9 if is_catalog else 5):
        a = 2*pi*(i+.22*rng.random())/(9 if is_catalog else 5) + phase
        if is_catalog and math.sin(a) > .82:
            continue
        v = rng.uniform(.14,.28) if is_catalog else rng.uniform(.26,.64)
        x,y,z = dome(a/(2*pi),v)
        w = rng.uniform(.033,.080) if is_catalog else rng.uniform(.055,.122)
        h = w*rng.uniform(.52,1.35)
        offset = rng.uniform(0,2*pi)
        col = _shade(slate if is_catalog else rock,rng.uniform(.76,1.13))

        def stone(u,t):
            b = u*2*pi
            wobbled = w*(1-t*t)*(1+.23*math.cos(3*b+offset)+.12*math.sin(5*b))
            return np.array([x+wobbled*math.cos(b)+.19*w*t,y-.022+h*t,
                             z+.80*wobbled*math.sin(b)-.14*w*t])

        _add(meshes,_mesh_from_fn(stone,nu=7,nv=3,
                                  color_fn=lambda u,t: _shade(col,.78+.31*t+.09*math.sin(4*pi*u))))

    if is_catalog and structure and structure != 'none':
        meshes.extend(make_structure(structure,base_y=summit+.016,scale=.90,richness=detail))

    # ---------- пальмы / зелень ----------
    n_palms = vegetation_count(content_len, kind)
    for plant_index in range(n_palms):
        ang = (plant_index + rng.uniform(-.22, .22)) * 2 * np.pi / max(n_palms, 1)
        if is_catalog and abs(ang % (2 * np.pi) - np.pi / 2) < .27:
            ang += .32
        bx, by, bz = dome(ang / (2 * np.pi),
                          rng.uniform(.27, .38) if is_catalog else rng.uniform(.33, .71))
        by -= .01
        # Short pines around the catalog leave the landmark clear.
        if is_catalog:
            height = rng.uniform(.16, .28)
            _add(meshes, _cylinder(bx, bz, by, .019, height, trunk, 6))
            for layer in range(3):
                y = by + height * (.38 + layer * .2)
                spread = .111 - layer * .022
                _add(meshes, _mesh_from_fn(
                    lambda u, v, y=y, spread=spread: np.array([
                        bx + np.cos(u * 2 * np.pi) * spread * (1 - v),
                        y + .17 * v,
                        bz + np.sin(u * 2 * np.pi) * spread * (1 - v)]),
                    nu=7, nv=1,
                    color_fn=lambda u, v, layer=layer: _shade(meadow, .65 + .16 * layer),
                ))
            continue
        height = rng.uniform(.37, .60)
        lean = rng.uniform(-.14, .14)

        def trunk_fn(u, v, bx=bx, bz=bz, by=by, height=height, lean=lean):
            a2 = u * 2 * np.pi
            rad = 0.023 * (1.0 - 0.5 * v)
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
            L = rng.uniform(.27, .39)
            droop = rng.uniform(.12, .23)

            def leaf_fn(u, v, la=la, L=L, droop=droop, top_x=top_x, top_y=top_y, top_z=top_z):
                w = .047 * np.sin(np.pi * u) ** 0.7
                dx = np.cos(la) * L * u
                dz = np.sin(la) * L * u
                dy = .078 * np.sin(u * np.pi * 0.8) - droop * u * u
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
