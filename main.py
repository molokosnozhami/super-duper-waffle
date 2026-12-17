#!/usr/bin/env python3
"""Ocean Notes — заметки в виде островов в океане (2D, Linux).

Управление:
  ЛКМ по острову         — выбрать и открыть редактор
  Перетаскивание острова — переместить по воде
  Правая кнопка мыши     — вращение камеры вокруг сцены
  Колесо мыши            — приблизить/отдалить
  W A S D / стрелки      — полёт камеры над океаном
  N                      — новая заметка-остров
  Ctrl+S                 — сохранить (и так автосохранение при закрытии редактора)
  Delete в списке        — затопить остров (удалить заметку)
  F1                     — справка
"""
from __future__ import annotations

import math
import os
import sys
import time
try:
    import tkinter as tk
    from tkinter import font as tkfont, messagebox, simpledialog, ttk
except ImportError as exc:
    if "_tkinter" in str(exc) or "libtk" in str(exc) or "tkinter" in str(exc):
        print("Ocean Notes needs Tk to open its desktop window.", file=sys.stderr)
        print("Install it on EndeavourOS with: sudo pacman -S --needed tk", file=sys.stderr)
        if __name__ == "__main__":
            sys.exit(1)
    raise

# сделать пакет импортируемым при запуске из любой директории
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from theme import apply_theme, recess, TIDE, WELL, SHELL, MIST, SUN, INK
from editor import NoteEditor
from storage import Store          # noqa: E402
import layout as archipelago_layout  # noqa: E402

HELP_TEXT = """\
Ocean Notes — ваши заметки как острова в океане

Камера:
  ПКМ + движение      — осмотреться (орбита)
  Колесо мыши         — зум
  W/A/S/D или стрелки — пролететь над океаном

Заметки:
  Клик по острову     — открыть заметку
  Перетащить остров   — переставить на карте
  N                   — новый остров (заметка)
  В окне заметки: Ctrl+S — сохранить, Esc — закрыть
  Кнопка «Затопить»   — удалить заметку

Архипелаги:
  «Новый архипелаг»   — создать директорию для заметок
  «Упорядочить»       — собрать острова по архипелагам
  В редакторе: «Запись-каталог» и «Подчинён каталогу»
  «Песок архипелага»  — пастельный цвет всех островов директории

Каждая заметка — отдельный Markdown-файл в
~/.local/share/ocean-notes/notes/<архипелаг>/
"""


