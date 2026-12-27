"""Settings modal for optional Gemini Vision AI Photo Categorizer."""

from __future__ import annotations

import tkinter as tk
import webbrowser
from typing import Callable

import customtkinter as ctk

from core.ai_photo import (
    AI_MAX_PER_RUN_OPTIONS,
    AI_PHOTO_CATEGORIES,
    AI_SCOPE_OPTIONS,
    AVAILABLE_AI_MODELS,
    AISettings,
    AISettingsStore,
    DEFAULT_AI_MAX_PER_RUN,
)

BG_DIALOG = ("#F8FAFC", "#0F172A")
BG_CARD = ("#FFFFFF", "#1E293B")
BORDER = ("#E2E8F0", "#334155")
TEXT_PRIMARY = ("#0F172A", "#F8FAFC")
TEXT_SECONDARY = ("#64748B", "#94A3B8")
ACCENT = ("#2563EB", "#3B82F6")
ACCENT_HOVER = ("#1D4ED8", "#2563EB")
BTN_SECONDARY = ("#E2E8F0", "#334155")
BTN_SECONDARY_HOVER = ("#CBD5E1", "#475569")
BTN_DANGER = ("#FEE2E2", "#451A1A")
BTN_DANGER_HOVER = ("#FECACA", "#5C2222")
BTN_DANGER_TEXT = ("#B91C1C", "#FCA5A5")
STATUS_OK = ("#047857", "#34D399")
STATUS_ERR = ("#B91C1C", "#FCA5A5")

AI_STUDIO_URL = "https://aistudio.google.com/apikey"


