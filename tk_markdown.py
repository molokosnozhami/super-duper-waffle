"""Render the shared Markdown preview into a read-only Tk Text widget."""
from html.parser import HTMLParser
from io import BytesIO
from urllib.parse import urlsplit
import webbrowser

from markdown_preview import render_markdown, resolve_image, verified_image


class TkMarkdown(HTMLParser):
    def __init__(self, editor, note_dir, legacy_root):
        super().__init__()
        self.editor = editor
        self.widget = editor.preview
        self.note_dir = note_dir
        self.legacy_root = legacy_root
        self.styles = []
        self.lists = []
        self.links = []
        self.cells = 0

    def add(self, text):
        tags = [style for _, group in self.styles for style in group]
        if self.links and self.links[-1]:
            tags.append('link')
        extra = (self.links[-1],) if self.links and self.links[-1] else ()
        self.widget.insert('end', text, (self.editor.tag(tuple(tags)),) + extra)

    def newline(self, blank=False):
        if self.widget.index('end-1c') == '1.0':
            return
        trailing = self.widget.get('end-3c', 'end-1c')
        required = 2 if blank else 1
        self.add('\n' * max(0, required - (len(trailing) - len(trailing.rstrip('\n')))))

    def handle_starttag(self, tag, attrib):
        fields = dict(attrib)
        if anchor := fields.get('id'):
            self.widget.mark_set('md-anchor-' + anchor, 'end-1c')
            self.widget.mark_gravity('md-anchor-' + anchor, 'left')
        if tag in {'ul', 'ol'}:
            self.newline()
            self.lists.append([tag, int(fields.get('start', '1'))])
        elif tag == 'li' and self.lists:
            self.newline()
            kind, number = self.lists[-1]
            self.add('  ' * (len(self.lists) - 1))
            if kind == 'ol':
                self.add(f'{number}. ')
                self.lists[-1][1] += 1
            elif 'task-list-item' not in fields.get('class', ''):
                self.add('• ')
        elif tag == 'input' and fields.get('type') == 'checkbox':
            self.add('☑ ' if 'checked' in fields else '☐ ')
        elif tag in {'blockquote', 'pre', 'table', 'section', 'div'}:
            self.newline(blank=not self.lists)
        elif tag in {'p', 'tr'} and not self.lists:
            self.newline()
            if tag == 'tr':
                self.cells = 0
        elif tag in {'td', 'th'}:
            if self.cells:
                self.add('  │  ')
            self.cells += 1
        elif tag == 'br':
            self.add('\n')
        elif tag == 'hr':
            self.newline()
            self.add('─' * 40 + '\n')
        elif tag == 'img':
            self.image(fields)
        elif tag == 'a':
            href = fields.get('href', '')
            try:
                allowed = href.startswith('#') or urlsplit(href).scheme in {'http', 'https', 'mailto'}
            except ValueError:
                allowed = False
            if allowed:
                name = f'md-link-{self.editor.preview_link_count}'
                self.editor.preview_link_count += 1
                self.widget.tag_bind(name, '<Button-1>', lambda _, u=href: self.open_link(u))
                self.links.append(name)
            else:
                self.links.append(None)
        style = {'strong': ('bold',), 'em': ('italic',), 's': ('strike',),
                 'del': ('strike',), 'blockquote': ('quote',), 'code': ('code',),
                 'pre': ('code',), 'th': ('bold', 'code'), 'td': ('code',),
                 'sup': ('sup',)}.get(tag, ())
        if len(tag) == 2 and tag[0] == 'h' and tag[1] in '123456':
            self.newline(blank=True)
            style = ('heading', tag)
        if tag == 'span' and (custom := fields.get('style')):
            style = (custom,)
        if style:
            self.styles.append((tag, style))

    def handle_endtag(self, tag):
        if tag in {'ul', 'ol'} and self.lists:
            self.lists.pop()
        if tag == 'a' and self.links:
            self.links.pop()
        if self.styles and self.styles[-1][0] == tag:
            self.styles.pop()
        if tag in {'blockquote', 'pre', 'table', 'ul', 'ol'} or tag in {
                'h1', 'h2', 'h3', 'h4', 'h5', 'h6'} or (tag == 'p' and not self.lists):
            self.newline(blank=not self.lists)
        elif tag in {'li', 'tr', 'p'}:
            self.newline()

    def handle_data(self, data):
        if not data or data == '\n':
            return
        self.add(data)

    def image(self, fields):
        source = resolve_image(self.note_dir, fields.get('src', ''), legacy_root=self.legacy_root)
        if source:
            try:
                from PIL import Image, ImageTk
                payload, _ = verified_image(source)
                with Image.open(BytesIO(payload)) as image:
                    image.thumbnail((600, 360))
                    photo = ImageTk.PhotoImage(image.convert('RGBA'), master=self.widget)
                self.editor.preview_images.append(photo)
                self.widget.image_create('end', image=photo)
                return
            except (OSError, ValueError):
                pass
        self.add(f'[Изображение: {fields.get("alt", "") or "без описания"}]')

    def open_link(self, url):
        if url.startswith('#'):
            mark = 'md-anchor-' + url[1:]
            if mark in self.widget.mark_names():
                self.widget.see(mark)
        else:
            webbrowser.open(url)


def show_markdown(editor, source):
    widget = editor.preview
    widget.configure(state='normal')
    try:
        widget.delete('1.0', 'end')
        for tag in widget.tag_names():
            if tag.startswith('md-link-'):
                widget.tag_delete(tag)
        for mark in widget.mark_names():
            if mark.startswith('md-anchor-'):
                widget.mark_unset(mark)
        editor.preview_link_count = 0
        editor.preview_images.clear()
        renderer = TkMarkdown(editor, editor.store.note_directory(editor.iid),
                              editor.store.dir / 'attachments' / editor.iid)
        renderer.feed(render_markdown(source))
        renderer.close()
        widget.yview_moveto(0)
    finally:
        widget.configure(state='disabled')
