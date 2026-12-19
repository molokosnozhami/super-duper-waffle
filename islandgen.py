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


def _ribbon_triangle(batch, a, b, c, color):
    # The leaves should be visible both from the air and from under the canopy.
    batch.append(((a, b, c), color))
    batch.append(((a, c, b), color * .74))


def _leaf_blade(batch, start, end, width, color, arch=0.0):
    direction = end - start
    lateral = np.cross(direction, (0.0, 1.0, 0.0))
    norm = np.linalg.norm(lateral)
    if norm <= 1e-10:
        return
    lateral *= width / norm
    middle = start + direction * .43 + np.array((0, arch, 0))
    keel = middle + np.array((0, width * .28, 0))
    left, right = middle + lateral, middle - lateral
    _ribbon_triangle(batch, start, left, keel, color * .86)
    _ribbon_triangle(batch, left, end, keel, color)
    _ribbon_triangle(batch, start, keel, right, color * .76)
    _ribbon_triangle(batch, right, keel, end, color * .91)


def _leaf_mesh(batch):
    positions = np.asarray([triangle for triangle, _ in batch], dtype=np.float32)
    colors = np.asarray([color for _, color in batch], dtype=np.float32)
    normals = np.cross(positions[:, 1] - positions[:, 0], positions[:, 2] - positions[:, 0])
    sizes = np.linalg.norm(normals, axis=1)
    keep = sizes > 1e-9
    return (positions[keep].reshape(-1, 3),
            np.repeat(normals[keep] / sizes[keep, None], 3, axis=0),
            np.clip(np.repeat(colors[keep], 3, axis=0), 0, 1))


def _palm(meshes, foliage, base, size, rng):
    phase = rng.uniform(0, 2 * math.pi)
    sway = np.array([math.cos(phase), 0.0, math.sin(phase)]) * size * rng.uniform(.13, .32)
    height = size * rng.uniform(.85, 1.1)
    bark = _hex('#9b7955')
    cream = _hex('#bca17c')
    green = tuple(_hex(color) for color in ('#288537', '#3d9b40', '#68ad45', '#529144', '#2d6c35'))

    def stem(u, v):
        angle = u * 2 * math.pi
        thickness = size * (.039 - .021 * v + .019 * (1 - v) ** 13)
        return (base + sway * v ** 1.72 +
                np.array([math.cos(angle) * thickness, height * v, math.sin(angle) * thickness]))

    def stem_color(u, v):
        rings = .22 + .17 * math.cos(40 * math.pi * v)
        return _shade(_blend(bark, cream, rings), .89 + .09 * math.cos(u * 15 * math.pi + phase))

    _add(meshes, _mesh_from_fn(stem, nu=9, nv=22, color_fn=stem_color))
    crown = base + sway + np.array([0, height, 0])
    for branch in range(10):
        az = phase + 2.399963 * branch + rng.uniform(-.17, .17)
        radial = np.array([math.cos(az), 0, math.sin(az)])
        side = np.array([-radial[2], 0, radial[0]])
        length = size * rng.uniform(.52, .78) * (1 - .038 * branch)
        uplift = size * rng.uniform(.18, .35) * (.55 + .07 * branch)
        drop = size * rng.uniform(.13, .30) * (1 - .064 * branch)
        col = green[(branch + int(phase * 2)) % len(green)]

        def spine(t):
            return crown + radial * (length*t) + np.array([0, uplift * math.sin(math.pi*t*.87) - drop*t*t, 0])

        for t in (.20, .30, .40, .50, .60, .70, .80, .89):
            taper = math.sin(math.pi * t) ** .68
            point = spine(t)
            for sign in (-1, 1):
                tip = (spine(min(.995, t + .13)) + side * (sign * length * .265 * taper) -
                       np.array([0, size * (.035 + .072 * t) * taper, 0]))
                _leaf_blade(foliage, point, tip, length * .041 * taper,
                            _shade(col, rng.uniform(.94, 1.12)), size * .019)
        for t0, t1 in ((0, .24), (.24, .48), (.48, .72), (.72, 1)):
            _leaf_blade(foliage, spine(t0), spine(t1),
                        length * .022 * (1 - .75 * t0), _blend(col, cream, .23))


