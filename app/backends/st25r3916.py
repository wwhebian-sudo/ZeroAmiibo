"""ST25R3916 NFC front-end backend (e.g. M5Stack Cap CC1101 + NFC via SPI)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from app.amiibo import AmiiboEntry
from app.backends import EmulationBackend


class ST25R3916Backend(EmulationBackend):
    """Drives ST25R3916 card emulation on CardputerZero Linux (CM0).

    Uses `/home/hebian/cardputerzero-amiibo/bin/st25r3916-emulate` (or PATH)
    over `/dev/spidev0.2` (kernel CS2 on GPIO22 via spi0-spidev2-gpio22-overlay).
    """

    name = "st25r3916"
    label_key = "backend_st25r"
    hint_key = "emulate_hint_nfc"

    def __init__(self, spi_dev: str = "/dev/spidev0.2") -> None:
        self.spi_dev = Path(spi_dev)
        self._proc: subprocess.Popen[bytes] | None = None
        self._active = False

    def is_available(self) -> bool:
        if sys.platform != "linux":
            return False
        return self._find_helper() is not None

    def _find_helper(self) -> str | None:
        import shutil
        local_bin = Path(__file__).resolve().parent.parent.parent / "bin" / "st25r3916-emulate"
        if local_bin.exists():
            return str(local_bin)
        for candidate in ("st25r3916-emulate", "zerotag-cli"):
            found = shutil.which(candidate)
            if found:
                return found
        return None

    def start(self, entry: AmiiboEntry, data: bytes, key_path: Path | None = None) -> tuple[bool, str]:
        self.stop()
        helper = self._find_helper()
        if not helper:
            return False, "Missing st25r3916-emulate helper"
        if not entry.file_path:
            return False, "No local .bin/.nfc file"
        # Write modified/rotated dump bytes to a temp file when different from source
        target_file = entry.file_path
        if data and data != entry.raw_bytes:
            tmp_path = Path("/tmp/cz_active_tag.bin")
            tmp_path.write_bytes(data)
            target_file = tmp_path
        # Use sudo -n if non-root so /dev/spidev0.2 and dtoverlay work seamlessly
        import os
        import shutil
        cmd = []
        if os.geteuid() != 0 and shutil.which("sudo"):
            cmd.extend(["sudo", "-n", "--"])
        cmd.extend([helper, "emulate", "--spi", str(self.spi_dev), "--file", str(target_file)])
        if key_path and key_path.exists():
            cmd.extend(["--keys", str(key_path)])
        try:
            self._log_file = open("/tmp/st25r3916_emu.log", "wb")
            self._proc = subprocess.Popen(cmd, stdout=self._log_file, stderr=subprocess.STDOUT)
            self._active = True
            return True, f"ST25R3916 ({self.spi_dev.name})"
        except OSError as exc:
            self._active = False
            return False, str(exc)

    def stop(self) -> None:
        import os
        import shutil
        # Because helper runs under sudo -n (root), terminate via sudo pkill first so it never hangs
        if sys.platform == "linux" and os.geteuid() != 0 and shutil.which("sudo"):
            try:
                subprocess.run(
                    ["sudo", "-n", "pkill", "-INT", "-x", "st25r3916-emula"],
                    timeout=1.5,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except Exception:
                pass
        if self._proc is not None:
            try:
                self._proc.wait(timeout=1.0)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None
        if getattr(self, "_log_file", None) is not None:
            try:
                self._log_file.close()
            except Exception:
                pass
            self._log_file = None
        self._active = False

    @property
    def active(self) -> bool:
        return self._active and (self._proc is None or self._proc.poll() is None)

    def get_status(self) -> dict[str, object]:
        log_path = Path("/tmp/st25r3916_emu.log")
        efd = False
        activated = False
        read_count = 0
        if log_path.exists():
            try:
                text = log_path.read_text(encoding="utf-8", errors="ignore")
                for line in text.splitlines():
                    if line.startswith("EFD="):
                        efd = line.strip().endswith("1")
                    elif "ACTIVATED" in line:
                        activated = True
                    elif line.startswith("READ_COUNT="):
                        try:
                            read_count = int(line.split("=", 1)[1].strip())
                        except ValueError:
                            pass
            except OSError:
                pass
        return {"efd": efd, "activated": activated, "read_count": read_count}
