# OneClick Organizer

A modern, **100% offline** Windows 10 & 11 desktop app that sorts messy folders into clean category subfolders in a single click — complete with dry-run preview and instant Undo.

![OneClick Organizer](assets/product_banner.png)

- 👉 **Interactive Browser Demo & Early Access:** https://oneclick-organizer.axonlabs.workers.dev/
- 🎥 **60-Second Video Walkthrough:** https://youtu.be/fIYh16uqCE4
- 🚀 **Product Hunt:** https://www.producthunt.com/products/oneclick-organizer

### Guides
- [How to Clean a Messy Windows Downloads Folder in 1 Click](https://oneclick-organizer.axonlabs.workers.dev/guides/organize-windows-downloads-folder)
- [Best Offline Alternative to DropIt & File Juggler](https://oneclick-organizer.axonlabs.workers.dev/guides/offline-alternative-to-dropit-file-juggler)
- [Sort Photos by EXIF Date & Find Big Files Offline](https://oneclick-organizer.axonlabs.workers.dev/guides/sort-photos-by-date-and-find-big-files-offline)

## Features
- **One-Click Organization by Type & Subcategory:** Sorts top-level files into clean categories (`Images`, `Documents`, `Videos`, `Audio`, `Archives`, `Disk Images`, `Installers`, `Code`, `3D & CAD`, `Fonts`, `Others`) and optional subcategories such as:
  - `Documents/PDFs`, `Documents/Word & Text`, `Documents/Spreadsheets`, `Documents/Presentations`, `Documents/E-Books`
  - `Images/Photos`, `Images/RAW`, `Images/GIFs`, `Images/Vectors & Icons`, `Images/Design Files`
  - `Videos/Subtitles`, `Audio/Lossless`, `Audio/Music & Voice`
  - `Installers/Apps`, `Installers/Scripts`
  - `Code/Python`, `Code/Web`, `Code/Data & Config`, `Code/Source`
  - `Others/Torrents`
- **Smart Size & Age Buckets:**
  - **Big Files** (enabled by default, configurable threshold: `50 MB`, `100 MB`, `250 MB`, `500 MB`, or `1 GB`) — automatically groups large and very big files into size tiers inside `Big Files` (e.g., `Large (100-500 MB)`, `Very Big (500 MB-1 GB)`, `Huge (1 GB+)`) or flat `Big Files` when subcategories are off. Displays total size in the preview and per-file sizes for files ≥ 10 MB in the Activity Log.
  - **Old Files** (optional toggle) — groups files untouched for 6+ months into `Old Files/<Category>`.
- **Quick Folder Presets**: Jump straight to **Downloads**, **Desktop**, or **Documents**, or browse to any folder on your PC.
- **Live Preview Chips**: Instantly shows how many files are ready in each category before you organize.
- **Offline Smart Content Reading (100% private, no API key):** Reads inside randomly named `.pdf`, `.docx`, `.xlsx`, `.pptx`, `.txt`, `.md`, `.rtf`, and `.csv` files (and logs *why* each file matched) to automatically detect:
  - `Documents/Invoices & Receipts`, `Documents/Resumes & CVs`, `Documents/Contracts & Legal`, `Documents/Tax & Finance`, `Documents/Travel & Tickets`, `Documents/Medical & Health`, `Documents/Certificates & IDs`, and `Documents/Study & Notes`.
- **Offline Smart Photo & Screenshot Sorting (EXIF + Resolution):**
  - **Screenshots** (`Images/Screenshots`): Detects screenshot filenames (`Screenshot 2026-...`, `Snip...`) and unnamed PNGs matching exact screen dimensions (without camera EXIF).
  - **Photos by Date Taken** (`Images/Photos/YYYY/MM - Mon`): Reads camera EXIF `DateTimeOriginal` (and logs camera/phone model when available) instead of download/copy dates.
- **Optional AI Photo Categorizer (BYOK Gemini Vision, off by default):** Bring your own Gemini API key (`API Key...`) to sort photos into `Images/AI/` (`People & Portraits`, `Travel & Landscapes`, `Food & Drinks`, `Pets & Animals`, `Documents & Receipts`, `Screenshots & UI`, `Memes & Art`, `Products & Shopping`, `Events & Celebrations`, `Other Photos`). Defaults to **Only unsorted photos** (skips screenshots & EXIF-dated photos already sorted offline!) with a **per-run cap** (default `25` images/click) and sends only resized `512px` JPEG thumbnails during **Organize Now** — never during previews.
- **Smart Subfolder Sorting (toggleable, on by default):** Keeps each subfolder's internal contents 100% intact and groups loose subfolders under `Folders/`:
  - `Folders/Empty Folders`, `Folders/Code & Projects` (auto-detects `.git`, `package.json`, `pyproject.toml`, etc.), `Folders/Big Folders`, `Folders/Old Folders`, `Folders/Media & Photos`, `Folders/Documents`, `Folders/Archives & Backups`, `Folders/Installers & Apps`, `Folders/3D & CAD`, and `Folders/Other Folders`.
  - Automatically skips organizer category folders (`Images`, `Documents`, `Big Files`, `Folders`, etc.), hidden/system folders, and junctions/symlinks.
- **Safe by Default:**
  - Never modifies or flattens the contents inside existing subfolders.
  - Skips hidden/system files (`desktop.ini`, `Thumbs.db`, `.dot` files), Office lock files (`~$*`), and in-progress downloads (`.crdownload`, `.part`, `.tmp`).
  - Skips Windows shortcuts (`.lnk`, `.url`) by default so your Desktop icons stay put (toggleable).
  - Never overwrites existing files — duplicates are auto-renamed (`photo (1).jpg`).
- **Multi-Step Undo**: Click **Undo Last** to restore the previous batch back to exact original paths and remove any category folders left empty. History persists across restarts in `%LOCALAPPDATA%\OneClickOrganizer\history.json` (last 20 runs).
- **Dark & Light Mode**: Automatically follows your Windows theme with a quick toggle switch.

## Free vs. Pro Licensing (Dodo Payments)
OneClick Organizer ships with a ready-to-use **Freemium** licensing system (`core/licensing.py`) powered by **Dodo Payments' public license endpoints** (zero backend server required, \$0/month).

- **Free forever:** Basic file sorting by type (`Images`, `Documents`, `Videos`, etc.), Quick Presets, duplicate auto-rename safety, Activity Log, and **Undo Last**.
- **Pro (one-time license):** Detailed subcategories, `Big Files` size tiers, `Old Files (6+ mo)`, Offline Smart Content Reading, EXIF Photo Date Taken & Screenshot detection, and Smart Subfolder Sorting.

### Going Live in 3 Steps
1. Create a product with **License Keys enabled** on [Dodo Payments](https://dodopayments.com).
2. Open `core/licensing.py` and update:
   - `CHECKOUT_URL` → your Dodo Payments checkout link.
   - `DODO_API_BASE` → `"https://live.dodopayments.com"` (use `"https://test.dodopayments.com"` while testing).
   - `ALLOW_DEMO_KEY = False` *(important — disables the local `ONECLICK-DEMO-PRO` test key before publishing!)*
3. Rebuild `dist\OneClickOrganizer.exe`.

## Run from Source
```powershell
pip install -r requirements.txt
python main.py
```

## Run Tests
```powershell
python -m unittest discover -s tests -v
```

## Rebuild Standalone `.exe`
```powershell
python generate_icon.py
python -m PyInstaller --noconfirm --clean --onefile --windowed --name OneClickOrganizer --icon "assets\app_icon.ico" --add-data "assets\app_icon.ico;assets" --collect-all customtkinter main.py
```
The compiled executable is output to `dist\OneClickOrganizer.exe`.
