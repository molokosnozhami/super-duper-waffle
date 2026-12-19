import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ocean_notes'))
from markdown_notes import decode, encode, inline, preview_line
from storage import Store
import layout


class NotesTests(unittest.TestCase):
    def test_round_trip_and_unknown_metadata(self):
        note = dict(id='abc', title='Песок\nи вода', content='*Волна*\n---\n🪸\n', extra='data')
        self.assertEqual(decode(encode(note)), {k: v for k, v in note.items() if k != 'id'})

    def test_migration_preserves_backup_and_does_not_resurrect_deleted_notes(self):
        with tempfile.TemporaryDirectory() as directory:
            legacy = Path(directory) / 'islands.json'
            original = dict(id='abc', title='Прилив', content='Hello', color='#abc123',
                            x=2, z=-3, created=1, modified=4, extra='keep')
            payload = json.dumps({'islands': [original]}, ensure_ascii=False)
            legacy.write_text(payload, encoding='utf-8')
            store = Store(directory)
            migrated = store.get('abc')
            self.assertEqual(migrated['extra'], 'keep')
            # Sand colour is owned by the archipelago; migrated notes are normalised.
            self.assertEqual(migrated['color'], store.folder_color(''))
            store.update('abc', content='*new text*')
            self.assertEqual(Store(directory).get('abc')['extra'], 'keep')
            self.assertEqual(legacy.read_text(encoding='utf-8'), payload)
            self.assertTrue(store.remove('abc'))
            self.assertEqual(Store(directory).islands, [])
            self.assertFalse(Store(directory).first_run)

    def test_failed_atomic_save_does_not_change_note(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            note = store.add(content='original')
            with patch('storage.os.replace', side_effect=OSError('disk failure')):
                with self.assertRaises(OSError):
                    store.update(note['id'], content='not saved')
            self.assertEqual(note['content'], 'original')
            self.assertEqual(Store(directory).get(note['id'])['content'], 'original')
            self.assertEqual(len(list(store.notes_dir.iterdir())), 1)

    def test_v1_flat_notes_load_without_rewriting_markdown(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base / '.markdown-v1').touch()
            folder = base / 'notes' / 'Учёба'
            folder.mkdir(parents=True)
            original = dict(id='abc', title='Лекции', content='🪸\n```md\n---\n```\n\n',
                            color='#f4dcc9', x=2, z=3, created=1, modified=2,
                            folder='Учёба', extra='retained')
            flat = folder / 'abc.md'
            flat.write_text(encode(original), encoding='utf-8')
            docs = Store(directory)
            new_path = flat
            self.assertTrue(new_path.exists())
            self.assertEqual(new_path.read_text(encoding='utf-8'), encode(original))
            self.assertEqual(docs.folders(), ['Учёба'])
            self.assertEqual(Store(directory).get('abc'), original)

    def test_interrupted_note_directory_migration_can_be_restarted(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            notes = base / 'notes'
            notes.mkdir()
            (base / '.markdown-v1').touch()
            for iid in ('first', 'second'):
                note_dir = notes / f'{iid}.note'
                note_dir.mkdir()
                (note_dir / f'{iid}.md').write_text(encode(dict(
                    id=iid, title=iid, content=iid, color='#f6e7c1',
                    x=0, z=0, created=1, modified=2)), encoding='utf-8')
            real_rename = Path.rename

            def interrupted(path, target):
                if path.name == 'second.md':
                    raise OSError('simulated interruption')
                return real_rename(path, target)

            with patch('storage.Path.rename', interrupted):
                with self.assertRaises(OSError):
                    Store(directory)
            self.assertTrue((notes / 'first.md').is_file())
            self.assertTrue((notes / 'second.note' / 'second.md').is_file())
            resumed = Store(directory)
            self.assertEqual({note['content'] for note in resumed.islands}, {'first', 'second'})
            self.assertEqual(len(list(notes.rglob('*.md'))), 2)
            self.assertTrue(all(path.parent == notes for path in notes.rglob('*.md')))

    def test_migration_and_moves_preserve_old_local_image_links(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base / '.markdown-v1').touch()
            old_dir = base / 'attachments' / 'abc'
            old_dir.mkdir(parents=True)
            filename = '01' * 10 + '.png'
            (old_dir / filename).write_bytes(b'image payload')
            flat = base / 'notes' / 'abc.md'
            flat.parent.mkdir()
            flat.write_text(encode(dict(id='abc', title='Фото',
                content=f'![Фото](../attachments/abc/{filename})',
                color='#f6e7c1', x=0, z=0, created=1, modified=2)), encoding='utf-8')
            docs = Store(directory)
            relative = f'.assets/abc/{filename}'
            self.assertEqual(docs.get('abc')['content'], f'![Фото]({relative})')
            self.assertEqual((docs.note_directory('abc') / relative).read_bytes(), b'image payload')
            self.assertTrue((old_dir / filename).is_file())
            docs.update('abc', folder='Альбом')
            docs = Store(directory)
            self.assertEqual((docs.note_directory('abc') / relative).read_bytes(), b'image payload')
            self.assertTrue(docs.remove('abc'))
            self.assertEqual(Store(directory).folders(), ['Альбом'])
            self.assertTrue((docs.note_directory('abc', 'Альбом') / relative).is_file())

    def test_flattens_note_directory_and_rebases_all_inserted_attachments(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base / '.note-directories-v1').touch()
            old_dir = base / 'notes' / 'Работа' / 'abc.note'
            assets = old_dir / 'assets'
            assets.mkdir(parents=True)
            (assets / 'image.png').write_bytes(b'image payload')
            literal = '![Фото](assets/image.png)'
            examples = f'\n\n```markdown\n{literal}\n```\n\nИнлайн: `{literal}`\n'
            definitions = '\n[photo]: assets/image.png\n\n![Reference][photo]'
            html = '\n\n<img src="assets/image.png">\n'
            body = literal + examples + definitions + html
            (old_dir / 'abc.md').write_text(encode(dict(
                id='abc', title='Фото', content=body,
                folder='Работа', kind='catalog', structure='lenin',
                color='#f4dcc9', x=0, z=0, created=1, modified=2)), encoding='utf-8')
            docs = Store(directory)
            self.assertEqual(docs.folders(), ['Работа'])
            self.assertTrue((old_dir.parent / 'abc.md').is_file())
            self.assertFalse(old_dir.exists())
            self.assertEqual(docs.get('abc')['structure'], 'lenin')
            expected = ('![Фото](.assets/abc/image.png)' + examples
                        + (definitions + html).replace('assets/', '.assets/abc/'))
            self.assertEqual(docs.get('abc')['content'], expected)
            self.assertEqual((docs.attachment_directory('abc') / 'image.png').read_bytes(),
                             b'image payload')
            self.assertEqual(Store(directory).get('abc')['content'], expected)

    def test_flattening_keeps_unrelated_files_but_does_not_list_them_as_folders(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base / '.note-directories-v1').touch()
            old_dir = base / 'notes' / 'abc.note'
            (old_dir / 'manual').mkdir(parents=True)
            sidecar = old_dir / 'manual' / 'example.md'
            sidecar.write_text('Unrelated user data', encoding='utf-8')
            (old_dir / 'abc.md').write_text(encode(dict(
                id='abc', title='Фото', content='Markdown', color='#f6e7c1',
                x=0, z=0, created=1, modified=2)), encoding='utf-8')
            for _ in range(3):
                docs = Store(directory)
                self.assertEqual(docs.folders(), [])
                self.assertEqual([note['id'] for note in docs.islands], ['abc'])
                self.assertEqual(sidecar.read_text(encoding='utf-8'), 'Unrelated user data')

    def test_failed_folder_move_preserves_original_directory_and_content(self):
        with tempfile.TemporaryDirectory() as directory:
            docs = Store(directory)
            note = docs.add(content='original')
            folder = docs.create_folder('Цель')
            original = docs.note_directory(note['id'])
            with patch('storage.os.replace', side_effect=OSError('disk failure')):
                with self.assertRaises(OSError):
                    docs.update(note['id'], folder=folder)
            self.assertEqual(docs.note_directory(note['id']), original)
            self.assertTrue(original.is_dir())
            self.assertFalse((docs.note_directory(note['id'], folder) / f'{note["id"]}.md').exists())
            self.assertEqual(Store(directory).get(note['id'])['content'], 'original')

    def test_preview_combines_styles_and_leaves_html_inert(self):
        source = '<span style="color:#246868"><span style="font-family:DejaVu Serif">*water*</span></span>'
        self.assertEqual([(chunk, tags) for chunk, tags in inline(source) if chunk],
                         [('water', ('color:#246868', 'font-family:DejaVu Serif', 'italic'))])
        literal = '<img src="https://example.com/test">'
        self.assertEqual(''.join(chunk for chunk, _ in inline(literal)), literal)

    def test_malformed_markdown_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            path = store.notes_dir / 'broken.md'
            path.write_text('not a note', encoding='utf-8')
            with self.assertRaises(OSError):
                Store(directory)
            self.assertEqual(path.read_text(encoding='utf-8'), 'not a note')

    def test_folders_are_real_directories_and_notes_move_between_them(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            folder = store.create_folder('Работа')
            note = store.add(title='План', content='x', folder=folder, kind='catalog')
            in_folder = store.note_directory(note['id']) / f'{note["id"]}.md'
            self.assertTrue(in_folder.exists())
            self.assertEqual(in_folder.parent, store.notes_dir / folder)
            self.assertEqual(store.folders(), [folder])
            self.assertIn('folder: "Работа"', in_folder.read_text(encoding='utf-8'))
            self.assertEqual(Store(directory).get(note['id'])['folder'], folder)

            store.update(note['id'], folder='')
            self.assertFalse(in_folder.exists())
            at_root = store.note_directory(note['id']) / f'{note["id"]}.md'
            self.assertTrue(at_root.exists())
            self.assertNotIn('folder', Store(directory).get(note['id']))

            moved = Store(directory).update(note['id'], folder=folder)
            self.assertEqual(moved['folder'], folder)
            self.assertTrue((store.note_directory(note['id'], folder) / f'{note["id"]}.md').exists())

    def test_catalog_delete_detaches_children_and_keeps_them(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            folder = store.create_folder('Дом')
            parent = store.add(title='Каталог', folder=folder, kind='catalog')
            child = store.add(title='Полка', folder=folder, parent=parent['id'])
            self.assertTrue(store.remove(parent['id']))
            self.assertEqual(store.get(child['id'])['parent'], '')
            self.assertTrue(Store(directory).get(child['id']))
            self.assertIsNone(Store(directory).get(parent['id']))

    def test_archipelago_colours_persist(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            folder = store.create_folder('Учёба', '#dbe8f4')
            self.assertEqual(store.folder_color(folder), '#dbe8f4')
            reloaded = Store(directory)
            self.assertEqual(reloaded.folder_color(folder), '#dbe8f4')
            reloaded.set_folder_color(folder, '#f2d9df')
            self.assertEqual(Store(directory).folder_color(folder), '#f2d9df')

    def test_layout_keeps_one_folder_close_and_separates_archipelagos(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            work = store.create_folder('Работа')
            home = store.create_folder('Дом')
            first = store.add(title='A', folder=work)
            second = store.add(title='B', folder=work)
            third = store.add(title='C', folder=home)
            layout.arrange(store)
            first, second, third = (store.get(n['id']) for n in (first, second, third))
            inside_work = math.hypot(first['x'] - second['x'], first['z'] - second['z'])
            between = math.hypot(first['x'] - third['x'], first['z'] - third['z'])
            self.assertLess(inside_work, between)

    def test_preview_line_recognises_common_markdown_blocks(self):
        self.assertEqual(preview_line('## Заголовок')['kind'], 'heading')
        self.assertEqual(preview_line('## Заголовок')['level'], 2)
        task = preview_line('  - [x] Готово')
        self.assertEqual((task['kind'], task['done'], task['indent']), ('task', True, 2))
        self.assertEqual(preview_line('> цитата')['kind'], 'quote')
        self.assertEqual(preview_line('- пункт')['kind'], 'bullet')
        self.assertEqual(preview_line('---')['kind'], 'rule')


if __name__ == '__main__':
    unittest.main()
