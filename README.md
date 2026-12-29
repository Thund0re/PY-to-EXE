# ByteForge — Python to EXE Builder

A lightweight desktop GUI that turns Python scripts into standalone `.exe` files.
It has a liquid glass look with a cyberpunk feel, live build logs, and options for smaller, faster executables.

---

## Features

- **Liquid glass cyberpunk UI**: neon gradient header, glass cards, glowing accents.
- **Fast, light builds**: the *Light & Fast* option adds `--optimize=2` and excludes unused standard library modules.
- **Full PyInstaller control**:
  - Single file (`--onefile`) or folder (`--onedir`).
  - Windowed mode (`--windowed`) for apps without a console window.
  - Optional UPX compression (used only when `upx` is on PATH).
  - Custom exe name with character cleanup.
  - Extra data files (`--add-data`) and hidden imports (`--hidden-import`).
- **Live log console**: color-coded output, copy log, clear log, auto-scroll.
- **Safe cancel**: stops the PyInstaller process tree.
- **Build summary**: shows exe size and build time in the log.
- **Saved settings**: remembers flags, window size, and recent scripts.
- **Portable clipboard**: uses the Windows clipboard API on Windows, Tk clipboard elsewhere.

See [docs/USAGE.md](docs/USAGE.md) for the full usage guide and build tips.

---

## Requirements

- Python 3.9 or newer.
- PyInstaller:

```bash
pip install -r requirements.txt
```

Optional: `pip install pipreqs` to create `requirements.txt` when a project has none.

---

## Quick Start

```bash
git clone <your-repo-url>
cd PY-to-EXE
pip install -r requirements.txt
python main.py
```

1. Pick your target `.py` file.
2. Optional: pick an `.ico` icon.
3. Choose where the exe goes: `portables/` next to the script, or the script folder.
4. Set the mode flags. Keep **Light & Fast** on for smaller exes.
5. Click **Build Executable**.

---

## Output Layout

| Mode | Result |
| --- | --- |
| `portables/` + single file | `<script_dir>/portables/<name>.exe` |
| `portables/` + folder | `<script_dir>/portables/<name>/<name>.exe` |
| same folder + single file | `<script_dir>/<name>.exe` |
| same folder + folder | `<script_dir>/<name>/<name>.exe` |

Temporary folders (`.pybuilder_build/`, `.pybuilder_dist/`) and the `.spec` file are removed after each build.

---

## Project Structure

```text
PY-to-EXE/
├── main.py           # Application source
├── README.md         # Overview
├── docs/
│   └── USAGE.md      # Usage guide, options, build tips
├── requirements.txt  # Dependencies
├── LICENSE           # MIT license
└── .gitignore        # Build outputs and local files
```

---

## License

MIT. See [LICENSE](LICENSE).
