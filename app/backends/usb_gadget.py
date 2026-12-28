"""Linux USB OTG Gadget backend (wired Switch Pro Controller Amiibo mode)."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from app.amiibo import AmiiboEntry
from app.backends import EmulationBackend


class USBGadgetBackend(EmulationBackend):
    """Emulates a wired Nintendo Switch Pro Controller with Amiibo over USB-C OTG.

    CardputerZero's right-side USB-C port supports Linux USB Gadget (configfs).
    Requires `hidg0` gadget configured and a helper script (e.g. `nx-amiibo-gadget`).
    """

    name = "usb_gadget"
    label_key = "backend_usb"
    hint_key = "emulate_hint_usb"

    def __init__(self, hidg_path: str = "/dev/hidg0") -> None:
        self.hidg_path = Path(hidg_path)
        self._proc: subprocess.Popen[bytes] | None = None
        self._active = False

    def is_available(self) -> bool:
        if sys.platform != "linux":
            return False
        return self.hidg_path.exists() and self._find_helper() is not None

    def _find_helper(self) -> str | None:
        for candidate in ("nx-amiibo-gadget", "switch-amiibo-usb"):
            found = shutil.which(candidate)
            if found:
                return found
        return None

    def start(self, entry: AmiiboEntry, data: bytes, key_path: Path | None = None) -> tuple[bool, str]:
        self.stop()
        helper = self._find_helper()
        if not helper:
            return False, "Missing nx-amiibo-gadget helper (/dev/hidg0)"
        if not entry.file_path:
            return False, "No local .bin/.nfc file"
        cmd = [helper, "--device", str(self.hidg_path), "--amiibo", str(entry.file_path)]
        if key_path and key_path.exists():
            cmd.extend(["--keys", str(key_path)])
        try:
            self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self._active = True
            return True, f"USB-OTG ({self.hidg_path.name})"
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
