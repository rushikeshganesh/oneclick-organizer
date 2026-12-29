"""Licensing and Free vs. Pro feature gating backed by Dodo Payments public license API.

Dodo Payments' /licenses/activate, /licenses/validate, and /licenses/deactivate
endpoints are public and require no secret API key in desktop client builds.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import socket
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

# ---------------------------------------------------------------------------
# Merchant Configuration (update these before publishing publicly)
# ---------------------------------------------------------------------------
# 1. Paste your Dodo Payments product checkout URL here:
CHECKOUT_URL = "https://test.checkout.dodopayments.com/buy/pdt_0NuhIVFux2GVYMRlkRBuT?quantity=1"
# 2. Switch to "https://live.dodopayments.com" when going live:
DODO_API_BASE = "https://test.dodopayments.com"
# 3. Set ALLOW_DEMO_KEY = False before releasing to paying customers!
ALLOW_DEMO_KEY = False
DEMO_LICENSE_KEY = "ONECLICK-DEMO-PRO"
TRIAL_DAYS = 3
# 4. Axon Labs block-list / active-device check endpoint (optional; fails open if offline)
AXON_LICENSE_CHECK_URL = "https://oneclick-organizer.axonlabs.workers.dev/api/license-check"

REQUEST_TIMEOUT_SECONDS = 12
OFFLINE_REVALIDATE_DAYS = 14

# Internal integrity salt combined with a local machine fingerprint.
_SIG_SALT = b"OneClickOrganizer::LicenseCache::v1"

# Pro-only option attribute names on OrganizeOptions.
PRO_OPTION_FIELDS: frozenset[str] = frozenset({
    "use_subcategories",
    "separate_big_files",
    "separate_old_files",
    "smart_content",
    "smart_images",
    "sort_subfolders",
    "ai_photos",
})


def default_license_path() -> Path:
    """Return the default license cache path inside %LOCALAPPDATA%."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base_dir = Path(local_app_data) / "OneClickOrganizer"
    else:
        base_dir = Path.home() / ".oneclick_organizer"
    return base_dir / "license.json"


def get_device_name() -> str:
    """Return a friendly device label for license activation slots."""
    try:
        host = socket.gethostname().strip()
        if host:
            return host[:60]
    except OSError:
        pass
    return os.environ.get("COMPUTERNAME", "Windows PC")[:60]


def _machine_fingerprint() -> str:
    """Return a stable local machine fingerprint hash for cache signing."""
    raw = "|".join([
        os.environ.get("COMPUTERNAME", ""),
        os.environ.get("USERNAME", ""),
        str(uuid.getnode()),
    ])
    return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()


