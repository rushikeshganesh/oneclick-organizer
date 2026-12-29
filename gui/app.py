"""Modern CustomTkinter desktop GUI for OneClick File Organizer."""

from __future__ import annotations

import os
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from core.categories import BIG_FILE_PRESETS_MB, format_file_size
from core.licensing import LicenseManager
from core.organizer import (
    FileOrganizer,
    OrganizeOptions,
    OrganizeResult,
    UndoResult,
    get_common_folders,
)
from gui.ai_dialog import AISettingsDialog
from gui.license_dialog import LicenseDialog

APP_TITLE = "OneClick Organizer"
# Set to True whenever you want to expose the optional BYOK Gemini AI Photo Categorizer UI.
SHOW_AI_PHOTO_UI = False

# Visual palette (light, dark) tuples
BG_APP = ("#F3F5F9", "#0F172A")
BG_CARD = ("#FFFFFF", "#1E293B")
BG_CHIP = ("#EEF2FF", "#273449")
BORDER_CARD = ("#E2E8F0", "#334155")
TEXT_PRIMARY = ("#0F172A", "#F8FAFC")
TEXT_SECONDARY = ("#64748B", "#94A3B8")
ACCENT = ("#2563EB", "#3B82F6")
ACCENT_HOVER = ("#1D4ED8", "#2563EB")
BTN_SECONDARY = ("#E2E8F0", "#334155")
BTN_SECONDARY_HOVER = ("#CBD5E1", "#475569")
BTN_PRESET_ACTIVE = ("#DBEAFE", "#1E3A5F")
BTN_PRESET_ACTIVE_TEXT = ("#1D4ED8", "#93C5FD")
CHIP_FOLDER_BG = ("#ECFDF5", "#14352B")
CHIP_FOLDER_TEXT = ("#047857", "#6EE7B7")
CHIP_SMART_BG = ("#F3E8FF", "#2E1A47")
CHIP_SMART_TEXT = ("#7E22CE", "#D8B4FE")
CHIP_PHOTO_BG = ("#E0F2FE", "#0C2D48")
CHIP_PHOTO_TEXT = ("#0369A1", "#7DD3FC")
BADGE_FREE_BG = ("#FEF3C7", "#452C0F")
BADGE_FREE_TEXT = ("#B45309", "#FCD34D")
BADGE_PRO_BG = ("#D1FAE5", "#12382B")
BADGE_PRO_TEXT = ("#047857", "#6EE7B7")

SMART_DOC_CATEGORIES: frozenset[str] = frozenset({
    "Documents/Invoices & Receipts",
    "Documents/Resumes & CVs",
    "Documents/Contracts & Legal",
    "Documents/Tax & Finance",
    "Documents/Travel & Tickets",
    "Documents/Medical & Health",
    "Documents/Certificates & IDs",
    "Documents/Study & Notes",
})
STATUS_OK = ("#047857", "#34D399")
STATUS_WARN = ("#B45309", "#FBBF24")
STATUS_INFO = ("#1D4ED8", "#60A5FA")


