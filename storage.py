"""One Markdown file per island, grouped into real archipelago folders.

Each archipelago has its own directory of independent Markdown files.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
import uuid

from markdown_notes import decode, encode

def _folder_center(folder, names):
    # local copy to avoid circular import with layout.py
    import math
    names = list(names) or ['']
    if len(names) == 1:
        return (0.0, 0.0)
    radius = 13.0 + 6.5 * len(names) ** 0.82
    try:
        index = names.index(folder)
    except ValueError:
        index = len(names)
    angle = 2 * math.pi * index / max(len(names), 1)
    return (radius * math.cos(angle), radius * math.sin(angle))

# Soft pastel sand shades.  The colour belongs to the whole archipelago.
PASTELS = [
    '#f6e7c1',  # vanilla
    '#f4dcc9',  # peach
    '#f2d9df',  # rose quartz
    '#eadff5',  # lavender
    '#dbe8f4',  # powder blue
    '#dcefdd',  # mint
    '#f0e6c8',  # buttermilk
    '#e9ddf0',  # lilac
    '#f5e0c8',  # apricot
    '#d9e8e4',  # sea glass
]
PALETTE = PASTELS
KINDS = ('note', 'catalog')
STRUCTURES = ('none', 'manor', 'izba', 'castle', 'tower', 'skyscraper', 'lenin')
STRUCTURE_LABELS = {
    'none': 'Без постройки',
    'manor': 'Усадьба',
    'izba': 'Изба',
    'castle': 'Замок',
    'tower': 'Башня',
    'skyscraper': 'Небоскрёб',
    'lenin': 'Статуя В. И. Ленина',
}
# color is kept only for legacy metadata; archipelago colour is the source of truth.
EDITABLE = {'title', 'content', 'color', 'x', 'z', 'folder', 'parent', 'kind', 'structure'}
FOLDER_MAX = 64
FOLDER_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
COLOR_RE = re.compile(r'#[0-9a-fA-F]{6}')
ID_RE = re.compile(r'[A-Za-z0-9_-]{1,80}')
NOTE_SUFFIX = '.note'
PRESERVED_ASSETS = '.deleted-note-assets'


def atomic_write(path, text):
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def normalise_folder(value):
    """Return a safe POSIX-style relative folder name ('' means the root)."""
    if value is None:
        return ''
    if not isinstance(value, str):
        raise ValueError('invalid folder name')
    value = value.replace('\\', '/').strip().strip('/')
    if not value:
        return ''
    if len(value) > 160:
        raise ValueError('folder path is too long')
    parts = []
    for part in value.split('/'):
        if not part:
            continue
        if (part in ('.', '..') or part.startswith('.') or part != part.strip()
                or len(part) > FOLDER_MAX or FOLDER_BAD.search(part)
                or part.endswith('.')):
            raise ValueError(f'invalid folder name: {part!r}')
        parts.append(part)
    return '/'.join(parts)


def _preserved_assets(directory):
    primary = directory / (directory.name.removesuffix(NOTE_SUFFIX) + '.md')
    return (directory / PRESERVED_ASSETS).is_file() and not primary.exists()


class Store:
    def __init__(self, path=None):
        base = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
        self.dir = Path(path) if path is not None else base / 'ocean-notes'
        self.notes_dir = self.dir / 'notes'
        self.file = self.dir / 'islands.json'
        self.marker = self.dir / '.markdown-v1'
        self.directory_marker = self.dir / '.note-directories-v1'
        self.flat_marker = self.dir / '.archipelago-markdown-v1'
        self.colors_file = self.dir / 'archipelagos.json'
        self.first_run = not (self.marker.exists() or self.file.exists() or
                              any(self.notes_dir.rglob('*.md')))
        self.islands = []
        self.folder_colors = {}
        self.folder_structures = {}
        self._paths = {}
        self._note_dirs = set()
        self.load()

    # ---------------- paths & validation ----------------
    def _archipelago_path(self, folder):
        folder = normalise_folder(folder)
        base = self.notes_dir
        for part in folder.split('/') if folder else ():
            base /= part
            if (base in self._note_dirs or base.is_symlink() or _preserved_assets(base)):
                raise ValueError(f'invalid archipelago location: {folder!r}')
        if self.notes_dir.is_symlink():
            raise ValueError('the notes directory must not be a symbolic link')
        return base

    def _path(self, iid, folder=''):
        if not isinstance(iid, str) or not ID_RE.fullmatch(iid):
            raise ValueError(f'invalid island ID: {iid!r}')
        path = self._archipelago_path(folder) / f'{iid}.md'
        if path.is_symlink():
            raise ValueError(f'invalid symbolic link for island: {iid!r}')
        return path

    @staticmethod
    def _assets_at(directory, iid):
        base = directory / '.assets'
        path = base / iid
        if base.is_symlink() or path.is_symlink():
            raise ValueError('symbolic links are not supported for attachments')
        return path

    def attachment_directory(self, iid):
        return self._assets_at(self.note_directory(iid), iid)

    def note_directory(self, iid, folder=None):
        """Existing note directory, or its intended location in a given folder."""
        if folder is None and isinstance(iid, str) and iid in self._paths:
            return self._paths[iid].parent
        return self._path(iid, folder or '').parent

    def _validate(self, note):
        self._path(note['id'], note.get('folder', ''))
        if (not all(isinstance(note[key], str) for key in ('title', 'content', 'color')) or
                not COLOR_RE.fullmatch(note['color']) or
                not all(type(note[key]) in (int, float) and math.isfinite(note[key])
                        for key in ('x', 'z', 'created', 'modified'))):
            raise ValueError('invalid island metadata')
        parent = note.get('parent', '')
        if parent and (not isinstance(parent, str) or not ID_RE.fullmatch(parent)):
            raise ValueError(f'invalid parent ID: {parent!r}')
        if note.get('kind', 'note') not in KINDS:
            raise ValueError(f'invalid note kind: {note.get("kind")!r}')
        structure = note.get('structure', 'none')
        if structure not in STRUCTURES:
            raise ValueError(f'invalid structure: {structure!r}')

    # ---------------- archipelago metadata ----------------
    def _load_colors(self):
        self.folder_colors = {}
        self.folder_structures = {}
        try:
            raw = json.loads(self.colors_file.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return
        if not isinstance(raw, dict):
            raise ValueError('archipelagos.json must contain an object')
        # Legacy format: {"Folder": "#aabbcc"}
        simple = all(isinstance(v, str) for v in raw.values())
        for key, value in raw.items():
            if not isinstance(key, str):
                raise ValueError('invalid archipelago entry')
            folder = normalise_folder(key)
            if simple:
                if not isinstance(value, str) or not COLOR_RE.fullmatch(value):
                    raise ValueError('invalid archipelago colour entry')
                self.folder_colors[folder] = value
            else:
                if not isinstance(value, dict):
                    raise ValueError('invalid archipelago entry')
                color = value.get('color')
                if not isinstance(color, str) or not COLOR_RE.fullmatch(color):
                    raise ValueError('invalid archipelago colour entry')
                self.folder_colors[folder] = color
                structure = value.get('structure', 'none')
                if structure not in STRUCTURES:
                    raise ValueError('invalid archipelago structure')
                self.folder_structures[folder] = structure

    def _save_colors(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        data = {}
        for name in sorted(set(self.folder_colors) | set(self.folder_structures)):
            color = self.folder_colors.get(name, PASTELS[0])
            entry = {'color': color}
            structure = self.folder_structures.get(name, 'none')
            if structure and structure != 'none':
                entry['structure'] = structure
            data[name] = entry
        atomic_write(self.colors_file, json.dumps(data, ensure_ascii=False, indent=2) + '\n')

    def _ensure_colors(self):
        """Give every known archipelago a stable pastel colour."""
        names = [''] + self.folders()
        changed = False
        for index, name in enumerate(names):
            if name not in self.folder_colors:
                self.folder_colors[name] = PASTELS[index % len(PASTELS)]
                changed = True
        if changed:
            try:
                self._save_colors()
            except OSError:
                # A read-only data directory must not make the notes unreadable.
                pass

    def folders(self):
        """Sorted archipelago names, excluding the root ('')."""
        found = set()
        if self.notes_dir.exists():
            for dirpath, dirnames, _filenames in os.walk(self.notes_dir):
                dirnames[:] = sorted(d for d in dirnames if not d.startswith('.')
                                     and Path(dirpath, d) not in self._note_dirs
                                     and not Path(dirpath, d).is_symlink()
                                     and not _preserved_assets(Path(dirpath, d)))
                rel = Path(dirpath).relative_to(self.notes_dir)
                if rel != Path('.'):
                    found.add(rel.as_posix())
        for note in self.islands:
            folder = normalise_folder(note.get('folder', ''))
            if folder:
                found.add(folder)
        return sorted(found)

    def folder_color(self, folder=''):
        folder = normalise_folder(folder)
        if folder not in self.folder_colors:
            self._ensure_colors()
        return self.folder_colors.get(folder, PASTELS[0])

    def set_folder_color(self, folder, color):
        folder = normalise_folder(folder)
        if not isinstance(color, str) or not COLOR_RE.fullmatch(color):
            raise ValueError(f'invalid colour: {color!r}')
        self.folder_colors[folder] = color
        self._save_colors()
        # Keep every island in the archipelago painted with the archipelago sand.
        for note in self.islands:
            if (note.get('folder') or '') == folder and note.get('color') != color:
                note['color'] = color
                try:
                    self._write(note)
                except OSError:
                    pass
        return color

    def folder_structure(self, folder=''):
        folder = normalise_folder(folder)
        return self.folder_structures.get(folder, 'none')

    def set_folder_structure(self, folder, structure):
        folder = normalise_folder(folder)
        if structure not in STRUCTURES:
            raise ValueError(f'invalid structure: {structure!r}')
        self.folder_structures[folder] = structure
        self._save_colors()
        return structure

    def create_folder(self, name, color=None, structure='none'):
        folder = normalise_folder(name)
        if not folder:
            raise ValueError('folder name is empty')
        self._archipelago_path(folder).mkdir(parents=True, exist_ok=True)
        if color is not None:
            self.set_folder_color(folder, color)
        else:
            self.folder_color(folder)
        if structure and structure != 'none':
            self.set_folder_structure(folder, structure)
        # Every archipelago must have its own catalog island in the centre.
        if not self.folder_catalog(folder):
            names = [''] + self.folders()
            cx, cz = _folder_center(folder, names)
            self.add(title=folder, content='', x=cx, z=cz, folder=folder,
                     kind='catalog', structure=self.folder_structure(folder))
        return folder

    def folder_catalog(self, folder=''):
        folder = normalise_folder(folder)
        catalogs = (note for note in self.islands
                    if (note.get('folder') or '') == folder and note.get('kind') == 'catalog')
        return min(catalogs, key=lambda n: (n['created'], n['id']), default=None)

    def recenter_catalog(self, folder=''):
        from layout import catalogue_position

        hub = self.folder_catalog(folder)
        if hub is None:
            return
        peers = [note for note in self.islands if note is not hub
                 and (note.get('folder') or '') == folder]
        x, z = catalogue_position(hub, peers)
        if not (abs(hub['x'] - x) <= 1e-8 and abs(hub['z'] - z) <= 1e-8):
            # Geography is derived metadata, not an edit to the note.
            self._write({**hub, 'x': x, 'z': z})
            hub.update(x=x, z=z)

    def ensure_folder_catalog(self, folder=''):
        folder = normalise_folder(folder)
        if not folder:
            return None
        note = self.folder_catalog(folder)
        if note is None:
            note = self.add(title=folder, content='', folder=folder, kind='catalog',
                            structure=self.folder_structure(folder))
        return note

    # ---------------- loading ----------------
    def load(self):
        try:
            self._archipelago_path('')
            legacy = []
            if not self.marker.exists() and self.file.exists():
                legacy = json.loads(self.file.read_text(encoding='utf-8'))['islands']
            for note in legacy:
                self._validate(note)
            self._load_colors()
            islands = []
            paths = {}
            note_dirs = set()
            # Before the first completed migration, the old folder metadata
            # distinguishes an archipelago named "id.note" from a migrated note.
            migrated = self.directory_marker.exists()
            for dirpath, dirnames, filenames in os.walk(self.notes_dir):
                directory = Path(dirpath)
                dirnames[:] = sorted(d for d in dirnames if not d.startswith('.')
                                     and not (directory / d).is_symlink()
                                     and not _preserved_assets(directory / d))
                rel = directory.relative_to(self.notes_dir)
                named_id = directory.name.removesuffix(NOTE_SUFFIX)
                container = (not self.flat_marker.exists() and rel != Path('.') and directory.name.endswith(NOTE_SUFFIX)
                             and bool(ID_RE.fullmatch(named_id))
                             and f'{named_id}.md' in filenames)
                if container:
                    canonical = directory / f'{named_id}.md'
                    if canonical.is_symlink():
                        raise ValueError(f'{canonical}: symbolic links are not supported')
                    folder = rel.parent.as_posix() if rel.parent != Path('.') else ''
                    belongs_to_directory = migrated
                    if not migrated:
                        with canonical.open(encoding='utf-8', newline='') as source:
                            metadata = decode(source.read().replace('\r\n', '\n'))
                        belongs_to_directory = normalise_folder(metadata.get('folder', '')) == folder
                    if belongs_to_directory:
                        note_dirs.add(directory)
                        dirnames[:] = []
                        filenames = [canonical.name]
                    else:
                        container = False
                if not container:
                    folder = rel.as_posix() if rel != Path('.') else ''
                for name in sorted(filenames):
                    if name.startswith('.') or not name.endswith('.md'):
                        continue
                    path = directory / name
                    try:
                        if path.is_symlink():
                            raise ValueError('symbolic links are not supported')
                        with path.open(encoding='utf-8', newline='') as source:
                            note = {**decode(source.read().replace('\r\n', '\n')), 'id': path.stem}
                        if folder:
                            note['folder'] = folder
                        else:
                            note.pop('folder', None)
                        self._validate(note)
                    except (ValueError, KeyError, TypeError) as exc:
                        raise ValueError(f'{path}: {exc}') from exc
                    if path.stem in paths:
                        raise ValueError(f'duplicate island ID: {path.stem}')
                    paths[path.stem] = path
                    islands.append(note)

            self.notes_dir.mkdir(parents=True, exist_ok=True)
            self._note_dirs = note_dirs
            self._paths = paths
            for note in islands:
                iid = note['id']
                source = paths[iid]
                destination = self._path(iid, note.get('folder', ''))
                if source == destination:
                    continue
                if destination.exists():
                    raise FileExistsError(destination)
                old_assets = source.parent / 'assets'
                new_assets = self._assets_at(destination.parent, iid)
                self._copy_assets(old_assets, new_assets)
                # Rebase actual Markdown links without editing code examples.
                from markdown_preview import rebase_legacy_assets
                content = rebase_legacy_assets(note['content'], iid)
                if content != note['content']:
                    atomic_write(source, encode({**note, 'content': content}))
                    note['content'] = content
                # Preserve unrecognised sidecar files rather than deleting them.
                saved = source.parent / PRESERVED_ASSETS
                atomic_write(saved, '1\n')
                source.rename(destination)
                paths[iid] = destination
                if old_assets.is_dir() and not old_assets.is_symlink():
                    shutil.rmtree(old_assets)
                try:
                    if not any(item != saved for item in source.parent.iterdir()):
                        saved.unlink()
                        source.parent.rmdir()
                except OSError:
                    pass
            for note in legacy:
                if note['id'] not in paths:
                    self._write(note)
                    islands.append(note)
            if not self.marker.exists():
                atomic_write(self.marker, '1\n')
            if not self.flat_marker.exists():
                atomic_write(self.flat_marker, '1\n')
            self.islands = islands
            for note in islands:
                content = self._upgrade_legacy_images(note)
                if content != note['content']:
                    self._write({**note, 'content': content})
                    note['content'] = content
            self._ensure_colors()
            for folder in dict.fromkeys(note.get('folder') or '' for note in self.islands):
                try:
                    self.recenter_catalog(folder)
                except OSError:
                    pass  # Keep a read-only notebook usable.
            # Normalise: sand colour belongs to the archipelago, not the island.
            dirty = []
            for note in self.islands:
                color = self.folder_color(note.get('folder', ''))
                if note.get('color') != color:
                    note['color'] = color
                    dirty.append(note)
                if note.get('kind') != 'catalog' and note.get('structure', 'none') != 'none':
                    note['structure'] = 'none'
                    dirty.append(note)
            for note in dirty:
                try:
                    self._write(note)
                except OSError:
                    pass
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise OSError(f'Could not load notes from {self.dir}: {exc}') from exc

    def _upgrade_legacy_images(self, note):
        """Keep images inserted by older versions working after the note moves."""
        iid = note['id']
        source_dir = self.dir / 'attachments' / iid
        if not source_dir.is_dir() or source_dir.is_symlink() or source_dir.parent.is_symlink():
            return note['content']
        destinations = re.compile(
            r'(!\[[^\]\n]*\]\()(?:(?:\.\./)+)attachments/' + re.escape(iid)
            + r'/([0-9a-f]{20}\.(?:png|jpe?g|gif|bmp|webp))(?=\))')
        target_dir = self.attachment_directory(iid)

        def relocate(match):
            filename = match[2]
            source = source_dir / filename
            target = target_dir / filename
            if not source.is_file() or source.is_symlink():
                return match[0]
            if target_dir.is_symlink() or target.is_symlink():
                raise ValueError(f'{target}: symbolic links are not supported')
            target_dir.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                fd, temp = tempfile.mkstemp(dir=target_dir)
                try:
                    with os.fdopen(fd, 'wb') as destination, source.open('rb') as asset:
                        shutil.copyfileobj(asset, destination)
                        destination.flush()
                        os.fsync(destination.fileno())
                    os.replace(temp, target)
                finally:
                    Path(temp).unlink(missing_ok=True)
            return match[1] + f'.assets/{iid}/' + filename

        return destinations.sub(relocate, note['content'])

    @staticmethod
    def _copy_assets(source, destination):
        if source.is_symlink():
            raise ValueError(f'Unsupported attachment symlink: {source}')
        if not source.exists():
            return
        if not source.is_dir():
            raise ValueError(f'Attachments must be in a directory: {source}')
        for file in source.rglob('*'):
            target = destination / file.relative_to(source)
            if file.is_symlink() or target.is_symlink():
                raise ValueError('Symbolic links in attachments are not supported')
            if file.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            elif file.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists() and target.read_bytes() != file.read_bytes():
                    raise FileExistsError(target)
                if not target.exists():
                    fd, temp = tempfile.mkstemp(dir=target.parent)
                    try:
                        with os.fdopen(fd, 'wb') as out, file.open('rb') as asset:
                            shutil.copyfileobj(asset, out)
                            out.flush()
                            os.fsync(out.fileno())
                        os.replace(temp, target)
                    finally:
                        Path(temp).unlink(missing_ok=True)
            else:
                raise ValueError(f'Not a regular attachment: {file}')

    def _write(self, note, path=None):
        self._validate(note)
        path = path or self._path(note['id'], note.get('folder', ''))
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(path, encode(note))
        self._paths[note['id']] = path

    # ---------------- mutations ----------------
    def add(self, title='', content='', x=0.0, z=0.0, color=None,
            folder='', parent='', kind='note', structure='none'):
        folder = normalise_folder(folder)
        if kind not in KINDS:
            raise ValueError(f'invalid note kind: {kind!r}')
        if structure not in STRUCTURES:
            raise ValueError(f'invalid structure: {structure!r}')
        parent = parent or ''
        if parent:
            if not ID_RE.fullmatch(parent):
                raise ValueError(f'invalid parent ID: {parent!r}')
            if self.get(parent) is None:
                raise ValueError('parent note does not exist')
        if kind == 'catalog':
            # Keep the catalog at the heart of its archipelago.
            names = [''] + self.folders()
            if folder and folder not in names:
                names.append(folder)
                names = [''] + sorted([n for n in names if n])
            x, z = _folder_center(folder, names)
        now = time.time()
        note = dict(id=uuid.uuid4().hex[:12], title=title, content=content, x=x, z=z,
                    color=self.folder_color(folder),
                    folder=folder, parent=parent, kind=kind,
                    structure=structure if kind == 'catalog' else 'none',
                    created=now, modified=now)
        self._write(note)
        self.islands.append(note)
        self.recenter_catalog(folder)
        if kind == 'catalog' and structure and structure != 'none':
            self.set_folder_structure(folder, structure)
        return note

    def update(self, iid, **fields):
        note = self.get(iid)
        if note is None:
            return None
        changes = {}
        for key, value in fields.items():
            if key not in EDITABLE:
                continue
            if key == 'folder':
                value = normalise_folder(value)
                old = normalise_folder(note.get(key, ''))
            elif key == 'parent':
                value = value or ''
                old = note.get(key, '')
                if value:
                    if not isinstance(value, str) or not ID_RE.fullmatch(value) or value == iid:
                        raise ValueError(f'invalid parent ID: {value!r}')
                    if self.get(value) is None:
                        raise ValueError('parent note does not exist')
            elif key == 'kind':
                if value not in KINDS:
                    raise ValueError(f'invalid note kind: {value!r}')
                old = note.get(key, 'note')
            elif key == 'structure':
                if value not in STRUCTURES:
                    raise ValueError(f'invalid structure: {value!r}')
                old = note.get(key, 'none')
            else:
                old = note.get(key)
            if value != old:
                changes[key] = value
        # Archipelago colour is authoritative for all islands in it.
        folder_now = normalise_folder(changes.get('folder', note.get('folder', '')))
        arch_color = self.folder_color(folder_now)
        if note.get('color') != arch_color and 'color' not in changes:
            changes['color'] = arch_color
        if not changes:
            return note
        updated = {**note, **changes, 'modified': time.time()}
        if updated.get('kind') != 'catalog':
            updated['structure'] = 'none'
        if 'folder' in changes:
            folder = changes['folder']
            if folder:
                self._archipelago_path(folder).mkdir(parents=True, exist_ok=True)
            parent = updated.get('parent', '')
            if parent:
                parent_note = self.get(parent)
                if (parent_note is None or
                        normalise_folder(parent_note.get('folder', '')) != folder):
                    updated['parent'] = ''
        # Catalog structure defines the archipelago's landmark.
        if updated.get('kind') == 'catalog' and updated.get('structure', 'none') != 'none':
            self.set_folder_structure(updated.get('folder', ''), updated['structure'])
        old_path = self._paths.get(iid) or self._path(iid, note.get('folder', ''))
        new_path = self._path(iid, updated.get('folder', ''))
        if new_path != old_path:
            if new_path.exists():
                raise FileExistsError(new_path)
            old_assets = self._assets_at(old_path.parent, iid)
            new_assets = self._assets_at(new_path.parent, iid)
            self._copy_assets(old_assets, new_assets)
            old_path.rename(new_path)
        try:
            self._write(updated, new_path)
        except (OSError, ValueError, TypeError):
            if new_path != old_path:
                new_path.rename(old_path)
            raise
        if new_path != old_path and old_assets.is_dir():
            # The new note is committed. A failed cleanup only leaves a safe copy.
            shutil.rmtree(old_assets, ignore_errors=True)
        previous_folder = note.get('folder') or ''
        note.update(updated)
        if {'x', 'z', 'kind', 'folder', 'content'} & changes.keys():
            self.recenter_catalog(previous_folder)
            if folder_now != previous_folder:
                self.recenter_catalog(folder_now)
        # Keep colours in sync across the archipelago when a note moves/loads.
        if 'folder' in changes or 'color' in changes:
            for other in self.islands:
                if other is note:
                    continue
                if (other.get('folder') or '') == (updated.get('folder') or ''):
                    if other.get('color') != arch_color:
                        other['color'] = arch_color
                        try:
                            self._write(other)
                        except OSError:
                            pass
        return note

    def remove(self, iid):
        note = self.get(iid)
        if note is None:
            return False
        # Detach subordinate notes so a deleted catalog does not leave orphans.
        for child in list(self.islands):
            if child.get('parent') == iid:
                self.update(child['id'], parent='')
        path = self._paths.get(iid) or self._path(iid, note.get('folder', ''))
        path.unlink(missing_ok=True)
        self._paths.pop(iid, None)
        # Keep attachments for manual recovery; hidden directories are not archipelagos.
        self.islands.remove(note)
        self.recenter_catalog(note.get('folder') or '')
        return True

    def get(self, iid):
        return next((i for i in self.islands if i['id'] == iid), None)