def _sign_record(payload: dict) -> str:
    """Compute HMAC-SHA256 integrity signature bound to this PC."""
    key = hashlib.sha256(_SIG_SALT + _machine_fingerprint().encode("utf-8")).digest()
    canonical = json.dumps(
        {
            "license_key": payload.get("license_key", ""),
            "instance_id": payload.get("instance_id", ""),
            "device_name": payload.get("device_name", ""),
            "activated_at": payload.get("activated_at", ""),
            "last_validated_at": payload.get("last_validated_at", ""),
            "mode": payload.get("mode", "live"),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hmac.new(key, canonical, hashlib.sha256).hexdigest()


def mask_license_key(license_key: str) -> str:
    """Mask the middle portion of a license key for safe UI display."""
    key = license_key.strip()
    if len(key) <= 8:
        return "*" * max(0, len(key) - 2) + key[-2:]
    return f"{key[:4]}-****-****-{key[-4:]}"


@dataclass(frozen=True)
class LicenseState:
    """Current locally known license state."""

    is_pro: bool
    license_key: str = ""
    instance_id: str = ""
    device_name: str = ""
    activated_at: str = ""
    last_validated_at: str = ""
    mode: str = "free"  # "free", "trial", "live", or "demo"

    @property
    def masked_key(self) -> str:
        return mask_license_key(self.license_key) if self.license_key else ""


@dataclass(frozen=True)
class LicenseActionResult:
    """Result returned by activate / deactivate / validate actions."""

    ok: bool
    message: str
    state: LicenseState


def _default_http_post(url: str, body: dict) -> tuple[int, dict]:
    """Perform a JSON POST request using stdlib urllib (zero extra deps)."""
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "OneClickOrganizer/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            parsed = json.loads(raw) if raw else {}
            return resp.status, parsed if isinstance(parsed, dict) else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="ignore") if exc.fp else ""
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = {}
        return exc.code, parsed if isinstance(parsed, dict) else {}


class LicenseManager:
    """Manages activation, offline signed caching, validation, and deactivation."""

    def __init__(
        self,
        path: Path | None = None,
        *,
        api_base: str = DODO_API_BASE,
        allow_demo_key: bool = ALLOW_DEMO_KEY,
        auto_trial: bool = False,
        trial_days: int = TRIAL_DAYS,
        license_check_url: str = AXON_LICENSE_CHECK_URL,
        http_post: Callable[[str, dict], tuple[int, dict]] | None = None,
    ) -> None:
        self.path = Path(path) if path else default_license_path()
        self.api_base = api_base.rstrip("/")
        self.allow_demo_key = allow_demo_key
        self.auto_trial = auto_trial
        self.trial_days = max(1, int(trial_days))
        self.license_check_url = license_check_url.strip()
        self._http_post = http_post or _default_http_post
        self._state = self._load_state()
        if self.auto_trial and not self.path.exists() and not self._state.is_pro:
            self._start_trial()

    def _start_trial(self) -> None:
        """Start a signed local Pro trial on first app launch."""
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        trial_state = LicenseState(
            is_pro=True,
            license_key="TRIAL-3-DAY",
            instance_id="trial",
            device_name=get_device_name(),
            activated_at=now_iso,
            last_validated_at=now_iso,
            mode="trial",
        )
        self._save_state(trial_state)

    @property
    def trial_days_left(self) -> int:
        """Return remaining whole/ceiling days if currently in trial mode."""
        if not self._state.is_pro or self._state.mode != "trial" or not self._state.activated_at:
            return 0
        try:
            started = datetime.fromisoformat(self._state.activated_at)
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            rem_secs = self.trial_days * 86400 - (datetime.now(timezone.utc) - started).total_seconds()
            if rem_secs <= 0:
                return 0
            return max(1, int((rem_secs + 86399) // 86400))
        except ValueError:
            return 0

    def _check_admin_blocklist(self, license_key: str, device_name: str) -> tuple[bool, str]:
        """Return (allowed, reason). Fails open on network errors so offline users aren't blocked."""
        if not self.license_check_url:
            return True, ""
        try:
            status, body = self._http_post(
                self.license_check_url,
                {"license_key": license_key, "device_name": device_name},
            )
            if status == 200 and body.get("allowed") is False:
                return False, str(body.get("reason") or "Access suspended by administrator.")
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        return True, ""

    @property
    def state(self) -> LicenseState:
        return self._state

    @property
    def is_pro(self) -> bool:
        return self._state.is_pro

    def _load_state(self) -> LicenseState:
        if not self.path.exists():
            return LicenseState(is_pro=False)
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return LicenseState(is_pro=False)

        if not isinstance(data, dict):
            return LicenseState(is_pro=False)

        stored_sig = str(data.get("sig", ""))
        expected_sig = _sign_record(data)
        if not stored_sig or not hmac.compare_digest(stored_sig, expected_sig):
            # Tampered or copied from another machine -> revert to Free safely.
            return LicenseState(is_pro=False)

        mode = str(data.get("mode", "live"))
        if mode == "demo" and not self.allow_demo_key:
            return LicenseState(is_pro=False)

        key = str(data.get("license_key", "")).strip()
        if not key:
            return LicenseState(is_pro=False)

        activated_at = str(data.get("activated_at", ""))
        if mode == "trial":
            try:
                started = datetime.fromisoformat(activated_at)
                if started.tzinfo is None:
                    started = started.replace(tzinfo=timezone.utc)
                if (datetime.now(timezone.utc) - started).total_seconds() >= self.trial_days * 86400:
                    return LicenseState(is_pro=False, mode="free")
            except ValueError:
                return LicenseState(is_pro=False)

        return LicenseState(
            is_pro=True,
            license_key=key,
            instance_id=str(data.get("instance_id", "")),
            device_name=str(data.get("device_name", "")),
            activated_at=activated_at,
            last_validated_at=str(data.get("last_validated_at", "")),
            mode=mode,
        )

    def _save_state(self, state: LicenseState) -> None:
        if not state.is_pro:
            self._clear_file()
            self._state = LicenseState(is_pro=False)
            return

        payload = {
            "license_key": state.license_key,
            "instance_id": state.instance_id,
            "device_name": state.device_name,
            "activated_at": state.activated_at,
            "last_validated_at": state.last_validated_at,
            "mode": state.mode,
        }
        payload["sig"] = _sign_record(payload)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self.path)
        self._state = state

    def _clear_file(self) -> None:
        try:
            if self.path.exists():
                self.path.unlink()
        except OSError:
            pass

    def activate(self, license_key: str) -> LicenseActionResult:
        """Activate a license key for this Windows PC."""
        key = license_key.strip()
        if not key:
            return LicenseActionResult(False, "Please enter a license key.", self._state)

        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        device = get_device_name()

        # Optional local demo mode for testing Free <-> Pro before launch.
        if self.allow_demo_key and key.upper() == DEMO_LICENSE_KEY:
            new_state = LicenseState(
                is_pro=True,
                license_key=DEMO_LICENSE_KEY,
                instance_id="demo_local_instance",
                device_name=device,
                activated_at=now_iso,
                last_validated_at=now_iso,
                mode="demo",
            )
            self._save_state(new_state)
            return LicenseActionResult(True, "Demo Pro unlocked! All features are active.", new_state)

        url = f"{self.api_base}/licenses/activate"
        try:
            status, body = self._http_post(url, {"license_key": key, "name": device})
        except (urllib.error.URLError, TimeoutError, OSError):
            return LicenseActionResult(
                False,
                "Could not reach license server. Check your internet connection.",
                self._state,
            )

        if status in (200, 201):
            allowed, block_reason = self._check_admin_blocklist(key, device)
            if not allowed:
                return LicenseActionResult(False, block_reason, self._state)
            instance_id = str(body.get("id", "")).strip()
            new_state = LicenseState(
                is_pro=True,
                license_key=key,
                instance_id=instance_id,
                device_name=device,
                activated_at=now_iso,
                last_validated_at=now_iso,
                mode="live",
            )
            self._save_state(new_state)
            return LicenseActionResult(True, "Pro license activated! All features unlocked.", new_state)

        if status == 404:
            return LicenseActionResult(False, "License key not found. Double-check and try again.", self._state)
        if status == 403:
            return LicenseActionResult(False, "This license key is disabled or expired.", self._state)
        if status == 422:
            detail = str(body.get("message") or body.get("error") or "").strip()
            msg = detail if detail else "Activation limit reached. Deactivate another PC first."
            return LicenseActionResult(False, msg, self._state)

        return LicenseActionResult(
            False,
            f"Activation failed (server returned HTTP {status}).",
            self._state,
        )

    def needs_revalidation(self) -> bool:
        """Return True if a live license hasn't been checked online recently."""
        if not self._state.is_pro or self._state.mode != "live":
            return False
        if not self._state.last_validated_at:
            return True
        try:
            last = datetime.fromisoformat(self._state.last_validated_at)
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            age_days = (datetime.now(timezone.utc) - last).total_seconds() / 86400
            return age_days >= OFFLINE_REVALIDATE_DAYS
        except ValueError:
            return True

    def validate_online(self, *, force: bool = False) -> LicenseActionResult:
        """Re-validate the stored live license key with Dodo Payments.

        Network failures keep the cached Pro license active so offline users
        are never locked out; only explicit server invalidation reverts to Free.
        """
        if not self._state.is_pro:
            return LicenseActionResult(False, "No active license.", self._state)
        if self._state.mode == "demo":
            return LicenseActionResult(True, "Demo Pro is active.", self._state)
        if not force and not self.needs_revalidation():
            return LicenseActionResult(True, "Pro license verified (cached).", self._state)

        payload: dict[str, str] = {"license_key": self._state.license_key}
        if self._state.instance_id:
            payload["license_key_instance_id"] = self._state.instance_id

        url = f"{self.api_base}/licenses/validate"
        try:
            status, body = self._http_post(url, payload)
        except (urllib.error.URLError, TimeoutError, OSError):
            return LicenseActionResult(True, "Offline — using cached Pro license.", self._state)

        if status == 200 and bool(body.get("valid", False)):
            allowed, block_reason = self._check_admin_blocklist(
                self._state.license_key,
                self._state.device_name,
            )
            if not allowed:
                self._save_state(LicenseState(is_pro=False))
                return LicenseActionResult(False, block_reason, self._state)
            now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
            updated = LicenseState(
                is_pro=True,
                license_key=self._state.license_key,
                instance_id=self._state.instance_id,
                device_name=self._state.device_name,
                activated_at=self._state.activated_at,
                last_validated_at=now_iso,
                mode="live",
            )
            self._save_state(updated)
            return LicenseActionResult(True, "Pro license verified.", updated)

        if status in (403, 404) or (status == 200 and body.get("valid") is False):
            self._save_state(LicenseState(is_pro=False))
            return LicenseActionResult(
                False,
                "Your license is no longer active. Reverted to Free tier.",
                self._state,
            )

        return LicenseActionResult(True, "Could not verify online right now — keeping Pro active.", self._state)

    def deactivate(self) -> LicenseActionResult:
        """Deactivate this PC's instance slot and revert to Free tier."""
        if not self._state.is_pro:
            return LicenseActionResult(True, "Already on Free tier.", self._state)

        if self._state.mode == "live" and self._state.instance_id:
            url = f"{self.api_base}/licenses/deactivate"
            try:
                status, _body = self._http_post(
                    url,
                    {
                        "license_key": self._state.license_key,
                        "license_key_instance_id": self._state.instance_id,
                    },
                )
                if status not in (200, 204, 404):
                    return LicenseActionResult(
                        False,
                        f"Could not deactivate on server (HTTP {status}).",
                        self._state,
                    )
            except (urllib.error.URLError, TimeoutError, OSError):
                return LicenseActionResult(
                    False,
                    "Connect to the internet to free up your PC activation slot.",
                    self._state,
                )

        self._save_state(LicenseState(is_pro=False))
        return LicenseActionResult(True, "License deactivated on this PC.", self._state)