def resource_path(relative_path: str) -> Path:
    """Resolve asset paths for both source execution and PyInstaller bundles."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / relative_path


class OrganizerApp(ctk.CTk):
    """Main window for OneClick File Organizer."""

    def __init__(self) -> None:
        super().__init__()

        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        self.license_manager = LicenseManager(auto_trial=True)
        self.organizer = FileOrganizer(license_manager=self.license_manager)
        self.common_folders = get_common_folders()
        self._is_busy = False
        self._scan_token = 0

        # Default target folder: Downloads if available, otherwise home directory
        initial_folder = self.common_folders.get("Downloads", Path.home())
        self.folder_var = tk.StringVar(value=str(initial_folder))
        self.skip_shortcuts_var = tk.BooleanVar(value=True)
        self.include_others_var = tk.BooleanVar(value=True)
        is_pro = self.license_manager.is_pro
        self.use_subcategories_var = tk.BooleanVar(value=is_pro)
        self.separate_big_files_var = tk.BooleanVar(value=is_pro)
        self.big_file_label_var = tk.StringVar(value="100 MB")
        self.separate_old_files_var = tk.BooleanVar(value=False)
        self.sort_subfolders_var = tk.BooleanVar(value=is_pro)
        self.smart_content_var = tk.BooleanVar(value=is_pro)
        self.smart_images_var = tk.BooleanVar(value=is_pro)
        self.ai_photos_var = tk.BooleanVar(value=False)

        self._preset_buttons: dict[str, ctk.CTkButton] = {}
        self._chip_widgets: list[ctk.CTkLabel] = []

        self._configure_window()
        self._build_ui()
        self._apply_license_ui()
        self._refresh_folder_state()
        self._update_undo_button()
        self._maybe_revalidate_license_in_background()

    def _configure_window(self) -> None:
        self.title(APP_TITLE)
        width, height = (820, 750) if SHOW_AI_PHOTO_UI else (800, 720)
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        pos_x = max(0, (screen_w - width) // 2)
        pos_y = max(0, (screen_h - height) // 2)
        self.geometry(f"{width}x{height}+{pos_x}+{pos_y}")
        self.minsize(740, 620)
        self.configure(fg_color=BG_APP)

        icon_path = resource_path("assets/app_icon.ico")
        if icon_path.exists():
            try:
                self.iconbitmap(str(icon_path))
            except tk.TclError:
                pass

    def _build_ui(self) -> None:
        container = ctk.CTkFrame(self, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=24, pady=20)

        # ---- Header ----
        header = ctk.CTkFrame(container, fg_color="transparent")
        header.pack(fill="x", pady=(0, 14))

        title_col = ctk.CTkFrame(header, fg_color="transparent")
        title_col.pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            title_col,
            text="OneClick Organizer",
            font=ctk.CTkFont(family="Segoe UI", size=24, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).pack(anchor="w")

        ctk.CTkLabel(
            title_col,
            text="Sort messy folders into clean categories in a single click — with instant undo.",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        header_right = ctk.CTkFrame(header, fg_color="transparent")
        header_right.pack(side="right", anchor="n", pady=(4, 0))

        self.license_btn = ctk.CTkButton(
            header_right,
            text="Free · Upgrade",
            height=28,
            width=126,
            corner_radius=14,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BADGE_FREE_BG,
            hover_color=BTN_SECONDARY_HOVER,
            text_color=BADGE_FREE_TEXT,
            command=lambda: self._open_license_dialog(),
        )
        self.license_btn.pack(side="left", padx=(0, 12))

        self.theme_switch = ctk.CTkSwitch(
            header_right,
            text="Dark mode",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
            command=self._toggle_theme,
            width=44,
        )
        self.theme_switch.pack(side="left")
        if ctk.get_appearance_mode().lower() == "dark":
            self.theme_switch.select()

        # ---- Folder Selection Card ----
        folder_card = ctk.CTkFrame(
            container,
            fg_color=BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_CARD,
        )
        folder_card.pack(fill="x", pady=(0, 12))

        folder_inner = ctk.CTkFrame(folder_card, fg_color="transparent")
        folder_inner.pack(fill="x", padx=16, pady=14)

        preset_row = ctk.CTkFrame(folder_inner, fg_color="transparent")
        preset_row.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(
            preset_row,
            text="Target Folder",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(side="left")

        preset_btns_frame = ctk.CTkFrame(preset_row, fg_color="transparent")
        preset_btns_frame.pack(side="right")

        for name in ("Downloads", "Desktop", "Documents"):
            if name not in self.common_folders:
                continue
            btn = ctk.CTkButton(
                preset_btns_frame,
                text=name,
                width=84,
                height=28,
                corner_radius=8,
                font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                fg_color=BTN_SECONDARY,
                hover_color=BTN_SECONDARY_HOVER,
                text_color=TEXT_PRIMARY,
                command=lambda n=name: self._select_preset(n),
            )
            btn.pack(side="left", padx=(6, 0))
            self._preset_buttons[name] = btn

        path_row = ctk.CTkFrame(folder_inner, fg_color="transparent")
        path_row.pack(fill="x")

        self.folder_entry = ctk.CTkEntry(
            path_row,
            textvariable=self.folder_var,
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            border_color=BORDER_CARD,
        )
        self.folder_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.folder_entry.bind("<Return>", lambda _e: self._refresh_folder_state())
        self.folder_entry.bind("<FocusOut>", lambda _e: self._refresh_folder_state())

        self.browse_btn = ctk.CTkButton(
            path_row,
            text="Browse...",
            width=86,
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            text_color=TEXT_PRIMARY,
            command=self._browse_folder,
        )
        self.browse_btn.pack(side="left", padx=(0, 6))

        self.open_btn = ctk.CTkButton(
            path_row,
            text="Open",
            width=66,
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            text_color=TEXT_PRIMARY,
            command=self._open_target_folder,
        )
        self.open_btn.pack(side="left")

        # ---- Snapshot Preview Card ----
        preview_card = ctk.CTkFrame(
            container,
            fg_color=BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_CARD,
        )
        preview_card.pack(fill="x", pady=(0, 12))

        preview_inner = ctk.CTkFrame(preview_card, fg_color="transparent")
        preview_inner.pack(fill="x", padx=16, pady=12)

        preview_header = ctk.CTkFrame(preview_inner, fg_color="transparent")
        preview_header.pack(fill="x")

        self.summary_label = ctk.CTkLabel(
            preview_header,
            text="Scanning folder...",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        )
        self.summary_label.pack(side="left")

        self.refresh_btn = ctk.CTkButton(
            preview_header,
            text="Refresh",
            width=68,
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            fg_color="transparent",
            hover_color=BTN_SECONDARY,
            text_color=TEXT_SECONDARY,
            command=self._refresh_folder_state,
        )
        self.refresh_btn.pack(side="right")

        self.chips_frame = ctk.CTkFrame(preview_inner, fg_color="transparent")
        self.chips_frame.pack(fill="x", pady=(8, 0))

        # ---- Options Card ----
        options_card = ctk.CTkFrame(
            container,
            fg_color=BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_CARD,
        )
        options_card.pack(fill="x", pady=(0, 14))

        options_inner = ctk.CTkFrame(options_card, fg_color="transparent")
        options_inner.pack(fill="x", padx=16, pady=10)

        options_row_top = ctk.CTkFrame(options_inner, fg_color="transparent")
        options_row_top.pack(fill="x", pady=(0, 8))

        self.subcategories_cb = ctk.CTkCheckBox(
            options_row_top,
            text="Use subcategories (PDFs, Photos, Web...)",
            variable=self.use_subcategories_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
            command=lambda: self._on_pro_option_click(self.use_subcategories_var, "Detailed subcategories"),
        )
        self.subcategories_cb.pack(side="left", padx=(0, 18))

        self.big_files_cb = ctk.CTkCheckBox(
            options_row_top,
            text="Big Files >=",
            variable=self.separate_big_files_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
            command=self._on_big_files_toggle,
        )
        self.big_files_cb.pack(side="left", padx=(0, 6))

        self.big_file_menu = ctk.CTkOptionMenu(
            options_row_top,
            values=list(BIG_FILE_PRESETS_MB.keys()),
            variable=self.big_file_label_var,
            width=88,
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BTN_SECONDARY,
            button_color=BTN_SECONDARY_HOVER,
            button_hover_color=ACCENT,
            text_color=TEXT_PRIMARY,
            command=lambda _val: self._refresh_folder_state(),
        )
        self.big_file_menu.pack(side="left", padx=(0, 18))

        self.old_files_cb = ctk.CTkCheckBox(
            options_row_top,
            text="Old Files (6+ mo)",
            variable=self.separate_old_files_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
            command=lambda: self._on_pro_option_click(self.separate_old_files_var, "Old Files (6+ mo)"),
        )
        self.old_files_cb.pack(side="left")

        options_row_bottom = ctk.CTkFrame(options_inner, fg_color="transparent")
        options_row_bottom.pack(fill="x")

        self.smart_content_cb = ctk.CTkCheckBox(
            options_row_bottom,
            text="Smart docs",
            variable=self.smart_content_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
            command=lambda: self._on_pro_option_click(self.smart_content_var, "Smart docs content reading"),
        )
        self.smart_content_cb.pack(side="left", padx=(0, 14))

        self.smart_images_cb = ctk.CTkCheckBox(
            options_row_bottom,
            text="Photos (EXIF) & Screenshots",
            variable=self.smart_images_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
            command=lambda: self._on_pro_option_click(self.smart_images_var, "Photos (EXIF) & Screenshots"),
        )
        self.smart_images_cb.pack(side="left", padx=(0, 14))

        self.sort_subfolders_cb = ctk.CTkCheckBox(
            options_row_bottom,
            text="Sort subfolders",
            variable=self.sort_subfolders_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
            command=lambda: self._on_pro_option_click(self.sort_subfolders_var, "Smart subfolder sorting"),
        )
        self.sort_subfolders_cb.pack(side="left", padx=(0, 14))

        self.skip_shortcuts_cb = ctk.CTkCheckBox(
            options_row_bottom,
            text="Skip shortcuts",
            variable=self.skip_shortcuts_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
            command=self._refresh_folder_state,
        )
        self.skip_shortcuts_cb.pack(side="left", padx=(0, 14))

        self.include_others_cb = ctk.CTkCheckBox(
            options_row_bottom,
            text='"Others"',
            variable=self.include_others_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
            command=self._refresh_folder_state,
        )
        self.include_others_cb.pack(side="left")

        options_row_ai = ctk.CTkFrame(options_inner, fg_color="transparent")
        if SHOW_AI_PHOTO_UI:
            options_row_ai.pack(fill="x", pady=(8, 0))

        self.ai_photos_cb = ctk.CTkCheckBox(
            options_row_ai,
            text="AI Photo Categorizer (Gemini Vision)",
            variable=self.ai_photos_var,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_PRIMARY,
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
            command=self._on_ai_photos_toggle,
        )
        self.ai_photos_cb.pack(side="left", padx=(0, 10))

        self.ai_key_btn = ctk.CTkButton(
            options_row_ai,
            text="API Key...",
            width=76,
            height=24,
            corner_radius=6,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            text_color=TEXT_PRIMARY,
            command=self._open_ai_settings,
        )
        self.ai_key_btn.pack(side="left", padx=(0, 8))

        self.ai_hint_label = ctk.CTkLabel(
            options_row_ai,
            text="Optional · sends 512px thumbnails only when organizing",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_SECONDARY,
        )
        self.ai_hint_label.pack(side="left")

        # ---- Primary One-Click Action Bar ----
        action_row = ctk.CTkFrame(container, fg_color="transparent")
        action_row.pack(fill="x", pady=(0, 10))

        self.organize_btn = ctk.CTkButton(
            action_row,
            text="Organize Now",
            height=48,
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            text_color="#FFFFFF",
            command=self._start_organize,
        )
        self.organize_btn.pack(side="left", fill="x", expand=True, padx=(0, 10))

        self.undo_btn = ctk.CTkButton(
            action_row,
            text="Undo Last",
            width=190,
            height=48,
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            text_color=TEXT_PRIMARY,
            command=self._start_undo,
        )
        self.undo_btn.pack(side="right")

        # ---- Status + Progress Bar ----
        status_row = ctk.CTkFrame(container, fg_color="transparent")
        status_row.pack(fill="x", pady=(0, 6))

        self.status_label = ctk.CTkLabel(
            status_row,
            text="Ready. Choose a folder and click Organize Now.",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
            anchor="w",
        )
        self.status_label.pack(side="left", fill="x", expand=True)

        self.progress_bar = ctk.CTkProgressBar(container, height=6, corner_radius=3)
        self.progress_bar.pack(fill="x", pady=(0, 12))
        self.progress_bar.set(0)

        # ---- Activity Log Card ----
        log_card = ctk.CTkFrame(
            container,
            fg_color=BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_CARD,
        )
        log_card.pack(fill="both", expand=True)

        log_header = ctk.CTkFrame(log_card, fg_color="transparent")
        log_header.pack(fill="x", padx=14, pady=(10, 4))

        ctk.CTkLabel(
            log_header,
            text="Activity Log",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(side="left")

        ctk.CTkButton(
            log_header,
            text="Clear",
            width=54,
            height=24,
            corner_radius=6,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            fg_color="transparent",
            hover_color=BTN_SECONDARY,
            text_color=TEXT_SECONDARY,
            command=self._clear_log,
        ).pack(side="right")

        self.log_box = ctk.CTkTextbox(
            log_card,
            font=ctk.CTkFont(family="Consolas", size=11),
            corner_radius=8,
            border_width=0,
            wrap="word",
            fg_color="transparent",
            text_color=TEXT_SECONDARY,
        )
        self.log_box.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.log_box.configure(state="disabled")

    def _toggle_theme(self) -> None:
        if self.theme_switch.get() == 1:
            ctk.set_appearance_mode("Dark")
        else:
            ctk.set_appearance_mode("Light")

    def _select_preset(self, name: str) -> None:
        path = self.common_folders.get(name)
        if path:
            self.folder_var.set(str(path))
            self._refresh_folder_state()

    def _browse_folder(self) -> None:
        current = self.folder_var.get().strip()
        initial_dir = current if Path(current).exists() else str(Path.home())
        selected = filedialog.askdirectory(initialdir=initial_dir, title="Select folder to organize")
        if selected:
            self.folder_var.set(str(Path(selected)))
            self._refresh_folder_state()

    def _open_target_folder(self) -> None:
        folder = Path(self.folder_var.get().strip())
        if folder.exists() and folder.is_dir():
            try:
                os.startfile(str(folder))  # type: ignore[attr-defined]
            except OSError as exc:
                self._set_status(f"Could not open folder: {exc}", STATUS_WARN)
        else:
            self._set_status("Selected folder does not exist.", STATUS_WARN)

    def _highlight_active_preset(self, current_folder: Path) -> None:
        try:
            current_resolved = current_folder.resolve()
        except OSError:
            current_resolved = current_folder

        for name, btn in self._preset_buttons.items():
            preset_path = self.common_folders[name]
            try:
                is_match = preset_path.resolve() == current_resolved
            except OSError:
                is_match = False

            if is_match:
                btn.configure(fg_color=BTN_PRESET_ACTIVE, text_color=BTN_PRESET_ACTIVE_TEXT)
            else:
                btn.configure(fg_color=BTN_SECONDARY, text_color=TEXT_PRIMARY)

    def _on_ai_photos_toggle(self) -> None:
        if not self.license_manager.is_pro:
            self.ai_photos_var.set(False)
            self._open_license_dialog(feature_prompt="AI Photo Categorizer")
            return
        if self.ai_photos_var.get() and not self.organizer.ai_categorizer.is_configured:
            self.ai_photos_var.set(False)
            self._open_ai_settings(auto_enable_on_save=True)
            return
        self._refresh_folder_state()

    def _open_ai_settings(self, *, auto_enable_on_save: bool = False) -> None:
        if not self.license_manager.is_pro:
            self._open_license_dialog(feature_prompt="AI Photo Categorizer")
            return

        def on_saved(configured: bool) -> None:
            if configured and auto_enable_on_save:
                self.ai_photos_var.set(True)
            elif not configured:
                self.ai_photos_var.set(False)
            status = "Gemini API key saved — AI Photo Categorizer ready." if configured else "Gemini API key cleared."
            self._set_status(status, STATUS_OK if configured else STATUS_INFO)
            self._refresh_folder_state()

        AISettingsDialog(
            self,
            self.organizer.ai_categorizer.settings_store,
            on_saved=on_saved,
        )

    def _current_options(self) -> OrganizeOptions:
        return OrganizeOptions(
            skip_shortcuts=self.skip_shortcuts_var.get(),
            include_others=self.include_others_var.get(),
            use_subcategories=self.use_subcategories_var.get(),
            separate_big_files=self.separate_big_files_var.get(),
            big_file_mb=BIG_FILE_PRESETS_MB.get(self.big_file_label_var.get(), 100),
            separate_old_files=self.separate_old_files_var.get(),
            old_file_days=180,
            sort_subfolders=self.sort_subfolders_var.get(),
            smart_content=self.smart_content_var.get(),
            smart_images=self.smart_images_var.get(),
            ai_photos=SHOW_AI_PHOTO_UI and self.ai_photos_var.get(),
        )

    def _apply_license_ui(self, *, auto_enable_pro_defaults: bool = False) -> None:
        is_pro = self.license_manager.is_pro
        if is_pro:
            if self.license_manager.state.mode == "demo":
                label = "PRO · Demo"
            elif self.license_manager.state.mode == "trial":
                days = self.license_manager.trial_days_left
                label = f"PRO Trial · {days}d left"
            else:
                label = "PRO Active"
            self.license_btn.configure(
                text=label,
                fg_color=BADGE_PRO_BG,
                text_color=BADGE_PRO_TEXT,
            )
            self.subcategories_cb.configure(text="Subcategories (PDFs, Photos, Web...)")
            self.big_files_cb.configure(text="Big Files >=")
            self.old_files_cb.configure(text="Old Files (6+ mo)")
            self.smart_content_cb.configure(text="Smart docs")
            self.smart_images_cb.configure(text="Photos (EXIF) & Screenshots")
            self.sort_subfolders_cb.configure(text="Sort subfolders")
            self.ai_photos_cb.configure(text="AI Photo Categorizer (Gemini Vision)")
            if auto_enable_pro_defaults:
                self.use_subcategories_var.set(True)
                self.separate_big_files_var.set(True)
                self.smart_content_var.set(True)
                self.smart_images_var.set(True)
                self.sort_subfolders_var.set(True)
            self.big_file_menu.configure(
                state="normal" if (self.separate_big_files_var.get() and not self._is_busy) else "disabled"
            )
            self.ai_key_btn.configure(state="normal" if not self._is_busy else "disabled")
        else:
            self.license_btn.configure(
                text="Free · Upgrade",
                fg_color=BADGE_FREE_BG,
                text_color=BADGE_FREE_TEXT,
            )
            self.subcategories_cb.configure(text="Subcategories [PRO]")
            self.big_files_cb.configure(text="Big Files >= [PRO]")
            self.old_files_cb.configure(text="Old Files [PRO]")
            self.smart_content_cb.configure(text="Smart docs [PRO]")
            self.smart_images_cb.configure(text="Photos & Screenshots [PRO]")
            self.sort_subfolders_cb.configure(text="Subfolders [PRO]")
            self.ai_photos_cb.configure(text="AI Photo Categorizer [PRO]")
            self.use_subcategories_var.set(False)
            self.separate_big_files_var.set(False)
            self.separate_old_files_var.set(False)
            self.smart_content_var.set(False)
            self.smart_images_var.set(False)
            self.sort_subfolders_var.set(False)
            self.ai_photos_var.set(False)
            self.big_file_menu.configure(state="disabled")
            self.ai_key_btn.configure(state="disabled")

    def _on_license_state_changed(self) -> None:
        is_pro = self.license_manager.is_pro
        self._apply_license_ui(auto_enable_pro_defaults=is_pro)
        if is_pro:
            self._set_status("Pro unlocked! All smart organizing features are active.", STATUS_OK)
        else:
            self._set_status("Switched to Free tier. Basic sorting & Undo remain active.", STATUS_INFO)
        self._refresh_folder_state()

    def _open_license_dialog(self, feature_prompt: str | None = None) -> None:
        LicenseDialog(
            self,
            self.license_manager,
            on_state_changed=self._on_license_state_changed,
            feature_prompt=feature_prompt,
        )

    def _on_pro_option_click(self, var: tk.BooleanVar, feature_name: str) -> None:
        if not self.license_manager.is_pro:
            var.set(False)
            self._open_license_dialog(feature_prompt=feature_name)
            return
        self._refresh_folder_state()

    def _maybe_revalidate_license_in_background(self) -> None:
        if not self.license_manager.needs_revalidation():
            return

        def worker() -> None:
            result = self.license_manager.validate_online(force=False)
            if not result.ok and not self.license_manager.is_pro:
                self.after(0, self._on_license_state_changed)

        threading.Thread(target=worker, daemon=True).start()

    def _on_big_files_toggle(self) -> None:
        if not self.license_manager.is_pro:
            self.separate_big_files_var.set(False)
            self._open_license_dialog(feature_prompt="Big Files size tiers")
            return
        state = "normal" if (self.separate_big_files_var.get() and not self._is_busy) else "disabled"
        self.big_file_menu.configure(state=state)
        self._refresh_folder_state()

    def _refresh_folder_state(self) -> None:
        folder = Path(self.folder_var.get().strip())
        self._highlight_active_preset(folder)
        self._scan_token += 1
        token = self._scan_token

        for chip in self._chip_widgets:
            chip.destroy()
        self._chip_widgets.clear()

        if not folder.exists() or not folder.is_dir():
            self.summary_label.configure(text="Folder not found — pick a valid folder.")
            if not self._is_busy:
                self.organize_btn.configure(state="disabled")
            return

        self.summary_label.configure(text="Scanning folder...")
        options = self._current_options()

        def scan_worker() -> None:
            result = self.organizer.preview_details(folder, options=options)
            self.after(0, lambda: self._apply_preview_result(token, result))

        threading.Thread(target=scan_worker, daemon=True).start()

    def _apply_preview_result(
        self,
        token: int,
        preview: tuple[dict[str, int], int, int],
    ) -> None:
        # Ignore stale scan results if the user switched folders/options meanwhile.
        if token != self._scan_token:
            return

        counts, total_bytes, folder_count = preview
        total = sum(counts.values())
        file_count = total - folder_count

        for chip in self._chip_widgets:
            chip.destroy()
        self._chip_widgets.clear()

        if total == 0:
            self.summary_label.configure(text="Folder looks clean — nothing left to organize.")
            if not self._is_busy:
                self.organize_btn.configure(state="disabled", text="Organize Now")
            return

        parts: list[str] = []
        if file_count:
            parts.append(f"{file_count} {'file' if file_count == 1 else 'files'}")
        if folder_count:
            parts.append(f"{folder_count} {'folder' if folder_count == 1 else 'folders'}")
        size_note = f"  ·  {format_file_size(total_bytes)}" if total_bytes > 0 else ""
        self.summary_label.configure(text=f"{' + '.join(parts)} ready to organize{size_note}")
        if not self._is_busy:
            self.organize_btn.configure(state="normal", text=f"Organize Now  ({total})")

        # Render category/subcategory chips across a clean 3-column grid
        cols = 3
        max_chips = 12
        items = list(counts.items())
        for idx, (category, count) in enumerate(items[:max_chips]):
            if category.startswith("Folders"):
                chip_bg, chip_fg = CHIP_FOLDER_BG, CHIP_FOLDER_TEXT
            elif category in SMART_DOC_CATEGORIES:
                chip_bg, chip_fg = CHIP_SMART_BG, CHIP_SMART_TEXT
            elif category == "Images/Screenshots" or category.startswith("Images/Photos/") or category.startswith("Images/AI/"):
                chip_bg, chip_fg = CHIP_PHOTO_BG, CHIP_PHOTO_TEXT
            elif category.startswith("Big Files") or category.startswith("Old Files"):
                chip_bg, chip_fg = BTN_PRESET_ACTIVE, BTN_PRESET_ACTIVE_TEXT
            else:
                chip_bg, chip_fg = BG_CHIP, TEXT_PRIMARY
            chip = ctk.CTkLabel(
                self.chips_frame,
                text=f"  {category} · {count}  ",
                font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
                fg_color=chip_bg,
                text_color=chip_fg,
                corner_radius=8,
                height=26,
            )
            chip.grid(row=idx // cols, column=idx % cols, padx=(0, 8), pady=(0, 6), sticky="w")
            self._chip_widgets.append(chip)

        if len(items) > max_chips:
            more = len(items) - max_chips
            extra_chip = ctk.CTkLabel(
                self.chips_frame,
                text=f"  +{more} more groups  ",
                font=ctk.CTkFont(family="Segoe UI", size=11),
                fg_color=BG_CHIP,
                text_color=TEXT_SECONDARY,
                corner_radius=8,
                height=26,
            )
            idx = max_chips
            extra_chip.grid(row=idx // cols, column=idx % cols, padx=(0, 8), pady=(0, 6), sticky="w")
            self._chip_widgets.append(extra_chip)

    def _update_undo_button(self) -> None:
        last_batch = self.organizer.history.peek_last()
        if self._is_busy:
            self.undo_btn.configure(state="disabled")
            return
        if last_batch is None:
            self.undo_btn.configure(state="disabled", text="Undo Last")
        else:
            count = last_batch.file_count
            noun = "file" if count == 1 else "files"
            self.undo_btn.configure(state="normal", text=f"Undo Last  ({count} {noun})")

    def _set_busy(self, busy: bool, status_text: str | None = None) -> None:
        self._is_busy = busy
        state = "disabled" if busy else "normal"
        self.folder_entry.configure(state=state)
        self.browse_btn.configure(state=state)
        self.refresh_btn.configure(state=state)
        self.subcategories_cb.configure(state=state)
        self.big_files_cb.configure(state=state)
        self.big_file_menu.configure(
            state="normal"
            if (not busy and self.license_manager.is_pro and self.separate_big_files_var.get())
            else "disabled"
        )
        self.old_files_cb.configure(state=state)
        self.smart_content_cb.configure(state=state)
        self.smart_images_cb.configure(state=state)
        self.skip_shortcuts_cb.configure(state=state)
        self.include_others_cb.configure(state=state)
        self.sort_subfolders_cb.configure(state=state)
        self.ai_photos_cb.configure(state=state)
        self.ai_key_btn.configure(
            state="normal" if (not busy and self.license_manager.is_pro) else "disabled"
        )
        for btn in self._preset_buttons.values():
            btn.configure(state=state)
        if busy:
            self.organize_btn.configure(state="disabled")
            self.undo_btn.configure(state="disabled")
            self.progress_bar.set(0)
        if status_text:
            self._set_status(status_text, STATUS_INFO)

    def _set_status(self, message: str, color: tuple[str, str] = TEXT_SECONDARY) -> None:
        self.status_label.configure(text=message, text_color=color)

    def _append_log(self, lines: list[str]) -> None:
        if not lines:
            return
        self.log_box.configure(state="normal")
        self.log_box.insert("end", "\n".join(lines) + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def _start_organize(self) -> None:
        if self._is_busy:
            return
        folder = Path(self.folder_var.get().strip())
        if not folder.exists() or not folder.is_dir():
            self._set_status("Please choose a valid folder first.", STATUS_WARN)
            return

        options = self._current_options()
        self._set_busy(True, f"Organizing {folder.name}...")

        def worker() -> None:
            def on_progress(done: int, total: int, filename: str) -> None:
                ratio = done / total if total else 1.0
                self.after(
                    0,
                    lambda r=ratio, d=done, t=total, fn=filename: (
                        self.progress_bar.set(r),
                        self._set_status(f"Moving {d}/{t}: {fn}", STATUS_INFO),
                    ),
                )

            result = self.organizer.organize_folder(
                folder,
                options=options,
                progress_callback=on_progress,
            )
            self.after(0, lambda: self._on_organize_done(result))

        threading.Thread(target=worker, daemon=True).start()

    def _on_organize_done(self, result: OrganizeResult) -> None:
        self._set_busy(False)
        self.progress_bar.set(1.0 if result.moved_count > 0 else 0.0)

        timestamp = datetime.now().strftime("%H:%M:%S")
        log_lines: list[str] = []

        if result.moved_count == 0 and result.error_count == 0:
            self._set_status("Nothing to organize — folder is already tidy!", STATUS_OK)
        else:
            cats = ", ".join(f"{k} ({v})" for k, v in result.category_counts.items())
            file_moved = result.moved_count - result.folders_moved_count
            summary_parts: list[str] = []
            if file_moved:
                summary_parts.append(f"{file_moved} {'file' if file_moved == 1 else 'files'}")
            if result.folders_moved_count:
                summary_parts.append(
                    f"{result.folders_moved_count} {'folder' if result.folders_moved_count == 1 else 'folders'}"
                )
            item_label = ", ".join(summary_parts) if summary_parts else f"{result.moved_count} items"
            size_note = f" ({format_file_size(result.total_size_bytes)})" if result.total_size_bytes >= 1024 * 1024 else ""
            summary = f"Organized {item_label}{size_note} in {result.duration_seconds:.2f}s"
            if result.error_count:
                summary += f" ({result.error_count} skipped)"
                self._set_status(summary, STATUS_WARN)
            else:
                self._set_status(summary, STATUS_OK)

            log_lines.append(f"[{timestamp}] ORGANIZE  {result.target_folder}")
            if cats:
                log_lines.append(f"  Categories: {cats}")
            max_shown = 120
            for entry in result.moved_entries[:max_shown]:
                log_lines.append(f"  + {entry}")
            if len(result.moved_entries) > max_shown:
                log_lines.append(f"  ... and {len(result.moved_entries) - max_shown} more files")
            for err in result.errors:
                log_lines.append(f"  ! {err}")
            log_lines.append("")
            self._append_log(log_lines)

        self._refresh_folder_state()
        self._update_undo_button()

    def _start_undo(self) -> None:
        if self._is_busy:
            return
        last_batch = self.organizer.history.peek_last()
        if last_batch is None:
            self._update_undo_button()
            return

        self._set_busy(True, "Restoring files to original locations...")

        def worker() -> None:
            def on_progress(done: int, total: int, filename: str) -> None:
                ratio = done / total if total else 1.0
                self.after(
                    0,
                    lambda r=ratio, d=done, t=total, fn=filename: (
                        self.progress_bar.set(r),
                        self._set_status(f"Restoring {d}/{t}: {fn}", STATUS_INFO),
                    ),
                )

            result = self.organizer.undo_last(progress_callback=on_progress)
            self.after(0, lambda: self._on_undo_done(result))

        threading.Thread(target=worker, daemon=True).start()

    def _on_undo_done(self, result: UndoResult | None) -> None:
        self._set_busy(False)
        if result is None:
            self._set_status("Nothing left to undo.", STATUS_INFO)
            self._update_undo_button()
            return

        self.progress_bar.set(1.0 if result.restored_count > 0 else 0.0)
        timestamp = datetime.now().strftime("%H:%M:%S")

        noun = "file" if result.restored_count == 1 else "files"
        summary = f"Undone! Restored {result.restored_count} {noun}"
        if result.missing_count or result.error_count:
            issues = result.missing_count + result.error_count
            summary += f" ({issues} missing/skipped)"
            self._set_status(summary, STATUS_WARN)
        else:
            self._set_status(summary, STATUS_OK)

        log_lines = [f"[{timestamp}] UNDO  {result.target_folder}"]
        max_shown = 120
        for entry in result.entries[:max_shown]:
            log_lines.append(f"  < {entry}")
        if len(result.entries) > max_shown:
            log_lines.append(f"  ... and {len(result.entries) - max_shown} more files")
        if result.removed_folders:
            log_lines.append(f"  Cleaned empty folders: {', '.join(result.removed_folders)}")
        for err in result.errors:
            log_lines.append(f"  ! {err}")
        log_lines.append("")
        self._append_log(log_lines)

        self._refresh_folder_state()
        self._update_undo_button()


def run_app() -> None:
    app = OrganizerApp()
    app.mainloop()
