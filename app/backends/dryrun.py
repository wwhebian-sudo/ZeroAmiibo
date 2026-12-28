"""Dry-run emulation backend for desktop preview and testing without NFC hardware."""
from __future__ import annotations

import logging
from pathlib import Path

from app.amiibo import AmiiboEntry
from app.backends import EmulationBackend

logger = logging.getLogger(__name__)


class DryRunBackend(EmulationBackend):
    name = "dryrun"
    label_key = "backend_dry"
    hint_key = "emulate_hint_dry"

    def __init__(self) -> None:
        self._active = False
        self._current_uid = ""

    def is_available(self) -> bool:
        return True

    def start(self, entry: AmiiboEntry, data: bytes, key_path: Path | None = None) -> tuple[bool, str]:
        self._active = True
        self._current_uid = entry.short_uid
        logger.info("[DryRun] Emulating %s (%d bytes, UID=%s)", entry.name_en, len(data), self._current_uid)
        return True, f"Dry-Run: {len(data)}B"

    def stop(self) -> None:
        if self._active:
            logger.info("[DryRun] Stopped emulation")
        self._active = False
        self._current_uid = ""

    @property
    def active(self) -> bool:
        return self._active
