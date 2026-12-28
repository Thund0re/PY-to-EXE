# ByteForge Usage Guide

This guide explains every option, the build steps, and how to get smaller and faster `.exe` files.

---

## 1. Build Steps

Click **Build Executable**. ByteForge runs four steps:

1. **Check dependencies**
   - If `requirements.txt` exists next to the script, ByteForge uses it.
   - If it is missing and `pipreqs` is installed, ByteForge generates it.
2. **Install dependencies**
   - Runs `pip install -r requirements.txt` when *Install requirements.txt* is on.
3. **Compile**
   - Runs PyInstaller with your options.
4. **Finalize**
   - Moves the output to the target folder.
   - Deletes temporary files.
   - Logs the exe size and build time.
   - Runs the exe if *Auto-run on success* is on.

---

## 2. Input Fields

| Field | Meaning |
| --- | --- |
| **Target Script** | The `.py` file that starts your app. |
| **Recent ▾** | Last 10 scripts. |
| **Icon (.ico)** | Optional icon for the exe. |
| **EXE Name** | Output name. Illegal characters are removed. Empty uses the script name. |
| **Add Data** | Files or folders to pack. Inside one entry, `;` separates `SOURCE;DEST`. Use `|` between entries. |
| **Hidden Imports** | Modules PyInstaller does not detect. Separate with `,` or `;`. |

**Add Data examples**

- One file: `config.json;.`
- One folder: `assets;assets`
- Two entries: `config.json;.|assets;assets`

`;` separates the source from the destination inside one entry. PyInstaller uses `;` on Windows and `:` on Linux/macOS. `|` separates entries.

---

## 3. Options

| Option | Flag | Notes |
| --- | --- | --- |
| Save to `portables/` | — | Output goes to `<script_dir>/portables/`. |
| Save to script folder | — | Output goes to `<script_dir>/`. |
| Install requirements.txt | — | Runs `pip install -r requirements.txt`. |
| Auto-run on success | — | Starts the exe after a good build. |
| Single File | `--onefile` | One exe. It unpacks to a temp folder at each start, so start is slower. |
| No Console | `--windowed` | Hides the console window. For GUI apps only. |
| UPX Compress | `--upx-dir=...` or `--noupx` | Smaller exe, slower start, more antivirus false alarms. Needs `upx` on PATH. |
| Light & Fast | `--optimize=2` + excludes | Smaller and faster exe. On by default. |

When UPX is off, ByteForge passes `--noupx` so PyInstaller never uses UPX by accident.

---

## 4. Small and Fast EXE Tips

### Pick the right mode

- **`--onedir` starts fastest.** The folder loads files in place. No unpack step.
- **`--onefile` is easiest to share**, but each start unpacks your files to a temp folder. Start time grows with exe size.
- If start speed matters, use `--onedir`. If you need one file, keep it small.

### Keep Light & Fast on

It adds `--optimize=2` and excludes modules your app rarely needs:

`test`, `unittest`, `pydoc`, `doctest`, `idlelib`, `lib2to3`, `ensurepip`, `venv`

This cuts size and start time with no change to normal app behavior.

### Avoid heavy imports

| Import | Why it is heavy | Better choice |
| --- | --- | --- |
| `pandas`, `numpy` | Tens of MB | Use only if you need them. |
| `matplotlib` | Large with all backends | Exclude backends you do not use. |
| `tkinter` | Pulls Tcl/Tk | Use only for GUI apps. |
| `requests` | Pulls `urllib3`, `certifi` | Use `urllib.request` if simple. |

### Use excludes for your own app

Add unused modules to **Hidden Imports**? No — use PyInstaller excludes.
ByteForge excludes the list above. For more, run PyInstaller yourself with `--exclude-module=NAME`, or add them to `LIGHT_EXCLUDES` in `main.py`.

### Code habits that reduce exe size

- Put heavy optional imports inside functions, not at the top.
- Do not import a library for one small task.
- Test with `--onedir` first to see what gets bundled. Open the `_internal` folder.

### Startup habits

- Do heavy work after the window shows. Use `after()` in Tkinter, or a thread.
- Do not scan big folders at start.
- Avoid `--windowed` for CLI apps: it hides useful error output.

### Build speed

- ByteForge no longer passes `--clean`, so PyInstaller reuses its cache. Rebuilds are much faster.
- Uncheck *Install requirements.txt* when dependencies are already installed.

---

## 5. Log Console

- **Colors**: cyan = command, yellow = warning, red = error, green = success.
- **Copy Log**: copies the full log.
- **Clear Log**: empties the log.
- **Auto-scroll**: follows new lines.

---

## 6. Settings File

ByteForge saves settings to:

- Windows: `%USERPROFILE%\.app_builder_gui.json`
- Linux / macOS: `~/.app_builder_gui.json`

Delete the file to reset all settings.

---

## 7. Common Problems

| Problem | Fix |
| --- | --- |
| Exe closes at once | Build without *No Console* to see the error. |
| `ModuleNotFoundError` in the exe | Add the module to **Hidden Imports**. |
| Missing data file | Add it to **Add Data** in `SOURCE;DEST` form. |
| Build is slow | Keep the PyInstaller cache. Do not delete `.pybuilder_build/` mid-way. |
| Antivirus blocks the exe | Turn off UPX. Sign the exe for sharing. |
| Build cancelled, old exe still there | The old exe stays until a new build replaces it. |
| Copy button fails | Check that another app is not holding the clipboard open. Try again. |

---

## 8. Cleaning Up

The app ignores build outputs in git via `.gitignore`:

- `portables/`
- `.pybuilder_build/`
- `.pybuilder_dist/`
- `*.spec`
- `__pycache__/`
