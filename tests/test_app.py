"""Automated tests for CardputerZero Amiibo Emulator."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.amiibo import (
    AMIIBO_ID_OFFSET,
    AmiiboDatabase,
    compute_bcc,
    extract_uid_bytes,
    parse_amiibo_file,
    parse_flipper_nfc,
    rotate_uid_in_dump,
)
from app.state import AppState
from app.ui_render import HEIGHT, WIDTH, render_frame

ROOT = Path(__file__).resolve().parent.parent


def _make_fake_ntag215(amiibo_id_hex: str = "0100000000040002") -> bytes:
    """Create a synthetic 540-byte NTAG215 dump for parser testing (not real Nintendo data)."""
    buf = bytearray(540)
    uid7 = bytes.fromhex("04aabbccddeeff")
    bcc0, bcc1 = compute_bcc(uid7)
    buf[0:3] = uid7[0:3]
    buf[3] = bcc0
    buf[4:8] = uid7[3:7]
    buf[8] = bcc1
    aid = bytes.fromhex(amiibo_id_hex)
    buf[AMIIBO_ID_OFFSET: AMIIBO_ID_OFFSET + 8] = aid
    return bytes(buf)


class AmiiboAppTests(unittest.TestCase):
    def test_database_loaded(self) -> None:
        db = AmiiboDatabase(ROOT / "data" / "amiibo_db.json")
        self.assertGreaterEqual(len(db.items), 900)
        self.assertGreaterEqual(len(db.series), 25)
        self.assertIn("0x09", db.series)
        self.assertEqual(db.series_name("0x09", "zh"), "塞尔达传说")
        self.assertEqual(db.series_name("0x09", "en"), "Legend Of Zelda")

    def test_parse_synthetic_bin_and_rotate_uid(self) -> None:
        db = AmiiboDatabase(ROOT / "data" / "amiibo_db.json")
        some_id = next(iter(db.items.keys()))
        raw = _make_fake_ntag215(some_id)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "test_tag.bin"
            p.write_bytes(raw)
            entry = parse_amiibo_file(p, db)
            self.assertTrue(entry.is_local)
            self.assertTrue(entry.valid_ntag)
            self.assertEqual(entry.amiibo_id, some_id)
            self.assertEqual(entry.file_size, 540)
            self.assertEqual(entry.uid_hex, "04aabbccddeeff")

            new_raw, new_uid = rotate_uid_in_dump(raw)
            self.assertEqual(len(new_raw), 540)
            self.assertNotEqual(new_uid, entry.uid_hex)
            self.assertTrue(new_uid.startswith("04"))
            # Verify BCC checksums after rotation
            u = extract_uid_bytes(new_raw)
            b0, b1 = compute_bcc(u)
            self.assertEqual(new_raw[3], b0)
            self.assertEqual(new_raw[8], b1)

    def test_parse_flipper_nfc(self) -> None:
        sample = """Filetype: Flipper NFC device
Version: 3
Device type: NTAG215
Page 0: 04 11 22 93
Page 1: 33 44 55 66
Page 2: 44 00 00 00
"""
        raw = parse_flipper_nfc(sample)
        self.assertEqual(len(raw), 12)
        self.assertEqual(extract_uid_bytes(raw).hex(), "04112233445566")

    def test_state_language_toggle_and_render(self) -> None:
        state = AppState(ROOT)
        # Ensure clean starting lang in test
        state.i18n.lang = "zh"
        frame_zh = render_frame(state)
        self.assertEqual(frame_zh.size, (WIDTH, HEIGHT))

        state.handle_key("l")
        self.assertEqual(state.i18n.lang, "en")
        frame_en = render_frame(state)
        self.assertEqual(frame_en.size, (WIDTH, HEIGHT))

        # Test local library search & F/X/Z/C navigation (CardputerZero 46-key cluster)
        state.tab_idx = 0
        if state.local_entries:
            state.handle_key("x")  # down
            state.handle_key("f")  # up
            state.handle_key("c")  # enter category
            self.assertIsNotNone(state.selected_category)
            state.handle_key("z")  # back to categories
            self.assertIsNone(state.selected_category)

            state.search_query = "zelda"
            results = state.filtered_entries()
            self.assertGreater(len(results), 0)
            state.handle_key("enter")
            self.assertEqual(state.view, "detail")
            frame_detail = render_frame(state)
            self.assertEqual(frame_detail.size, (WIDTH, HEIGHT))


if __name__ == "__main__":
    unittest.main()
