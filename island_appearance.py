"""Shared, dependency-free island sizing and vegetation for the two maps."""

CATALOG_MULTIPLIER = 2.5
CATALOG_MEADOW = '#60856c'
CATALOG_STONE = '#536765'
CATALOG_PATH = '#d1be92'


def island_growth(content_len: int) -> float:
    """Linear scale: each 1,000 Unicode Markdown characters adds 5%."""
    return 1.0 + 0.05 * max(0, content_len) / 1000


def island_scale(content_len: int, kind: str = 'note', base: float = 1.15) -> float:
    return base * island_growth(content_len) * (CATALOG_MULTIPLIER if kind == 'catalog' else 1)


def folder_character_totals(notes):
    """Sum Markdown bodies in each archipelago, including its catalog once."""
    totals = {}
    for note in notes:
        folder = note.get('folder') or ''
        totals[folder] = totals.get(folder, 0) + len(note.get('content', ''))
    return totals


def island_content_length(note, folder_chars=None):
    own = len(note.get('content', ''))
    if note.get('kind') == 'catalog' and folder_chars is not None:
        return folder_chars.get(note.get('folder') or '', own)
    return own


def vegetation_count(content_len, kind='note'):
    """Density grows with written content; the number of meshes stays bounded.

    Accessories also inherit the continuous world scale, including between
    successive whole plants. Limit instances, not the size of the island.
    """
    base, maximum = (8, 24) if kind == 'catalog' else (4, 16)
    return min(maximum, int(base * island_growth(content_len) + 0.5))



def landmark_detail(content_len):
    """One more decorative tier per thousand characters, up to five tiers."""
    return min(5, max(0, content_len) // 1000)
