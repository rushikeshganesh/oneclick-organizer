"""Unit tests for the core file organizer and undo engine."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from core.categories import format_file_size, get_big_file_tier
from core.history import HistoryStore
from core.organizer import FileOrganizer, OrganizeOptions


class TestFileOrganizer(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.target = self.root / "MessyDownloads"
        self.target.mkdir()
        self.history_file = self.root / "history.json"
        self.store = HistoryStore(path=self.history_file)
        self.organizer = FileOrganizer(history_store=self.store)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _create_file(self, rel_path: str, content: str = "data") -> Path:
        path = self.target / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_organize_by_file_type_and_skip_subfolders(self) -> None:
        self._create_file("vacation.JPG", "img1")
        self._create_file("report.pdf", "doc1")
        self._create_file("movie.mp4", "vid1")
        self._create_file("song.mp3", "aud1")
        self._create_file("backup.zip", "arc1")
        self._create_file("setup.exe", "ins1")
        self._create_file("script.py", "code1")
        self._create_file("font.ttf", "font1")
        self._create_file("mystery.xyz", "other1")
        # Nested file inside an existing folder must remain untouched
        nested = self._create_file("MyProject/notes.txt", "keep-me")

        summary = self.organizer.preview_summary(self.target)
        self.assertEqual(sum(summary.values()), 9)

        result = self.organizer.organize_folder(self.target)
        self.assertEqual(result.moved_count, 9)
        self.assertEqual(result.error_count, 0)
        self.assertTrue((self.target / "Images" / "vacation.JPG").exists())
        self.assertTrue((self.target / "Documents" / "report.pdf").exists())
        self.assertTrue((self.target / "Videos" / "movie.mp4").exists())
        self.assertTrue((self.target / "Audio" / "song.mp3").exists())
        self.assertTrue((self.target / "Archives" / "backup.zip").exists())
        self.assertTrue((self.target / "Installers" / "setup.exe").exists())
        self.assertTrue((self.target / "Code" / "script.py").exists())
        self.assertTrue((self.target / "Fonts" / "font.ttf").exists())
        self.assertTrue((self.target / "Others" / "mystery.xyz").exists())
        self.assertTrue(nested.exists())

    def test_skips_temp_system_hidden_and_shortcuts(self) -> None:
        self._create_file("downloading.crdownload")
        self._create_file("partial.part")
        self._create_file("temp.tmp")
        self._create_file("~$word.docx")
        self._create_file("desktop.ini")
        self._create_file(".hiddenfile")
        self._create_file("Chrome.lnk")
        self._create_file("Google.url")
        self._create_file("notes.txt")

        result = self.organizer.organize_folder(self.target, skip_shortcuts=True)
        self.assertEqual(result.moved_count, 1)
        self.assertTrue((self.target / "Documents" / "notes.txt").exists())
        self.assertTrue((self.target / "Chrome.lnk").exists())
        self.assertTrue((self.target / "Google.url").exists())
        self.assertTrue((self.target / "downloading.crdownload").exists())

        # When skip_shortcuts=False, shortcuts move to Others
        result2 = self.organizer.organize_folder(self.target, skip_shortcuts=False)
        self.assertEqual(result2.moved_count, 2)
        self.assertTrue((self.target / "Others" / "Chrome.lnk").exists())
        self.assertTrue((self.target / "Others" / "Google.url").exists())

    def test_exclude_others_option(self) -> None:
        self._create_file("photo.png")
        self._create_file("custom.abc")

        result = self.organizer.organize_folder(self.target, include_others=False)
        self.assertEqual(result.moved_count, 1)
        self.assertTrue((self.target / "Images" / "photo.png").exists())
        self.assertTrue((self.target / "custom.abc").exists())

    def test_duplicate_collision_auto_renames(self) -> None:
        existing = self._create_file("Images/photo.png", "old-photo")
        incoming = self._create_file("photo.png", "new-photo")

        result = self.organizer.organize_folder(self.target)
        self.assertEqual(result.moved_count, 1)
        self.assertFalse(incoming.exists())
        self.assertEqual(existing.read_text(encoding="utf-8"), "old-photo")
        renamed = self.target / "Images" / "photo (1).png"
        self.assertTrue(renamed.exists())
        self.assertEqual(renamed.read_text(encoding="utf-8"), "new-photo")

    def test_undo_restores_files_and_cleans_empty_folders(self) -> None:
        self._create_file("alpha.pdf", "pdf-data")
        self._create_file("beta.png", "png-data")

        org_result = self.organizer.organize_folder(self.target)
        self.assertEqual(org_result.moved_count, 2)
        self.assertTrue((self.target / "Documents").exists())
        self.assertTrue((self.target / "Images").exists())

        undo_result = self.organizer.undo_last()
        self.assertIsNotNone(undo_result)
        assert undo_result is not None
        self.assertEqual(undo_result.restored_count, 2)
        self.assertEqual(undo_result.missing_count, 0)
        self.assertTrue((self.target / "alpha.pdf").exists())
        self.assertTrue((self.target / "beta.png").exists())
        self.assertFalse((self.target / "Documents").exists())
        self.assertFalse((self.target / "Images").exists())
        self.assertIsNone(self.organizer.undo_last())

    def test_undo_preserves_non_empty_folders_and_handles_missing_and_collision(self) -> None:
        # Pre-existing folder with an unrelated file must NOT be deleted on undo
        self._create_file("Images/existing.jpg", "keep")
        self._create_file("pic.jpg", "moved-pic")
        self._create_file("gone.pdf", "will-delete")

        self.organizer.organize_folder(self.target)
        # Simulate user deleting gone.pdf after organize
        (self.target / "Documents" / "gone.pdf").unlink()
        # Simulate a new file appearing at pic.jpg original location
        self._create_file("pic.jpg", "new-pic")

        undo_result = self.organizer.undo_last()
        assert undo_result is not None
        self.assertEqual(undo_result.restored_count, 1)
        self.assertEqual(undo_result.renamed_count, 1)
        self.assertEqual(undo_result.missing_count, 1)
        self.assertEqual((self.target / "pic.jpg").read_text(encoding="utf-8"), "new-pic")
        self.assertEqual((self.target / "pic (1).jpg").read_text(encoding="utf-8"), "moved-pic")
        self.assertTrue((self.target / "Images" / "existing.jpg").exists())
        self.assertFalse((self.target / "Documents").exists())

    def test_subcategories_and_new_categories(self) -> None:
        self._create_file("invoice.pdf")
        self._create_file("budget.xlsx")
        self._create_file("slides.pptx")
        self._create_file("novel.epub")
        self._create_file("selfie.png")
        self._create_file("cat.gif")
        self._create_file("logo.svg")
        self._create_file("mockup.psd")
        self._create_file("shoot.raw")
        self._create_file("movie.srt")
        self._create_file("track.flac")
        self._create_file("voice.mp3")
        self._create_file("app.py")
        self._create_file("index.html")
        self._create_file("config.json")
        self._create_file("helper.bat")
        self._create_file("phone.apk")
        self._create_file("ubuntu.iso")
        self._create_file("model.stl")
        self._create_file("ubuntu.torrent")

        opts = OrganizeOptions(
            use_subcategories=True,
            separate_big_files=False,
            separate_old_files=False,
        )
        result = self.organizer.organize_folder(self.target, options=opts)
        self.assertEqual(result.moved_count, 20)
        expected = [
            "Documents/PDFs/invoice.pdf",
            "Documents/Spreadsheets/budget.xlsx",
            "Documents/Presentations/slides.pptx",
            "Documents/E-Books/novel.epub",
            "Images/Photos/selfie.png",
            "Images/GIFs/cat.gif",
            "Images/Vectors & Icons/logo.svg",
            "Images/Design Files/mockup.psd",
            "Images/RAW/shoot.raw",
            "Videos/Subtitles/movie.srt",
            "Audio/Lossless/track.flac",
            "Audio/Music & Voice/voice.mp3",
            "Code/Python/app.py",
            "Code/Web/index.html",
            "Code/Data & Config/config.json",
            "Installers/Scripts/helper.bat",
            "Installers/Apps/phone.apk",
            "Disk Images/ubuntu.iso",
            "3D & CAD/model.stl",
            "Others/Torrents/ubuntu.torrent",
        ]
        for rel in expected:
            self.assertTrue((self.target / rel).exists(), f"Missing expected path: {rel}")

        # Undo should cleanly remove both nested leaf folders and empty parent folders
        undo_result = self.organizer.undo_last()
        assert undo_result is not None
        self.assertEqual(undo_result.restored_count, 20)
        for top in ("Documents", "Images", "Videos", "Audio", "Code", "Installers", "Disk Images", "3D & CAD", "Others"):
            self.assertFalse((self.target / top).exists(), f"Empty folder not cleaned up: {top}")

    def test_big_files_and_old_files_priority_and_nested_undo(self) -> None:
        # 1.2 MB video (exceeds 1 MB threshold in test)
        big_video = self.target / "clip.mp4"
        big_video.write_bytes(b"\0" * (1200 * 1024))

        # Small file, backdated by 220 days
        old_doc = self._create_file("archive_notes.pdf", "old")
        old_time = time.time() - (220 * 86400)
        os.utime(old_doc, (old_time, old_time))

        # Big AND old file -> Big Files should win priority
        big_old_zip = self.target / "huge_old.zip"
        big_old_zip.write_bytes(b"\0" * (1100 * 1024))
        os.utime(big_old_zip, (old_time, old_time))

        # Regular small recent file
        self._create_file("fresh.pdf", "new")

        opts = OrganizeOptions(
            use_subcategories=True,
            separate_big_files=True,
            big_file_mb=1,
            separate_old_files=True,
            old_file_days=180,
        )
        result = self.organizer.organize_folder(self.target, options=opts)
        self.assertEqual(result.moved_count, 4)
        self.assertTrue((self.target / "Big Files" / "Large (1-250 MB)" / "clip.mp4").exists())
        self.assertTrue((self.target / "Big Files" / "Large (1-250 MB)" / "huge_old.zip").exists())
        self.assertTrue((self.target / "Old Files" / "Documents" / "archive_notes.pdf").exists())
        self.assertTrue((self.target / "Documents" / "PDFs" / "fresh.pdf").exists())

        # Undo should restore all 4 and remove all created parent/child folders
        undo_result = self.organizer.undo_last()
        assert undo_result is not None
        self.assertEqual(undo_result.restored_count, 4)
        self.assertFalse((self.target / "Big Files").exists())
        self.assertFalse((self.target / "Old Files").exists())
        self.assertFalse((self.target / "Documents").exists())

    def test_big_file_tiers_and_size_formatting(self) -> None:
        mb = 1024 * 1024
        gb = 1024 * mb

        self.assertEqual(format_file_size(512), "512 B")
        self.assertEqual(format_file_size(2048), "2 KB")
        self.assertEqual(format_file_size(42 * mb), "42.0 MB")
        self.assertEqual(format_file_size(512 * mb), "512 MB")
        self.assertEqual(format_file_size(int(2.5 * gb)), "2.50 GB")
        self.assertEqual(format_file_size(12 * gb), "12.0 GB")

        # Default 100 MB threshold
        self.assertIsNone(get_big_file_tier(99 * mb, 100))
        self.assertEqual(get_big_file_tier(150 * mb, 100), "Big Files/Large (100-500 MB)")
        self.assertEqual(get_big_file_tier(700 * mb, 100), "Big Files/Very Big (500 MB-1 GB)")
        self.assertEqual(get_big_file_tier(3 * gb, 100), "Big Files/Huge (1 GB+)")

        # 50 MB threshold
        self.assertEqual(get_big_file_tier(80 * mb, 50), "Big Files/Large (50-250 MB)")
        self.assertEqual(get_big_file_tier(400 * mb, 50), "Big Files/Very Big (250 MB-1 GB)")
        self.assertEqual(get_big_file_tier(2 * gb, 50), "Big Files/Huge (1 GB+)")

        # 500 MB threshold
        self.assertEqual(get_big_file_tier(800 * mb, 500), "Big Files/Very Big (500 MB-2 GB)")
        self.assertEqual(get_big_file_tier(3 * gb, 500), "Big Files/Huge (2 GB+)")

        # 1 GB threshold
        self.assertEqual(get_big_file_tier(2 * gb, 1024), "Big Files/Very Big (1-5 GB)")
        self.assertEqual(get_big_file_tier(8 * gb, 1024), "Big Files/Huge (5 GB+)")

    def test_big_files_flat_when_subcategories_disabled(self) -> None:
        big_iso = self.target / "system.iso"
        big_iso.write_bytes(b"\0" * (1100 * 1024))

        opts = OrganizeOptions(
            use_subcategories=False,
            separate_big_files=True,
            big_file_mb=1,
        )
        result = self.organizer.organize_folder(self.target, options=opts)
        self.assertEqual(result.moved_count, 1)
        self.assertTrue((self.target / "Big Files" / "system.iso").exists())

    def test_smart_subfolder_sorting_and_undo(self) -> None:
        # 1. Empty folder
        (self.target / "EmptyBox").mkdir()

        # 2. Code project (detected by package.json marker even if big)
        proj = self.target / "MyWebApp"
        proj.mkdir()
        (proj / "package.json").write_text("{}", encoding="utf-8")
        (proj / "index.js").write_text("console.log(1)", encoding="utf-8")
        (proj / "big_bundle.bin").write_bytes(b"\0" * (1200 * 1024))

        # 3. Media folder
        photos = self.target / "Trip2026"
        photos.mkdir()
        for i in range(3):
            (photos / f"img{i}.jpg").write_text("img", encoding="utf-8")

        # 4. Documents folder
        docs = self.target / "TaxPapers"
        docs.mkdir()
        (docs / "a.pdf").write_text("pdf", encoding="utf-8")
        (docs / "b.xlsx").write_text("xls", encoding="utf-8")

        # 5. Archives folder
        arcs = self.target / "OldBackups"
        arcs.mkdir()
        (arcs / "one.zip").write_text("zip", encoding="utf-8")

        # 6. Big folder (not a project, >= 1 MB test threshold)
        big_dir = self.target / "HugeDump"
        big_dir.mkdir()
        (big_dir / "data.bin").write_bytes(b"\0" * (1200 * 1024))

        # 7. Old folder (backdated 220 days)
        old_dir = self.target / "AncientNotes"
        old_dir.mkdir()
        old_file = old_dir / "old.txt"
        old_file.write_text("old", encoding="utf-8")
        old_time = time.time() - (220 * 86400)
        os.utime(old_file, (old_time, old_time))
        os.utime(old_dir, (old_time, old_time))

        # 8. Reserved organizer folder must NEVER be moved inside Folders/
        reserved = self.target / "Images"
        reserved.mkdir()
        (reserved / "existing.png").write_text("keep", encoding="utf-8")

        # 9. Mixed folder -> Other Folders
        mixed = self.target / "RandomStuff"
        mixed.mkdir()
        (mixed / "note.txt").write_text("a", encoding="utf-8")
        (mixed / "pic.png").write_text("b", encoding="utf-8")
        (mixed / "song.mp3").write_text("c", encoding="utf-8")
        (mixed / "misc.xyz").write_text("d", encoding="utf-8")
        (mixed / "misc2.abc").write_text("e", encoding="utf-8")

        opts = OrganizeOptions(
            use_subcategories=True,
            separate_big_files=True,
            big_file_mb=1,
            separate_old_files=True,
            old_file_days=180,
            sort_subfolders=True,
        )
        result = self.organizer.organize_folder(self.target, options=opts)
        self.assertEqual(result.folders_moved_count, 8)
        self.assertTrue((self.target / "Folders" / "Empty Folders" / "EmptyBox").exists())
        self.assertTrue((self.target / "Folders" / "Code & Projects" / "MyWebApp").exists())
        self.assertTrue((self.target / "Folders" / "Media & Photos" / "Trip2026").exists())
        self.assertTrue((self.target / "Folders" / "Documents" / "TaxPapers").exists())
        self.assertTrue((self.target / "Folders" / "Archives & Backups" / "OldBackups").exists())
        self.assertTrue((self.target / "Folders" / "Big Folders" / "HugeDump").exists())
        self.assertTrue((self.target / "Folders" / "Old Folders" / "AncientNotes").exists())
        self.assertTrue((self.target / "Folders" / "Other Folders" / "RandomStuff").exists())
        # Reserved folder stayed put!
        self.assertTrue((self.target / "Images" / "existing.png").exists())
        self.assertFalse((self.target / "Folders" / "Media & Photos" / "Images").exists())

        # Undo should restore every single folder and clean up empty Folders/ tree
        undo_result = self.organizer.undo_last()
        assert undo_result is not None
        self.assertEqual(undo_result.restored_count, 8)
        self.assertFalse((self.target / "Folders").exists())
        for name in ("EmptyBox", "MyWebApp", "Trip2026", "TaxPapers", "OldBackups", "HugeDump", "AncientNotes", "RandomStuff"):
            self.assertTrue((self.target / name).exists(), f"Folder not restored: {name}")

    def test_subfolder_sorting_flat_mode_and_collision(self) -> None:
        (self.target / "Folders" / "Dup").mkdir(parents=True)
        (self.target / "Folders" / "Dup" / "keep.txt").write_text("existing", encoding="utf-8")
        (self.target / "Dup").mkdir()
        (self.target / "Dup" / "new.txt").write_text("incoming", encoding="utf-8")

        opts = OrganizeOptions(use_subcategories=False, sort_subfolders=True)
        result = self.organizer.organize_folder(self.target, options=opts)
        self.assertEqual(result.folders_moved_count, 1)
        self.assertTrue((self.target / "Folders" / "Dup" / "keep.txt").exists())
        self.assertTrue((self.target / "Folders" / "Dup (1)" / "new.txt").exists())

    def _create_docx(self, filename: str, text: str) -> Path:
        path = self.target / filename
        xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f'<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body>'
            '</w:document>'
        )
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("word/document.xml", xml)
        return path

    def _create_xlsx(self, filename: str, strings: list[str]) -> Path:
        path = self.target / filename
        items = "".join(f"<si><t>{s}</t></si>" for s in strings)
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f"{items}</sst>"
        )
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("xl/sharedStrings.xml", xml)
        return path

    def _create_simple_pdf(self, filename: str, text: str) -> Path:
        """Write a minimal valid 1-page PDF containing readable ASCII text."""
        safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1")
        objects = [
            b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
            b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
            (
                b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n"
            ),
            b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
            (
                f"5 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1")
                + stream
                + b"\nendstream endobj\n"
            ),
        ]
        pdf = bytearray(b"%PDF-1.4\n")
        offsets = [0]
        for obj in objects:
            offsets.append(len(pdf))
            pdf.extend(obj)
        xref_pos = len(pdf)
        pdf.extend(f"xref\n0 {len(offsets)}\n".encode("latin-1"))
        pdf.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
        pdf.extend(
            f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
        )
        path = self.target / filename
        path.write_bytes(bytes(pdf))
        return path

    def test_smart_content_classification_pdf_docx_xlsx_txt(self) -> None:
        # Randomly named files whose contents reveal their topic
        self._create_file("doc_001.txt", "TAX INVOICE\nInvoice Number: 4021\nBill To: Acme Corp\nAmount Due: $450.00")
        self._create_docx("random_file_88.docx", "Curriculum Vitae - Work Experience - Technical Skills - Education")
        self._create_simple_pdf("scan_9921.pdf", "Non-Disclosure Agreement. The receiving party hereby agrees to governing law.")
        self._create_xlsx("sheet_x.xlsx", ["Bank Statement", "Opening Balance", "Closing Balance"])
        self._create_file("trip_doc.txt", "Boarding Pass\nFlight AI-202\nDeparture Time: 08:30\nPNR: ABC123")
        self._create_file("report_4.txt", "Lab Report\nPatient Name: Jane Doe\nReference Range: Normal\nDiagnosis: Healthy")
        self._create_file("file_7.txt", "Certificate of Completion\nThis is to certify that Alex successfully completed the course.")
        self._create_file("notes_x.md", "Table of Contents\nChapter 1\nAbstract and Methodology\nReferences")
        # Unrelated text should NOT trigger a false positive (also checks 'activation' != 'vat')
        self._create_file("grocery.txt", "Buy milk, eggs, bread, coffee, activation code for toaster")

        opts = OrganizeOptions(
            use_subcategories=True,
            separate_big_files=False,
            smart_content=True,
        )
        result = self.organizer.organize_folder(self.target, options=opts)
        self.assertEqual(result.moved_count, 9)
        self.assertTrue((self.target / "Documents" / "Invoices & Receipts" / "doc_001.txt").exists())
        self.assertTrue((self.target / "Documents" / "Resumes & CVs" / "random_file_88.docx").exists())
        self.assertTrue((self.target / "Documents" / "Contracts & Legal" / "scan_9921.pdf").exists())
        self.assertTrue((self.target / "Documents" / "Tax & Finance" / "sheet_x.xlsx").exists())
        self.assertTrue((self.target / "Documents" / "Travel & Tickets" / "trip_doc.txt").exists())
        self.assertTrue((self.target / "Documents" / "Medical & Health" / "report_4.txt").exists())
        self.assertTrue((self.target / "Documents" / "Certificates & IDs" / "file_7.txt").exists())
        self.assertTrue((self.target / "Documents" / "Study & Notes" / "notes_x.md").exists())
        self.assertTrue((self.target / "Documents" / "Word & Text" / "grocery.txt").exists())
        # Reason tag should appear in log entries for content-matched files
        self.assertTrue(any("[content:" in entry for entry in result.moved_entries))

        # Undo restores all 9 and cleans up every smart subfolder
        undo_result = self.organizer.undo_last()
        assert undo_result is not None
        self.assertEqual(undo_result.restored_count, 9)
        self.assertFalse((self.target / "Documents").exists())

    def test_smart_content_disabled_falls_back_to_extension(self) -> None:
        self._create_file("doc_001.txt", "TAX INVOICE\nInvoice Number: 4021\nAmount Due: $450.00")
        opts = OrganizeOptions(use_subcategories=True, smart_content=False)
        self.organizer.organize_folder(self.target, options=opts)
        self.assertTrue((self.target / "Documents" / "Word & Text" / "doc_001.txt").exists())

    def test_smart_images_exif_date_and_screenshots(self) -> None:
        from PIL import Image

        # 1. Camera JPEG with EXIF Make, Model, and DateTimeOriginal in ExifIFD
        photo_path = self.target / "DSC_0421.jpg"
        img = Image.new("RGB", (64, 64), color=(10, 120, 200))
        exif = img.getexif()
        exif[271] = "Apple"  # Make
        exif[272] = "iPhone 15"  # Model
        exif_ifd = exif.get_ifd(0x8769)
        exif_ifd[36867] = "2025:07:14 18:30:00"  # DateTimeOriginal
        img.save(photo_path, format="JPEG", exif=exif.tobytes())

        # 2. Named screenshot
        named_ss = self.target / "Screenshot 2026-12-22 103000.png"
        Image.new("RGB", (100, 80), color=(255, 255, 255)).save(named_ss, format="PNG")

        # 3. Unnamed PNG at exact 1920x1080 desktop resolution (no camera EXIF)
        res_ss = self.target / "image_99.png"
        Image.new("RGB", (1920, 1080), color=(20, 20, 20)).save(res_ss, format="PNG")

        # 4. Random web JPG without EXIF -> normal Images/Photos
        web_jpg = self.target / "wallpaper_download.jpg"
        Image.new("RGB", (100, 100), color=(50, 180, 50)).save(web_jpg, format="JPEG")

        opts = OrganizeOptions(
            use_subcategories=True,
            separate_big_files=False,
            smart_images=True,
        )
        result = self.organizer.organize_folder(self.target, options=opts)
        self.assertEqual(result.moved_count, 4)
        self.assertTrue((self.target / "Images" / "Photos" / "2025" / "07 - Jul" / "DSC_0421.jpg").exists())
        self.assertTrue((self.target / "Images" / "Screenshots" / "Screenshot 2026-12-22 103000.png").exists())
        self.assertTrue((self.target / "Images" / "Screenshots" / "image_99.png").exists())
        self.assertTrue((self.target / "Images" / "Photos" / "wallpaper_download.jpg").exists())
        self.assertTrue(any("photo: 2025-07-14, Apple iPhone 15" in e for e in result.moved_entries))
        self.assertTrue(any("screenshot: 1920x1080" in e for e in result.moved_entries))

        # Undo restores all 4 and removes nested YYYY/MM - Mon folders cleanly
        undo_result = self.organizer.undo_last()
        assert undo_result is not None
        self.assertEqual(undo_result.restored_count, 4)
        self.assertFalse((self.target / "Images").exists())

    def test_smart_images_disabled_keeps_regular_subcategories(self) -> None:
        from PIL import Image

        ss = self.target / "Screenshot 2026-12-22.png"
        Image.new("RGB", (100, 80), color=(255, 255, 255)).save(ss, format="PNG")
        opts = OrganizeOptions(use_subcategories=True, smart_images=False)
        self.organizer.organize_folder(self.target, options=opts)
        self.assertTrue((self.target / "Images" / "Photos" / "Screenshot 2026-12-22.png").exists())


if __name__ == "__main__":
    unittest.main()
