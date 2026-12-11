"""Hub v3 Native Desktop Shell (pywebview + WebView2 + Resident Instant Wake).

Design for zero-latency folder-like opening:
- Loads pre-hydrated HTML directly from SQLite (<5 ms) so first paint is immediate.
- Closing the window (X) hides it to the Windows system tray instead of tearing
  down WebView2, keeping it resident in memory.
- Subsequent launches via HubLauncher.exe or `hub gui` hit POST /api/window/show
  and bring the already-painted window to the foreground in ~15-30 ms.
- Explicit Quit button (sidebar footer or tray menu) exits cleanly.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from hubcore import catalog, config, locks, server
from hubcore.adapters import refresh_all

WINDOW_TITLE = "Hub — Workstation Control Plane"
WINDOW_STATE_KEY = "v3_window_state"
DEFAULT_WIDTH = 1280
DEFAULT_HEIGHT = 820
MIN_WIDTH = 920
MIN_HEIGHT = 600
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19
SW_RESTORE = 9
SW_SHOW = 5


def _apply_win32_chrome(hwnd: int, dark: bool = True, icon_path: Path | None = None):
    if not hwnd:
        return
    try:
        val = ctypes.c_int(1 if dark else 0)
        dwm = ctypes.windll.dwmapi
        if dwm.DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(val), 4) != 0:
            dwm.DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, ctypes.byref(val), 4)
    except Exception:
        pass
    if icon_path and icon_path.exists():
        try:
            user32 = ctypes.windll.user32
            hicon_big = user32.LoadImageW(0, str(icon_path), 1, 32, 32, 0x00000010)
            hicon_small = user32.LoadImageW(0, str(icon_path), 1, 16, 16, 0x00000010)
            if hicon_big:
                user32.SendMessageW(hwnd, 0x0080, 1, hicon_big)
            if hicon_small:
                user32.SendMessageW(hwnd, 0x0080, 0, hicon_small)
        except Exception:
            pass


def _force_foreground(hwnd: int):
    if not hwnd:
        return
    try:
        user32 = ctypes.windll.user32
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        else:
            user32.ShowWindow(hwnd, SW_SHOW)
        # Brief topmost pulse reliably promotes window above File Explorer / terminals
        HWND_TOPMOST = -1
        HWND_NOTOPMOST = -2
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE)
        user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE)
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def _usable_geometry(saved: dict, screens: list) -> dict:
    w = int(saved.get("width") or DEFAULT_WIDTH)
    h = int(saved.get("height") or DEFAULT_HEIGHT)
    w = max(MIN_WIDTH, w)
    h = max(MIN_HEIGHT, h)
    x = saved.get("x")
    y = saved.get("y")
    if not screens:
        return {"width": w, "height": h, "x": None, "y": None, "maximized": bool(saved.get("maximized"))}
    s0 = screens[0]
    sw = int(getattr(s0, "width", 1920))
    sh = int(getattr(s0, "height", 1080))
    w = min(w, max(MIN_WIDTH, sw - 40))
    h = min(h, max(MIN_HEIGHT, sh - 60))
    if not isinstance(x, int) or not isinstance(y, int) or x < -50 or y < -20 or x > sw - 120 or y > sh - 80:
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2)
    return {"width": w, "height": h, "x": x, "y": y, "maximized": bool(saved.get("maximized"))}


def _attach_tray_icon(win, on_show, on_refresh, on_quit):
    """Best-effort native Windows system tray icon via WinForms (zero extra deps)."""
    try:
        native = getattr(win, "native", None)
        if native is None:
            return None
        from System import Action
        from System.Drawing import Icon as NetIcon
        from System.Windows.Forms import ContextMenuStrip, NotifyIcon, MouseButtons

        ico_path = config.HUB_ROOT / "assets" / "hub.ico"
        tray_holder = {}

        def _create():
            ni = NotifyIcon()
            ni.Text = "Hub — Control Plane (Click to open)"
            if ico_path.exists():
                ni.Icon = NetIcon(str(ico_path))
            menu = ContextMenuStrip()
            mi_open = menu.Items.Add("Open Hub")
            mi_open.Click += lambda _s, _e: threading.Thread(target=on_show, args=("",), daemon=True).start()
            mi_ref = menu.Items.Add("Refresh Catalog")
            mi_ref.Click += lambda _s, _e: threading.Thread(target=on_refresh, daemon=True).start()
            menu.Items.Add("-")
            mi_quit = menu.Items.Add("Quit Hub")
            mi_quit.Click += lambda _s, _e: threading.Thread(target=on_quit, daemon=True).start()
            ni.ContextMenuStrip = menu

            def _mouse_click(_s, e):
                if e.Button == MouseButtons.Left:
                    threading.Thread(target=on_show, args=("",), daemon=True).start()

            ni.MouseClick += _mouse_click
            ni.Visible = True
            tray_holder["ni"] = ni

        if hasattr(native, "Invoke") and native.InvokeRequired:
            native.Invoke(Action(_create))
        else:
            _create()
        return tray_holder
    except Exception:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Hub v3 Resident Desktop Shell")
    parser.add_argument("--minimized", action="store_true", help="Start hidden/warm in system tray")
    parser.add_argument("--view", default="", help="Initial view name")
    parser.add_argument("--port", type=int, default=None, help="Override daemon port")
    args = parser.parse_args(argv)

    # Single-instance fast wake: if Hub v3 is already resident, pop it open immediately!
    if server.wake_running_daemon(args.view):
        return 0

    try:
        lock_ctx = locks.resource_lock("hub-desktop-v3")
        lock_ctx.__enter__()
    except locks.ResourceBusy:
        server.wake_running_daemon(args.view)
        return 0

    # Ensure catalog has at least one snapshot on very first ever cold boot
    if not catalog.has_cached_data():
        refresh_all()

    state_ref = {"window": None, "quitting": False, "tray": None, "hwnd": 0}

    def _get_hwnd() -> int:
        win = state_ref["window"]
        if not win:
            return 0
        try:
            native = getattr(win, "native", None)
            if native is not None and hasattr(native, "Handle"):
                return int(native.Handle.ToInt64())
        except Exception:
            pass
        return state_ref["hwnd"]

    def on_show(view: str = ""):
        win = state_ref["window"]
        if not win:
            return
        try:
            win.show()
        except Exception:
            pass
        hwnd = _get_hwnd()
        _force_foreground(hwnd)
        if view:
            try:
                safe_v = json.dumps(view)
                win.evaluate_js(f"window.__hubSwitchView && window.__hubSwitchView({safe_v})")
            except Exception:
                pass
        else:
            try:
                win.evaluate_js("window.__hubSwitchView && window.__hubSwitchView('')")
            except Exception:
                pass

    def on_quit():
        state_ref["quitting"] = True
        tray = state_ref.get("tray")
        if tray and "ni" in tray:
            try:
                tray["ni"].Visible = False
                tray["ni"].Dispose()
            except Exception:
                pass
        win = state_ref["window"]
        if win:
            try:
                win.destroy()
            except Exception:
                pass

    httpd = server.create_server(args.port, on_show=on_show, on_quit=on_quit)
    actual_port = httpd.server_address[1]
    server.write_daemon_info(actual_port, httpd.api_token)
    httpd.start_background()
    srv_thread = threading.Thread(target=httpd.serve_forever, name="HubV3HttpServer", daemon=True)
    srv_thread.start()

    url = f"http://127.0.0.1:{actual_port}/" + (f"#view={args.view}" if args.view else "")

    try:
        import webview
    except Exception:
        # Edge --app fallback if pywebview unavailable
        edge = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
        if edge.exists():
            subprocess.Popen([str(edge), f"--app={url}"], close_fds=True)
        else:
            webbrowser.open(url)
        try:
            while srv_thread.is_alive():
                time.sleep(1.0)
        except KeyboardInterrupt:
            pass
        finally:
            httpd.stop_background()
            httpd.shutdown()
            httpd.server_close()
            server.clear_daemon_info()
            lock_ctx.__exit__(None, None, None)
        return 0

    saved_geom = catalog.get_meta(WINDOW_STATE_KEY, {}) or {}
    geom = _usable_geometry(saved_geom, list(webview.screens))
    theme = catalog.get_meta("theme", "dark")
    bg_color = "#121618" if theme == "dark" else "#f3f5f4"

    win = webview.create_window(
        WINDOW_TITLE,
        url,
        width=geom["width"],
        height=geom["height"],
        x=geom["x"],
        y=geom["y"],
        min_size=(MIN_WIDTH, MIN_HEIGHT),
        maximized=geom["maximized"] and not args.minimized,
        hidden=bool(args.minimized),
        confirm_close=False,
        background_color=bg_color,
    )
    state_ref["window"] = win

    def _save_geom():
        try:
            catalog.set_meta(WINDOW_STATE_KEY, {
                "x": int(win.x),
                "y": int(win.y),
                "width": int(win.width),
                "height": int(win.height),
                "maximized": False,
            })
        except Exception:
            pass

    def _on_closing():
        _save_geom()
        if state_ref["quitting"]:
            return True
        # Resident mode: hide instead of destroying WebView2 so re-open is ~15 ms!
        try:
            win.hide()
        except Exception:
            return True
        return False

    def _on_shown():
        hwnd = _get_hwnd()
        state_ref["hwnd"] = hwnd
        server.write_daemon_info(actual_port, httpd.api_token, hwnd=hwnd)
        _apply_win32_chrome(hwnd, dark=(catalog.get_meta("theme", "dark") == "dark"),
                            icon_path=config.HUB_ROOT / "assets" / "hub.ico")
        if state_ref["tray"] is None:
            state_ref["tray"] = _attach_tray_icon(
                win, on_show, lambda: httpd.trigger_refresh(), on_quit
            )

    def _on_loaded():
        # Also record HWND on loaded even when started with --minimized (hidden=True)
        hwnd = _get_hwnd()
        if hwnd and hwnd != state_ref["hwnd"]:
            state_ref["hwnd"] = hwnd
            server.write_daemon_info(actual_port, httpd.api_token, hwnd=hwnd)
            _apply_win32_chrome(hwnd, dark=(catalog.get_meta("theme", "dark") == "dark"),
                                icon_path=config.HUB_ROOT / "assets" / "hub.ico")
            if state_ref["tray"] is None:
                state_ref["tray"] = _attach_tray_icon(
                    win, on_show, lambda: httpd.trigger_refresh(), on_quit
                )

    win.events.closing += _on_closing
    win.events.shown += _on_shown
    win.events.loaded += _on_loaded

    try:
        webview.start(debug=False, private_mode=False)
    finally:
        tray = state_ref.get("tray")
        if tray and "ni" in tray:
            try:
                tray["ni"].Visible = False
                tray["ni"].Dispose()
            except Exception:
                pass
        httpd.stop_background()
        httpd.shutdown()
        httpd.server_close()
        server.clear_daemon_info()
        lock_ctx.__exit__(None, None, None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
