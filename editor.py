"""Shared Markdown editor for the 3D navigator and the 2D map."""
import re
import tkinter as tk
from tkinter import colorchooser, font, messagebox, simpledialog, ttk

from markdown_notes import FONTS, inline, preview_line
from storage import PASTELS, STRUCTURE_LABELS
from theme import INK, MIST, SHELL, TIDE

ROOT_FOLDER = 'Без архипелага'
NO_PARENT = '— без каталога —'


class NoteEditor(tk.Toplevel):
    def __init__(self, root, store, note, changed, deleted):
        super().__init__(root)
        self.iid = note['id']
        self.store, self.changed, self.deleted = store, changed, deleted
        self.geometry('720x620')
        self.minsize(520, 420)
        self.configure(bg=MIST)
        self.title('Заметка — ' + (note['title'] or 'Без названия'))
        self.heading = tk.StringVar(self, note['title'])
        self.folder_var = tk.StringVar(self, self.folder_label(note.get('folder', '')))
        self.catalog_var = tk.BooleanVar(self, note.get('kind', 'note') == 'catalog')
        self.structure_var = tk.StringVar(self, STRUCTURE_LABELS.get(note.get('structure', 'none'), 'Без постройки'))
        self.parent_var = tk.StringVar(self)
        self.parent_map = {}
        self.previewing = False
        self.fonts = {}
        self.message = tk.StringVar(self)
        area = ttk.Frame(self, style='Glass.TFrame', padding=16)
        area.pack(fill='both', expand=True)
        title = tk.Entry(area, textvariable=self.heading, font=('DejaVu Serif', 18),
                         bg=SHELL, fg=INK, relief='sunken', bd=2)
        title.pack(fill='x', ipady=4)

        meta = ttk.Frame(area, style='Glass.TFrame')
        meta.pack(fill='x', pady=(8, 0))
        ttk.Label(meta, text='Архипелаг:', style='Glass.TLabel').pack(side='left')
        self.folder_box = ttk.Combobox(meta, textvariable=self.folder_var,
                                       values=self.folder_choices(), state='readonly',
                                       width=22)
        self.folder_box.pack(side='left', padx=(6, 3))
        self.folder_box.bind('<<ComboboxSelected>>', self.on_folder_changed)
        ttk.Button(meta, text='+', width=3, command=self.add_folder).pack(side='left')
        tk.Checkbutton(meta, text='Запись-каталог', variable=self.catalog_var,
                       command=self.refresh_parents, bg=MIST, fg=INK,
                       activebackground=MIST, selectcolor=SHELL,
                       font=('DejaVu Sans', 10)).pack(side='left', padx=(14, 0))

        parent_row = ttk.Frame(area, style='Glass.TFrame')
        parent_row.pack(fill='x', pady=(6, 0))
        ttk.Label(parent_row, text='Подчинён каталогу:', style='Glass.TLabel').pack(side='left')
        self.parent_box = ttk.Combobox(parent_row, textvariable=self.parent_var,
                                       state='readonly', width=34)
        self.parent_box.pack(side='left', padx=(6, 0))

        structure_row = ttk.Frame(area, style='Glass.TFrame')
        structure_row.pack(fill='x', pady=(6, 0))
        ttk.Label(structure_row, text='Строение каталога:', style='Glass.TLabel').pack(side='left')
        self.structure_box = ttk.Combobox(structure_row, textvariable=self.structure_var,
                                          values=list(STRUCTURE_LABELS.values()),
                                          state='readonly', width=28)
        self.structure_box.pack(side='left', padx=(6, 0))
        ttk.Label(structure_row, text='(видно на большом острове-каталоге)',
                  style='Glass.TLabel').pack(side='left', padx=(8, 0))

        bar = ttk.Frame(area, style='Glass.TFrame')
        bar.pack(fill='x', pady=8)
        ttk.Button(bar, text='Курсив', command=lambda: self.wrap('*', '*')).pack(side='left')
        menu = ttk.Menubutton(bar, text='Шрифт')
        choices = tk.Menu(menu, tearoff=False)
        for label, family in FONTS.items():
            choices.add_command(label=label, command=lambda f=family: self.span('font-family', f))
        menu.configure(menu=choices)
        menu.pack(side='left', padx=4)
        ttk.Button(bar, text='Цвет текста', command=self.choose_text_color).pack(side='left')
        self.preview_button = ttk.Button(bar, text='Просмотр', command=self.toggle_preview)
        self.preview_button.pack(side='right')
        self.paper = ttk.Frame(area, style='Glass.TFrame')
        self.paper.pack(fill='both', expand=True)
        self.body = self.make_text(undo=True)
        self.body.insert('1.0', note['content'])
        self.body.edit_reset()
        self.body.pack(fill='both', expand=True)
        self.preview = self.make_text()
        actions = ttk.Frame(area, style='Glass.TFrame')
        actions.pack(fill='x', pady=(8, 0))
        ttk.Button(actions, text='Сохранить', command=self.save).pack(side='left')
        ttk.Button(actions, text='Затопить остров', command=self.sink).pack(side='right')
        sand = ttk.Menubutton(actions, text='Песок архипелага')
        shades = tk.Menu(sand, tearoff=False)
        for index, color in enumerate(PASTELS, 1):
            shades.add_command(label=f'Оттенок {index}', background=color,
                               command=lambda c=color: self.set_archipelago_color(c))
        shades.add_separator()
        shades.add_command(label='Свой цвет…', command=self.choose_archipelago_color)
        sand.configure(menu=shades)
        sand.pack(side='left', padx=4)
        ttk.Label(area, textvariable=self.message, style='Glass.TLabel').pack(anchor='w', pady=(4, 0))
        self.bind('<Control-s>', self.save_key)
        self.bind('<Escape>', self.close)
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.refresh_parents(note.get('parent', ''))
        self.body.focus_set()

    # ---------------- archipelago helpers ----------------
    @staticmethod
    def folder_label(folder):
        return folder or ROOT_FOLDER

    def folder_choices(self):
        return [ROOT_FOLDER] + self.store.folders()

    def selected_folder(self):
        label = self.folder_var.get()
        return '' if label == ROOT_FOLDER else label

    def refresh_folders(self):
        self.folder_box.configure(values=self.folder_choices())

    def on_folder_changed(self, _event=None):
        self.refresh_parents()
        # show structure for this folder's catalog
        folder = self.selected_folder()
        struct = self.store.folder_structure(folder)
        self.structure_var.set(STRUCTURE_LABELS.get(struct, 'Без постройки'))
        self.message.set(f'Цвет песка архипелага задаёт оттенок всех островов.')

    def add_folder(self):
        name = simpledialog.askstring('Новый архипелаг',
                                      'Название директории для заметок:',
                                      parent=self)
        if not name or not name.strip():
            return
        try:
            folder = self.store.create_folder(name)
        except (OSError, ValueError) as exc:
            messagebox.showerror('Не удалось создать архипелаг', str(exc), parent=self)
            return
        self.folder_var.set(folder)
        self.refresh_folders()
        self.refresh_parents()
        self.changed()
        self.message.set(f'Архипелаг «{folder}» создан. Каталог уже ждёт в центре.')

    def refresh_parents(self, preferred=None):
        if preferred is None:
            preferred = self.parent_map.get(self.parent_var.get(), '')
        folder = self.selected_folder()
        self.parent_map = {NO_PARENT: ''}
        for note in self.store.islands:
            if (note['id'] != self.iid and note.get('kind') == 'catalog'
                    and (note.get('folder') or '') == folder):
                title = (note.get('title') or 'Без названия').strip().splitlines()[0][:32]
                label = title
                if label in self.parent_map:
                    label = f'{title} [{note["id"][:4]}]'
                self.parent_map[label] = note['id']
        self.parent_box.configure(values=list(self.parent_map))
        chosen = next((label for label, iid in self.parent_map.items()
                       if iid == preferred), NO_PARENT)
        self.parent_var.set(chosen)
        is_catalog = self.catalog_var.get()
        self.structure_box.configure(state='readonly' if is_catalog else 'disabled')
        if not is_catalog:
            self.structure_var.set(STRUCTURE_LABELS['none'])

    def set_archipelago_color(self, color):
        folder = self.selected_folder()
        try:
            self.store.set_folder_color(folder, color)
        except (OSError, ValueError) as exc:
            messagebox.showerror('Не удалось сохранить цвет', str(exc), parent=self)
            return
        self.changed()
        self.message.set(f'Цвет песка архипелага «{folder or ROOT_FOLDER}» обновлён.')

    def choose_archipelago_color(self):
        folder = self.selected_folder()
        _, color = colorchooser.askcolor(parent=self, title='Цвет песка архипелага',
                                         initialcolor=self.store.folder_color(folder))
        if color:
            self.set_archipelago_color(color)

    # ---------------- editor ----------------
    def make_text(self, **kwargs):
        return tk.Text(self.paper, wrap='word', font=('DejaVu Sans', 12), bg=SHELL,
                       fg=INK, selectbackground='#9bdacf', selectforeground=INK,
                       insertbackground=TIDE, padx=14, pady=12, bd=2, relief='sunken',
                       exportselection=False, **kwargs)

    def wrap(self, before, after):
        if self.previewing:
            self.toggle_preview()
        selected = self.body.tag_ranges('sel')
        if not selected:
            self.message.set('Выделите текст для форматирования.')
            self.body.focus_set()
            return
        start, end = map(str, selected)
        text = self.body.get(start, end)
        # Keep Markdown delimiters on each line, outside its leading/trailing spaces.
        def format_line(match):
            return match[1] + before + match[2] + after + match[3]

        formatted = re.sub(r'^([^\S\n]*)(\S(?:[^\n]*?\S)?)([^\S\n]*)$',
                           format_line, text, flags=re.M)
        self.body.edit_separator()
        self.body.replace(start, end, formatted)
        self.body.edit_separator()
        self.body.tag_remove('sel', '1.0', 'end')
        self.body.tag_add('sel', start, f'{start}+{self.body.tk.call("string", "length", formatted)}c')
        self.message.set('Форматирование добавлено. Откройте просмотр.')
        self.body.focus_set()

    def span(self, key, value):
        self.wrap(f'<span style="{key}:{value}">', '</span>')

    def choose_text_color(self):
        _, color = colorchooser.askcolor(parent=self, title='Цвет текста')
        if color:
            self.span('color', color)

    def toggle_preview(self):
        self.previewing = not self.previewing
        if not self.previewing:
            self.preview.pack_forget()
            self.body.pack(fill='both', expand=True)
            self.preview_button.configure(text='Просмотр')
            self.body.focus_set()
            return
        self.body.pack_forget()
        self.preview.configure(state='normal')
        self.preview.delete('1.0', 'end')
        for line in self.body.get('1.0', 'end-1c').splitlines():
            info = preview_line(line)
            kind = info['kind']
            if kind == 'rule':
                self.preview.insert('end', '─' * 38 + '\n', (self.tag(('rule',)),))
                continue
            tags = []
            prefix = ' ' * info['indent']
            if kind == 'heading':
                tags.extend(('heading', f'h{info["level"]}'))
            elif kind == 'quote':
                tags.append('quote')
                prefix += '▎ '
            elif kind == 'task':
                tags.append('task')
                prefix += '☑ ' if info['done'] else '☐ '
                if info['done']:
                    tags.append('done')
            elif kind == 'bullet':
                tags.append('bullet')
                prefix += '• '
            if prefix:
                self.preview.insert('end', prefix, (self.tag(tuple(tags)),) if tags else ())
            for chunk, styles in inline(info['text']):
                if chunk:
                    self.preview.insert('end', chunk,
                                        (self.tag(tuple(styles + tuple(tags))),) if styles or tags else ())
            self.preview.insert('end', '\n')
        self.preview.configure(state='disabled')
        self.preview.pack(fill='both', expand=True)
        self.preview_button.configure(text='Редактировать')

    def tag(self, tags):
        if tags not in self.fonts:
            heading = 'heading' in tags
            level = next((int(t[1:]) for t in tags if re.fullmatch(r'h[1-6]', t)), 1)
            options = dict(family=FONTS['Mono'] if 'code' in tags else FONTS['Sans'],
                           size={1: 22, 2: 20, 3: 18, 4: 16, 5: 14, 6: 13}.get(level, 12)
                           if heading else 12,
                           weight='bold' if heading or 'bold' in tags else 'normal',
                           slant='italic' if 'italic' in tags or 'quote' in tags else 'roman')
            foreground = INK
            if 'quote' in tags:
                foreground = '#4c736d'
            elif 'rule' in tags:
                foreground = '#78a8a2'
            elif 'bullet' in tags or 'task' in tags:
                foreground = '#246868'
            for t in tags:
                if t.startswith('color:'):
                    foreground = t.split(':', 1)[1]
                elif t.startswith('font-family:'):
                    options['family'] = t.split(':', 1)[1]
            name = f'format-{len(self.fonts)}'
            face = font.Font(root=self, **options)
            self.preview.tag_configure(name, font=face, foreground=foreground,
                                       overstrike=1 if 'done' in tags else 0)
            self.fonts[tags] = (name, face)
        return self.fonts[tags][0]

    def save(self):
        title = self.heading.get().strip()
        folder = self.selected_folder()
        kind = 'catalog' if self.catalog_var.get() else 'note'
        parent = self.parent_map.get(self.parent_var.get(), '')
        structure = 'none'
        if kind == 'catalog':
            label = self.structure_var.get()
            structure = next((k for k, v in STRUCTURE_LABELS.items() if v == label), 'none')
        try:
            if self.store.update(self.iid, title=title, content=self.body.get('1.0', 'end-1c'),
                                 folder=folder, kind=kind, parent=parent,
                                 structure=structure) is None:
                raise OSError('Заметка не найдена.')
        except (OSError, ValueError) as exc:
            messagebox.showerror('Не удалось сохранить заметку', str(exc), parent=self)
            return False
        self.changed()
        self.title('Заметка — ' + (title or 'Без названия'))
        self.message.set('Заметка сохранена')
        return True

    def save_key(self, _event=None):
        self.save()
        return 'break'

    def close(self, _event=None):
        if self.save():
            self.destroy()
        return 'break'

    def sink(self):
        self.deleted(self.iid)
