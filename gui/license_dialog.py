"""Upgrade / License Activation modal dialog for OneClick Organizer."""

from __future__ import annotations

import threading
import tkinter as tk
import webbrowser
from typing import Callable

import customtkinter as ctk

from core.licensing import (
    ALLOW_DEMO_KEY,
    CHECKOUT_URL,
    DEMO_LICENSE_KEY,
    LicenseActionResult,
    LicenseManager,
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
STATUS_INFO = ("#1D4ED8", "#60A5FA")

PRO_BENEFITS = (
    "Detailed subcategories (PDFs, Spreadsheets, Code/Web, Design, RAW)",
    "Big Files size tiers (Large, Very Big, Huge) & Old Files (6+ mo)",
    "Offline smart content reading (Invoices, Resumes, Contracts, Tax)",
    "Offline EXIF photo Date Taken & automatic Screenshot detection",
    "Smart subfolder sorting (Projects, Empty, Media, Big Folders)",
    "Instant offline usage once activated — Undo always stays free",
)


class LicenseDialog(ctk.CTkToplevel):
    """Modal dialog for purchasing, activating, inspecting, or deactivating Pro."""

    def __init__(
        self,
        parent: ctk.CTk,
        license_manager: LicenseManager,
        *,
        on_state_changed: Callable[[], None],
        feature_prompt: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.license_manager = license_manager
        self.on_state_changed = on_state_changed
        self.feature_prompt = feature_prompt
        self._busy = False

        self.title("OneClick Organizer Pro")
        self.resizable(False, False)
        self.configure(fg_color=BG_DIALOG)
        self.transient(parent)
        self.grab_set()

        width, height = 470, 490 if not license_manager.is_pro else 360
        parent.update_idletasks()
        px = parent.winfo_rootx() + max(0, (parent.winfo_width() - width) // 2)
        py = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{px}+{py}")

        self._body = ctk.CTkFrame(self, fg_color="transparent")
        self._body.pack(fill="both", expand=True, padx=22, pady=18)

        if self.license_manager.is_pro:
            self._build_pro_active_view()
        else:
            self._build_upgrade_view()

    def _build_upgrade_view(self) -> None:
        ctk.CTkLabel(
            self._body,
            text="Unlock OneClick Organizer Pro",
            font=ctk.CTkFont(family="Segoe UI", size=19, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).pack(anchor="w")

        subtitle = (
            f"'{self.feature_prompt}' is a Pro feature. Upgrade once to unlock everything."
            if self.feature_prompt
            else "One-time purchase — unlock every smart organizing feature offline."
        )
        ctk.CTkLabel(
            self._body,
            text=subtitle,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
            anchor="w",
            wraplength=420,
            justify="left",
        ).pack(anchor="w", pady=(3, 12))

        benefits_card = ctk.CTkFrame(
            self._body,
            fg_color=BG_CARD,
            corner_radius=10,
            border_width=1,
            border_color=BORDER,
        )
        benefits_card.pack(fill="x", pady=(0, 14))

        for line in PRO_BENEFITS:
            ctk.CTkLabel(
                benefits_card,
                text=f"  +  {line}",
                font=ctk.CTkFont(family="Segoe UI", size=11),
                text_color=TEXT_PRIMARY,
                anchor="w",
                wraplength=400,
                justify="left",
            ).pack(anchor="w", padx=12, pady=3)

        self.buy_btn = ctk.CTkButton(
            self._body,
            text="Buy Pro License",
            height=40,
            corner_radius=9,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            text_color="#FFFFFF",
            command=lambda: webbrowser.open(CHECKOUT_URL),
        )
        self.buy_btn.pack(fill="x", pady=(0, 14))

        ctk.CTkLabel(
            self._body,
            text="Already have a license key?",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).pack(anchor="w", pady=(0, 6))

        key_row = ctk.CTkFrame(self._body, fg_color="transparent")
        key_row.pack(fill="x", pady=(0, 6))

        self.key_var = tk.StringVar()
        self.key_entry = ctk.CTkEntry(
            key_row,
            textvariable=self.key_var,
            placeholder_text="Paste license key here...",
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family="Consolas", size=12),
            border_color=BORDER,
        )
        self.key_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.key_entry.bind("<Return>", lambda _e: self._on_activate())

        self.activate_btn = ctk.CTkButton(
            key_row,
            text="Activate",
            width=96,
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            text_color=TEXT_PRIMARY,
            command=self._on_activate,
        )
        self.activate_btn.pack(side="right")

        self.status_label = ctk.CTkLabel(
            self._body,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_SECONDARY,
            anchor="w",
            wraplength=420,
            justify="left",
        )
        self.status_label.pack(anchor="w", pady=(2, 0))

        if ALLOW_DEMO_KEY:
            ctk.CTkLabel(
                self._body,
                text=f"Test mode enabled — try key: {DEMO_LICENSE_KEY}",
                font=ctk.CTkFont(family="Consolas", size=10),
                text_color=TEXT_SECONDARY,
                anchor="w",
            ).pack(anchor="w", pady=(8, 0))

    def _build_pro_active_view(self) -> None:
        st = self.license_manager.state
        ctk.CTkLabel(
            self._body,
            text="OneClick Organizer Pro Active",
            font=ctk.CTkFont(family="Segoe UI", size=19, weight="bold"),
            text_color=STATUS_OK,
            anchor="w",
        ).pack(anchor="w")

        ctk.CTkLabel(
            self._body,
            text="All smart organizing features are unlocked on this PC.",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
            anchor="w",
        ).pack(anchor="w", pady=(2, 14))

        info_card = ctk.CTkFrame(
            self._body,
            fg_color=BG_CARD,
            corner_radius=10,
            border_width=1,
            border_color=BORDER,
        )
        info_card.pack(fill="x", pady=(0, 14))

        mode_label = "Local Demo Key" if st.mode == "demo" else "Dodo Payments License"
        rows = (
            ("License Key", st.masked_key),
            ("Device", st.device_name or "This PC"),
            ("Type", mode_label),
            ("Activated", st.activated_at.replace("T", " ").replace("+00:00", " UTC") if st.activated_at else "-"),
        )
        for label, value in rows:
            row = ctk.CTkFrame(info_card, fg_color="transparent")
            row.pack(fill="x", padx=14, pady=5)
            ctk.CTkLabel(
                row,
                text=label,
                font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
                text_color=TEXT_SECONDARY,
                width=90,
                anchor="w",
            ).pack(side="left")
            ctk.CTkLabel(
                row,
                text=value,
                font=ctk.CTkFont(family="Consolas", size=11),
                text_color=TEXT_PRIMARY,
                anchor="w",
            ).pack(side="left", fill="x", expand=True)

        btn_row = ctk.CTkFrame(self._body, fg_color="transparent")
        btn_row.pack(fill="x", pady=(4, 6))

        self.deactivate_btn = ctk.CTkButton(
            btn_row,
            text="Deactivate This PC",
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color=BTN_DANGER,
            hover_color=BTN_DANGER_HOVER,
            text_color=BTN_DANGER_TEXT,
            command=self._on_deactivate,
        )
        self.deactivate_btn.pack(side="left")

        ctk.CTkButton(
            btn_row,
            text="Close",
            width=96,
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            text_color=TEXT_PRIMARY,
            command=self.destroy,
        ).pack(side="right")

        self.status_label = ctk.CTkLabel(
            self._body,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_SECONDARY,
            anchor="w",
            wraplength=420,
            justify="left",
        )
        self.status_label.pack(anchor="w", pady=(6, 0))

    def _on_activate(self) -> None:
        if self._busy:
            return
        key = self.key_var.get().strip()
        if not key:
            self.status_label.configure(text="Please enter a license key.", text_color=STATUS_ERR)
            return

        self._busy = True
        self.activate_btn.configure(state="disabled", text="Checking...")
        self.key_entry.configure(state="disabled")
        self.status_label.configure(text="Validating license key...", text_color=STATUS_INFO)

        def worker() -> None:
            result = self.license_manager.activate(key)
            self.after(0, lambda: self._finish_activate(result))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_activate(self, result: LicenseActionResult) -> None:
        self._busy = False
        if result.ok:
            self.on_state_changed()
            self.destroy()
            return
        self.activate_btn.configure(state="normal", text="Activate")
        self.key_entry.configure(state="normal")
        self.status_label.configure(text=result.message, text_color=STATUS_ERR)

    def _on_deactivate(self) -> None:
        if self._busy:
            return
        self._busy = True
        self.deactivate_btn.configure(state="disabled", text="Deactivating...")
        self.status_label.configure(text="Releasing this PC slot...", text_color=STATUS_INFO)

        def worker() -> None:
            result = self.license_manager.deactivate()
            self.after(0, lambda: self._finish_deactivate(result))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_deactivate(self, result: LicenseActionResult) -> None:
        self._busy = False
        if result.ok:
            self.on_state_changed()
            self.destroy()
            return
        self.deactivate_btn.configure(state="normal", text="Deactivate This PC")
        self.status_label.configure(text=result.message, text_color=STATUS_ERR)
