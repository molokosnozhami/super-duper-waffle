# Ocean Notes

A desktop notebook where each note is an island. Explore a 3D ocean with clear turquoise shallows, moving waves, and sunlight on the water, or use the lightweight 2D map. Both views share the same notes and editor.

## Run on EndeavourOS

From the `workspace` folder:

```bash
bash start-ocean-notes.sh
```

You need Python and Tk. On a fresh EndeavourOS install:

```bash
sudo pacman -S --needed python tk
```

The default view is a single desktop window with an interactive 3D lagoon. It needs PyQt6, graphics drivers with OpenGL 3.3 or newer, and the project’s Python dependencies. Install Qt and XWayland on EndeavourOS if they are not already installed:

```bash
sudo pacman -S --needed python-pyqt6 xorg-xwayland
```

Then install the Python dependencies into a local virtual environment:

```bash
python3 -m venv .venv
```

```bash
.venv/bin/python -m pip install -r ocean_notes/requirements-3d.txt
```

The launcher automatically uses `.venv` for 3D if it exists. If 3D cannot start, it prints the reason and falls back to 2D. To choose 2D directly:

```bash
bash start-ocean-notes.sh --2d
```

## Work with notes

Click a card to open its note, or press **Ctrl+N** to create one. **Ctrl+F** focuses search; **Enter** opens the first match. Drag to pan, right-drag to orbit, and scroll to zoom. Pause the waves from the sidebar. Press **F1** for controls.

In the editor, select text, then use **Курсив** (italic), **Шрифт** (font), and **Цвет текста** (text color). **Просмотр** switches to the formatted preview, and **Редактировать** returns to Markdown source. Headings, bold, italic, inline code, lists, task lists, quotes and horizontal rules are previewed. **Ctrl+S** saves; **Esc** or closing the editor saves and exits. Fonts and colors are stored in limited inline HTML spans; other Markdown readers may hide those styles. Standard Markdown italics and plain text remain readable. Raw HTML is not run in the preview.

## Archipelagos and catalogs

Notes can be grouped into archipelago directories. Use **Новый архипелаг** (or the **+** button in the editor) to create one; the destination selector controls where a new island is placed. Creating an archipelago also creates its **catalog note** — the main island placed at the center of that archipelago.

Islands from one directory are packed close together, while different directories are spread apart. **Упорядочить** rebuilds that layout at any time.

Each archipelago has its own sand color (shared by all its islands). Pick a pastel shade or a custom color from **Песок архипелага** in the editor.

A catalog is the main note of an archipelago: it is a big island (2–3× larger) in the center. In the editor you can choose a structure for it: manor, izba, castle, tower, skyscraper, or a stone statue of V. I. Lenin. Island size and richness grow with note content (+5% per 1000 characters).

A subordinate note selects its catalog in **Подчинён каталогу**, which draws a visible tether line to the catalog. Deleting a catalog keeps its subordinate notes and simply removes the link.

Notes are stored in `~/.local/share/ocean-notes/notes/` (or `$XDG_DATA_HOME/ocean-notes/notes/` if set), each as a UTF-8 `.md` file under its archipelago directory. Keep the top `---` metadata block intact when editing a file outside the app; its values use JSON syntax. Archipelago colors live in `archipelagos.json` beside the notes folder. Existing notes are migrated automatically and the old `islands.json` is left untouched as a backup. Close the app before editing the files externally or starting another instance.
