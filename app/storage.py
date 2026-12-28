"""Persistent configuration storage for CardputerZero Amiibo."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class AppConfig:
    lang: str = "zh"
    backend: str = "auto"  # auto | dryrun | st25r3916 | pn532 | usb_gadget
    auto_rotate_uid: bool = False
    format_filter: str = "bin"  # bin | nfc | all
    amiibo_dir: str = ""  # empty = auto-detect
    favorites: list[str] = field(default_factory=list)
    recent: list[str] = field(default_factory=list)

    def toggle_favorite(self, key: str) -> bool:
        if key in self.favorites:
            self.favorites.remove(key)
            return False
        self.favorites.append(key)
        return True

    def is_favorite(self, key: str) -> bool:
        return key in self.favorites

    def push_recent(self, key: str, limit: int = 20) -> None:
        if key in self.recent:
            self.recent.remove(key)
        self.recent.insert(0, key)
        del self.recent[limit:]


def load_config(path: Path) -> AppConfig:
    if not path.exists():
        return AppConfig()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return AppConfig(
            lang=raw.get("lang", "zh"),
            backend=raw.get("backend", "auto"),
            auto_rotate_uid=bool(raw.get("auto_rotate_uid", False)),
            format_filter=raw.get("format_filter", "bin"),
            amiibo_dir=raw.get("amiibo_dir", ""),
            favorites=list(raw.get("favorites", [])),
            recent=list(raw.get("recent", [])),
        )
    except Exception:
        return AppConfig()


def save_config(path: Path, cfg: AppConfig) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(cfg), ensure_ascii=False, indent=2), encoding="utf-8")
