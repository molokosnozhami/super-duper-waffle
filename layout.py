"""Deterministic placement helpers for archipelagos.

Islands of one directory are packed around that directory's centre, while the
directory centres themselves are spread around a wide ring.  This keeps notes
from the same archipelago visibly close together and different archipelagos
clearly separated.
"""
from __future__ import annotations

import math

GOLDEN_ANGLE = math.pi * (3.0 - math.sqrt(5.0))


def folder_names(store):
    return [''] + store.folders()


def centres(names):
    """Map archipelago names to ring centres, with the root first if alone."""
    names = list(names) or ['']
    if len(names) == 1:
        return {names[0]: (0.0, 0.0)}
    radius = 13.0 + 6.5 * len(names) ** 0.82
    return {
        name: (radius * math.cos(2 * math.pi * index / len(names)),
               radius * math.sin(2 * math.pi * index / len(names)))
        for index, name in enumerate(names)
    }


def centre_for(store, folder=''):
    return centres(folder_names(store)).get(folder or '', (0.0, 0.0))


def spiral(index, spacing=6.5):
    if index <= 0:
        return 0.0, 0.0
    radius = spacing * math.sqrt(index)
    angle = index * GOLDEN_ANGLE
    return radius * math.cos(angle), radius * math.sin(angle)


def free_spot(store, folder='', spacing=6.5):
    """Find a free position inside an archipelago's cluster."""
    folder = folder or ''
    cx, cz = centre_for(store, folder)
    peers = sum(1 for note in store.islands
                if (note.get('folder') or '') == folder)
    for index in range(peers, peers + 240):
        dx, dz = spiral(index, spacing)
        x, z = cx + dx, cz + dz
        if all(math.hypot(x - note['x'], z - note['z']) >= spacing * 0.85
               for note in store.islands):
            return float(x), float(z)
    return float(cx), float(cz)


def arrange(store):
    """Rearrange every island into its archipelago; return how many moved."""
    names = folder_names(store)
    layout = centres(names)
    groups = {}
    for note in sorted(store.islands,
                       key=lambda n: (n.get('folder') or '', n.get('created', 0))):
        groups.setdefault(note.get('folder') or '', []).append(note)
    moved = 0
    for folder, notes in groups.items():
        # Catalog is the heart of the archipelago: always at the centre.
        catalogs = [n for n in notes if n.get('kind') == 'catalog']
        others = [n for n in notes if n.get('kind') != 'catalog']
        catalogs.sort(key=lambda n: n.get('created', 0))
        others.sort(key=lambda n: n.get('created', 0))
        ordered = catalogs + others
        cx, cz = layout.get(folder, (0.0, 0.0))
        # If there are multiple catalogs (legacy), keep first in centre.
        other_index = 0
        for pos, note in enumerate(ordered):
            if note.get('kind') == 'catalog' and pos == 0:
                x, z = cx, cz
            else:
                other_index += 1
                dx, dz = spiral(other_index)
                x, z = cx + dx, cz + dz
            if abs(note.get('x', 0.0) - x) > 1e-6 or abs(note.get('z', 0.0) - z) > 1e-6:
                store.update(note['id'], x=float(x), z=float(z))
                moved += 1
    return moved
