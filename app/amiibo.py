"""Amiibo metadata DB loader and NTAG215 (.bin / .nfc) parser."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Standard NTAG215 dump lengths used across tools
VALID_BIN_SIZES = {532, 540, 572}
NTAG215_PAGE_COUNT = 135
NTAG215_STANDARD_SIZE = 540
# Amiibo Model ID (head + tail = 8 bytes) lives at offset 0x54..0x5B in raw NTAG215 dump
AMIIBO_ID_OFFSET = 0x54
AMIIBO_ID_LENGTH = 8


@dataclass
class AmiiboEntry:
    amiibo_id: str
    name_en: str
    name_zh: str
    series_code: str = "0x14"
    game_series: str = ""
    type_code: str = "0x00"
    release: str = ""
    # Local file fields (None if catalog-only metadata entry)
    file_path: Path | None = None
    file_size: int = 0
    uid_hex: str = ""
    valid_ntag: bool = False
    raw_bytes: bytes = field(default=b"", repr=False)

    @property
    def is_local(self) -> bool:
        return self.file_path is not None

    def display_name(self, lang: str) -> str:
        if lang == "zh" and self.name_zh:
            return self.name_zh
        return self.name_en

    @property
    def short_uid(self) -> str:
        if not self.uid_hex:
            return "--"
        return ":".join(self.uid_hex[i:i + 2] for i in range(0, len(self.uid_hex), 2)).upper()

    @property
    def key(self) -> str:
        if self.file_path is not None:
            return f"file:{self.file_path.name}"
        return f"id:{self.amiibo_id}"


class AmiiboDatabase:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.series: dict[str, dict[str, str]] = {}
        self.types: dict[str, dict[str, str]] = {}
        self.items: dict[str, dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        if not self.db_path.exists():
            return
        data = json.loads(self.db_path.read_text(encoding="utf-8"))
        self.series = data.get("series", {})
        self.types = data.get("types", {})
        self.items = data.get("amiibos", {})

    def series_name(self, code: str, lang: str) -> str:
        info = self.series.get(code.lower())
        if not info:
            return code
        return info.get(lang) or info.get("en") or code

    def type_name(self, code: str, lang: str) -> str:
        info = self.types.get(code.lower())
        if not info:
            return code
        return info.get(lang) or info.get("en") or code

    def lookup(self, amiibo_id: str) -> dict[str, Any] | None:
        return self.items.get(amiibo_id.lower())

    def all_series_codes(self) -> list[str]:
        return sorted(self.series.keys(), key=lambda c: self.series[c].get("en", c))

    def to_catalog_entries(self) -> list[AmiiboEntry]:
        entries: list[AmiiboEntry] = []
        for aid, meta in self.items.items():
            entries.append(
                AmiiboEntry(
                    amiibo_id=aid,
                    name_en=meta.get("name_en", aid),
                    name_zh=meta.get("name_zh", meta.get("name_en", aid)),
                    series_code=meta.get("series", "0x14"),
                    game_series=meta.get("game_series", ""),
                    type_code=meta.get("type", "0x00"),
                    release=meta.get("release", ""),
                )
            )
        entries.sort(key=lambda e: (e.series_code, e.name_en.lower()))
        return entries


def extract_uid_bytes(data: bytes) -> bytes:
    """Extract the 7-byte NTAG215 UID from raw dump bytes."""
    if len(data) < 9:
        return b""
    # Page 0: UID0 UID1 UID2 BCC0
    # Page 1: UID3 UID4 UID5 UID6
    return data[0:3] + data[4:8]


def compute_bcc(uid7: bytes) -> tuple[int, int]:
    """Compute NTAG215 BCC0 and BCC1 checksums for a 7-byte UID."""
    if len(uid7) != 7:
        raise ValueError("UID must be exactly 7 bytes")
    bcc0 = 0x88 ^ uid7[0] ^ uid7[1] ^ uid7[2]
    bcc1 = uid7[3] ^ uid7[4] ^ uid7[5] ^ uid7[6]
    return bcc0, bcc1


def rotate_uid_in_dump(data: bytes) -> tuple[bytes, str]:
    """Generate a new random 7-byte NTAG215 UID (keeping 0x04 NXP prefix).

    Note: On real retail Amiibos, Nintendo signs the UID using key_retail.bin.
    When key_retail.bin is present, an external re-signing step (or ST25R3916/
    USB gadget signer) is required for consoles to accept the modified tag.
    """
    buf = bytearray(data)
    if len(buf) < 10:
        return bytes(buf), ""
    uid7 = bytes([0x04]) + os.urandom(6)
    bcc0, bcc1 = compute_bcc(uid7)
    buf[0:3] = uid7[0:3]
    buf[3] = bcc0
    buf[4:8] = uid7[3:7]
    buf[8] = bcc1
    return bytes(buf), uid7.hex()


def parse_flipper_nfc(text: str) -> bytes:
    """Parse a Flipper Zero `.nfc` NTAG215 text file into raw bytes."""
    pages: dict[int, bytes] = {}
    for line in text.splitlines():
        m = re.match(r"^\s*Page\s+(\d+)\s*:\s*([0-9A-Fa-f\s]+)$", line)
        if not m:
            continue
        idx = int(m.group(1))
        raw_hex = re.sub(r"\s+", "", m.group(2))
        if len(raw_hex) == 8:
            pages[idx] = bytes.fromhex(raw_hex)
    if not pages:
        return b""
    max_page = max(pages.keys())
    out = bytearray((max_page + 1) * 4)
    for idx, val in pages.items():
        out[idx * 4: idx * 4 + 4] = val
    return bytes(out)


def _infer_series_from_path(path: Path) -> str:
    """Infer Amiibo series code from folder/file name when ID isn't in metadata DB."""
    full = " ".join(path.parts).lower()
    if any(k in full for k in ("animal crossing", "[ac]", "[hhd]", "happy home", "series 1", "series 2", "series 3", "series 4", "series 5", "welcome amiibo", "sanrio")):
        return "0x05"
    if any(k in full for k in ("smash", "ssb")):
        return "0x00"
    if "zelda" in full:
        return "0x09"
    if "splatoon" in full:
        return "0x04"
    if "mario sports" in full:
        return "0x0e"
    if "super mario" in full or "mario" in full:
        return "0x01"
    if "monster hunter" in full:
        return "0x0f"
    if "fire emblem" in full:
        return "0x12"
    if "kirby" in full:
        return "0x0c"
    if "metroid" in full:
        return "0x13"
    if "pokemon" in full or "pokken" in full or "pikachu" in full:
        return "0x0d"
    if "powerup" in full or "power-up" in full or "nintendo world" in full:
        return "0xff"
    if "yoshi" in full:
        return "0x03"
    if "xenoblade" in full:
        return "0x1b"
    if "yu-gi-oh" in full or "yugioh" in full:
        return "0x19"
    if "shovel knight" in full:
        return "0x0a"
    if "skylanders" in full:
        return "0x07"
    if "power pros" in full:
        return "0x17"
    return "0x14"


