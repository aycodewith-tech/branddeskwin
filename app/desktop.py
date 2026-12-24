"""BrandDesk AI - native desktop window (pywebview).

The dashboard is still the exact same HTML/JS app served by the built-in HTTP
server, but instead of a browser tab it lives in its own real application
window (Microsoft Edge WebView2 on Windows) with an icon, a proper title bar,
a minimum size and a small native bridge so the UI can drive OS-level things:

    window.pywebview.api.minimize()            minimise to the taskbar
    window.pywebview.api.toggle_maximize()     maximise / restore
    window.pywebview.api.toggle_fullscreen()   borderless full screen
    window.pywebview.api.set_on_top(True)      keep above other windows
    window.pywebview.api.close()               close the app
    window.pywebview.api.open_external(url)    open a link in the real browser
    window.pywebview.api.pick_folder()         native folder chooser
    window.pywebview.api.app_info()            name / version / url / mode

Everything here is additive: if pywebview (or the WebView2 runtime) is missing
the caller falls back to plain browser mode, which still works.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as wt
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

from . import paths

APP_NAME = "BrandDesk AI"
APP_VERSION = "1.0"
DEFAULT_SIZE = (1440, 920)
MIN_SIZE = (1040, 680)
BG_COLOR = "#0a0e14"

_WEBVIEW2_CLIENT = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
_MUTEX_NAME = "Global\\BrandDeskAI.DesktopWindow"


# --------------------------------------------------------------------------- #
#  pre-flight checks
# --------------------------------------------------------------------------- #
def webview_available() -> tuple[bool, str]:
    """Can we actually open a native window?  -> (ok, reason)"""
    try:
        import webview  # noqa: F401
    except Exception as exc:                                   # not installed
        return False, f"pywebview is not installed ({exc}).  pip install pywebview"

    if os.name == "nt":
        if not _webview2_runtime():
            return False, ("Microsoft Edge WebView2 runtime not found. Install it from "
                           "https://developer.microsoft.com/microsoft-edge/webview2/")
        try:
            import clr  # noqa: F401  (pythonnet drives the WinForms host)
        except Exception as exc:
            return False, f"pythonnet missing ({exc}).  pip install pythonnet"
    return True, ""


def _webview2_runtime() -> bool:
    """True when an Edge WebView2 runtime is registered (HKLM or HKCU, 32/64)."""
    try:
        import winreg
    except Exception:
        return False
    keys = [
        (winreg.HKEY_LOCAL_MACHINE,
         rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{_WEBVIEW2_CLIENT}"),
        (winreg.HKEY_LOCAL_MACHINE,
         rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{_WEBVIEW2_CLIENT}"),
        (winreg.HKEY_CURRENT_USER,
         rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{_WEBVIEW2_CLIENT}"),
    ]
    for root, key in keys:
        try:
            with winreg.OpenKey(root, key) as k:
                pv, _ = winreg.QueryValueEx(k, "pv")
                if pv and pv not in ("0.0.0.0", ""):
                    return True
        except Exception:
            continue
    return False


# --------------------------------------------------------------------------- #
#  single-instance helpers
# --------------------------------------------------------------------------- #
def _acquire_mutex() -> object | None:
    """Hold a named mutex for the life of the process.  None -> already held."""
    if os.name != "nt":
        return True
    try:
        k32 = ctypes.windll.kernel32
        handle = k32.CreateMutexW(None, False, _MUTEX_NAME)
        if not handle:
            return True                       # cannot tell -> do not block
        if k32.GetLastError() == 183:          # ERROR_ALREADY_EXISTS
            k32.CloseHandle(handle)
            return None
        return handle
    except Exception:
        return True


def _focus_existing_window(title: str = APP_NAME) -> bool:
    """Bring an already-open BrandDesk window to the front.  True if found."""
    if os.name != "nt":
        return False
    try:
        import win32con
        import win32gui
    except Exception:
        return False
    found: list[int] = []

    def _cb(hwnd, _):
        try:
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == title:
                found.append(hwnd)
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(_cb, None)
        if not found:
            return False
        hwnd = found[0]
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------- #
#  embedded HTTP server on a background thread
# --------------------------------------------------------------------------- #
class _ServerThread(threading.Thread):
    """Runs the existing BrandDesk request handler on its own thread."""

    def __init__(self, host: str, port: int):
        super().__init__(daemon=True, name="branddesk-http")
        self.host = host
        self.port = port
        self.httpd = None
        self.error: BaseException | None = None
        self.ready = threading.Event()

    def run(self) -> None:
        from http.server import ThreadingHTTPServer

        from .server import Handler
        try:
            self.httpd = ThreadingHTTPServer((self.host, self.port), Handler)
            self.httpd.daemon_threads = True
            self.port = self.httpd.server_address[1]
        except BaseException as exc:                      # port busy, perms, ...
            self.error = exc
            self.ready.set()
            return
        self.ready.set()
        try:
            self.httpd.serve_forever(poll_interval=0.25)
        except Exception:
            pass

    def stop(self) -> None:
        httpd, self.httpd = self.httpd, None
        if httpd is not None:
            try:
                httpd.shutdown()
            except Exception:
                pass
            try:
                httpd.server_close()
            except Exception:
                pass


# --------------------------------------------------------------------------- #
#  raw Win32 window control
# --------------------------------------------------------------------------- #
#  WHY THIS EXISTS
#  ---------------
#  The JS bridge runs on a WebView2 callback thread, NOT on the WinForms UI
#  thread.  Touching WinForms properties from there deadlocks: measured with
#  tests/_probe.py, ``window.on_top = True`` (Form.TopMost) never returned and
#  froze the whole window, and ``window.destroy()`` closed the app without ever
#  calling JS back.  Everything below therefore goes straight to user32, and
#  every call is additionally run on a worker thread with a join timeout, so a
#  stuck OS call can never freeze the UI.
# --------------------------------------------------------------------------- #
_u32 = ctypes.WinDLL("user32", use_last_error=True)

SW_SHOWNORMAL = 1
SW_MAXIMIZE = 3
SW_SHOW = 5
SW_MINIMIZE = 6
SW_RESTORE = 9

GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_POPUP = 0x80000000
WS_OVERLAPPEDWINDOW = 0x00CF0000

HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
HWND_TOP = 0

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_NOOWNERZORDER = 0x0200
SWP_NOSENDCHANGING = 0x0400
SWP_SHOWWINDOW = 0x0040
SWP_ASYNCWINDOWPOS = 0x4000

WM_CLOSE = 0x0010
MONITOR_DEFAULTTONEAREST = 2
GA_ROOT = 2

if hasattr(_u32, "GetWindowLongPtrW"):                       # 64-bit Python
    _u32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    _u32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
    _u32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    _u32.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
    _GETLONG, _SETLONG = _u32.GetWindowLongPtrW, _u32.SetWindowLongPtrW
else:                                                         # 32-bit Python
    _u32.GetWindowLongW.restype = ctypes.c_long
    _u32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
    _u32.SetWindowLongW.restype = ctypes.c_long
    _u32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_long]
    _GETLONG, _SETLONG = _u32.GetWindowLongW, _u32.SetWindowLongW

_u32.IsWindow.argtypes = [wt.HWND]
_u32.IsWindow.restype = wt.BOOL
_u32.IsWindowVisible.argtypes = [wt.HWND]
_u32.IsWindowVisible.restype = wt.BOOL
_u32.IsIconic.argtypes = [wt.HWND]
_u32.IsIconic.restype = wt.BOOL
_u32.IsZoomed.argtypes = [wt.HWND]
_u32.IsZoomed.restype = wt.BOOL
_u32.GetWindowTextLengthW.argtypes = [wt.HWND]
_u32.GetWindowTextLengthW.restype = ctypes.c_int
_u32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
_u32.GetWindowTextW.restype = ctypes.c_int
_u32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
_u32.GetClassNameW.restype = ctypes.c_int
_u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
_u32.GetWindowThreadProcessId.restype = wt.DWORD
_u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
_u32.ShowWindow.restype = wt.BOOL
_u32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, ctypes.c_uint]
_u32.SetWindowPos.restype = wt.BOOL
_u32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
_u32.GetWindowRect.restype = wt.BOOL
_u32.PostMessageW.argtypes = [wt.HWND, ctypes.c_uint, wt.WPARAM, wt.LPARAM]
_u32.PostMessageW.restype = wt.BOOL
_u32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
_u32.MonitorFromWindow.restype = wt.HANDLE
_u32.SetForegroundWindow.argtypes = [wt.HWND]
_u32.SetForegroundWindow.restype = wt.BOOL
_u32.WindowFromPoint.argtypes = [wt.POINT]
_u32.WindowFromPoint.restype = wt.HWND
_u32.GetAncestor.argtypes = [wt.HWND, ctypes.c_uint]
_u32.GetAncestor.restype = wt.HWND

_ENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
_u32.EnumWindows.argtypes = [_ENUMPROC, wt.LPARAM]
_u32.EnumWindows.restype = wt.BOOL


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT),
                ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def _text(hwnd: int) -> str:
    n = _u32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 2)
    _u32.GetWindowTextW(hwnd, buf, n + 2)
    return buf.value


def _classname(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    _u32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _rect(hwnd: int) -> tuple[int, int, int, int]:
    r = wt.RECT()
    if not _u32.GetWindowRect(hwnd, ctypes.byref(r)):
        return (0, 0, 0, 0)
    return (r.left, r.top, r.right, r.bottom)


def _find_main_window(title: str = APP_NAME, timeout: float = 6.0) -> int:
    """Locate OUR top-level window handle.

    Never uses WinForms.  Walks every top-level window, keeps the visible ones
    owned by this process, prefers an exact title match, then the largest.
    0 -> not found yet (caller retries while the GUI is still coming up).
    """
    pid = os.getpid()
    deadline = time.time() + timeout

    while True:
        found: list[tuple[int, int]] = []                     # (score, hwnd)

        def _cb(hwnd, _lparam):
            try:
                if not _u32.IsWindowVisible(hwnd):
                    return True
                wpid = wt.DWORD(0)
                _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
                if wpid.value != pid:
                    return True
                cls = _classname(hwnd)
                if cls in ("#32770", "IME", "MSCTFIME UI"):   # dialogs / helpers
                    return True
                t = _text(hwnd)
                if not t:
                    return True
                l, tp, r, b = _rect(hwnd)
                area = max(0, r - l) * max(0, b - tp)
                score = area + (10 ** 9 if t == title else 0)
                found.append((score, int(hwnd)))
            except Exception:
                pass
            return True

        try:
            _u32.EnumWindows(_ENUMPROC(_cb), 0)
        except Exception:
            return 0
        if found:
            found.sort(reverse=True)
            return found[0][1]
        if time.time() >= deadline:
            return 0
        time.sleep(0.15)


def _monitor_rect(hwnd: int) -> tuple[int, int, int, int]:
    mon = _u32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    mi = _MONITORINFO()
    mi.cbSize = ctypes.sizeof(_MONITORINFO)
    if mon and _u32.GetMonitorInfoW(mon, ctypes.byref(mi)):
        m = mi.rcMonitor
        return (m.left, m.top, m.right, m.bottom)
    return (0, 0, 0, 0)


def _run_detached(fn, timeout: float = 1.5):
    """Run fn() on a worker thread and wait at most `timeout` s.

    -> (finished, value).  A stuck Win32 call can therefore never freeze the
    WebView2 bridge thread that called us.
    """
    box: dict = {}
    done = threading.Event()

    def _go() -> None:
        try:
            box["v"] = fn()
        except BaseException as exc:                          # noqa: BLE001
            box["err"] = exc
            try:                                              # never fail silently
                with open(paths.LOG_FILE, "a", encoding="utf-8") as fh:
                    fh.write("[win32] %s: %r\n" % (type(exc).__name__, exc))
            except Exception:
                pass
        finally:
            done.set()

    threading.Thread(target=_go, daemon=True, name="branddesk-win32").start()
    done.wait(timeout)
    return (done.is_set(), box.get("v"))


# --------------------------------------------------------------------------- #
#  the native bridge exposed to JavaScript
# --------------------------------------------------------------------------- #
class JsApi:
    """Public methods here become ``window.pywebview.api.<name>()`` in the UI.

    NOTE: every attribute must stay private (leading underscore) - pywebview
    walks the public attribute graph of the api object and would otherwise try
    to serialise the whole WinForms/WebView2 control tree.
    """

    def __init__(self, url: str, host: str, port: int):
        self._window = None
        self._url = url
        self._host = host
        self._port = port
        self._fullscreen = False
        self._maximized = False
        self._hwnd = 0
        self._title = APP_NAME
        self._saved = None                # style/rect saved before fullscreen
        self._closing = False

    # -- handle ------------------------------------------------------------- #
    def _h(self) -> int:
        """Cached HWND of our own top-level window (0 -> not created yet)."""
        h = self._hwnd
        if h and _u32.IsWindow(h):
            return h
        h = _find_main_window(self._title, timeout=4.0)
        self._hwnd = h
        return h

    # -- info --------------------------------------------------------------- #
    def app_info(self) -> dict:
        h = self._h()
        return {
            "name": APP_NAME,
            "version": APP_VERSION,
            "url": self._url,
            "host": self._host,
            "port": self._port,
            "mode": "window",
            "platform": sys.platform,
            "python": sys.version.split()[0],
            "hwnd": int(h or 0),
            "rect": list(_rect(h)) if h else [0, 0, 0, 0],
            "monitor": list(_monitor_rect(h)) if h else [0, 0, 0, 0],
            "minimized": bool(h and _u32.IsIconic(h)),
            "maximized": bool(h and _u32.IsZoomed(h)),
            "fullscreen": bool(self._fullscreen),
            "on_top": bool(h and (_GETLONG(h, GWL_EXSTYLE) & WS_EX_TOPMOST)),
        }

    # -- window controls (raw Win32, never WinForms) ------------------------- #
    def minimize(self) -> bool:
        h = self._h()
        if not h:
            return False
        _run_detached(lambda: _u32.ShowWindow(h, SW_MINIMIZE))
        self._maximized = False
        return bool(_u32.IsIconic(h))

    def maximize(self) -> bool:
        h = self._h()
        if not h:
            return False
        _run_detached(lambda: _u32.ShowWindow(h, SW_MAXIMIZE))
        self._maximized = True
        return bool(_u32.IsZoomed(h))

    def restore(self) -> bool:
        h = self._h()
        if not h:
            return False
        _run_detached(lambda: _u32.ShowWindow(h, SW_RESTORE))
        self._maximized = bool(_u32.IsZoomed(h))
        return True

    def toggle_maximize(self) -> bool:
        """True -> the window is now maximised, False -> restored."""
        h = self._h()
        if not h:
            return False
        if _u32.IsZoomed(h):
            return not self.restore() or False
        return self.maximize()

    def toggle_fullscreen(self) -> bool:
        """Borderless full screen over the monitor, done with SetWindowLong/
        SetWindowPos so nothing here can deadlock the bridge thread."""
        h = self._h()
        if not h:
            return False

        if not self._fullscreen:
            style = _GETLONG(h, GWL_STYLE)
            exstyle = _GETLONG(h, GWL_EXSTYLE)
            rect = _rect(h)
            zoomed = bool(_u32.IsZoomed(h))
            self._saved = (style, exstyle, rect, zoomed)

            mon = _monitor_rect(h)
            if not mon[2] and not mon[3]:
                return False

            def _enter() -> bool:
                _SETLONG(h, GWL_STYLE,
                                    (style & ~WS_OVERLAPPEDWINDOW) | WS_POPUP)
                _u32.SetWindowPos(h, HWND_TOP, mon[0], mon[1],
                                  mon[2] - mon[0], mon[3] - mon[1],
                                  SWP_FRAMECHANGED | SWP_NOOWNERZORDER
                                  | SWP_SHOWWINDOW | SWP_NOACTIVATE)
                r = _rect(h)
                return r == mon

            ok, val = _run_detached(_enter, timeout=2.0)
            self._fullscreen = bool(ok and val)
            return self._fullscreen

        style, exstyle, rect, zoomed = self._saved or (
            _GETLONG(h, GWL_STYLE), _GETLONG(h, GWL_EXSTYLE), _rect(h), False)

        def _leave() -> bool:
            _SETLONG(h, GWL_STYLE, style)
            _SETLONG(h, GWL_EXSTYLE, exstyle)
            _u32.SetWindowPos(h, HWND_TOP, rect[0], rect[1],
                              rect[2] - rect[0], rect[3] - rect[1],
                              SWP_FRAMECHANGED | SWP_NOOWNERZORDER | SWP_NOACTIVATE)
            if zoomed:
                _u32.ShowWindow(h, SW_MAXIMIZE)
            return True

        ok, _ = _run_detached(_leave, timeout=2.0)
        if ok:
            self._fullscreen = False
            self._saved = None
        return self._fullscreen

    def set_on_top(self, flag: bool = True) -> bool:
        """Keep above other windows - SetWindowPos with SWP_ASYNCWINDOWPOS, so
        it is posted to the window's thread and can never block us."""
        h = self._h()
        if not h:
            return False
        insert_after = HWND_TOPMOST if flag else HWND_NOTOPMOST
        flags = (SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS)
        _run_detached(lambda: _u32.SetWindowPos(h, insert_after, 0, 0, 0, 0, flags))
        for _ in range(25):                       # async -> poll for the result
            if bool(_GETLONG(h, GWL_EXSTYLE) & WS_EX_TOPMOST) == bool(flag):
                break
            time.sleep(0.02)
        return bool(_GETLONG(h, GWL_EXSTYLE) & WS_EX_TOPMOST)

    def close(self) -> bool:
        """Ask the window to close with WM_CLOSE (posted, non-blocking) so this
        call returns True *before* the webview is torn down.  Calling
        window.destroy() here instead hung the bridge and never answered JS."""
        if self._closing:
            return True
        self._closing = True
        h = self._h()
        if h:
            # post WM_CLOSE on a timer so this call answers JS *first*: a reply
            # cannot be delivered once the webview is gone.
            threading.Timer(0.15, lambda: _u32.PostMessageW(h, WM_CLOSE, 0, 0)).start()
            return True
        try:                                      # no window -> just stop
            threading.Timer(0.05, self._window.destroy).start()
        except Exception:
            pass
        return False

    # -- OS integration ----------------------------------------------------- #
    def open_external(self, url: str = "") -> bool:
        """Open a link in the user's real browser (never inside the app window)."""
        try:
            scheme = str(url).split(":", 1)[0].lower().strip()
            if scheme not in ("http", "https", "mailto", "tel"):
                return False
            return bool(webbrowser.open(str(url)))
        except Exception:
            return False

    def pick_folder(self, start: str = "") -> str:
        """Native folder chooser (modal by design: it returns when the user
        picks or cancels).  Returns the chosen path or ''."""
        try:
            import webview
            res = _run_detached(lambda: self._window.create_file_dialog(
                webview.FOLDER_DIALOG, directory=start or str(Path.home())),
                timeout=600.0)[1]
            if res:
                return str(res[0]) if isinstance(res, (list, tuple)) else str(res)
        except Exception:
            pass
        return ""


