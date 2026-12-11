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
from ctypes import wintypes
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
APP_USER_MODEL_ID = "Hub.WorkstationControlPlane"
APP_DISPLAY_NAME = "Hub"
WINDOW_STATE_KEY = "v3_window_state"
DEFAULT_WIDTH = 1280
DEFAULT_HEIGHT = 820
MIN_WIDTH = 920
MIN_HEIGHT = 600
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19
SW_RESTORE = 9
SW_SHOW = 5
WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040
SM_CXICON = 11
SM_CYICON = 12
SM_CXSMICON = 49
SM_CYSMICON = 50
VT_LPWSTR = 31


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [
        ("fmtid", _GUID),
        ("pid", ctypes.c_ulong),
    ]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_ushort),
        ("wReserved1", ctypes.c_ushort),
        ("wReserved2", ctypes.c_ushort),
        ("wReserved3", ctypes.c_ushort),
        ("pwszVal", ctypes.c_void_p),
        ("_pad", ctypes.c_void_p),
    ]


_IID_IPROPERTYSTORE = _GUID(
    0x886D8EEB, 0x8CF2, 0x4446, (ctypes.c_ubyte * 8)(0x8D, 0x02, 0xCD, 0xBA, 0x1D, 0xBD, 0xCF, 0x99)
)
_FMTID_APPUSERMODEL = _GUID(
    0x9F4C2855, 0x9F79, 0x4B39, (ctypes.c_ubyte * 8)(0xA8, 0xD0, 0xE1, 0xD4, 0x2D, 0xE1, 0xD5, 0xF3)
)
_PKEY_APPUSERMODEL_RELAUNCH_COMMAND = _PROPERTYKEY(_FMTID_APPUSERMODEL, 2)
_PKEY_APPUSERMODEL_RELAUNCH_ICON = _PROPERTYKEY(_FMTID_APPUSERMODEL, 3)
_PKEY_APPUSERMODEL_RELAUNCH_NAME = _PROPERTYKEY(_FMTID_APPUSERMODEL, 4)
_PKEY_APPUSERMODEL_ID = _PROPERTYKEY(_FMTID_APPUSERMODEL, 5)

_WIN32_CACHE: dict[str, object] = {}
_ICON_HANDLES: dict[str, int] = {}


def _win32_apis():
    if _WIN32_CACHE:
        return _WIN32_CACHE
    # Use private WinDLL instances so argtypes/restype never collide with pywebview's ctypes.windll.
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE,
        wintypes.LPCWSTR,
        wintypes.UINT,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.DestroyIcon.restype = wintypes.BOOL
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [wintypes.LPCWSTR]
    shell32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
    shell32.SHGetPropertyStoreForWindow.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    shell32.SHGetPropertyStoreForWindow.restype = ctypes.c_long

    dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
    dwmapi.DwmSetWindowAttribute.argtypes = [
        wintypes.HWND,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long

    _WIN32_CACHE["user32"] = user32
    _WIN32_CACHE["shell32"] = shell32
    _WIN32_CACHE["dwmapi"] = dwmapi
    return _WIN32_CACHE


def _set_process_app_user_model_id(app_id: str = APP_USER_MODEL_ID) -> bool:
    """Separate Hub's taskbar identity from pythonw.exe before any window is created."""
    if os.name != "nt":
        return False
    try:
        shell32 = _win32_apis()["shell32"]
        hr = shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        return hr == 0
    except Exception:
        return False


def _set_window_app_user_model_properties(hwnd: int, icon_path: Path | None = None) -> bool:
    """Bind taskbar AppUserModelID and relaunch icon/command directly to the HWND."""
    if os.name != "nt" or not hwnd:
        return False
    ppv = ctypes.c_void_p()
    try:
        shell32 = _win32_apis()["shell32"]
        hr = shell32.SHGetPropertyStoreForWindow(
            hwnd, ctypes.byref(_IID_IPROPERTYSTORE), ctypes.byref(ppv)
        )
        if hr < 0 or not ppv.value:
            return False

        vtable_ptr = ctypes.cast(ppv, ctypes.POINTER(ctypes.c_void_p)).contents.value
        vtable = ctypes.cast(vtable_ptr, ctypes.POINTER(ctypes.c_void_p))
        release_fn = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])
        set_value_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.POINTER(_PROPERTYKEY),
            ctypes.POINTER(_PROPVARIANT),
        )(vtable[6])
        commit_fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtable[7])

        try:
            launcher = config.HUB_ROOT / "HubLauncher.exe"
            relaunch_cmd = (
                str(launcher)
                if launcher.exists()
                else f'"{sys.executable}" "{Path(__file__).resolve()}"'
            )
            icon_res = ""
            if icon_path and icon_path.exists():
                icon_res = str(icon_path)
            elif launcher.exists():
                icon_res = f"{launcher},0"

            props: list[tuple[_PROPERTYKEY, str]] = [
                (_PKEY_APPUSERMODEL_ID, APP_USER_MODEL_ID),
                (_PKEY_APPUSERMODEL_RELAUNCH_COMMAND, relaunch_cmd),
                (_PKEY_APPUSERMODEL_RELAUNCH_NAME, APP_DISPLAY_NAME),
            ]
            if icon_res:
                props.append((_PKEY_APPUSERMODEL_RELAUNCH_ICON, icon_res))

            ok = True
            for key, text in props:
                buf = ctypes.create_unicode_buffer(text)
                pv = _PROPVARIANT()
                pv.vt = VT_LPWSTR
                pv.pwszVal = ctypes.addressof(buf)
                if set_value_fn(ppv, ctypes.byref(key), ctypes.byref(pv)) < 0:
                    ok = False
            commit_fn(ppv)
            return ok
        finally:
            release_fn(ppv)
    except Exception:
        return False


