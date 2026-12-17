#!/usr/bin/env python3
"""Ocean Notes — заметки в виде островов в океане (Linux, OpenGL 3.3).

Запуск:            python3 ocean.py
Без 3D-ускорения:  python3 main.py   (2D-карта, тот же редактор)

Управление (3D):
  ЛКМ по острову        — выбрать и открыть заметку
  Перетаскивание ЛКМ    — столкнуть остров с места / тянуть по воде
  ПКМ + движение        — осмотреться
  Колесо                — приблизить/отдалить
  W A S D / стрелки     — полёт над океаном
  N                     — новый остров-заметка
  Esc                   — закрыть окно заметки / снять выделение
  Ctrl+S                — сохранить заметку
  F1                    — справка
"""
from __future__ import annotations

import hashlib
import math
import os
import sys
import time
try:
    import tkinter as tk
    from tkinter import font as tkfont, messagebox, ttk
except ImportError as exc:
    if __name__ == "__main__":
        sys.exit(f"Ocean Notes needs Tk: {exc}\n"
                 "On EndeavourOS: sudo pacman -S --needed tk")
    raise

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from theme import apply_theme, recess, TIDE, WELL, SHELL, MIST, SUN, INK
from editor import NoteEditor
from storage import Store      # noqa: E402

HELP_TEXT = """\
Ocean Notes — ваши заметки как острова в океане 🌊🏝

Камера:
  ПКМ + движение       — осмотреться (свободный взгляд)
  Колесо мыши          — зум
  W/A/S/D или стрелки  — пролететь над океаном

Заметки:
  Клик по острову      — открыть заметку
  Перетащить остров     — переставить его по воде
  N                    — новая заметка (новый остров)
  В окне заметки: Ctrl+S — сохранить, Esc — закрыть
  «Затопить»           — удалить заметку вместе с островом

Остров растёт вместе с объёмом текста. Данные хранятся в
~/.local/share/ocean-notes/notes/
"""


def _seed_from(iid: str) -> int:
    return int(hashlib.md5(iid.encode()).hexdigest()[:8], 16)