# --------------------------------------------------------------------------- #
#  entry point
# --------------------------------------------------------------------------- #
def open_window(host: str = "127.0.0.1", port: int | None = None,
                width: int | None = None, height: int | None = None,
                debug: bool = False, title: str = APP_NAME,
                maximized: bool = False, on_top: bool = False,
                on_ready=None, auto_close_s: float | None = None) -> int:
    """Start the local server + the native window.  Returns a process exit code.

    on_ready(window)  - optional callback run on a worker thread once the GUI
                        loop is up (used by tests/window_check.py).
    auto_close_s      - optional: close the window automatically after N secs.
    """
    ok, reason = webview_available()
    if not ok:
        print(f"[desktop] native window unavailable: {reason}")
        print("[desktop] falling back to browser mode ...")
        return open_window_browser(host, port)

    # one window at a time -> focus the one that already exists
    lock = _acquire_mutex()
    if lock is None and _focus_existing_window(title):
        print(f"[desktop] {title} is already open - brought it to the front.")
        return 0

    import webview

    from . import store
    from .server import _free_port

    my_port = _free_port(port or 8765)
    srv = _ServerThread(host, my_port)
    srv.start()
    srv.ready.wait(15)
    if srv.error is not None:
        print(f"[desktop] could not start the local server on {host}:{my_port} - {srv.error}")
        return 1

    url = f"http://{host}:{srv.port}/"
    api = JsApi(url, host, srv.port)

    w, h = width or DEFAULT_SIZE[0], height or DEFAULT_SIZE[1]
    storage = paths.DATA_DIR / "webview"
    storage.mkdir(parents=True, exist_ok=True)
    icon = str(paths.WEB_DIR / "icon.ico") if (paths.WEB_DIR / "icon.ico").exists() else None

    window = webview.create_window(
        title,
        url,
        js_api=api,
        width=w,
        height=h,
        min_size=MIN_SIZE,
        resizable=True,
        maximized=maximized,
        on_top=on_top,
        text_select=True,
        zoomable=True,
        confirm_close=False,
        background_color=BG_COLOR,
    )
    api._window = window
    api._title = title          # so the HWND lookup matches a custom title too

    def _on_shown() -> None:
        store.log_activity("system", f"{APP_NAME} desktop window opened on {url}")

    def _on_closed() -> None:
        store.log_activity("system", f"{APP_NAME} desktop window closed")
        srv.stop()

    try:
        window.events.shown += _on_shown
        window.events.closed += _on_closed
        window.events.maximized += lambda: setattr(api, "_maximized", True)
        window.events.minimized += lambda: setattr(api, "_maximized", False)
    except Exception:
        pass

    store.log_activity("system", f"{APP_NAME} started on {url}")
    print("\n" + "=" * 66)
    print(f"  {APP_NAME}  -  multi-agent brand & social media manager")
    print("=" * 66)
    print(f"  Window    : {title}  ({w}x{h})")
    print(f"  Local API : {url}api/state")
    print("  Close     : the window's X button, or Ctrl+C here")
    print("=" * 66 + "\n")

    def _boot() -> None:
        """Runs on a worker thread once the GUI loop is live."""
        if on_ready is not None:
            try:
                on_ready(window)
            except Exception:
                import traceback
                traceback.print_exc()
        if auto_close_s:
            import time as _time
            _time.sleep(auto_close_s)
            try:
                window.destroy()
            except Exception:
                pass

    code = 0
    try:
        webview.start(_boot if (on_ready is not None or auto_close_s) else None,
                      gui="edgechromium", debug=debug, private_mode=False,
                      storage_path=str(storage), icon=icon)
    except Exception as exc:
        print(f"[desktop] the window failed to start ({exc}); falling back to the browser.")
        store.log_activity("system", f"desktop window failed ({exc}) - browser fallback")
        srv.stop()
        return open_window_browser(host, port)
    finally:
        srv.stop()
    return code


def open_window_browser(host: str, port: int | None = None) -> int:
    """Plain browser mode - the original behaviour, also the fallback."""
    from . import server
    server.serve(host=host, port=port, open_browser=True)
    return 0
