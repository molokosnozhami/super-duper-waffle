import os
from pathlib import Path
import tempfile
import unittest

from markdown_preview import (
    fenced_code, markdown_link, prefix_lines, render_markdown, resolve_image, save_image,
)
from storage import Store


class MarkdownPreviewTests(unittest.TestCase):
    def test_formats_headings_lists_links_code_tables_and_footnotes(self):
        source = """# Заголовок

**жирный** *курсив* ~~зачёркивание~~ `код`

- [x] Сделано
  - Подпункт

1. Один
2. Два

> Цитата

| A | B |
| --- | --- |
| 1 | 2 |

```python
print('<b>')
```

[Ссылка](https://example.org) и сноска[^1].

[^1]: Примечание
"""
        view = render_markdown(source)
        for expected in ('<h1>Заголовок</h1>', '<strong>жирный</strong>', '<em>курсив</em>',
                         '<s>зачёркивание</s>', '<code>код</code>', 'checked="checked"',
                         '<ol>', '<blockquote>', '<table>', 'class="language-python"',
                         '&lt;b&gt;', 'href="https://example.org"', 'class="footnotes"'):
            self.assertIn(expected, view)

    def test_raw_html_inert_and_legacy_styles_kept(self):
        html = render_markdown('<script>run()</script>\n\n'
                               '<span style="color:#325678">цвет</span> '
                               '<span style="color:#325678" onclick="run()">текст</span>\n\n'
                               '[bad](javascript:alert%281%29)')
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('<span style="color:#325678">цвет</span>', html)
        self.assertNotIn('<span style="color:#325678" onclick', html)
        self.assertNotIn('href="javascript:', html)

    def test_editor_actions_preserve_multiline_selection(self):
        self.assertEqual(prefix_lines('Первая\n  Вторая', lambda n: f'{n}. '),
                         '1. Первая\n  2. Вторая')
        self.assertEqual(fenced_code('```'), '````\n```\n````')
        self.assertEqual(markdown_link('Тест ]', 'https://example.org/a (b)'),
                         '[Тест \\]](https://example.org/a%20%28b%29)')

    def test_image_portability_and_no_remote_or_external_file_loading(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            store = Store(root / 'data')
            note = store.add(title='Тест')
            image = root / 'cat.png'
            Image.new('RGBA', (8, 8), 'red').save(image)
            link = save_image(store, note['id'], image)
            directory = store.note_directory(note['id'])
            self.assertEqual(resolve_image(directory, link), directory / link)
            for url in ('https://example.org/img.png', 'file:///tmp/img.png',
                        '//example.org/img.png', '%2Ftmp%2Fimg.png', '../../../cat.png'):
                self.assertIsNone(resolve_image(directory, url))
            (directory / 'escape.png').symlink_to(image)
            self.assertIsNone(resolve_image(directory, 'escape.png'))
            store.create_folder('Остров')
            store.update(note['id'], folder='Остров')
            self.assertTrue(resolve_image(store.note_directory(note['id']), link).is_file())

    @unittest.skipUnless(os.environ.get('DISPLAY'), 'Tk preview needs an X display')
    def test_tk_editor_open_format_preview_and_save(self):
        import tkinter as tk
        from editor import NoteEditor

        with tempfile.TemporaryDirectory() as work:
            root = tk.Tk()
            root.withdraw()
            try:
                store = Store(Path(work))
                note = store.add(title='Тест', content='Волны\nМоре')
                changed = []
                editor = NoteEditor(root, store, note, lambda: changed.append(True), lambda _: None)
                editor.body.tag_add('sel', '1.0', '2.end')
                editor.format_lines(lambda n: f'{n}. ')
                self.assertEqual(editor.body.get('1.0', 'end-1c'), '1. Волны\n2. Море')
                editor.toggle_preview()
                self.assertTrue(editor.previewing)
                self.assertIn('2. Море', editor.preview.get('1.0', 'end-1c'))
                self.assertTrue(editor.save())
                self.assertTrue(changed)
                editor.destroy()
                self.assertEqual(Store(Path(work)).islands[0]['content'], '1. Волны\n2. Море')
            finally:
                root.destroy()

    def test_qt_checkbox_fallback(self):
        plain = render_markdown('- [x] Done\n- [ ] Pending', plain_checkboxes=True)
        self.assertIn('☑ Done', plain)
        self.assertIn('☐ Pending', plain)
        self.assertNotIn('<input', plain)