def _undergrowth(batch, base, size, rng, flowers=None):
    leaves = tuple(_hex(color) for color in ('#477b39', '#5a923b', '#64ab47', '#306b39', '#7cae45'))
    for i in range(9):
        az = i * 2.399963 + rng.uniform(-.3, .3)
        direction = np.array((math.cos(az), 0, math.sin(az)))
        origin = base + direction * size * rng.uniform(.04, .18)
        middle = origin + direction * size * .37 + np.array([0, size*rng.uniform(.31, .75), 0])
        tip = middle + direction * size * rng.uniform(.30, .69) - np.array([0, size*.16, 0])
        color = leaves[i % len(leaves)]
        _leaf_blade(batch, origin, middle, size*.19, color, size*.045)
        _leaf_blade(batch, middle, tip, size*.16, color, size*.035)
        if flowers is not None and i % 2 == 0:
            heart = middle + np.array([0, size*.09, 0])
            _leaf_blade(batch, origin, heart, size*.025, leaves[0])
            for petal in range(5):
                p = 2 * math.pi * petal / 5 + az
                end = heart + size * np.array([.22*math.cos(p), .065, .22*math.sin(p)])
                _leaf_blade(batch, heart, end, size*.102, _shade(flowers, .76+.06*petal), size*.02)


