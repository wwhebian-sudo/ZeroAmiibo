"""UI state machine and keyboard controller for CardputerZero Amiibo."""
from __future__ import annotations

import time
from pathlib import Path

from app.amiibo import AmiiboDatabase, AmiiboEntry, scan_local_amiibos
from app.backends import BACKEND_ORDER, EmulationBackend, create_backend
from app.i18n import I18n
from app.resign import resign_with_new_uid
from app.storage import AppConfig, load_config, save_config

TABS = ["local", "fav", "settings"]


class AppState:
    def __init__(self, root: Path, amiibo_dir_override: Path | None = None) -> None:
        self.root = root
        self.config_path = root / "data" / "config.json"
        self.db_path = root / "data" / "amiibo_db.json"

        self.cfg: AppConfig = load_config(self.config_path)
        self.i18n = I18n(self.cfg.lang)
        self.db = AmiiboDatabase(self.db_path)
        self.amiibo_dir = self._resolve_amiibo_dir(amiibo_dir_override)
        self.key_path = self._find_key_file()

        self.local_entries: list[AmiiboEntry] = []
        self.series_codes: list[str] = ["__all__"] + self.db.all_series_codes()
        self.series_idx: int = 0

        self.tab_idx: int = 0
        self.view: str = "list"  # list | detail | emulating | about
        self.cursor: int = 0
        self.scroll: int = 0
        self.cat_cursor: int = 0
        self.cat_scroll: int = 0
        self.selected_category: str | None = None
        self.settings_cursor: int = 0

        self.search_active: bool = False
        self.search_query: str = ""

        self.selected_entry: AmiiboEntry | None = None
        self.active_data: bytes = b""
        self.emulate_msg: str = ""
        self.emulate_uid: str = ""

        self.toast_msg: str = ""
        self.toast_until: float = 0.0
        self.should_quit: bool = False

        self.backend: EmulationBackend = create_backend(self.cfg.backend)
        self.rescan(silent=True)

    def _resolve_amiibo_dir(self, override: Path | None) -> Path:
        if override is not None and override.exists():
            return override
        if self.cfg.amiibo_dir:
            p = Path(self.cfg.amiibo_dir)
            if p.exists():
                return p
        local_default = self.root / "amiibo"
        if local_default.exists() and any(local_default.rglob("*.bin")):
            return local_default
        if local_default.exists() and any(local_default.rglob("*.nfc")):
            return local_default
        home = Path.home()
        for candidate in (
            home / "Desktop" / "amibo" / "AmiiboDB数据",
            home / "Desktop" / "amibo",
            home / "Desktop" / "amiibo",
        ):
            if candidate.exists():
                return candidate
        local_default.mkdir(parents=True, exist_ok=True)
        return local_default

    def _find_key_file(self) -> Path | None:
        for p in (
            self.amiibo_dir / "key_retail.bin",
            self.amiibo_dir / "Amiibo Bin" / "!Essential Files" / "key_retail.bin",
            self.root / "amiibo" / "key_retail.bin",
            self.root / "data" / "key_retail.bin",
        ):
            if p.exists():
                return p
        return None

    @property
    def current_tab(self) -> str:
        return TABS[self.tab_idx]

    @property
    def current_series(self) -> str:
        return self.series_codes[self.series_idx]

    def show_toast(self, msg: str, duration: float = 2.0) -> None:
        self.toast_msg = msg
        self.toast_until = time.monotonic() + duration

    def active_toast(self) -> str:
        if self.toast_msg and time.monotonic() < self.toast_until:
            return self.toast_msg
        return ""

    def rescan(self, silent: bool = False) -> None:
        self.local_entries = scan_local_amiibos(self.amiibo_dir, self.db, fmt=self.cfg.format_filter)
        self.key_path = self._find_key_file()
        self.cursor = 0
        self.scroll = 0
        if not silent:
            self.show_toast(self.i18n.t("msg_rescan_ok", n=len(self.local_entries)))

    def cycle_format(self) -> None:
        order = ["bin", "nfc", "all"]
        try:
            idx = order.index(self.cfg.format_filter)
        except ValueError:
            idx = 0
        self.cfg.format_filter = order[(idx + 1) % len(order)]
        self.save()
        self.rescan(silent=False)

    def _base_entries_for_tab(self) -> list[AmiiboEntry]:
        tab = self.current_tab
        if tab == "local":
            return self.local_entries
        if tab == "fav":
            return [e for e in self.local_entries if self.cfg.is_favorite(e.key)]
        return []

    def category_list(self) -> list[tuple[str, int]]:
        """Return [(series_code, count), ...] sorted by count descending."""
        base = self._base_entries_for_tab()
        counts: dict[str, int] = {}
        for e in base:
            sc = e.series_code.lower()
            counts[sc] = counts.get(sc, 0) + 1
        return sorted(counts.items(), key=lambda kv: (-kv[1], self.db.series_name(kv[0], "en").lower()))

    @property
    def showing_categories(self) -> bool:
        return (
            self.current_tab == "local"
            and self.selected_category is None
            and not self.search_active
            and not self.search_query
        )

    def filtered_entries(self) -> list[AmiiboEntry]:
        base = self._base_entries_for_tab()
        if not base:
            return []

        q = self.search_query.strip().lower()
        if q:
            return [
                e for e in base
                if q in e.name_en.lower()
                or q in e.name_zh.lower()
                or q in e.amiibo_id.lower()
                or q in e.game_series.lower()
                or q in self.db.series_name(e.series_code, "zh").lower()
                or q in self.db.series_name(e.series_code, "en").lower()
            ]

        if self.selected_category is not None:
            sc = self.selected_category.lower()
            return [e for e in base if e.series_code.lower() == sc]

        return base

    def _clamp_cat_cursor(self, total: int, visible_rows: int = 5) -> None:
        if total <= 0:
            self.cat_cursor = 0
            self.cat_scroll = 0
            return
        self.cat_cursor = max(0, min(self.cat_cursor, total - 1))
        if self.cat_cursor < self.cat_scroll:
            self.cat_scroll = self.cat_cursor
        elif self.cat_cursor >= self.cat_scroll + visible_rows:
            self.cat_scroll = self.cat_cursor - visible_rows + 1

    def _clamp_cursor(self, total: int, visible_rows: int = 5) -> None:
        if total <= 0:
            self.cursor = 0
            self.scroll = 0
            return
        self.cursor = max(0, min(self.cursor, total - 1))
        if self.cursor < self.scroll:
            self.scroll = self.cursor
        elif self.cursor >= self.scroll + visible_rows:
            self.scroll = self.cursor - visible_rows + 1

    def save(self) -> None:
        self.cfg.lang = self.i18n.lang
        save_config(self.config_path, self.cfg)

    def toggle_lang(self) -> None:
        self.i18n.toggle()
        self.save()
        self.show_toast(self.i18n.t("msg_lang_switched"))

    def cycle_backend(self) -> None:
        if self.backend.active:
            self.backend.stop()
        try:
            idx = BACKEND_ORDER.index(self.cfg.backend)
        except ValueError:
            idx = 0
        self.cfg.backend = BACKEND_ORDER[(idx + 1) % len(BACKEND_ORDER)]
        self.backend = create_backend(self.cfg.backend)
        self.save()

    def start_emulation(self, entry: AmiiboEntry) -> None:
        if not entry.is_local:
            self.show_toast(self.i18n.t("msg_no_dump"), duration=2.5)
            return
        data = entry.raw_bytes
        uid = entry.short_uid
        if self.cfg.auto_rotate_uid:
            data, uid_hex, _ = resign_with_new_uid(data, self.key_path)
            uid = ":".join(uid_hex[i:i + 2] for i in range(0, len(uid_hex), 2)).upper()
        ok, msg = self.backend.start(entry, data, self.key_path)
        self.selected_entry = entry
        self.active_data = data
        self.emulate_uid = uid
        self.emulate_msg = msg
        if ok:
            self.cfg.push_recent(entry.key)
            self.save()
            self.view = "emulating"
        else:
            self.show_toast(f"{self.i18n.t('status_error')}: {msg}", duration=3.0)

    def rotate_active_uid(self) -> None:
        if not self.selected_entry or not self.active_data:
            return
        new_data, uid_hex, resigned = resign_with_new_uid(self.active_data, self.key_path)
        self.active_data = new_data
        self.emulate_uid = ":".join(uid_hex[i:i + 2] for i in range(0, len(uid_hex), 2)).upper()
        if self.backend.active:
            self.backend.start(self.selected_entry, new_data, self.key_path)
        self.show_toast(self.i18n.t("msg_uid_resigned" if resigned else "msg_uid_unsigned"))

    def switch_emulating_card(self, delta: int) -> None:
        entries = self.filtered_entries()
        if not entries:
            return
        self.cursor = (self.cursor + delta) % len(entries)
        self._clamp_cursor(len(entries))
        self.start_emulation(entries[self.cursor])

    def stop_emulation(self) -> None:
        self.backend.stop()
        self.view = "detail" if self.selected_entry else "list"

    def handle_key(self, key: str, char: str = "") -> None:
        """Process a normalized key event."""
        k = key.lower()

        # Search input mode
        if self.search_active:
            if k in ("escape", "esc"):
                self.search_active = False
            elif k in ("enter", "return"):
                self.search_active = False
                self.cursor = 0
                self.scroll = 0
            elif k == "backspace":
                self.search_query = self.search_query[:-1]
                self.cursor = 0
                self.scroll = 0
            elif char and len(char) == 1 and char.isprintable():
                self.search_query += char
                self.cursor = 0
                self.scroll = 0
            return

        # Global language switch shortcut
        if k == "l" and self.view != "emulating":
            self.toggle_lang()
            return

        if k == "q" and self.view == "list":
            self.backend.stop()
            self.should_quit = True
            return

        if self.view == "emulating":
            if k in ("escape", "esc", "backspace", "z"):
                self.stop_emulation()
            elif k == "r":
                self.rotate_active_uid()
            elif k in ("up", "f"):
                self.switch_emulating_card(-1)
            elif k in ("down", "x"):
                self.switch_emulating_card(1)
            return

        if self.view == "about":
            if k in ("escape", "esc", "backspace", "enter", "return"):
                self.view = "list"
            return

        if self.view == "detail":
            if k in ("escape", "esc", "backspace"):
                self.view = "list"
            elif k in ("enter", "return") and self.selected_entry:
                self.start_emulation(self.selected_entry)
            elif k == "s" and self.selected_entry:
                added = self.cfg.toggle_favorite(self.selected_entry.key)
                self.save()
                self.show_toast(self.i18n.t("msg_fav_added" if added else "msg_fav_removed"))
            return

        # List / Settings view
        if k == "tab":
            self.tab_idx = (self.tab_idx + 1) % len(TABS)
            self.cursor = 0
            self.scroll = 0
            self.cat_cursor = 0
            self.cat_scroll = 0
            self.selected_category = None
            return

        # Normalize CardputerZero physical 46-key directional cluster (NO Fn needed!)
        # F = Up, X = Down, Z = Left, C = Right
        if k == "f":
            k = "up"
        elif k == "x":
            k = "down"
        elif k == "z":
            k = "left"
        elif k == "c":
            k = "right"

        if self.current_tab == "settings":
            settings_count = 6
            if k == "up":
                self.settings_cursor = (self.settings_cursor - 1) % settings_count
            elif k == "down":
                self.settings_cursor = (self.settings_cursor + 1) % settings_count
            elif k in ("enter", "return", "right", "left"):
                if self.settings_cursor == 0:
                    self.toggle_lang()
                elif self.settings_cursor == 1:
                    self.cycle_backend()
                elif self.settings_cursor == 2:
                    self.cfg.auto_rotate_uid = not self.cfg.auto_rotate_uid
                    self.save()
                elif self.settings_cursor == 3:
                    self.cycle_format()
                elif self.settings_cursor == 4 and k in ("enter", "return"):
                    self.rescan()
                elif self.settings_cursor == 5 and k in ("enter", "return"):
                    self.view = "about"
            return

        # Search trigger (Space)
        if k in ("space", " "):
            self.search_active = True
            return

        # Category browser mode (Level 1)
        if self.showing_categories:
            cats = self.category_list()
            if k == "up":
                self.cat_cursor -= 1
                self._clamp_cat_cursor(len(cats))
            elif k == "down":
                self.cat_cursor += 1
                self._clamp_cat_cursor(len(cats))
            elif k in ("enter", "return", "right") and cats:
                self._clamp_cat_cursor(len(cats))
                self.selected_category = cats[self.cat_cursor][0]
                self.cursor = 0
                self.scroll = 0
            return

        # Item list mode (Level 2 inside category, or Search results, or Favs)
        entries = self.filtered_entries()
        if k == "up":
            self.cursor -= 1
            self._clamp_cursor(len(entries))
        elif k == "down":
            self.cursor += 1
            self._clamp_cursor(len(entries))
        elif k in ("escape", "esc", "backspace"):
            if self.search_query:
                self.search_query = ""
                self.cursor = 0
                self.scroll = 0
            elif self.selected_category is not None:
                self.selected_category = None
                self.cursor = 0
                self.scroll = 0
        elif k == "left":
            if self.selected_category is not None and not self.search_query:
                self.selected_category = None
                self.cursor = 0
                self.scroll = 0
        elif k == "s" and entries:
            self._clamp_cursor(len(entries))
            entry = entries[self.cursor]
            added = self.cfg.toggle_favorite(entry.key)
            self.save()
            self.show_toast(self.i18n.t("msg_fav_added" if added else "msg_fav_removed"))
        elif k in ("enter", "return") and entries:
            self._clamp_cursor(len(entries))
            self.selected_entry = entries[self.cursor]
            self.view = "detail"
