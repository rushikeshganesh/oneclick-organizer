"""Unit tests for the optional Gemini Vision AI Photo Categorizer."""

from __future__ import annotations

import base64
import io
import tempfile
import unittest
import urllib.error
from pathlib import Path

from PIL import Image

from core.ai_photo import (
    AIPhotoCategorizer,
    AISettings,
    AISettingsStore,
    _parse_gemini_json,
    encode_thumbnail_base64,
)
from core.history import HistoryStore
from core.licensing import LicenseManager
from core.organizer import FileOrganizer, OrganizeOptions


class TestAIPhotoCategorizer(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.target = self.root / "Photos"
        self.target.mkdir()
        self.settings_store = AISettingsStore(path=self.root / "ai_settings.json")
        self.history_store = HistoryStore(path=self.root / "history.json")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _make_img(self, name: str, size=(200, 150), color=(220, 120, 80)) -> Path:
        p = self.target / name
        Image.new("RGB", size, color=color).save(p, format="JPEG")
        return p

    def test_settings_store_save_load_clear(self) -> None:
        self.assertFalse(self.settings_store.load().is_configured)
        self.settings_store.save(AISettings(api_key="test-key-123", model="gemini-helium"))
        loaded = self.settings_store.load()
        self.assertTrue(loaded.is_configured)
        self.assertEqual(loaded.api_key, "test-key-123")
        self.assertEqual(loaded.model, "gemini-helium")
        self.settings_store.clear()
        self.assertFalse(self.settings_store.load().is_configured)

    def test_thumbnail_encoder_resizes_large_image(self) -> None:
        big = self._make_img("huge.jpg", size=(2000, 1500))
        b64 = encode_thumbnail_base64(big, max_px=512)
        assert b64 is not None
        decoded = Image.open(io.BytesIO(base64.b64decode(b64)))
        self.assertLessEqual(max(decoded.size), 512)
        self.assertEqual(decoded.format, "JPEG")

    def test_parse_gemini_json_handles_fences_and_rejects_unknown(self) -> None:
        ok_body = {
            "candidates": [
                {"content": {"parts": [{"text": '```json\n{"category": "Food & Drinks", "label": "hot ramen bowl"}\n```'}]}}
            ]
        }
        self.assertEqual(_parse_gemini_json(ok_body), ("Food & Drinks", "hot ramen bowl"))

        bad_body = {
            "candidates": [
                {"content": {"parts": [{"text": '{"category": "Random Made Up Folder", "label": "oops"}'}]}}
            ]
        }
        self.assertEqual(_parse_gemini_json(bad_body), (None, "oops"))

    def test_categorizer_sends_header_not_query_param_and_handles_errors(self) -> None:
        self.settings_store.save(AISettings(api_key="SECRET_KEY_XYZ"))
        photo = self._make_img("meal.jpg")
        seen: list[tuple[str, str]] = []

        def fake_post(url: str, api_key: str, _body: dict) -> tuple[int, dict]:
            seen.append((url, api_key))
            return 200, {
                "candidates": [
                    {"content": {"parts": [{"text": '{"category": "Food & Drinks", "label": "pasta dish"}'}]}}
                ]
            }

        cat = AIPhotoCategorizer(self.settings_store, http_post=fake_post)
        match = cat.classify_photo(photo)
        assert match is not None
        self.assertEqual(match.category, "Images/AI/Food & Drinks")
        self.assertEqual(match.reason, "ai: pasta dish")
        self.assertNotIn("SECRET_KEY_XYZ", seen[0][0])
        self.assertEqual(seen[0][1], "SECRET_KEY_XYZ")

        # Network error / rate limit gracefully returns None
        failing = AIPhotoCategorizer(
            self.settings_store,
            http_post=lambda _u, _k, _b: (_ for _ in ()).throw(urllib.error.URLError("offline")),
        )
        self.assertIsNone(failing.classify_photo(photo))
        rate_limited = AIPhotoCategorizer(self.settings_store, http_post=lambda _u, _k, _b: (429, {}))
        self.assertIsNone(rate_limited.classify_photo(photo))

    def test_organizer_preview_skips_remote_ai_and_pro_gate_enforced(self) -> None:
        self.settings_store.save(AISettings(api_key="KEY-1"))
        self._make_img("dinner.jpg")
        Image.new("RGB", (100, 80), color=(255, 255, 255)).save(
            self.target / "Screenshot 2026-12-23.png",
            format="PNG",
        )

        api_calls = 0

        def fake_post(_url: str, _key: str, _body: dict) -> tuple[int, dict]:
            nonlocal api_calls
            api_calls += 1
            return 200, {
                "candidates": [
                    {"content": {"parts": [{"text": '{"category": "Food & Drinks", "label": "pizza slice"}'}]}}
                ]
            }

        ai = AIPhotoCategorizer(self.settings_store, http_post=fake_post)
        lic = LicenseManager(path=self.root / "license.json", allow_demo_key=True)
        org = FileOrganizer(history_store=self.history_store, license_manager=lic, ai_categorizer=ai)

        opts = OrganizeOptions(use_subcategories=True, smart_images=True, ai_photos=True)

        # Free tier clamps ai_photos -> 0 remote calls
        org.scan_folder(self.target, options=opts, allow_remote_ai=True)
        self.assertEqual(api_calls, 0)

        # Unlock Pro -> preview still makes 0 remote calls!
        self.assertTrue(lic.activate("ONECLICK-DEMO-PRO").ok)
        org.preview_details(self.target, options=opts)
        self.assertEqual(api_calls, 0)

        # Organize Now triggers AI once for dinner.jpg (screenshot stays in Images/Screenshots)
        res = org.organize_folder(self.target, options=opts)
        self.assertEqual(api_calls, 1)
        self.assertEqual(res.moved_count, 2)
        self.assertTrue((self.target / "Images" / "AI" / "Food & Drinks" / "dinner.jpg").exists())
        self.assertTrue((self.target / "Images" / "Screenshots" / "Screenshot 2026-12-23.png").exists())
        self.assertTrue(any("[ai: pizza slice]" in e for e in res.moved_entries))

        # Undo restores both cleanly and removes empty Images/AI tree
        undo_res = org.undo_last()
        assert undo_res is not None
        self.assertEqual(undo_res.restored_count, 2)
        self.assertFalse((self.target / "Images").exists())

    def test_only_unsorted_skips_exif_photos_and_respects_max_per_run(self) -> None:
        # 1 EXIF-dated camera photo (already sortable offline!)
        cam_path = self.target / "cam_photo.jpg"
        img = Image.new("RGB", (64, 64), color=(10, 120, 200))
        exif = img.getexif()
        exif[271] = "Apple"
        exif[272] = "iPhone 15"
        exif.get_ifd(0x8769)[36867] = "2026:09:10 12:00:00"
        img.save(cam_path, format="JPEG", exif=exif.tobytes())

        # 3 plain undated images
        self._make_img("u1.jpg")
        self._make_img("u2.jpg")
        self._make_img("u3.jpg")

        # Default only_unsorted=True, max_per_run=2 -> sends ONLY 2 undated images (skips EXIF & stops at cap!)
        self.settings_store.save(AISettings(api_key="KEY-2", only_unsorted=True, max_per_run=2))
        api_calls = 0

        def fake_post(_url: str, _key: str, _body: dict) -> tuple[int, dict]:
            nonlocal api_calls
            api_calls += 1
            return 200, {
                "candidates": [
                    {"content": {"parts": [{"text": '{"category": "Pets & Animals", "label": "golden dog"}'}]}}
                ]
            }

        ai = AIPhotoCategorizer(self.settings_store, http_post=fake_post)
        org = FileOrganizer(history_store=self.history_store, ai_categorizer=ai)
        opts = OrganizeOptions(use_subcategories=True, smart_images=True, ai_photos=True)
        res = org.organize_folder(self.target, options=opts)

        self.assertEqual(api_calls, 2)
        self.assertEqual(res.moved_count, 4)
        # EXIF camera photo stayed offline in YYYY/MM - Mon!
        self.assertTrue((self.target / "Images" / "Photos" / "2026" / "09 - Sep" / "cam_photo.jpg").exists())
        # First 2 undated went to AI, 3rd stayed offline in Images/Photos
        self.assertTrue((self.target / "Images" / "AI" / "Pets & Animals" / "u1.jpg").exists())
        self.assertTrue((self.target / "Images" / "AI" / "Pets & Animals" / "u2.jpg").exists())
        self.assertTrue((self.target / "Images" / "Photos" / "u3.jpg").exists())


if __name__ == "__main__":
    unittest.main()
