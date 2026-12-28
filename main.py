#!/usr/bin/env python3
"""Entry point for CardputerZero Amiibo Emulator & Library Manager.

Supports:
  --driver tk     Desktop preview window (default on Windows/macOS)
  --driver fb0    Direct Linux framebuffer /dev/fb0 (for CardputerZero ST7789v3)
                  Uses evdev (tca8418c built-in keyboard) when available.
  --dump-png PATH Render a single 320x170 frame to PNG and exit
  --lang zh|en    Override startup language
  --amiibo-dir P  Override local Amiibo folder path
"""
from __future__ import annotations

import argparse
import mmap
import os
import sys
import time
from pathlib import Path

from app.state import AppState
from app.ui_render import HEIGHT, WIDTH, render_frame

ROOT = Path(__file__).resolve().parent


def _rgb888_to_rgb565_bytes(img) -> bytes:
    """Fast RGB888 -> little-endian RGB565 conversion for ST7789 /dev/fb0."""
    try:
        import numpy as np

        arr = np.asarray(img.convert("RGB"), dtype=np.uint16)
        val = ((arr[:, :, 0] & 0xF8) << 8) | ((arr[:, :, 1] & 0xFC) << 3) | (arr[:, :, 2] >> 3)
        return val.astype("<u2").tobytes()
    except ImportError:
        raw = img.convert("RGB").tobytes()
        out = bytearray((len(raw) // 3) * 2)
        j = 0
        for i in range(0, len(raw), 3):
            r = raw[i]
            g = raw[i + 1]
            b = raw[i + 2]
            val = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
            out[j] = val & 0xFF
            out[j + 1] = (val >> 8) & 0xFF
            j += 2
        return bytes(out)


def _find_evdev_keyboard():
    """Find CardputerZero's built-in tca8418c matrix keyboard (or any keyboard)."""
    try:
        import evdev
    except ImportError:
        return None
    fallback = None
    for path in evdev.list_devices():
        try:
            dev = evdev.InputDevice(path)
        except OSError:
            continue
        name = (dev.name or "").lower()
        if "tca8418" in name:
            return dev
        caps = dev.capabilities()
        if evdev.ecodes.EV_KEY in caps:
            keys = caps[evdev.ecodes.EV_KEY]
            if evdev.ecodes.KEY_A in keys and evdev.ecodes.KEY_ENTER in keys:
                fallback = dev
    return fallback


def _evdev_code_to_key(code: int, shift: bool = False) -> tuple[str, str]:
    import evdev.ecodes as ec

    special = {
        ec.KEY_UP: "up",
        ec.KEY_DOWN: "down",
        ec.KEY_LEFT: "left",
        ec.KEY_RIGHT: "right",
        ec.KEY_ENTER: "enter",
        ec.KEY_KPENTER: "enter",
        ec.KEY_ESC: "escape",
        ec.KEY_TAB: "tab",
        ec.KEY_BACKSPACE: "backspace",
        ec.KEY_SPACE: "space",
        ec.KEY_MINUS: "_" if shift else "-",
        ec.KEY_SLASH: "/",
        ec.KEY_DOT: ".",
        ec.KEY_COMMA: ",",
        ec.KEY_SEMICOLON: ";",
    }
    if code in special:
        val = special[code]
        return val, (" " if code == ec.KEY_SPACE else (val if len(val) == 1 else ""))

    name = ec.KEY.get(code, "")
    if isinstance(name, list):
        name = name[0]
    if name.startswith("KEY_") and len(name) == 5:
        ch = name[4]
        ch = ch.upper() if shift else ch.lower()
        return ch.lower(), ch
    return "", ""


def _write_frame_to_fb(fb_map: mmap.mmap, frame, bpp: int, fb_size: int) -> None:
    if bpp == 16:
        buf = _rgb888_to_rgb565_bytes(frame)
    else:
        buf = frame.convert("RGBA").tobytes("raw", "BGRA")
    fb_map.seek(0)
    fb_map.write(buf[:fb_size])


def _run_fb0(state: AppState, fb_dev: str = "/dev/fb0") -> None:
    """Direct Linux framebuffer renderer using evdev (tca8418c) with stdin fallback."""
    import select

    bpp_path = Path("/sys/class/graphics") / Path(fb_dev).name / "bits_per_pixel"
    bpp = 16
    if bpp_path.exists():
        try:
            bpp = int(bpp_path.read_text().strip())
        except ValueError:
            bpp = 16

    fb_size = WIDTH * HEIGHT * (bpp // 8)
    kbd = _find_evdev_keyboard()
    use_evdev = kbd is not None

    old_settings = None
    fd_in = None
    if not use_evdev and sys.stdin.isatty():
        import termios
        import tty

        fd_in = sys.stdin.fileno()
        old_settings = termios.tcgetattr(fd_in)
        tty.setcbreak(fd_in)

    grabbed = False
    if use_evdev and kbd is not None:
        try:
            kbd.grab()
            grabbed = True
        except OSError:
            grabbed = False

    shift_held = False
    exit_hold_start: float | None = None
    exit_hold_secs = 2.0
    dirty = True
    last_toast_active = False
    last_emu_status = None

    try:
        with open(fb_dev, "r+b") as fb:
            fb_map = mmap.mmap(fb.fileno(), fb_size, mmap.MAP_SHARED, mmap.PROT_WRITE)
            try:
                while not state.should_quit:
                    # Check 2-second hold-to-exit timer (Esc or Backspace)
                    if exit_hold_start is not None:
                        elapsed = time.monotonic() - exit_hold_start
                        if elapsed >= exit_hold_secs:
                            state.backend.stop()
                            state.should_quit = True
                            break
                        if elapsed >= 0.4:
                            rem = max(0.0, exit_hold_secs - elapsed)
                            state.show_toast(state.i18n.t("msg_hold_exit", s=rem), duration=0.4)
                            dirty = True

                    # Live refresh emulation status pill (EFD / ACTIVATED / READ_COUNT)
                    if state.view == "emulating":
                        cur_status = state.backend.get_status()
                        if cur_status != last_emu_status:
                            last_emu_status = cur_status
                            dirty = True
                    else:
                        last_emu_status = None

                    toast_now = bool(state.active_toast())
                    if dirty or (toast_now != last_toast_active):
                        frame = render_frame(state)
                        _write_frame_to_fb(fb_map, frame, bpp, fb_size)
                        dirty = False
                        last_toast_active = toast_now

                    wait_fds = []
                    if use_evdev and kbd is not None:
                        wait_fds.append(kbd.fd)
                    elif fd_in is not None:
                        wait_fds.append(fd_in)

                    if not wait_fds:
                        time.sleep(0.1)
                        continue

                    rlist, _, _ = select.select(wait_fds, [], [], 0.1)
                    if not rlist:
                        continue

                    if use_evdev and kbd is not None and kbd.fd in rlist:
                        import evdev.ecodes as ec

                        for event in kbd.read():
                            if event.type != ec.EV_KEY:
                                continue
                            if event.code in (ec.KEY_LEFTSHIFT, ec.KEY_RIGHTSHIFT):
                                shift_held = event.value != 0
                                continue
                            # Long-press Esc or Backspace for 2s to exit cleanly
                            if event.code in (ec.KEY_ESC, ec.KEY_BACKSPACE):
                                if event.value == 1:  # press
                                    exit_hold_start = time.monotonic()
                                    key, char = _evdev_code_to_key(event.code, shift_held)
                                    if key:
                                        state.handle_key(key, char)
                                        dirty = True
                                elif event.value == 0:  # release
                                    exit_hold_start = None
                                continue
                            # Handle press (1) and auto-repeat (2)
                            if event.value in (1, 2):
                                key, char = _evdev_code_to_key(event.code, shift_held)
                                if key:
                                    state.handle_key(key, char)
                                    dirty = True
                    elif fd_in is not None and fd_in in rlist:
                        ch = os.read(fd_in, 8)
                        key, char = _decode_ansi_key(ch)
                        if key:
                            state.handle_key(key, char)
                            dirty = True
            finally:
                fb_map.close()
    finally:
        if use_evdev and kbd is not None:
            if grabbed:
                try:
                    kbd.ungrab()
                except OSError:
                    pass
            try:
                kbd.close()
            except OSError:
                pass
        if old_settings is not None and fd_in is not None:
            import termios

            termios.tcsetattr(fd_in, termios.TCSADRAIN, old_settings)
        state.backend.stop()


def _decode_ansi_key(raw: bytes) -> tuple[str, str]:
    mapping = {
        b"\x1b[A": "up",
        b"\x1b[B": "down",
        b"\x1b[C": "right",
        b"\x1b[D": "left",
        b"\x1b": "escape",
        b"\r": "enter",
        b"\n": "enter",
        b"\t": "tab",
        b"\x7f": "backspace",
        b"\x08": "backspace",
    }
    if raw in mapping:
        return mapping[raw], ""
    try:
        s = raw.decode("utf-8", errors="ignore")
        if s:
            return s[0], s[0]
    except Exception:
        pass
    return "", ""


def _run_tk(state: AppState, scale: int = 3) -> None:
    import tkinter as tk
    from PIL import ImageTk

    root = tk.Tk()
    root.title("CardputerZero Amiibo Emulator (320×170)")
    root.configure(bg="#0a0c10")
    root.resizable(False, False)

    canvas = tk.Label(root, bg="#0a0c10", bd=0)
    canvas.pack(padx=12, pady=12)

    tk_img_ref = {"img": None}

    def refresh() -> None:
        if state.should_quit:
            root.destroy()
            return
        frame = render_frame(state)
        if scale > 1:
            frame = frame.resize((WIDTH * scale, HEIGHT * scale), resample=0)
        photo = ImageTk.PhotoImage(frame)
        tk_img_ref["img"] = photo
        canvas.configure(image=photo)
        root.after(100, refresh)

    def on_key(event: tk.Event) -> None:
        keysym = event.keysym.lower()
        char = event.char or ""
        if keysym in ("up", "down", "left", "right", "return", "escape", "tab", "backspace"):
            state.handle_key(keysym, "")
        elif keysym == "slash":
            state.handle_key("/", "/")
        elif char and char.isprintable():
            state.handle_key(char, char)

    root.bind("<Key>", on_key)
    root.protocol("WM_DELETE_WINDOW", lambda: (state.backend.stop(), root.destroy()))
    refresh()
    root.mainloop()


def main() -> None:
    parser = argparse.ArgumentParser(description="CardputerZero Amiibo Emulator")
    parser.add_argument("--driver", choices=["auto", "tk", "fb0"], default="auto")
    parser.add_argument("--fb", default="/dev/fb0", help="Linux framebuffer device path")
    parser.add_argument("--scale", type=int, default=3, help="Scale factor for tk preview window")
    parser.add_argument("--lang", choices=["zh", "en"], default=None, help="Override UI language")
    parser.add_argument("--amiibo-dir", type=str, default=None, help="Path to local Amiibo .bin/.nfc folder")
    parser.add_argument("--dump-png", type=str, default=None, help="Render one frame to PNG and exit")
    args = parser.parse_args()

    amiibo_override = Path(args.amiibo_dir) if args.amiibo_dir else None
    state = AppState(ROOT, amiibo_dir_override=amiibo_override)
    if args.lang:
        state.i18n.lang = args.lang

    if args.dump_png:
        out = Path(args.dump_png)
        out.parent.mkdir(parents=True, exist_ok=True)
        render_frame(state).save(out)
        print(f"Saved preview frame to {out}")
        return

    driver = args.driver
    if driver == "auto":
        driver = "fb0" if (sys.platform == "linux" and Path(args.fb).exists()) else "tk"

    if driver == "fb0":
        _run_fb0(state, args.fb)
    else:
        _run_tk(state, scale=max(1, args.scale))


if __name__ == "__main__":
    main()
