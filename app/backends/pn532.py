"""PN532 NFC module backend (via I2C / Grove port on CardputerZero)."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from app.amiibo import AmiiboEntry
from app.backends import EmulationBackend


class PN532Backend(EmulationBackend):
    """Wraps libnfc / nfc-emulate-forum-tag4 or external NTAG215 helper for PN532."""

    name = "pn532"
    label_key = "backend_pn532"
    hint_key = "emulate_hint_nfc"

    def __init__(self) -> None:
        self._proc: subprocess.Popen[bytes] | None = None
        self._active = False

    def is_available(self) -> bool:
        if sys.platform != "linux":
            return False
        has_i2c = Path("/dev/i2c-1").exists() or Path("/dev/i2c-0").exists()
        return has_i2c and self._find_helper() is not None

    def _find_helper(self) -> str | None:
        for candidate in ("pn532-ntag215", "nfc-emulate-uid"):
            found = shutil.which(candidate)
            if found:
                return found
        return None

    def start(self, entry: AmiiboEntry, data: bytes, key_path: Path | None = None) -> tuple[bool, str]:
        self.stop()
        helper = self._find_helper()
        if not helper:
            return False, "Missing pn532-ntag215 helper"
        if not entry.file_path:
            return False, "No local .bin/.nfc file"
        try:
            self._proc = subprocess.Popen(
                [helper, str(entry.file_path)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            self._active = True
            return True, "PN532 active"
        except OSError as exc:
            self._active = False
            return False, str(exc)

    def stop(self) -> None:
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=2)
            except Exception:
                self._proc.kill()
            self._proc = None
        self._active = False

    @property
    def active(self) -> bool:
        return self._active and (self._proc is None or self._proc.poll() is None)