class AISettingsDialog(ctk.CTkToplevel):
    """Modal for configuring the user's optional Gemini API key & model."""

    def __init__(
        self,
        parent: ctk.CTk,
        settings_store: AISettingsStore,
        *,
        on_saved: Callable[[bool], None],
    ) -> None:
        super().__init__(parent)
        self.settings_store = settings_store
        self.on_saved = on_saved
        current = settings_store.load()

        self.title("AI Photo Categorizer Settings")
        self.resizable(False, False)
        self.configure(fg_color=BG_DIALOG)
        self.transient(parent)
        self.grab_set()

        width, height = 470, 520
        parent.update_idletasks()
        px = parent.winfo_rootx() + max(0, (parent.winfo_width() - width) // 2)
        py = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{px}+{py}")

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=22, pady=18)

        ctk.CTkLabel(
            body,
            text="AI Photo Categorizer (Optional)",
            font=ctk.CTkFont(family="Segoe UI", size=18, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).pack(anchor="w")

        ctk.CTkLabel(
            body,
            text=(
                "Uses your own Gemini API key to sort photos by what's inside them. "
                "Only sends resized 512px thumbnails when you click Organize Now."
            ),
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
            wraplength=420,
            justify="left",
            anchor="w",
        ).pack(anchor="w", pady=(3, 12))

        card = ctk.CTkFrame(body, fg_color=BG_CARD, corner_radius=10, border_width=1, border_color=BORDER)
        card.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            card,
            text="Gemini API Key",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).pack(anchor="w", padx=14, pady=(12, 4))

        key_row = ctk.CTkFrame(card, fg_color="transparent")
        key_row.pack(fill="x", padx=14, pady=(0, 8))

        self.key_var = tk.StringVar(value=current.api_key)
        self.key_entry = ctk.CTkEntry(
            key_row,
            textvariable=self.key_var,
            placeholder_text="AIza...",
            show="*",
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family="Consolas", size=12),
            border_color=BORDER,
        )
        self.key_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self._show_key = False
        self.toggle_btn = ctk.CTkButton(
            key_row,
            text="Show",
            width=60,
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            text_color=TEXT_PRIMARY,
            command=self._toggle_show_key,
        )
        self.toggle_btn.pack(side="right")

        link_row = ctk.CTkFrame(card, fg_color="transparent")
        link_row.pack(fill="x", padx=14, pady=(0, 10))

        ctk.CTkButton(
            link_row,
            text="Get a free Gemini key at Google AI Studio",
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            fg_color="transparent",
            hover_color=BTN_SECONDARY,
            text_color=ACCENT,
            anchor="w",
            command=lambda: webbrowser.open(AI_STUDIO_URL),
        ).pack(side="left")

        model_row = ctk.CTkFrame(card, fg_color="transparent")
        model_row.pack(fill="x", padx=14, pady=(0, 12))

        ctk.CTkLabel(
            model_row,
            text="Model",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
            width=64,
            anchor="w",
        ).pack(side="left")

        model_values = list(AVAILABLE_AI_MODELS)
        if current.model and current.model not in model_values:
            model_values.insert(0, current.model)
        self.model_var = tk.StringVar(value=current.model or model_values[0])
        ctk.CTkOptionMenu(
            model_row,
            values=model_values,
            variable=self.model_var,
            height=30,
            corner_radius=7,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            fg_color=BTN_SECONDARY,
            button_color=BTN_SECONDARY_HOVER,
            button_hover_color=ACCENT,
            text_color=TEXT_PRIMARY,
        ).pack(side="left", fill="x", expand=True)

        scope_row = ctk.CTkFrame(card, fg_color="transparent")
        scope_row.pack(fill="x", padx=14, pady=(0, 10))

        ctk.CTkLabel(
            scope_row,
            text="Which",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
            width=64,
            anchor="w",
        ).pack(side="left")

        initial_scope = AI_SCOPE_OPTIONS[0] if current.only_unsorted else AI_SCOPE_OPTIONS[1]
        self.scope_var = tk.StringVar(value=initial_scope)
        ctk.CTkOptionMenu(
            scope_row,
            values=list(AI_SCOPE_OPTIONS),
            variable=self.scope_var,
            height=30,
            corner_radius=7,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            fg_color=BTN_SECONDARY,
            button_color=BTN_SECONDARY_HOVER,
            button_hover_color=ACCENT,
            text_color=TEXT_PRIMARY,
        ).pack(side="left", fill="x", expand=True)

        cap_row = ctk.CTkFrame(card, fg_color="transparent")
        cap_row.pack(fill="x", padx=14, pady=(0, 12))

        ctk.CTkLabel(
            cap_row,
            text="Max/run",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
            width=64,
            anchor="w",
        ).pack(side="left")

        cap_values = list(AI_MAX_PER_RUN_OPTIONS)
        curr_cap = str(current.max_per_run)
        if curr_cap not in cap_values:
            cap_values.insert(0, curr_cap)
        self.cap_var = tk.StringVar(value=curr_cap)
        ctk.CTkOptionMenu(
            cap_row,
            values=cap_values,
            variable=self.cap_var,
            width=84,
            height=30,
            corner_radius=7,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            fg_color=BTN_SECONDARY,
            button_color=BTN_SECONDARY_HOVER,
            button_hover_color=ACCENT,
            text_color=TEXT_PRIMARY,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkLabel(
            cap_row,
            text="images max per click (saves quota)",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_SECONDARY,
            anchor="w",
        ).pack(side="left")

        cats_preview = ", ".join(AI_PHOTO_CATEGORIES[:-1])
        ctk.CTkLabel(
            body,
            text=f"Folders created under Images/AI/: {cats_preview}, and Other Photos.",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_SECONDARY,
            wraplength=420,
            justify="left",
            anchor="w",
        ).pack(anchor="w", pady=(0, 12))

        btn_row = ctk.CTkFrame(body, fg_color="transparent")
        btn_row.pack(fill="x")

        if current.is_configured:
            ctk.CTkButton(
                btn_row,
                text="Clear Key",
                width=92,
                height=38,
                corner_radius=8,
                font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                fg_color=BTN_DANGER,
                hover_color=BTN_DANGER_HOVER,
                text_color=BTN_DANGER_TEXT,
                command=self._on_clear,
            ).pack(side="left")

        ctk.CTkButton(
            btn_row,
            text="Save",
            width=110,
            height=38,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            text_color="#FFFFFF",
            command=self._on_save,
        ).pack(side="right")

        ctk.CTkButton(
            btn_row,
            text="Cancel",
            width=84,
            height=38,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            text_color=TEXT_PRIMARY,
            command=self.destroy,
        ).pack(side="right", padx=(0, 8))

        self.status_label = ctk.CTkLabel(
            body,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_SECONDARY,
            anchor="w",
        )
        self.status_label.pack(anchor="w", pady=(8, 0))

    def _toggle_show_key(self) -> None:
        self._show_key = not self._show_key
        self.key_entry.configure(show="" if self._show_key else "*")
        self.toggle_btn.configure(text="Hide" if self._show_key else "Show")

    def _on_save(self) -> None:
        api_key = self.key_var.get().strip()
        if not api_key:
            self.status_label.configure(
                text="Paste your Gemini API key before saving (or click Cancel).",
                text_color=STATUS_ERR,
            )
            return
        try:
            max_per_run = max(1, int(self.cap_var.get()))
        except ValueError:
            max_per_run = DEFAULT_AI_MAX_PER_RUN
        self.settings_store.save(
            AISettings(
                api_key=api_key,
                model=self.model_var.get().strip(),
                only_unsorted=(self.scope_var.get() == AI_SCOPE_OPTIONS[0]),
                max_per_run=max_per_run,
            )
        )
        self.on_saved(True)
        self.destroy()

    def _on_clear(self) -> None:
        self.settings_store.clear()
        self.on_saved(False)
        self.destroy()
