"""Unit tests for Dodo Payments licensing, tamper resistance, and Free vs Pro gating."""

from __future__ import annotations

import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.history import HistoryStore
from core.licensing import DEMO_LICENSE_KEY, LicenseManager, mask_license_key
from core.organizer import FileOrganizer, OrganizeOptions, enforce_options_for_tier


class TestLicensing(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.lic_path = self.root / "license.json"
        self.hist_path = self.root / "history.json"
        self.target = self.root / "Downloads"
        self.target.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_mask_license_key(self) -> None:
        self.assertEqual(mask_license_key("ABCD-1234-5678-WXYZ"), "ABCD-****-****-WXYZ")
        self.assertEqual(mask_license_key("short"), "***rt")

    def test_demo_activate_persist_tamper_and_deactivate(self) -> None:
        mgr = LicenseManager(path=self.lic_path, allow_demo_key=True)
        self.assertFalse(mgr.is_pro)

        res = mgr.activate(DEMO_LICENSE_KEY)
        self.assertTrue(res.ok)
        self.assertTrue(mgr.is_pro)
        self.assertEqual(mgr.state.mode, "demo")

        # Persists cleanly across fresh manager instance
        reloaded = LicenseManager(path=self.lic_path, allow_demo_key=True)
        self.assertTrue(reloaded.is_pro)

        # Disabled demo mode rejects both cached demo state and new demo activation
        prod = LicenseManager(path=self.lic_path, allow_demo_key=False)
        self.assertFalse(prod.is_pro)
        self.assertFalse(prod.activate(DEMO_LICENSE_KEY).ok)

        # Tampering with license.json reverts safely to Free
        raw = json.loads(self.lic_path.read_text(encoding="utf-8"))
        raw["license_key"] = "FAKE-KEY-9999-XXXX"
        self.lic_path.write_text(json.dumps(raw), encoding="utf-8")
        tampered = LicenseManager(path=self.lic_path, allow_demo_key=True)
        self.assertFalse(tampered.is_pro)

        # Re-activate and cleanly deactivate
        self.assertTrue(tampered.activate(DEMO_LICENSE_KEY).ok)
        self.assertTrue(tampered.deactivate().ok)
        self.assertFalse(tampered.is_pro)
        self.assertFalse(self.lic_path.exists())

    def test_live_dodo_api_activate_validate_offline_and_deactivate(self) -> None:
        calls: list[tuple[str, dict]] = []
        responses: list[object] = [
            (201, {"id": "lki_test_123"}),
            urllib.error.URLError("offline"),
            (200, {"valid": True}),
            (200, {"valid": False}),
        ]

        def fake_post(url: str, body: dict) -> tuple[int, dict]:
            calls.append((url, body))
            nxt = responses.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt  # type: ignore[return-value]

        mgr = LicenseManager(
            path=self.lic_path,
            api_base="https://test.dodopayments.com",
            allow_demo_key=False,
            license_check_url="",
            http_post=fake_post,
        )

        # Activate
        act = mgr.activate("DODO-ABCD-1234-EFGH")
        self.assertTrue(act.ok)
        self.assertTrue(mgr.is_pro)
        self.assertEqual(mgr.state.instance_id, "lki_test_123")
        self.assertEqual(calls[0][0], "https://test.dodopayments.com/licenses/activate")
        self.assertEqual(calls[0][1]["license_key"], "DODO-ABCD-1234-EFGH")

        # Offline re-validation keeps cached Pro active
        off = mgr.validate_online(force=True)
        self.assertTrue(off.ok)
        self.assertTrue(mgr.is_pro)

        # Online valid response refreshes cache
        val = mgr.validate_online(force=True)
        self.assertTrue(val.ok)
        self.assertTrue(mgr.is_pro)
        self.assertEqual(calls[2][0], "https://test.dodopayments.com/licenses/validate")
        self.assertEqual(calls[2][1]["license_key_instance_id"], "lki_test_123")

        # Server explicitly reports invalid -> reverts to Free
        revoked = mgr.validate_online(force=True)
        self.assertFalse(revoked.ok)
        self.assertFalse(mgr.is_pro)
        self.assertFalse(self.lic_path.exists())

    def test_admin_blocklist_revokes_pro_license(self) -> None:
        def fake_post(url: str, _body: dict) -> tuple[int, dict]:
            if url.endswith("/api/license-check"):
                return 200, {"allowed": False, "reason": "Suspended by Axon Labs"}
            if url.endswith("/licenses/activate"):
                return 201, {"id": "lki_1"}
            return 200, {"valid": True}

        mgr = LicenseManager(
            path=self.lic_path,
            allow_demo_key=False,
            license_check_url="https://oneclick-organizer.axonlabs.workers.dev/api/license-check",
            http_post=fake_post,
        )
        res = mgr.activate("BLOCKED-KEY")
        self.assertFalse(res.ok)
        self.assertFalse(mgr.is_pro)
        self.assertIn("Suspended", res.message)

    def test_live_dodo_error_codes_and_deactivate_slot(self) -> None:
        responses: list[tuple[int, dict]] = [
            (404, {}),
            (403, {}),
            (422, {"message": "Activation limit reached."}),
            (201, {"id": "lki_slot_9"}),
            (200, {}),
        ]
        sent: list[tuple[str, dict]] = []

        def fake_post(url: str, body: dict) -> tuple[int, dict]:
            sent.append((url, body))
            return responses.pop(0)

        mgr = LicenseManager(
            path=self.lic_path,
            api_base="https://live.dodopayments.com",
            allow_demo_key=False,
            license_check_url="",
            http_post=fake_post,
        )
        self.assertIn("not found", mgr.activate("BAD-KEY").message.lower())
        self.assertIn("disabled", mgr.activate("EXP-KEY").message.lower())
        self.assertIn("limit", mgr.activate("FULL-KEY").message.lower())
        self.assertTrue(mgr.activate("GOOD-KEY").ok)
        self.assertTrue(mgr.deactivate().ok)
        self.assertEqual(sent[-1][0], "https://live.dodopayments.com/licenses/deactivate")
        self.assertEqual(sent[-1][1]["license_key_instance_id"], "lki_slot_9")
        self.assertFalse(mgr.is_pro)

    def test_needs_revalidation_after_grace_period(self) -> None:
        mgr = LicenseManager(path=self.lic_path, allow_demo_key=False, http_post=lambda _u, _b: (201, {"id": "lki_1"}))
        self.assertTrue(mgr.activate("KEY-1").ok)
        self.assertFalse(mgr.needs_revalidation())

        # Backdate last_validated_at by 20 days and re-sign
        from core.licensing import _sign_record

        data = json.loads(self.lic_path.read_text(encoding="utf-8"))
        data["last_validated_at"] = (datetime.now(timezone.utc) - timedelta(days=20)).isoformat(timespec="seconds")
        data["sig"] = _sign_record(data)
        self.lic_path.write_text(json.dumps(data), encoding="utf-8")

        reloaded = LicenseManager(path=self.lic_path, allow_demo_key=False)
        self.assertTrue(reloaded.is_pro)
        self.assertTrue(reloaded.needs_revalidation())

    def test_engine_enforces_free_vs_pro_tier_and_keeps_undo_free(self) -> None:
        from PIL import Image

        # Create invoice txt, screenshot png, and subfolder
        (self.target / "doc_001.txt").write_text(
            "TAX INVOICE\nInvoice Number: 99\nAmount Due: $100",
            encoding="utf-8",
        )
        Image.new("RGB", (100, 80), color=(255, 255, 255)).save(
            self.target / "Screenshot 2026-12-22.png",
            format="PNG",
        )
        (self.target / "EmptySub").mkdir()

        mgr = LicenseManager(path=self.lic_path, allow_demo_key=True)
        org = FileOrganizer(history_store=HistoryStore(path=self.hist_path), license_manager=mgr)

        all_pro_opts = OrganizeOptions(
            use_subcategories=True,
            separate_big_files=True,
            separate_old_files=True,
            smart_content=True,
            smart_images=True,
            sort_subfolders=True,
        )

        # Helper unit check
        clamped = enforce_options_for_tier(all_pro_opts, is_pro=False)
        self.assertFalse(clamped.use_subcategories)
        self.assertFalse(clamped.smart_content)
        self.assertFalse(clamped.smart_images)
        self.assertFalse(clamped.sort_subfolders)

        # Free tier: basic flat sorting only, subfolder untouched
        res_free = org.organize_folder(self.target, options=all_pro_opts)
        self.assertEqual(res_free.moved_count, 2)
        self.assertEqual(res_free.folders_moved_count, 0)
        self.assertTrue((self.target / "Documents" / "doc_001.txt").exists())
        self.assertTrue((self.target / "Images" / "Screenshot 2026-12-22.png").exists())
        self.assertTrue((self.target / "EmptySub").exists())

        # Undo is always FREE!
        undo_free = org.undo_last()
        assert undo_free is not None
        self.assertEqual(undo_free.restored_count, 2)

        # Activate Pro -> exact same options now unlock smart docs, screenshots, and subfolder sorting!
        self.assertTrue(mgr.activate(DEMO_LICENSE_KEY).ok)
        res_pro = org.organize_folder(self.target, options=all_pro_opts)
        self.assertEqual(res_pro.moved_count, 3)
        self.assertEqual(res_pro.folders_moved_count, 1)
        self.assertTrue((self.target / "Documents" / "Invoices & Receipts" / "doc_001.txt").exists())
        self.assertTrue((self.target / "Images" / "Screenshots" / "Screenshot 2026-12-22.png").exists())
        self.assertTrue((self.target / "Folders" / "Empty Folders" / "EmptySub").exists())

    def test_three_day_trial_starts_and_expires(self) -> None:
        from datetime import datetime, timedelta, timezone
        from core.licensing import _sign_record

        mgr = LicenseManager(path=self.lic_path, auto_trial=True, trial_days=3, license_check_url="")
        self.assertTrue(mgr.is_pro)
        self.assertEqual(mgr.state.mode, "trial")
        self.assertEqual(mgr.trial_days_left, 3)

        # Backdate trial start by 4 days and re-sign -> should expire to Free without resetting
        data = json.loads(self.lic_path.read_text(encoding="utf-8"))
        data["activated_at"] = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat(timespec="seconds")
        data["sig"] = _sign_record(data)
        self.lic_path.write_text(json.dumps(data), encoding="utf-8")

        expired = LicenseManager(path=self.lic_path, auto_trial=True, trial_days=3, license_check_url="")
        self.assertFalse(expired.is_pro)
        self.assertEqual(expired.trial_days_left, 0)


if __name__ == "__main__":
    unittest.main()