def _release_icon_handles():
    if os.name != "nt" or not _ICON_HANDLES:
        return
    try:
        user32 = _win32_apis()["user32"]
        for key in list(_ICON_HANDLES):
            handle = _ICON_HANDLES.pop(key, 0)
            if handle:
                user32.DestroyIcon(handle)
    except Exception:
        _ICON_HANDLES.clear()


def _set_winforms_icon(win, icon_path: Path | None = None):
    """Ensure the underlying WinForms Form.Icon is also bound to hub.ico."""
    if not win or not icon_path or not icon_path.exists():
        return
    try:
        native = getattr(win, "native", None)
        if native is None:
            return
        from System import Action
        from System.Drawing import Icon as NetIcon

        def _apply():
            native.Icon = NetIcon(str(icon_path))

        if hasattr(native, "Invoke") and native.InvokeRequired:
            native.Invoke(Action(_apply))
        else:
            _apply()
    except Exception:
        pass


def _apply_win32_chrome(hwnd: int, dark: bool = True, icon_path: Path | None = None):
    if os.name != "nt" or not hwnd:
        return
    apis = _win32_apis()
    try:
        val = ctypes.c_int(1 if dark else 0)
        dwm = apis["dwmapi"]
        if dwm.DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(val), 4) != 0:
            dwm.DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, ctypes.byref(val), 4)
    except Exception:
        pass
    _set_window_app_user_model_properties(hwnd, icon_path=icon_path)
    if icon_path and icon_path.exists():
        try:
            user32 = apis["user32"]
            cx_big = user32.GetSystemMetrics(SM_CXICON) or 32
            cy_big = user32.GetSystemMetrics(SM_CYICON) or 32
            cx_small = user32.GetSystemMetrics(SM_CXSMICON) or 16
            cy_small = user32.GetSystemMetrics(SM_CYSMICON) or 16
            hicon_big = user32.LoadImageW(None, str(icon_path), IMAGE_ICON, cx_big, cy_big, LR_LOADFROMFILE)
            if not hicon_big:
                hicon_big = user32.LoadImageW(None, str(icon_path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
            hicon_small = user32.LoadImageW(None, str(icon_path), IMAGE_ICON, cx_small, cy_small, LR_LOADFROMFILE)
            if hicon_big:
                user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon_big)
                old_big = _ICON_HANDLES.get("big")
                _ICON_HANDLES["big"] = hicon_big
                if old_big and old_big != hicon_big:
                    user32.DestroyIcon(old_big)
            if hicon_small:
                user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon_small)
                old_small = _ICON_HANDLES.get("small")
                _ICON_HANDLES["small"] = hicon_small
                if old_small and old_small != hicon_small:
                    user32.DestroyIcon(old_small)
        except Exception:
            pass


def _force_foreground(hwnd: int):
    if os.name != "nt" or not hwnd:
        return
    try:
        user32 = _win32_apis()["user32"]
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        else:
            user32.ShowWindow(hwnd, SW_SHOW)
        # Brief topmost pulse reliably promotes window above File Explorer / terminals
        HWND_TOPMOST = ctypes.c_void_p(-1)
        HWND_NOTOPMOST = ctypes.c_void_p(-2)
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

    # Must be set before WinForms/WebView2 initializes so Windows Taskbar uses Hub's identity, not pythonw.exe.
    _set_process_app_user_model_id(APP_USER_MODEL_ID)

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

    ico_path = config.HUB_ROOT / "assets" / "hub.ico"

    def _on_shown():
        hwnd = _get_hwnd()
        state_ref["hwnd"] = hwnd
        server.write_daemon_info(actual_port, httpd.api_token, hwnd=hwnd)
        _set_winforms_icon(win, ico_path)
        _apply_win32_chrome(hwnd, dark=(catalog.get_meta("theme", "dark") == "dark"),
                            icon_path=ico_path)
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
            _set_winforms_icon(win, ico_path)
            _apply_win32_chrome(hwnd, dark=(catalog.get_meta("theme", "dark") == "dark"),
                                icon_path=ico_path)
            if state_ref["tray"] is None:
                state_ref["tray"] = _attach_tray_icon(
                    win, on_show, lambda: httpd.trigger_refresh(), on_quit
                )

    win.events.closing += _on_closing
    win.events.shown += _on_shown
    win.events.loaded += _on_loaded

    try:
        start_kwargs = {"debug": False, "private_mode": False}
        if ico_path.exists():
            start_kwargs["icon"] = str(ico_path)
        webview.start(**start_kwargs)
    finally:
        _release_icon_handles()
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
