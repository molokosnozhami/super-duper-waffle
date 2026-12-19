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
    """Place a new blank note, accounting for where its hub will move."""
    from island_appearance import folder_character_totals

    folder = folder or ''
    hub = store.folder_catalog(folder)
    others = [note for note in store.islands if note is not hub]
    peers = [note for note in others if (note.get('folder') or '') == folder]
    totals = folder_character_totals(store.islands)
    occupied = [(note, radius(note, totals)) for note in others]
    new = {'folder': folder, 'content': '', 'kind': 'note'}
    new_radius = radius(new, totals)
    hub_radius = radius(hub, totals) if hub else 0.0
    cx, cz = (hub['x'], hub['z']) if hub else centre_for(store, folder)

    candidates = []
    if hub is not None and len(peers) == 1:
        peer = peers[0]
        dx, dz = cx - peer['x'], cz - peer['z']
        length = math.hypot(dx, dz)
        if length == 0:
            dx, dz, length = 1.0, 0.0, 1.0
        # Try a reflection about the current hub, stretching only when
        # necessary to clear both shores around the midpoint.
        distance = max(2 * length, 2 * (hub_radius + max(new_radius, radius(peer, totals)) + 1.0))
        candidates.append((peer['x'] + dx * distance / length, peer['z'] + dz * distance / length))
    step = max(spacing, new_radius + 1.0, hub_radius + new_radius + 1.0)
    for index in range(len(peers) + bool(hub), len(peers) + bool(hub) + 240):
        dx, dz = spiral(index, step)
        candidates.append((cx + dx, cz + dz))
    # Deterministic escape route if everything in the local spiral is packed.
    edge = max((math.hypot(note['x'] - cx, note['z'] - cz) + reach
                for note, reach in occupied), default=0.0)
    far = (len(peers) + 1) * (2 * edge + 2 * (hub_radius + new_radius + 1.0))
    candidates.append((cx + far, cz))

    safe_fallback = candidates[-1]
    best_hub_gap = -math.inf
    for x, z in candidates:
        if any(math.hypot(x - note['x'], z - note['z']) < new_radius + reach + 1.0
               for note, reach in occupied):
            continue
        if hub is None:
            return float(x), float(z)
        hx, hz = catalogue_position(hub, peers + [{**new, 'x': x, 'z': z}])
        if math.hypot(x - hx, z - hz) < new_radius + hub_radius + 1.0 - 1e-8:
            continue
        gap = min((math.hypot(hx - note['x'], hz - note['z']) - hub_radius - reach
                   for note, reach in occupied), default=math.inf)
        if gap >= 1.0 - 1e-8:
            return float(x), float(z)
        if gap > best_hub_gap:
            safe_fallback, best_hub_gap = (x, z), gap
    return tuple(map(float, safe_fallback))


def radius(note, totals):
    from island_appearance import island_content_length, island_scale

    return 1.15 * island_scale(island_content_length(note, totals),
                               note.get('kind', 'note'), base=2.1)


def catalogue_position(hub, peers):
    if not peers:
        return hub['x'], hub['z']
    if len(peers) == 1:
        # A centroid for one peer would put both islands on top of each other.
        # Keep the hub at least one shore-to-shore gap from that island.
        other = peers[0]
        totals = {(hub.get('folder') or ''): len(hub['content']) + len(other['content'])}
        reach = radius(hub, totals) + radius(other, totals) + 1.0
        dx, dz = hub['x'] - other['x'], hub['z'] - other['z']
        length = math.hypot(dx, dz)
        if length >= reach - 1e-8:
            return hub['x'], hub['z']
        if not length:
            return other['x'] - reach, other['z']
        return other['x'] + dx * reach / length, other['z'] + dz * reach / length
    # Divide before summing so even very large finite coordinates stay finite.
    count = len(peers)
    return (math.fsum(note['x'] / count for note in peers),
            math.fsum(note['z'] / count for note in peers))


def arrange(store):
    """Pack clusters around their hub without overlapping shores."""
    from island_appearance import folder_character_totals

    totals = folder_character_totals(store.islands)
    groups = {}
    for note in sorted(store.islands, key=lambda n: (n['created'], n['id'])):
        groups.setdefault(note.get('folder') or '', []).append(note)
    specs = {}
    width = 0.0
    for folder, notes in groups.items():
        hub = store.folder_catalog(folder)
        peers = [note for note in notes if note is not hub]
        outside = max((radius(note, totals) for note in peers), default=0.0)
        hub_radius = radius(hub, totals) if hub else 0.0
        ring = 0.0
        if peers and (hub or len(peers) > 1):
            ring = hub_radius + outside + 1.0 if hub else 0.0
            if len(peers) > 1:
                ring = max(ring, (2 * outside + 1.0) / (2 * math.sin(math.pi / len(peers))))
        specs[folder] = (hub, peers, ring)
        width = max(width, hub_radius, ring + outside)
    names = folder_names(store)
    if len(names) == 1:
        destinations = {names[0]: (0.0, 0.0)}
    else:
        separation = (2 * width + 3.0) / (2 * math.sin(math.pi / len(names)))
        base = 13.0 + 6.5 * len(names) ** 0.82
        destinations = {name: (x * max(1.0, separation / base), z * max(1.0, separation / base))
                        for name, (x, z) in centres(names).items()}
    previous = {note['id']: (note['x'], note['z']) for note in store.islands}
    for folder, (hub, peers, ring) in specs.items():
        cx, cz = destinations.get(folder, (0.0, 0.0))
        for index, note in enumerate(peers):
            angle = 2 * math.pi * index / len(peers)
            x, z = cx + ring * math.cos(angle), cz + ring * math.sin(angle)
            if abs(note['x'] - x) > 1e-7 or abs(note['z'] - z) > 1e-7:
                store.update(note['id'], x=x, z=z)
        if hub is not None:
            store.update(hub['id'], x=cx, z=cz)
    return sum(math.hypot(note['x'] - previous[note['id']][0],
                          note['z'] - previous[note['id']][1]) > 1e-7
               for note in store.islands)