class App:
    def __init__(self):
        self.store = Store()
        self.selected_id: str | None = None
        self.scale_map: dict[str, float] = {}
        self._list_ids: list[str | None] = []

        # камера: орбита вокруг точки interest
        self.cam_target = [0.0, 0.5, 0.0]
        self.cam_yaw = 0.6
        self.cam_pitch = 0.55
        self.cam_dist = 26.0

        self._drag_island: str | None = None
        self._drag_moved = False
        self._drag_origin = None
        self._orbiting = False
        self._last_mouse = (0.0, 0.0)
        self._wave_time = 0.0
        self._last_frame = time.monotonic()
        self._waves_paused = False
        self._keys: set[str] = set()

        self._build_ui()
        self._rebuild_all_islands()
        if self.store.first_run:
            self._demo_seed()
        self._frame_job = self.root.after(16, self._tick)

    def _demo_seed(self):
        """Несколько демо-островов и архипелагов при первом запуске."""
        work = self.store.create_folder('Работа', structure='tower')
        home = self.store.create_folder('Дом', structure='izba')
        catalog = self.store.folder_catalog(work)
        if catalog:
            self.store.update(catalog['id'],
                              title='Рабочий каталог',
                              content='Главная запись архипелага «Работа».\n\nК ней ссылаются подчинённые заметки.')
        self.store.add(title='Идея', content='Сделать приложение, где заметки — это острова… сделано 🏝',
                       folder=work, parent=catalog['id'] if catalog else '', x=8, z=0)
        self.store.add(title='Задачи на неделю', content='- Созвон\n- Ревью\n- Дизайн',
                       folder=work, parent=catalog['id'] if catalog else '', x=0, z=8)
        shopping = self.store.folder_catalog(home)
        if shopping:
            self.store.update(shopping['id'], title='Домашний каталог',
                              content='- Кофе\n- Хлеб\n- Рыба')
        self.store.add(title='Домашние дела', content='Полить растения, разобрать полку',
                       folder=home, parent=shopping['id'] if shopping else '', x=8, z=0)
        self.store.add(title='Добро пожаловать',
                       content='Это океан ваших заметок.\n\nКликните по острову — '
                               'откроется редактор. Каждая директория — отдельный архипелаг '
                               'со своим цветом песка. Перетаскивайте острова, летайте WASD, '
                               'вращайте камеру правой кнопкой мыши.',
                       x=-18, z=-14)
        archipelago_layout.arrange(self.store)
        self._rebuild_all_islands()

    # ---------------- UI ----------------
    def _build_ui(self):
        self.root = tk.Tk()
        self.root.title("Ocean Notes — заметки-острова")
        self.root.geometry("1280x800")
        self.root.configure(bg=TIDE)

        self.ui_font = tkfont.Font(family="DejaVu Sans", size=11)
        self.hi_font = tkfont.Font(family="DejaVu Sans", size=13, weight="bold")

        apply_theme(self.root, self.ui_font, self.hi_font)

        outer = ttk.Frame(self.root, style="Ocean.TFrame")
        outer.pack(fill="both", expand=True)

        # --- верхняя панель ---
        top = ttk.Frame(outer, style="Ocean.TFrame", padding=(12, 8))
        top.pack(fill="x")
        ttk.Label(top, text="🌊  Ocean Notes", style="Title.TLabel").pack(side="left")
        ttk.Button(top, text="Новый остров  (N)", command=self.new_note).pack(side="right", padx=6)
        ttk.Button(top, text="Справка  (F1)", command=self.show_help).pack(side="right", padx=6)
        ttk.Button(top, text="Упорядочить", command=self.arrange_islands).pack(side="right", padx=6)
        ttk.Button(top, text="＋ Архипелаг", command=self.new_folder).pack(side="right", padx=6)

        ttk.Label(top, text="Новый в:", style="Title.TLabel").pack(side="right", padx=(14, 2))
        self.new_folder_box = ttk.Combobox(top, state="readonly", width=17)
        self.new_folder_box.pack(side="right")

        self.wave_button = ttk.Button(top, text="Остановить волны", command=self._toggle_waves)
        self.wave_button.pack(side="right", padx=6)

        body = ttk.Frame(outer, style="Ocean.TFrame")
        body.pack(fill="both", expand=True)

        # --- сайдбар со списком заметок ---
        side = ttk.Frame(body, style="Ocean.TFrame", padding=(10, 4))
        side.pack(side="left", fill="y")
        ttk.Label(side, text="Острова", style="Title.TLabel").pack(anchor="w")
        lb_frame = ttk.Frame(side, style="Ocean.TFrame")
        recess(lb_frame)
        lb_frame.pack(fill="both", expand=True, pady=6)
        self.listbox = tk.Listbox(lb_frame, bg=WELL, fg=SHELL,
                                  font=self.ui_font, relief="flat",
                                  activestyle="none", highlightthickness=0,
                                  selectbackground=SUN,
                                  selectforeground=INK, width=30)
        self.listbox.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(lb_frame, command=self.listbox.yview)
        sb.pack(side="right", fill="y")
        self.listbox.configure(yscrollcommand=sb.set)
        self.listbox.bind("<<ListboxSelect>>", self._on_list_select)
        self.listbox.bind("<Double-Button-1>", lambda e: self.open_selected())
        self.listbox.bind("<Delete>", lambda e: self.delete_selected())

        hint = ttk.Label(side, text="ЛКМ — лететь к острову\nДвойной клик — открыть\nDel — затопить",
                         style="Title.TLabel", justify="left")
        hint.configure(font=self.ui_font, foreground="#6fa8c4")
        hint.pack(anchor="w", pady=(4, 8))

        # --- canvas с океаном ---
        right = ttk.Frame(body, style="Ocean.TFrame")
        right.pack(side="right", fill="both", expand=True)
        self.canvas = tk.Canvas(right, bg=TIDE, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Button-3>", self._on_orbit_start)
        self.canvas.bind("<B3-Motion>", self._on_orbit_move)
        self.canvas.bind("<ButtonRelease-3>", self._on_orbit_end)
        self.canvas.bind("<Button-4>", lambda e: self._on_wheel(-1))   # Linux вверх
        self.canvas.bind("<Button-5>", lambda e: self._on_wheel(+1))   # Linux вниз
        try:
            self.canvas.bind("<MouseWheel>", lambda e: self._on_wheel(
                -1 if e.delta > 0 else 1))                              # fallback
        except tk.TclError:
            pass
        for k in ("w", "a", "s", "d", "Up", "Down", "Left", "Right"):
            self.canvas.bind_all("<KeyPress-%s>" % k if False else f"<KeyPress-{k}>",
                                 self._on_key)
            self.canvas.bind_all(f"<KeyRelease-{k}>", self._on_key_rel)
        self.canvas.bind_all("n", lambda e: self._global_hotkey(e, self.new_note))
        self.canvas.bind_all("N", lambda e: self._global_hotkey(e, self.new_note))
        self.canvas.bind_all("<Escape>", lambda e: self._deselect())
        self.canvas.bind_all("<F1>", lambda e: self.show_help())

        self.status = tk.Label(self.root, text="", bg=WELL, fg=MIST,
                               anchor="w", font=self.ui_font, padx=12)
        self.status.pack(fill="x", side="bottom", before=outer)

        self.editor_win: tk.Toplevel | None = None
        self.root.protocol("WM_DELETE_WINDOW", self._close_app)

    # ---------------- islands data <-> meshes ----------------
    def _island_scale(self, isl: dict) -> float:
        from islandgen import island_scale
        content_len = len(isl.get("content", "")) + len(isl.get("title", ""))
        return round(island_scale(content_len, isl.get("kind", "note")), 3)

    def _rebuild_all_islands(self):
        self.scale_map = {i["id"]: self._island_scale(i) for i in self.store.islands}
        self._refresh_folder_choices()
        self._refresh_list()

    def _folder_label(self, folder):
        return folder or "Без архипелага"

    def _folder_choices(self):
        return ["Без архипелага"] + self.store.folders()

    def _refresh_folder_choices(self):
        current = self.new_folder_box.get()
        self.new_folder_box.configure(values=self._folder_choices())
        if current not in self._folder_choices():
            self.new_folder_box.set("Без архипелага")

    def _new_note_folder(self):
        label = self.new_folder_box.get()
        return "" if label in ("", "Без архипелага") else label

    def _refresh_list(self):
        sel = self.selected_id
        self.listbox.delete(0, "end")
        self._list_ids = []
        idx_sel = None
        ordered = sorted(self.store.islands, key=lambda i: i["modified"], reverse=True)
        groups = {}
        for isl in ordered:
            groups.setdefault(isl.get("folder") or "", []).append(isl)
        folders = [""] + self.store.folders()
        for folder in folders:
            notes = groups.get(folder, [])
            header = f"◆  {self._folder_label(folder)}  ·  {len(notes)}"
            self.listbox.insert("end", header)
            self.listbox.itemconfig("end", fg="#8fc8c4",
                                    selectbackground=WELL, selectforeground="#8fc8c4")
            self._list_ids.append(None)
            for isl in notes:
                title = (isl["title"].strip() or "Без названия").splitlines()[0][:34]
                date = time.strftime("%d.%m", time.localtime(isl["modified"]))
                marker = "★" if isl.get("kind") == "catalog" else "◍"
                self.listbox.insert("end", f"   {marker}  {title}   ·  {date}")
                self._list_ids.append(isl["id"])
                if isl["id"] == sel:
                    idx_sel = self.listbox.size() - 1
                    self.listbox.itemconfig(idx_sel, fg=INK, bg=SUN)
        if idx_sel is not None:
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(idx_sel)
            self.listbox.see(idx_sel)
        self.status.config(text=f"Островов: {len(self.store.islands)}   ·   "
                                f"Архипелагов: {len(self.store.folders())}   ·   "
                                "ЛКМ — лететь, перетащить — двигать, ПКМ — камера")

    def _canvas_w(self):
        w = self.canvas.winfo_width()
        return max(w, 320)

    def _canvas_h(self):
        h = self.canvas.winfo_height()
        return max(h, 240)

    # ---------------- picking & camera ----------------
    def _project(self, x, y, z):
        """Мировые координаты -> экранные (tkinter-карта и для GL-оверлея)."""
        cw, ch = self._canvas_w(), self._canvas_h()
        fx, rx, ux = self._basis()
        ox, oy, oz = self._cam_eye()
        dx, dy, dz = x - ox, y - oy, z - oz
        px = dx * rx[0] + dy * rx[1] + dz * rx[2]
        py = dx * ux[0] + dy * ux[1] + dz * ux[2]
        pz = dx * fx[0] + dy * fx[1] + dz * fx[2]
        if pz <= 0.1:
            return None
        f = (ch * 0.5) / math.tan(math.radians(55) / 2)
        sx = cw / 2 + px * f / pz
        syy = ch / 2 - py * f / pz
        return sx, syy, pz

    def _pick(self, mx, my):
        best = None
        bestd = 1e9
        for isl in self.store.islands:
            p = self._project(isl["x"], 0.4, isl["z"])
            if not p:
                continue
            sx, sy, dist = p
            r = max(14.0, self.scale_map.get(isl["id"], 1.5) * 420.0 / max(dist, 1.0))
            d = math.hypot(mx - sx, my - sy)
            if d < r and dist < bestd:
                bestd, best = dist, isl["id"]
        return best

    def _screen_to_water(self, mx, my):
        """Обратная проекция точки экрана на плоскость y=0."""
        cw, ch = self._canvas_w(), self._canvas_h()
        fwd, right, up = self._basis()
        focal = (ch * 0.5) / math.tan(math.radians(55) / 2)
        sx, sy = (mx - cw / 2) / focal, (ch / 2 - my) / focal
        eye_dir = tuple(f + sx * r + sy * u for f, r, u in zip(fwd, right, up))
        ox, oy, oz = self._cam_eye()
        dx, dy, dz = eye_dir
        if abs(dy) < 1e-6:
            return None
        t = -oy / dy
        if t <= 0:
            return None
        return (ox + dx * t, oz + dz * t)

    def _basis(self):
        cy, sy = math.cos(self.cam_yaw), math.sin(self.cam_yaw)
        cp, sp = math.cos(self.cam_pitch), math.sin(self.cam_pitch)
        return (-sy * cp, -sp, -cy * cp), (cy, 0, -sy), (-sy * sp, cp, -cy * sp)

    def _cam_eye(self):
        cp, sp = math.cos(self.cam_pitch), math.sin(self.cam_pitch)
        return (self.cam_target[0] + self.cam_dist * math.sin(self.cam_yaw) * cp,
                self.cam_target[1] + self.cam_dist * sp,
                self.cam_target[2] + self.cam_dist * math.cos(self.cam_yaw) * cp)

    # ---------------- mouse handlers ----------------
    def _on_press(self, ev):
        iid = self._pick(ev.x, ev.y)
        self._last_mouse = (ev.x, ev.y)
        self._drag_moved = False
        if iid:
            self._drag_island = iid
            note = self.store.get(iid)
            self._drag_origin = (note["x"], note["z"])
            self.select(iid, fly=False)
        else:
            self._drag_island = None

    def _on_drag(self, ev):
        if self._drag_island:
            hit = self._screen_to_water(ev.x, ev.y)
            if hit:
                self._drag_moved = True
                isl = self.store.get(self._drag_island)
                if isl:
                    isl["x"], isl["z"] = hit
                self.status.config(text="Остров передвинут")
            return

    def _on_release(self, ev):
        if self._drag_island:
            if self._drag_moved:
                self._save_drag()
            else:
                self.open_by_id(self._drag_island)
        self._drag_island = None

    def _save_drag(self):
        note = self.store.get(self._drag_island)
        if note is None:
            return
        x, z = note['x'], note['z']
        note['x'], note['z'] = self._drag_origin
        try:
            self.store.update(note['id'], x=x, z=z)
        except OSError as exc:
            messagebox.showerror('Не удалось переместить остров', str(exc))
        self._refresh_list()

    def _on_orbit_start(self, ev):
        self._orbiting = True
        self._last_mouse = (ev.x, ev.y)

    def _on_orbit_move(self, ev):
        if self._orbiting:
            dx = ev.x - self._last_mouse[0]
            dy = ev.y - self._last_mouse[1]
            self.cam_yaw -= dx * 0.005
            self.cam_pitch = min(1.45, max(0.08, self.cam_pitch + dy * 0.005))
            self._last_mouse = (ev.x, ev.y)

    def _on_orbit_end(self, ev):
        self._orbiting = False

    def _on_wheel(self, sign):
        self.cam_dist = min(120.0, max(6.0, self.cam_dist * (1.0 + 0.12 * sign)))

    @staticmethod
    def _focus_in_text(w) -> bool:
        cls = w.winfo_class()
        return cls in ("Text", "Entry", "TEntry", "TCombobox", "Listbox")

    def _on_key(self, ev):
        if self._focus_in_text(self.root.focus_get() or self.root):
            return
        self._keys.add(ev.keysym.lower())

    def _on_key_rel(self, ev):
        self._keys.discard(ev.keysym.lower())

    def _global_hotkey(self, ev, fn):
        if self._focus_in_text(self.root.focus_get() or self.root):
            return
        fn()

    # ---------------- actions ----------------
    def select(self, iid: str, fly: bool = True):
        self.selected_id = iid
        if fly:
            isl = self.store.get(iid)
            if isl:
                self._fly_target = (isl["x"], isl["z"])
        self._refresh_list()

    def _on_list_select(self, ev):
        sel = self.listbox.curselection()
        if not sel:
            return
        index = sel[0]
        if index >= len(self._list_ids) or self._list_ids[index] is None:
            self.listbox.selection_clear(0, "end")
            return
        self.select(self._list_ids[index], fly=True)

    def _deselect(self):
        self.selected_id = None
        self._refresh_list()

    def open_selected(self):
        if self.selected_id:
            self.open_by_id(self.selected_id)

    def new_folder(self):
        name = simpledialog.askstring('Новый архипелаг',
                                      'Название директории для заметок:',
                                      parent=self.root)
        if not name or not name.strip():
            return
        try:
            folder = self.store.create_folder(name)
        except (OSError, ValueError) as exc:
            messagebox.showerror('Не удалось создать архипелаг', str(exc))
            return
        self._rebuild_all_islands()
        self.new_folder_box.set(folder)
        self.status.config(text=f'Архипелаг «{folder}» создан. '
                                'Новые заметки будут попадать в него.')

    def arrange_islands(self):
        try:
            moved = archipelago_layout.arrange(self.store)
        except (OSError, ValueError) as exc:
            messagebox.showerror('Не удалось упорядочить острова', str(exc))
            return
        self._rebuild_all_islands()
        self.status.config(text=f'Архипелаги собраны: перемещено островов — {moved}.')

    def new_note(self):
        folder = self._new_note_folder()
        x, z = archipelago_layout.free_spot(self.store, folder)
        try:
            isl = self.store.add(title="Новый остров", content="", x=x, z=z,
                                 folder=folder)
        except (OSError, ValueError) as exc:
            messagebox.showerror('Не удалось создать заметку', str(exc))
            return
        self._rebuild_all_islands()
        self.select(isl["id"])
        self.open_by_id(isl["id"])

    def delete_selected(self):
        if self.selected_id:
            self.delete_island(self.selected_id)

    def delete_island(self, iid):
        note = self.store.get(iid)
        if note is None or not messagebox.askyesno(
                'Затопить остров?', f'Удалить заметку «{note["title"] or "Без названия"}»?',
                parent=(self.editor_win if self.editor_win and self.editor_win.winfo_exists() else self.root)):
            return False
        try:
            if not self.store.remove(iid):
                return False
        except OSError as exc:
            messagebox.showerror('Не удалось удалить заметку', str(exc))
            return False
        if self.editor_win and self.editor_win.winfo_exists() and self.editor_win.iid == iid:
            self.editor_win.destroy()
        if self.selected_id == iid:
            self.selected_id = None
        self._rebuild_all_islands()
        return True

    def _toggle_waves(self):
        self._waves_paused = not self._waves_paused
        self.wave_button.configure(text="Включить волны" if self._waves_paused else "Остановить волны")

    def show_help(self):
        win = tk.Toplevel(self.root)
        win.title("Справка")
        win.configure(bg=WELL)
        txt = tk.Text(win, bg=WELL, fg=SHELL, wrap="word",
                      font=self.ui_font, relief="flat", padx=14, pady=12,
                      highlightthickness=0)
        txt.insert("1.0", HELP_TEXT)
        txt.config(state="disabled")
        txt.pack(fill="both", expand=True)
        win.geometry("520x460")

    # ---------------- editor window ----------------
    def open_by_id(self, iid):
        note = self.store.get(iid)
        if note is None:
            return
        if self.editor_win and self.editor_win.winfo_exists():
            if self.editor_win.iid == iid:
                self.editor_win.lift()
                return
            self.editor_win.close()
            if self.editor_win.winfo_exists():
                return
        self.editor_win = NoteEditor(self.root, self.store, note, self._rebuild_all_islands, self.delete_island)

    # ---------------- main loop ----------------
    def _tick(self):
        now = time.monotonic()
        dt = min(now - self._last_frame, .05)
        self._last_frame = now
        if not self._waves_paused:
            self._wave_time += dt
        # клавиатурное движение
        speed = self.cam_dist * 0.9 * dt
        k = self._keys
        fwd = 0
        if "w" in k or "up" in k:
            fwd += 1
        if "s" in k or "down" in k:
            fwd -= 1
        strafe = 0
        if "a" in k or "left" in k:
            strafe -= 1
        if "d" in k or "right" in k:
            strafe += 1
        if fwd or strafe:
            yaw = self.cam_yaw
            self.cam_target[0] += (-math.sin(yaw) * fwd + math.cos(yaw) * strafe) * speed
            self.cam_target[2] += (-math.cos(yaw) * fwd - math.sin(yaw) * strafe) * speed
        # плавный подлёт к выбранному
        ft = getattr(self, "_fly_target", None)
        if ft:
            tx, tz = ft
            cx, _, cz = self.cam_target
            nx, nz = cx + (tx - cx) * 0.08, cz + (tz - cz) * 0.08
            self.cam_target = [nx, self.cam_target[1], nz]
            if math.hypot(tx - nx, tz - nz) < 0.3:
                self._fly_target = None

        self._render_map(self._wave_time)
        self._frame_job = self.root.after(16, self._tick)

    def _render_map(self, now):
        """Запасной рендер: стилизованная 2D-карта океана с островами."""
        cv = self.canvas
        cw, ch = self._canvas_w(), self._canvas_h()
        cv.delete("all")
        # фон-океан с полосами волн
        grad = ["#031c2e", "#052a42", "#073a5a", "#0a4a70", "#0d5a85"]
        bands = 14
        for bi in range(bands):
            y0 = ch * bi / bands
            col = grad[min(int(bi * len(grad) / bands), len(grad) - 1)]
            cv.create_rectangle(-4, y0, cw + 4, ch * (bi + 1) / bands + 2,
                                fill=col, outline="")
        ph = (now % 6.0) / 6.0
        for wi in range(9):
            yy = (ch * (wi + 0.5) / 9 + math.sin(ph * 2 * math.pi + wi) * 6)
            amp = 10 + 6 * math.sin(wi * 1.7)
            pts = []
            for xx in range(0, cw + 1, 12):
                pts.extend([xx, yy + math.sin(xx * 0.02 + ph * 2 * math.pi + wi) * amp * 0.4])
            cv.create_line(*pts, smooth=True, width=2,
                           fill="#1d6f96", capstyle="round")

        # связи «каталог → подчинённая заметка»
        positions = {}
        for isl in self.store.islands:
            p = self._project(isl["x"], 0.4, isl["z"])
            if p:
                positions[isl["id"]] = p
        for isl in self.store.islands:
            parent = isl.get("parent")
            if parent and parent in positions and isl["id"] in positions:
                px, py, _ = positions[parent]
                cx, cy, _ = positions[isl["id"]]
                color = self.store.folder_color(isl.get("folder", ""))
                cv.create_line(px, py, cx, cy, fill=color, width=3,
                               capstyle="round", smooth=True)
                cv.create_oval((px+cx)/2-3, (py+cy)/2-3, (px+cx)/2+3, (py+cy)/2+3,
                               fill="#fff4cf", outline="")

        # острова
        items = []
        for isl in self.store.islands:
            p = positions.get(isl["id"])
            if not p:
                continue
            sx, sy, dist = p
            s = self.scale_map.get(isl["id"], 1.5)
            rpx = max(10.0, s * 420.0 / max(dist, 1.0))
            bob = math.sin(now * 0.9 + isl["x"] * 0.7 + isl["z"] * 0.5) * 3
            sy += bob
            sel = isl["id"] == self.selected_id
            sand = self.store.folder_color(isl.get("folder", ""))
            # тень/ореол
            if sel:
                cv.create_oval(sx - rpx * 1.5, sy - rpx * 1.5,
                               sx + rpx * 1.5, sy + rpx * 1.5,
                               outline="#f2c14e", width=3)
            # пляж
            cv.create_oval(sx - rpx, sy - rpx * 0.62, sx + rpx, sy + rpx * 0.62,
                           fill=sand, outline="#b98d4f", width=1)
            # поросль
            g = int(rpx * 0.45)
            cv.create_oval(sx - g, sy - g * 1.4, sx + g, sy,
                           fill="#2e8b57", outline="#1d6b41")
            # пальмочки
            if rpx > 16:
                for li in range(3):
                    a = math.pi * (0.15 + 0.35 * li)
                    lx = sx + math.cos(a) * rpx * 0.4
                    ly = sy - rpx * 0.5
                    cv.create_line(sx, sy - rpx * 0.1, lx, ly - g * 0.8,
                                   fill="#7a5230", width=max(2, int(rpx * 0.08)))
                    cv.create_oval(lx - g * 0.5, ly - g * 1.3, lx + g * 0.5, ly - g * 0.3,
                                   fill="#27ae60", outline="")
            if isl.get("kind") == "catalog":
                cv.create_text(sx, sy - rpx * 0.78, text="★", fill="#ffe08a",
                               font=self.hi_font)
            label = (isl["title"] or "Без названия").strip()[:22]
            if isl.get("kind") == "catalog":
                label = "★ " + label
            tid = cv.create_text(sx, sy + rpx * 0.85, text=label,
                                 fill="#eaf6fd" if not sel else "#ffe9a8",
                                 font=self.ui_font)
            items.append((tid, sx, sy, rpx))
        self._map_items = items

    # ---------------- run ----------------
    def _close_app(self):
        if self.editor_win and self.editor_win.winfo_exists():
            self.editor_win.close()
            if self.editor_win.winfo_exists():
                return
        self.root.after_cancel(self._frame_job)
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    try:
        app = App()
    except OSError as exc:
        sys.exit(str(exc))
    app.run()


if __name__ == "__main__":
    main()
