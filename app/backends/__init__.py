"""Emulation backend interface and hardware auto-detection."""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from app.amiibo import AmiiboEntry


class EmulationBackend(ABC):
    name: str = "base"
    label_key: str = "backend_dry"
    hint_key: str = "emulate_hint_dry"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if the required hardware/interface is detected."""

    @abstractmethod
    def start(self, entry: AmiiboEntry, data: bytes, key_path: Path | None = None) -> tuple[bool, str]:
        """Begin emulating the given NTAG215 dump. Returns (ok, message)."""

    @abstractmethod
    def stop(self) -> None:
        """Stop active emulation and release hardware."""

    @property
    @abstractmethod
    def active(self) -> bool:
        """Whether emulation is currently active."""

    def get_status(self) -> dict[str, object]:
        """Optional live status dict: {efd: bool, activated: bool, read_count: int}."""
        return {"efd": False, "activated": False, "read_count": 0}


from app.backends.dryrun import DryRunBackend
from app.backends.pn532 import PN532Backend
from app.backends.st25r3916 import ST25R3916Backend
from app.backends.usb_gadget import USBGadgetBackend

BACKEND_ORDER = ["auto", "st25r3916", "pn532", "usb_gadget", "dryrun"]


def create_backend(kind: str = "auto") -> EmulationBackend:
    if kind == "st25r3916":
        return ST25R3916Backend()
    if kind == "pn532":
        return PN532Backend()
    if kind == "usb_gadget":
        return USBGadgetBackend()
    if kind == "dryrun":
        return DryRunBackend()

    # Auto-detect real hardware first, fall back to DryRun
    for cls in (ST25R3916Backend, PN532Backend, USBGadgetBackend):
        inst = cls()
        if inst.is_available():
            return inst
    return DryRunBackend()
