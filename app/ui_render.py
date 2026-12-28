"""Pillow 320x170 pixel-crisp UI renderer for M5Stack CardputerZero (ST7789v3)."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont

from app.state import TABS, AppState

WIDTH = 320
HEIGHT = 170

# Palette (Nintendo-inspired dark handheld theme)
BG = (14, 17, 23)
PANEL = (24, 29, 39)
PANEL_ALT = (30, 36, 48)
BORDER = (52, 60, 78)
RED = (230, 0, 18)
CYAN = (0, 200, 255)
GREEN = (46, 213, 115)
AMBER = (255, 184, 0)
TEXT = (242, 245, 250)
MUTED = (148, 160, 184)
DIM = (92, 102, 122)

_FONT_CACHE: dict[int, ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}

FONT_CANDIDATES: list[str] = [
    # Linux / CardputerZero (Debian / Raspberry Pi OS)
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    # Windows
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    # macOS
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
]


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                f = ImageFont.truetype(path, size=size)
                _FONT_CACHE[size] = f
                return f
            except OSError:
                continue
    f = ImageFont.load_default()
    _FONT_CACHE[size] = f
    return f


def _trunc(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_w: int) -> str:
    if draw.textlength(text, font=font) <= max_w:
        return text
    ell = "…"
    lo, hi = 0, len(text)
    best = ell
    while lo <= hi:
        mid = (lo + hi) // 2
        cand = text[:mid] + ell
        if draw.textlength(cand, font=font) <= max_w:
            best = cand
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def render_frame(state: AppState) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)

    f_xs = _load_font(10)
    f_sm = _load_font(11)
    f_md = _load_font(13)
    f_lg = _load_font(15)

    # 1. Top tab bar (0..22)
    draw.rectangle((0, 0, WIDTH, 22), fill=PANEL)
    draw.line((0, 22, WIDTH, 22), fill=BORDER, width=1)

    tab_keys = {
        "local": "tab_local",
        "catalog": "tab_catalog",
        "fav": "tab_fav",
        "settings": "tab_settings",
    }
    tx = 6
    for i, tab in enumerate(TABS):
        label = state.i18n.t(tab_keys[tab])
        tw = int(draw.textlength(label, font=f_sm)) + 10
        if i == state.tab_idx:
            draw.rounded_rectangle((tx, 3, tx + tw, 20), radius=3, fill=RED)
            draw.text((tx + 5, 4), label, font=f_sm, fill=TEXT)
        else:
            draw.text((tx + 5, 4), label, font=f_sm, fill=MUTED)
        tx += tw + 3

    # Language badge on top-right
    lang_badge = "中" if state.i18n.lang == "zh" else "EN"
    lb_w = int(draw.textlength(lang_badge, font=f_xs)) + 10
    draw.rounded_rectangle((WIDTH - lb_w - 5, 4, WIDTH - 5, 19), radius=3, outline=CYAN, width=1)
    draw.text((WIDTH - lb_w, 5), lang_badge, font=f_xs, fill=CYAN)

    # 2. Body dispatch
    if state.view == "emulating":
        _draw_emulating(draw, state, f_xs, f_sm, f_md, f_lg)
    elif state.view == "detail":
        _draw_detail(draw, state, f_xs, f_sm, f_md)
    elif state.view == "about":
        _draw_about(draw, state, f_sm, f_md)
    elif state.current_tab == "settings":
        _draw_settings(draw, state, f_sm, f_md)
    else:
        _draw_list(draw, state, f_xs, f_sm, f_md)

    # 3. Bottom hint / toast bar (151..170)
    draw.rectangle((0, 151, WIDTH, HEIGHT), fill=PANEL)
    draw.line((0, 151, WIDTH, 151), fill=BORDER, width=1)

    toast = state.active_toast()
    if toast:
        draw.text((6, 154), _trunc(draw, toast, f_xs, WIDTH - 12), font=f_xs, fill=AMBER)
    else:
        if state.view == "emulating":
            hint = state.i18n.t("emulate_stop")
        elif state.view == "detail":
            hint = state.i18n.t("hint_detail")
        elif state.current_tab == "settings":
            hint = state.i18n.t("hint_settings")
        elif state.showing_categories:
            hint = state.i18n.t("hint_cats")
        else:
            hint = state.i18n.t("hint_items")
        draw.text((6, 154), _trunc(draw, hint, f_xs, WIDTH - 12), font=f_xs, fill=MUTED)

    return img


def _draw_list(draw: ImageDraw.ImageDraw, state: AppState, f_xs, f_sm, f_md) -> None:
    # Sub-bar (23..41): category summary, active category breadcrumb, or search bar
    draw.rectangle((0, 23, WIDTH, 41), fill=PANEL_ALT)

    if state.showing_categories:
        cats = state.category_list()
        total_tags = sum(cnt for _, cnt in cats)
        summary = state.i18n.t("cat_summary", cats=len(cats), total=total_tags)
        draw.text((6, 25), _trunc(draw, summary, f_sm, WIDTH - 66), font=f_sm, fill=CYAN)
        cnt_txt = state.i18n.t("count_fmt", cur=(state.cat_cursor + 1 if cats else 0), total=len(cats))
        cw = draw.textlength(cnt_txt, font=f_xs)
        draw.text((WIDTH - cw - 6, 26), cnt_txt, font=f_xs, fill=MUTED)

        if not cats:
            if state.current_tab == "local":
                draw.text((16, 62), state.i18n.t("no_local_title"), font=f_md, fill=AMBER)
                draw.text((16, 84), state.i18n.t("no_local_hint"), font=f_sm, fill=MUTED)
            else:
                draw.text((16, 78), state.i18n.t("no_match"), font=f_md, fill=MUTED)
            return

        visible_rows = 5
        row_h = 21
        y0 = 44
        state._clamp_cat_cursor(len(cats), visible_rows)
        window = cats[state.cat_scroll: state.cat_scroll + visible_rows]
        for i, (sc, cnt) in enumerate(window):
            idx = state.cat_scroll + i
            y = y0 + i * row_h
            selected = idx == state.cat_cursor
            if selected:
                draw.rounded_rectangle((4, y, WIDTH - 4, y + row_h - 2), radius=3, fill=(44, 54, 74))
                draw.rectangle((4, y + 2, 7, y + row_h - 4), fill=RED)
            badge = f"{cnt}"
            bw = max(24, int(draw.textlength(badge, font=f_xs)) + 10)
            bx = WIDTH - bw - 8
            draw.rounded_rectangle((bx, y + 3, bx + bw, y + 16), radius=3, outline=CYAN if selected else BORDER, width=1)
            btw = draw.textlength(badge, font=f_xs)
            draw.text((bx + (bw - btw) / 2, y + 3), badge, font=f_xs, fill=CYAN if selected else MUTED)
            sname = state.db.series_name(sc, state.i18n.lang)
            draw.text((14, y + 2), _trunc(draw, sname, f_sm, bx - 20), font=f_sm, fill=TEXT if selected else (210, 218, 232))
        return

    entries = state.filtered_entries()
    if state.search_active or state.search_query:
        prefix = state.i18n.t("search_prefix")
        cursor_ch = "_" if state.search_active else ""
        stext = f"{prefix}{state.search_query}{cursor_ch}"
        draw.text((6, 25), _trunc(draw, stext, f_sm, WIDTH - 64), font=f_sm, fill=CYAN)
    elif state.selected_category is not None:
        sname = state.db.series_name(state.selected_category, state.i18n.lang)
        draw.text((6, 25), _trunc(draw, f"‹ {sname}", f_sm, WIDTH - 66), font=f_sm, fill=TEXT)
    else:
        tab_label = state.i18n.t("tab_fav") if state.current_tab == "fav" else state.i18n.t("all_series")
        draw.text((6, 25), _trunc(draw, tab_label, f_sm, WIDTH - 66), font=f_sm, fill=TEXT)

    total = len(entries)
    cnt_txt = state.i18n.t("count_fmt", cur=(state.cursor + 1 if total else 0), total=total)
    cw = draw.textlength(cnt_txt, font=f_xs)
    draw.text((WIDTH - cw - 6, 26), cnt_txt, font=f_xs, fill=MUTED)

    if not entries:
        if state.current_tab == "local" and not state.search_query:
            draw.text((16, 62), state.i18n.t("no_local_title"), font=f_md, fill=AMBER)
            draw.text((16, 84), state.i18n.t("no_local_hint"), font=f_sm, fill=MUTED)
            draw.text((16, 102), state.i18n.t("no_local_hint2"), font=f_sm, fill=CYAN)
        elif state.current_tab == "fav" and not state.search_query:
            draw.text((16, 78), state.i18n.t("no_fav"), font=f_md, fill=MUTED)
        else:
            draw.text((16, 78), state.i18n.t("no_match"), font=f_md, fill=MUTED)
        return

    visible_rows = 5
    row_h = 21
    y0 = 44
    state._clamp_cursor(total, visible_rows)
    window = entries[state.scroll: state.scroll + visible_rows]

    for i, entry in enumerate(window):
        idx = state.scroll + i
        y = y0 + i * row_h
        selected = idx == state.cursor
        if selected:
            draw.rounded_rectangle((4, y, WIDTH - 4, y + row_h - 2), radius=3, fill=(44, 54, 74))
            draw.rectangle((4, y + 2, 7, y + row_h - 4), fill=RED)

        star = "★" if state.cfg.is_favorite(entry.key) else " "
        star_color = AMBER if star == "★" else DIM
        draw.text((10, y + 2), star, font=f_sm, fill=star_color)

        badge = "BIN" if entry.is_local else "META"
        badge_color = GREEN if entry.is_local else DIM
        bw = int(draw.textlength(badge, font=f_xs)) + 6
        bx = WIDTH - bw - 8
        draw.rounded_rectangle((bx, y + 3, bx + bw, y + 16), radius=2, outline=badge_color, width=1)
        draw.text((bx + 3, y + 3), badge, font=f_xs, fill=badge_color)

        name = entry.display_name(state.i18n.lang)
        name_color = TEXT if selected else (210, 218, 232)
        draw.text((24, y + 2), _trunc(draw, name, f_sm, bx - 30), font=f_sm, fill=name_color)


def _draw_detail(draw: ImageDraw.ImageDraw, state: AppState, f_xs, f_sm, f_md) -> None:
    entry = state.selected_entry
    if not entry:
        return
    draw.rounded_rectangle((6, 28, WIDTH - 6, 145), radius=5, fill=PANEL, outline=BORDER, width=1)

    star = "★ " if state.cfg.is_favorite(entry.key) else ""
    title = f"{star}{entry.display_name(state.i18n.lang)}"
    draw.text((14, 34), _trunc(draw, title, f_md, WIDTH - 28), font=f_md, fill=TEXT)

    # Secondary name when ZH is active and differs from EN
    y = 53
    if state.i18n.lang == "zh" and entry.name_zh != entry.name_en:
        draw.text((14, y), _trunc(draw, entry.name_en, f_xs, WIDTH - 28), font=f_xs, fill=MUTED)
        y += 14

    series_str = f"{state.i18n.t('series_label')}: {state.db.series_name(entry.series_code, state.i18n.lang)}"
    type_str = f"{state.i18n.t('type_label')}: {state.db.type_name(entry.type_code, state.i18n.lang)}"
    draw.text((14, y), _trunc(draw, series_str, f_sm, WIDTH - 28), font=f_sm, fill=CYAN)
    y += 16
    draw.text((14, y), f"{type_str}   {state.i18n.t('release_label')}: {entry.release or '--'}", font=f_xs, fill=MUTED)
    y += 15
    draw.text((14, y), f"{state.i18n.t('id_label')}: {entry.amiibo_id or '--'}", font=f_xs, fill=MUTED)
    y += 15

    if entry.is_local:
        status_txt = state.i18n.t("valid_ntag") if entry.valid_ntag else state.i18n.t("invalid_ntag")
        st_color = GREEN if entry.valid_ntag else AMBER
        draw.text((14, y), f"{state.i18n.t('uid_label')}: {entry.short_uid}", font=f_xs, fill=TEXT)
        y += 14
        draw.text((14, y), f"{entry.file_size}B  •  {status_txt}", font=f_xs, fill=st_color)
    else:
        draw.rounded_rectangle((14, 118, WIDTH - 14, 138), radius=3, outline=AMBER, width=1)
        draw.text((20, 121), _trunc(draw, state.i18n.t("catalog_only"), f_xs, WIDTH - 40), font=f_xs, fill=AMBER)


def _draw_emulating(draw: ImageDraw.ImageDraw, state: AppState, f_xs, f_sm, f_md, f_lg) -> None:
    entry = state.selected_entry
    status = state.backend.get_status()
    efd = bool(status.get("efd", False))
    activated = bool(status.get("activated", False))
    read_count = int(status.get("read_count", 0))

    border_col = GREEN if (read_count > 0 or activated) else (CYAN if efd else GREEN)
    draw.rounded_rectangle((8, 28, WIDTH - 8, 145), radius=6, fill=(20, 34, 42), outline=border_col, width=2)

    # Pulsing dot + title + card position badge
    draw.ellipse((18, 40, 28, 50), fill=border_col)
    draw.text((34, 36), state.i18n.t("emulate_title"), font=f_md, fill=border_col)
    entries = state.filtered_entries()
    if entries:
        pos_txt = f"{state.cursor + 1}/{len(entries)}"
        pw = draw.textlength(pos_txt, font=f_xs)
        draw.text((WIDTH - pw - 18, 39), pos_txt, font=f_xs, fill=MUTED)

    name = entry.display_name(state.i18n.lang) if entry else "--"
    draw.text((18, 58), _trunc(draw, name, f_lg, WIDTH - 36), font=f_lg, fill=TEXT)

    draw.text((18, 82), f"{state.i18n.t('uid_label')}: {state.emulate_uid or '--'}", font=f_sm, fill=CYAN)

    # Live RF / Read Counter pill
    if read_count > 0:
        live_txt = state.i18n.t("emu_reads", n=read_count)
        live_col = GREEN
    elif activated:
        live_txt = state.i18n.t("emu_active")
        live_col = GREEN
    elif efd:
        live_txt = state.i18n.t("emu_field")
        live_col = CYAN
    else:
        live_txt = state.i18n.t("emu_wait")
        live_col = AMBER
    draw.rounded_rectangle((18, 102, WIDTH - 18, 122), radius=4, outline=live_col, width=1)
    draw.text((26, 105), _trunc(draw, live_txt, f_sm, WIDTH - 52), font=f_sm, fill=live_col)

    draw.text((18, 126), _trunc(draw, state.emulate_msg or state.i18n.t(state.backend.hint_key), f_xs, WIDTH - 36), font=f_xs, fill=MUTED)


def _draw_settings(draw: ImageDraw.ImageDraw, state: AppState, f_sm, f_md) -> None:
    fmt_key = f"fmt_{state.cfg.format_filter}"
    rows = [
        (state.i18n.t("setting_lang"), state.i18n.t("setting_lang_val")),
        (state.i18n.t("setting_backend"), state.i18n.t(state.backend.label_key)),
        (
            state.i18n.t("setting_auto_uid"),
            state.i18n.t("setting_on") if state.cfg.auto_rotate_uid else state.i18n.t("setting_off"),
        ),
        (state.i18n.t("setting_format"), state.i18n.t(fmt_key)),
        (state.i18n.t("setting_rescan"), f"({len(state.local_entries)})"),
        (state.i18n.t("setting_about"), "›"),
    ]
    y0 = 26
    row_h = 20
    for i, (label, val) in enumerate(rows):
        y = y0 + i * row_h
        selected = i == state.settings_cursor
        if selected:
            draw.rounded_rectangle((6, y, WIDTH - 6, y + row_h - 2), radius=3, fill=(44, 54, 74))
            draw.rectangle((6, y + 2, 9, y + row_h - 4), fill=RED)
        draw.text((16, y + 2), label, font=f_sm, fill=TEXT if selected else MUTED)
        vw = draw.textlength(val, font=f_sm)
        draw.text((WIDTH - vw - 14, y + 2), val, font=f_sm, fill=CYAN if selected else TEXT)


def _draw_about(draw: ImageDraw.ImageDraw, state: AppState, f_sm, f_md) -> None:
    draw.rounded_rectangle((8, 28, WIDTH - 8, 145), radius=5, fill=PANEL, outline=BORDER, width=1)
    draw.text((16, 36), state.i18n.t("app_title"), font=f_md, fill=RED)
    lines = [
        state.i18n.t("about_line1"),
        state.i18n.t("about_line2"),
        state.i18n.t("about_line3"),
        state.i18n.t("about_line4"),
    ]
    for i, ln in enumerate(lines):
        draw.text((16, 60 + i * 19), _trunc(draw, ln, f_sm, WIDTH - 32), font=f_sm, fill=TEXT if i < 2 else MUTED)