# ======================================================================
#  Общая логика приложения (данные, заметки, UI редактора)
# ======================================================================
class CoreApp:
    """Всё, что не зависит от способа рендера сцены."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.store = Store()
        self.selected_id: str | None = None
        self.scale_map: dict[str, float] = {}
        self.rot_map: dict[str, float] = {}
        self.mesh_cache: dict[str, tuple] = {}
        self.editor_win: tk.Toplevel | None = None

        self.cam_target = [0.0, 0.5, 0.0]
        self.cam_yaw = 0.6
        self.cam_pitch = 0.34
        self.cam_dist = 26.0

        self.ui_font = tkfont.Font(family="DejaVu Sans", size=11)
        self.hi_font = tkfont.Font(family="DejaVu Sans", size=13, weight="bold")

    # ---------- геометрия островов ----------
    def island_scale(self, isl: dict) -> float:
        from islandgen import island_scale
        content_len = len(isl.get("content", "")) + len(isl.get("title", ""))
        return round(island_scale(content_len, isl.get("kind", "note")), 3)

    def mesh_for(self, isl: dict):
        color = self.store.folder_color(isl.get("folder", ""))
        kind = isl.get("kind", "note")
        structure = isl.get("structure", "none") if kind == "catalog" else "none"
        content_len = len(isl.get("content", "")) + len(isl.get("title", ""))
        sig = (color, kind, structure, content_len // 200)
        cached = self.mesh_cache.get(isl["id"])
        if cached and cached[0] == sig:
            return cached[1]
        from islandgen import island_meshes

        m = island_meshes(color, seed=_seed_from(isl["id"]), kind=kind,
                          structure=structure, content_len=content_len)
        self.mesh_cache[isl["id"]] = (sig, m)
        return m

    def recompute_maps(self):
        self.scale_map = {i["id"]: self.island_scale(i) for i in self.store.islands}
        self.rot_map = {i["id"]: (_seed_from(i["id"]) % 628) / 100.0
                        for i in self.store.islands}

    # ---------- действия ----------
    def new_note(self):
        ang = (len(self.store.islands) * 2.4) % (2 * math.pi)
        rad = 8 + (len(self.store.islands) % 5) * 4
        x, z = math.cos(ang) * rad, math.sin(ang) * rad
        try:
            isl = self.store.add(title="Новый остров", content="", x=x, z=z)
        except OSError as exc:
            messagebox.showerror('Не удалось создать заметку', str(exc))
            return
        self.after_change()
        self.select(isl["id"], fly=True)
        self.open_by_id(isl["id"])

    def delete_island(self, iid):
        note = self.store.get(iid)
        if note is None or not messagebox.askyesno(
                'Затопить остров?', f'Удалить заметку «{note["title"] or "Без названия"}»?',
                parent=(self.editor_win if self.editor_win and self.editor_win.winfo_exists() else self.side)):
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
        self.mesh_cache.pop(iid, None)
        self.after_change()
        return True

    def select(self, iid: str, fly: bool = True):
        self.selected_id = iid
        self.on_selection_changed(fly)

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
        self.editor_win = NoteEditor(self.root, self.store, note, self.after_change, self.delete_island)

    # hooks для наследников
    def after_change(self):
        raise NotImplementedError

    def on_selection_changed(self, fly: bool):
        raise NotImplementedError


# ======================================================================
#  3D-приложение: GLFW-окно + tkinter (редактор, список, справка)
# ======================================================================
class Ocean3D(CoreApp):
    def __init__(self):
        self._glfw = None
        self.renderer = None
        self._drag_island = None
        self._drag_moved = False
        self._drag_origin = None
        self._look = False
        self._last_mouse = (0.0, 0.0)
        self._wave_time = 0.0
        self._last_frame = time.monotonic()
        self._waves_paused = False
        self._keys: set[str] = set()
        self._fly_target = None
        self._frame_job = None

        # tkinter-часть живёт скрытой (нужна для Text/Toplevel)
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("Ocean Notes")
        try:
            self._initialize()
        except Exception:
            self.close()
            raise

    def _initialize(self):
        from renderer import OceanRenderer
        import glfw
        self._glfw = glfw
        self.renderer = OceanRenderer(1280, 800)
        self.renderer.init()
        super().__init__(self.root)
        self._style_tk()
        glfw.set_cursor_pos_callback(self.renderer.win, self._on_cursor)
        glfw.set_mouse_button_callback(self.renderer.win, self._mouse_button)
        glfw.set_scroll_callback(self.renderer.win, self._on_scroll)
        glfw.set_key_callback(self.renderer.win, self._on_key)
        glfw.set_framebuffer_size_callback(self.renderer.win, self._on_fbsize)
        self._on_fbsize(self.renderer.win, *glfw.get_framebuffer_size(self.renderer.win))

        self.recompute_maps()
        self.upload_all()
        self._build_side_ui()
        self.side.protocol("WM_DELETE_WINDOW", self._request_close)
        if self.store.first_run:
            self._demo_seed()
        self._frame_job = self.root.after(10, self._loop)

    # ---------------- стили и сайд-панель ----------------
    def _style_tk(self):
        apply_theme(self.root, self.ui_font, self.hi_font)

    def _build_side_ui(self):
        """Отдельное окно-«шхуна» со списком островов рядом с 3D."""
        self.side = tk.Toplevel(self.root)
        self.side.title("Острова")
        self.side.configure(bg=TIDE)
        self.side.geometry("300x640+40+80")
        frm = ttk.Frame(self.side, style="Ocean.TFrame", padding=8)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="🗺  Список островов", style="Title.TLabel").pack(anchor="w")
        lb_frame = ttk.Frame(frm, style="Ocean.TFrame")
        recess(lb_frame)
        lb_frame.pack(fill="both", expand=True, pady=6)
        self.listbox = tk.Listbox(lb_frame, bg=WELL, fg=SHELL,
                                  font=self.ui_font, relief="flat",
                                  activestyle="none", highlightthickness=0,
                                  selectbackground=SUN,
                                  selectforeground=INK)
        self.listbox.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(lb_frame, command=self.listbox.yview)
        sb.pack(side="right", fill="y")
        self.listbox.configure(yscrollcommand=sb.set)
        self.listbox.bind("<Double-Button-1>", lambda e: self._list_open())
        self.listbox.bind("<Return>", lambda e: self._list_open())
        self.listbox.bind("<Delete>", lambda e: self._list_delete())
        btns = ttk.Frame(frm, style="Ocean.TFrame")
        btns.pack(fill="x")
        ttk.Button(btns, text="Новый остров (N)",
                   command=self.new_note).pack(fill="x", pady=2)
        ttk.Button(btns, text="Справка (F1)",
                   command=self.show_help).pack(fill="x", pady=2)
        self.wave_button = ttk.Button(btns, text="Остановить волны", command=self._toggle_waves)
        self.wave_button.pack(fill="x", pady=2)

        self.status = tk.Label(frm, text="", bg=WELL, fg=MIST,
                               anchor="w", font=self.ui_font, padx=8, pady=4)
        self.status.pack(fill="x", side="bottom", pady=(6, 0))
        self.refresh_list()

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
        win.geometry("540x480+200+120")

    # ---------------- синхронизация ----------------
    def upload_all(self):
        meshes = {i["id"]: self.mesh_for(i) for i in self.store.islands}
        self.renderer.upload_islands(meshes)

    def after_change(self):
        self.recompute_maps()
        self.upload_all()
        self.refresh_list()

    def refresh_list(self):
        self.listbox.delete(0, "end")
        for isl in sorted(self.store.islands, key=lambda i: i["modified"], reverse=True):
            title = (isl["title"].strip() or "Без названия").splitlines()[0][:36]
            date = time.strftime("%d.%m", time.localtime(isl["modified"]))
            self.listbox.insert("end", f"◍  {title}   ·  {date}")
            if isl["id"] == self.selected_id:
                n = self.listbox.size() - 1
                self.listbox.selection_clear(0, "end")
                self.listbox.selection_set(n)
                self.listbox.itemconfig(n, bg=SUN, fg=INK)
        self.status.config(text=f"Островов: {len(self.store.islands)}")

    def on_selection_changed(self, fly: bool):
        if fly and self.selected_id:
            isl = self.store.get(self.selected_id)
            if isl:
                self._fly_target = (isl["x"], isl["z"])
        self.refresh_list()

    def _list_open(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        ordered = sorted(self.store.islands, key=lambda i: i["modified"], reverse=True)
        if sel[0] < len(ordered):
            isl = ordered[sel[0]]
            self.select(isl["id"], fly=True)
            self.open_by_id(isl["id"])

    def _list_delete(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        ordered = sorted(self.store.islands, key=lambda i: i["modified"], reverse=True)
        if sel[0] < len(ordered):
            self.delete_island(ordered[sel[0]]["id"])

    def _demo_seed(self):
        demo = [
            ("Добро пожаловать", "Это океан ваших заметок.\n\nДвойной клик по острову — "
             "откроется заметка. Перетаскивайте острова ЛКМ, летайте WASD, "
             "осматривайтесь правой кнопкой.", 0, 0),
            ("Список покупок", "- Кофе\n- Хлеб\n- Рыба", 12, -8),
            ("Идея", "Заметки — это острова… сделано 🏝", -10, 10),
        ]
        for t, c, x, z in demo:
            self.store.add(title=t, content=c, x=x, z=z)
        self.after_change()

    def _on_fbsize(self, win, w, h):
        self.renderer.width = max(w, 1)
        self.renderer.height = max(h, 1)
        try:
            self.renderer.set_viewport()
        except Exception:
            pass

    # ---------------- ввод GLFW ----------------
    def _mods_ctrl(self, mods) -> bool:
        glfw = self._glfw
        return bool(mods & (glfw.MOD_CONTROL | glfw.MOD_SHIFT | glfw.MOD_ALT | glfw.MOD_SUPER))

    def _on_cursor(self, win, x, y):
        glfw = self._glfw
        if self._look:
            dx = x - self._last_mouse[0]
            dy = y - self._last_mouse[1]
            self.cam_yaw -= dx * 0.004
            self.cam_pitch = min(1.45, max(0.06, self.cam_pitch + dy * 0.004))
        elif self._drag_island:
            hit = self._screen_to_water(x, y)
            if hit:
                self._drag_moved = True
                isl = self.store.get(self._drag_island)
                if isl:
                    isl["x"], isl["z"] = hit
                    self.status.config(
                        text=f"«{isl['title']}» плывёт: ({isl['x']:.0f}, {isl['z']:.0f})")
        self._last_mouse = (x, y)

    def _mouse_button(self, win, button, action, mods):
        glfw = self._glfw
        if action == glfw.PRESS:
            if button == glfw.MOUSE_BUTTON_RIGHT:
                self._look = True
                glfw.set_input_mode(win, glfw.CURSOR, glfw.CURSOR_DISABLED)
            elif button == glfw.MOUSE_BUTTON_LEFT:
                x, y = glfw.get_cursor_pos(win)
                iid = self._pick(x, y)
                self._last_mouse = (x, y)
                self._drag_moved = False
                if iid:
                    self._drag_island = iid
                    note = self.store.get(iid)
                    self._drag_origin = (note["x"], note["z"])
                    self.select(iid, fly=False)
        elif action == glfw.RELEASE:
            if button == glfw.MOUSE_BUTTON_RIGHT and self._look:
                self._look = False
                glfw.set_input_mode(win, glfw.CURSOR, glfw.CURSOR_NORMAL)
            elif button == glfw.MOUSE_BUTTON_LEFT and self._drag_island:
                if not self._drag_moved:
                    self.open_by_id(self._drag_island)
                else:
                    self._save_drag()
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
        self.refresh_list()

    def _on_scroll(self, win, xoff, yoff):
        self.cam_dist = min(140.0, max(5.0, self.cam_dist * (1.0 - 0.12 * yoff)))

    def _on_key(self, win, key, scancode, action, mods):
        glfw = self._glfw
        pressed = action in (glfw.PRESS, glfw.REPEAT)
        if pressed:
            if key in (glfw.KEY_W, glfw.KEY_UP):
                self._keys.add("f")
            if key in (glfw.KEY_S, glfw.KEY_DOWN):
                self._keys.add("b")
            if key in (glfw.KEY_A, glfw.KEY_LEFT):
                self._keys.add("l")
            if key in (glfw.KEY_D, glfw.KEY_RIGHT):
                self._keys.add("r")
            if key == glfw.KEY_N and action == glfw.PRESS and not self._mods_ctrl(mods):
                self.new_note()
            if key == glfw.KEY_F1:
                self.show_help()
            if key == glfw.KEY_ESCAPE:
                if self.editor_win and self.editor_win.winfo_exists():
                    self.editor_win.event_generate("<Escape>")
                else:
                    self.selected_id = None
                    self.refresh_list()
        else:
            for k, keys in (("f", (glfw.KEY_W, glfw.KEY_UP)),
                            ("b", (glfw.KEY_S, glfw.KEY_DOWN)),
                            ("l", (glfw.KEY_A, glfw.KEY_LEFT)),
                            ("r", (glfw.KEY_D, glfw.KEY_RIGHT))):
                if key in keys:
                    self._keys.discard(k)

    # ---------------- проекция/picking ----------------
    def _basis(self):
        cy, sy = math.cos(self.cam_yaw), math.sin(self.cam_yaw)
        cp, sp = math.cos(self.cam_pitch), math.sin(self.cam_pitch)
        fwd = (-sy * cp, -sp, -cy * cp)
        right = (cy, 0.0, -sy)
        up = (-sy * sp, cp, -cy * sp)
        return fwd, right, up

    def _cam_eye(self):
        cp, sp = math.cos(self.cam_pitch), math.sin(self.cam_pitch)
        return (self.cam_target[0] + self.cam_dist * math.sin(self.cam_yaw) * cp,
                self.cam_target[1] + self.cam_dist * sp,
                self.cam_target[2] + self.cam_dist * math.cos(self.cam_yaw) * cp)

    def _project(self, x, y, z):
        fwd, right, up = self._basis()
        eye = self._cam_eye()
        w, h = (max(n, 1) for n in self._glfw.get_window_size(self.renderer.win))
        d = (x - eye[0], y - eye[1], z - eye[2])
        px = d[0] * right[0] + d[1] * right[1] + d[2] * right[2]
        py = d[0] * up[0] + d[1] * up[1] + d[2] * up[2]
        pz = d[0] * fwd[0] + d[1] * fwd[1] + d[2] * fwd[2]
        if pz <= 0.1:
            return None
        f = (h * 0.5) / math.tan(math.radians(55) / 2)
        return w / 2 + px * f / pz, h / 2 - py * f / pz, pz

    def _pick(self, mx, my):
        best, bestd = None, 1e18
        for isl in self.store.islands:
            p = self._project(isl["x"], 0.55 * self.scale_map.get(isl["id"], 1.5),
                              isl["z"])
            if not p:
                continue
            sx, sy, dist = p
            r = max(18.0, self.scale_map.get(isl["id"], 1.5) * 520.0 / max(dist, 1.0))
            d = math.hypot(mx - sx, my - sy)
            if d < r and dist < bestd:
                bestd, best = dist, isl["id"]
        return best

    def _screen_to_water(self, mx, my):
        fwd, right, up = self._basis()
        eye = self._cam_eye()
        w, h = (max(n, 1) for n in self._glfw.get_window_size(self.renderer.win))
        tan_h = math.tan(math.radians(55) / 2)
        ndx = (mx - w / 2) / (h * 0.5) * tan_h
        ndy = -(my - h / 2) / (h * 0.5) * tan_h
        d = (fwd[0] + right[0] * ndx + up[0] * ndy,
             fwd[1] + right[1] * ndx + up[1] * ndy,
             fwd[2] + right[2] * ndx + up[2] * ndy)
        if abs(d[1]) < 1e-6:
            return None
        t = -eye[1] / d[1]
        if t <= 0:
            return None
        return (eye[0] + d[0] * t, eye[2] + d[2] * t)

    # ---------------- главный цикл ----------------
    def _loop(self):
        self._frame_job = None
        glfw = self._glfw
        now = time.monotonic()
        dt = min(now - self._last_frame, .05)
        self._last_frame = now
        if not self._waves_paused:
            self._wave_time += dt
        speed = self.cam_dist * 0.9 * dt
        k = self._keys
        fwd = ("f" in k) - ("b" in k)
        strafe = ("r" in k) - ("l" in k)
        if fwd or strafe:
            yaw = self.cam_yaw
            self.cam_target[0] += (-math.sin(yaw) * fwd + math.cos(yaw) * strafe) * speed
            self.cam_target[2] += (-math.cos(yaw) * fwd - math.sin(yaw) * strafe) * speed
        ft = self._fly_target
        if ft:
            tx, tz = ft
            cx, _, cz = self.cam_target
            nx, nz = cx + (tx - cx) * 0.07, cz + (tz - cz) * 0.07
            self.cam_target = [nx, self.cam_target[1], nz]
            if math.hypot(tx - nx, tz - nz) < 0.3:
                self._fly_target = None

        glfw.poll_events()
        if glfw.window_should_close(self.renderer.win):
            glfw.set_window_should_close(self.renderer.win, False)
            if self._request_close():
                return
        eye = self._cam_eye()
        self.renderer.render(self._wave_time, eye, tuple(self.cam_target),
                             self.store.islands, self.selected_id,
                             self.scale_map, self.rot_map)
        glfw.swap_buffers(self.renderer.win)
        self._frame_job = self.root.after(10, self._loop)

    def _request_close(self):
        if self.editor_win and self.editor_win.winfo_exists():
            self.editor_win.close()
            if self.editor_win.winfo_exists():
                return False
        self.root.quit()
        return True

    def run(self):
        try:
            self.root.mainloop()
        finally:
            self.close()

    def close(self):
        if self._frame_job is not None:
            self.root.after_cancel(self._frame_job)
            self._frame_job = None
        try:
            if self.renderer is not None:
                self.renderer.destroy()
        finally:
            self.root.destroy()


# ======================================================================
#  Точка входа: пробуем 3D, иначе — 2D-карта (main.py)
# ======================================================================
def main():
    try:
        app = Ocean3D()
    except OSError as ex:
        sys.exit(str(ex))
    except Exception as ex:
        print(f"[ocean] 3D недоступен: {ex.__class__.__name__}: {ex}", file=sys.stderr)
        print("[ocean] Запускаю режим карты (2D)…", file=sys.stderr)
        from main import main as run_map
        run_map()
    else:
        app.run()


if __name__ == "__main__":
    main()