def parse_amiibo_file(path: Path, db: AmiiboDatabase) -> AmiiboEntry:
    """Parse a local `.bin` or `.nfc` file and enrich it from AmiiboDatabase."""
    suffix = path.suffix.lower()
    if suffix == ".nfc":
        raw = parse_flipper_nfc(path.read_text(encoding="utf-8", errors="ignore"))
    else:
        raw = path.read_bytes()

    file_size = len(raw)
    valid_size = file_size in VALID_BIN_SIZES
    uid_bytes = extract_uid_bytes(raw)
    uid_hex = uid_bytes.hex()

    # Check BCC0/BCC1 consistency if long enough
    bcc_ok = False
    if len(uid_bytes) == 7 and len(raw) >= 9:
        bcc0, bcc1 = compute_bcc(uid_bytes)
        bcc_ok = (raw[3] == bcc0) and (raw[8] == bcc1)

    amiibo_id = ""
    if len(raw) >= AMIIBO_ID_OFFSET + AMIIBO_ID_LENGTH:
        amiibo_id = raw[AMIIBO_ID_OFFSET: AMIIBO_ID_OFFSET + AMIIBO_ID_LENGTH].hex()

    meta = db.lookup(amiibo_id) if amiibo_id else None
    fallback_name = path.stem.replace("_", " ").strip()
    if meta:
        name_en = meta.get("name_en", fallback_name)
        name_zh = meta.get("name_zh", name_en)
        series_code = meta.get("series", "0x14")
        game_series = meta.get("game_series", "")
        type_code = meta.get("type", "0x00")
        release = meta.get("release", "")
    else:
        name_en = fallback_name
        name_zh = fallback_name
        series_code = _infer_series_from_path(path)
        game_series = ""
        type_code = "0x00"
        release = ""

    return AmiiboEntry(
        amiibo_id=amiibo_id,
        name_en=name_en,
        name_zh=name_zh,
        series_code=series_code,
        game_series=game_series,
        type_code=type_code,
        release=release,
        file_path=path,
        file_size=file_size,
        uid_hex=uid_hex,
        valid_ntag=(valid_size and bcc_ok) or valid_size,
        raw_bytes=raw,
    )


def scan_local_amiibos(
    folder: Path,
    db: AmiiboDatabase,
    fmt: str = "bin",
) -> list[AmiiboEntry]:
    """Recursively scan folder for valid NTAG215 `.bin` and/or `.nfc` files.

    Skips utility/key/firmware files such as `!Essential Files`, `key_retail.bin`,
    `locked-secret.bin`, `unfixed-info.bin`, and oversized firmware `.bin` files.
    `fmt`: "bin" (default), "nfc", or "all".
    """
    if not folder.exists():
        return []
    skip_names = {
        "key_retail.bin",
        "locked-secret.bin",
        "unfixed-info.bin",
        "ally-all-in-839.bin",
    }
    allowed_exts = {".bin", ".nfc"} if fmt == "all" else {f".{fmt}"}
    entries: list[AmiiboEntry] = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        low_name = path.name.lower()
        if low_name in skip_names or low_name.startswith("m5launcher"):
            continue
        if any(part.lower().startswith("!essential") for part in path.parts):
            continue
        ext = path.suffix.lower()
        if ext not in allowed_exts:
            continue
        # Fast pre-filter for .bin files so huge firmware images are never read into RAM
        if ext == ".bin":
            try:
                sz = path.stat().st_size
            except OSError:
                continue
            if sz not in VALID_BIN_SIZES:
                continue
        try:
            entry = parse_amiibo_file(path, db)
        except OSError:
            continue
        if entry.file_size not in VALID_BIN_SIZES:
            continue
        entries.append(entry)
    entries.sort(key=lambda e: (e.series_code, e.name_en.lower()))
    return entries