def island_meshes(color_hex: str, seed: int = 0, kind: str = 'note',
                  structure: str = 'none', content_len: int = 0):
    """Produce the unit island; the renderer applies size growth once."""
    rng = np.random.default_rng(seed)
    sand = _blend(_hex('#ffeecc'), _hex(color_hex), .30)
    wet_sand = _blend(sand, _hex('#a2b3a5'), .42)
    rock = _hex('#788887')
    clay = _hex('#a99b84')
    tidal_rock = _hex('#83a89c')
    fern = _hex('#82ae58')

    is_catalog = kind == 'catalog'
    detail = landmark_detail(content_len)
    meadow = _blend(_hex(CATALOG_MEADOW), _hex('#3f843f'), .75)
    slate = _blend(_hex(CATALOG_STONE), rock, .60)
    phase = (seed % 1009) / 1009 * 2 * math.pi
    pi = math.pi
    radius = .982 if is_catalog else .91
    exponent = .74 if is_catalog else .69
    summit = .340
    meshes = []

    def wobble(ang):
        # Three headlands, smaller erosion and a wide calm cove to the south.
        shape = (.98 + .105*math.cos(2*ang+.7*phase) + .081*math.cos(3*ang+phase)
                 + .035*math.sin(5*ang-phase) + .013*math.cos(9*ang+1.6*phase))
        if is_catalog and math.sin(ang) > .86:
            shape = _blend(shape, .93 + .07*math.sin(ang), _smooth(.86,.99,math.sin(ang)))
        return shape

    def surface(ang, v, r):
        if is_catalog:
            # One gently sloping beach, a distinctive steep bluff, then a
            # second low shelf tapering into an engineered level summit.
            y = float(np.interp(v, (0,.055,.14,.21,.25,.32,.38,.55,1),
                                 (-.026,.004,.041,.070,.135,.188,.236,summit,summit)))
            relief = math.sin(4*ang+phase)*.021 + math.cos(8*ang+v*12)*.009
            y += relief * math.sin(pi*v)**.66 * (1-_smooth(.36,.63,v))
            return _blend(summit, y, _smooth(.575,.71,r))
        y = float(np.interp(v, (0,.060,.19,.25,.32,.42,.55,.72,1),
                             (-.023,.003,.038,.068,.116,.154,.211,.240,.263)))
        hills = .021*math.sin(3*ang-2*phase+2*v)+.023*math.cos(6*ang+v*16)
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
        if contour < .059:
            return _shade(_blend(tidal_rock, wet_sand, _smooth(.005,.059,contour)),1+grit)
        if contour < .248:
            beach = _blend(wet_sand,sand,_smooth(.052,.126,contour))
            # Broken shells/small stones in a narrow high-water line.
            return _shade(beach,1+grit + .05*math.cos(61*a+90*v))
        if contour < .363:
            # Clearly separated rock strata, jagged interrupted seams.
            band = v*73 + .33*math.sin(3*a+phase) + .24*math.cos(10*a)
            layer = .5+.5*math.sin(band)
            color = _blend(slate if is_catalog else rock,clay, .18+.42*layer)
            cove = _smooth(.76,.97, math.sin(a)) if is_catalog else 0
            cliff = _shade(_blend(color, sand*.94, cove*.64), .99 + .09*math.cos(band*2)+grit)
            # Pockets of beach behind the wrack line and low scrub between rocks.
            shore = _smooth(.235,.31,contour) * (.57+.43*math.cos(2*a+phase)**2)
            return _blend(_shade(sand, .98+grit), cliff, shore)
        shrubs = .49 + .26*math.sin(6*a+v*19+phase) + .18*math.cos(10*a-v*26)
        grassy = _blend(meadow*.78, fern,shrubs*.58)
        if is_catalog:
            return _shade(grassy,.99+grit)
        dirt = _blend(sand*.77,rock*.85,_smooth(.47,.87,v))
        return _shade(_blend(dirt,grassy,.39+.47*shrubs),1+grit)

    reef_light = _hex('#c3d6b7')
    reef_deep = _hex('#578b87')
    reef_dark = _hex('#536c66')

    def shelf(u, v):
        a = u*2*pi
        ease = 1-v
        extension = .27 + .06*math.cos(2*a+phase) + .035*math.sin(5*a-phase)
        r = radius*wobble(a) + extension*ease
        scours = .009*math.sin(7*a-13*v) + .006*math.cos(13*a+22*v)
        y = surface(a,0,radius*wobble(a)) - .39*ease**2.05 + scours*math.sin(pi*v)
        return (r*math.cos(a), y, r*math.sin(a))

    def reef_color(u, v):
        a = u*2*pi
        patches = .55*math.sin(8*a+14*v+phase) + .24*math.cos(17*a-23*v) + .21*math.cos(27*a+35*v)
        color = _blend(reef_deep, reef_light, _smooth(.04,.75,v))
        color = _blend(color, reef_dark, .55*_smooth(.22,.74,patches)*math.sin(pi*v)**.40)
        return _blend(color, tidal_rock, _smooth(.85,1.0,v))

    land = _mesh_from_fn(dome, nu=100 if is_catalog else 68,
                         nv=32 if is_catalog else 26, color_fn=dome_color)
    underwater = _mesh_from_fn(shelf, nu=100 if is_catalog else 68, nv=8, color_fn=reef_color)
    land = tuple(np.concatenate((a,b),axis=0) for a,b in zip(land,underwater))
    if is_catalog:
        paved = _paving(ground,phase)
        land = tuple(np.concatenate((a,b),axis=0) for a,b in zip(land,paved))
    _add(meshes,land)

    # Rock clusters wash up through the shallows at irregular headlands.
    rock_count = 18 if is_catalog else 12
    for i in range(rock_count):
        a = 2*pi*(i+.6*rng.random())/rock_count + phase
        if is_catalog and math.sin(a) > .82:
            continue
        offshore = i % 3 != 0
        if offshore:
            x,y,z = shelf(a/(2*pi),rng.uniform(.26,.91))
        else:
            x,y,z = dome(a/(2*pi),rng.uniform(.12,.28))
        w = rng.uniform(.026,.079) if offshore else rng.uniform(.041,.107)
        h = w*rng.uniform(.65,1.47)
        offset = rng.uniform(0,2*pi)
        col = _shade(slate if is_catalog else rock,rng.uniform(.76,1.13))

        def stone(u,t):
            b = u*2*pi
            wobbled = w*(1-t*t)*(1+.23*math.cos(3*b+offset)+.12*math.sin(5*b))
            return np.array([x+wobbled*math.cos(b)+.19*w*t,y-.022+h*t,
                             z+.80*wobbled*math.sin(b)-.14*w*t])

        _add(meshes,_mesh_from_fn(stone,nu=11,nv=5,
                                  color_fn=lambda u,t: _shade(col,.78+.31*t+.09*math.sin(4*pi*u))))

    if is_catalog and structure and structure != 'none':
        meshes.extend(make_structure(structure,base_y=summit+.016,scale=.90,richness=detail))

    foliage = []
    palms = vegetation_count(content_len, kind) + (9 if is_catalog else 8)
    bases = []
    for i in range(palms * 7):
        a = i * 2.399963 + phase + rng.uniform(-.21,.21)
        v = rng.uniform(.25,.42) if is_catalog else rng.uniform(.28,.65)
        base = dome(a/(2*pi), v)
        x, y, z = base
        if is_catalog and (math.hypot(x,z) < .56 or (z > .43 and abs(x) < .205)):
            continue
        if any(math.hypot(x-x0,z-z0) < .115 for x0,z0 in bases):
            continue
        bases.append((x,z))
        size = rng.uniform(.21,.41) if is_catalog else rng.uniform(.29,.50)
        _palm(meshes, foliage, base - np.array([0,.007,0]), size, rng)
        if len(bases) >= palms:
            break

    flowers = tuple(_hex(c) for c in ('#ec6549', '#ec9c57', '#e7cc69', '#e9a1aa', '#f9ecc7'))
    for i in range(57 if is_catalog else 38):
        a = i*2.399963 + phase + rng.uniform(-.22,.22)
        v = rng.uniform(.25,.49) if is_catalog else rng.uniform(.22,.77)
        base = dome(a/(2*pi),v)
        x,y,z = base
        if is_catalog and (math.hypot(x,z) < .50 or (z > .43 and abs(x) < .151)):
            continue
        size = rng.uniform(.032,.086)
        _undergrowth(foliage, base, size, rng,
                     flowers[(i+seed)%len(flowers)] if i % 4 == 0 else None)
    if foliage:
        _add(meshes, _leaf_mesh(foliage))

    return meshes
