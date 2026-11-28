"""Desktop shell for Windows 11.

* Runs the API server (uvicorn) in a background thread on 127.0.0.1.
* Opens the UI in a native window (pywebview → Microsoft Edge WebView2,
  pre-installed on Windows 11). Falls back to the default browser.
* System tray icon (pystray): open, listen, mute, emergency stop, quit.
* Global hotkeys (pynput): toggle listening and push-to-talk.

Everything here is Windows-oriented and is **pending local validation**.
"""
from __future__ import annotations

import logging
import threading
import time
import webbrowser

import httpx

log = logging.getLogger("jarvis.desktop")


def _start_server(port: int) -> threading.Thread:
    import uvicorn

    from jarvis.api.server import create_app

    config = uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning",
                            ws_ping_interval=20, ws_ping_timeout=20)
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, name="jarvis-api", daemon=True)
    t.start()
    return t


def _wait_ready(base: str, timeout: float = 40) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if httpx.get(f"{base}/api/health", timeout=1, trust_env=False).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.3)
    return False


class DesktopController:
    def __init__(self, base: str, token: str):
        self.base = base
        self.token = token
        self.window = None

    def api(self, method: str, path: str, **kw):
        try:
            return httpx.request(method, f"{self.base}{path}", headers={"Authorization": f"Bearer {self.token}"},
                                 timeout=10, trust_env=False, **kw)
        except httpx.HTTPError as e:
            log.warning("api %s %s: %s", method, path, e)
            return None

    def show(self):
        if self.window is not None:
            try:
                self.window.restore()
                self.window.show()
                return
            except Exception:  # noqa: BLE001
                pass
        webbrowser.open(f"{self.base}/#token={self.token}")

    def listen(self):
        self.api("POST", "/api/voice/listen")

    def emergency(self):
        self.api("POST", "/api/emergency-stop")

    def stop_speaking(self):
        self.api("POST", "/api/voice/stop-speaking")


def _tray_icon_image():
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 60, 60), outline=(0, 229, 255, 255), width=4)
    d.ellipse((18, 18, 46, 46), fill=(0, 229, 255, 220))
    d.ellipse((26, 26, 38, 38), fill=(220, 252, 255, 255))
    return img


def start_tray(ctrl: DesktopController, on_quit) -> None:
    try:
        import pystray
    except ImportError:
        log.info("pystray no instalado: sin icono de bandeja")
        return
    menu = pystray.Menu(
        pystray.MenuItem("Abrir JARVIS", lambda: ctrl.show(), default=True),
        pystray.MenuItem("Escuchar (Ctrl+Alt+J)", lambda: ctrl.listen()),
        pystray.MenuItem("Silenciar voz", lambda: ctrl.stop_speaking()),
        pystray.MenuItem("⛔ PARADA DE EMERGENCIA", lambda: ctrl.emergency()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Salir", lambda icon: (icon.stop(), on_quit())),
    )
    icon = pystray.Icon("jarvis", _tray_icon_image(), "JARVIS", menu)
    threading.Thread(target=icon.run, name="jarvis-tray", daemon=True).start()


def start_hotkeys(ctrl: DesktopController, toggle: str, ptt: str) -> None:
    try:
        from pynput import keyboard
    except ImportError:
        log.info("pynput no instalado: sin atajos globales")
        return

    hk = keyboard.GlobalHotKeys({toggle: ctrl.listen, "<ctrl>+<alt>+<shift>+s": ctrl.emergency})
    hk.daemon = True
    hk.start()

    # Push-to-talk: hold the combo, release to send.
    combo = {k.strip() for k in ptt.split("+")}
    pressed: set[str] = set()
    active = {"on": False}

    def name(k) -> str:
        if hasattr(k, "char") and k.char:
            return k.char.lower()
        n = str(k).replace("Key.", "")
        n = {"ctrl_l": "ctrl", "ctrl_r": "ctrl", "alt_l": "alt", "alt_r": "alt", "alt_gr": "alt",
             "shift_l": "shift", "shift_r": "shift"}.get(n, n)
        return f"<{n}>" if len(n) > 1 else n

    def on_press(k):
        pressed.add(name(k))
        if combo <= pressed and not active["on"]:
            active["on"] = True
            ctrl.api("POST", "/api/voice/ptt-down")

    def on_release(k):
        pressed.discard(name(k))
        if active["on"] and not combo <= pressed:
            active["on"] = False
            ctrl.api("POST", "/api/voice/ptt-up")

    listener = keyboard.Listener(on_press=on_press, on_release=on_release)
    listener.daemon = True
    listener.start()


def run_desktop(args) -> None:
    from jarvis.config import load_settings
    from jarvis.security.auth import get_or_create_token

    s = load_settings()
    port = s.security.port
    base = f"http://127.0.0.1:{port}"
    token = get_or_create_token()
    try:
        already = httpx.get(f"{base}/api/health", timeout=1, trust_env=False).status_code == 200
    except httpx.HTTPError:
        already = False
    if not already:
        _start_server(port)
        if not _wait_ready(base):
            raise SystemExit("El servidor de JARVIS no arrancó; revisa logs/jarvis.log o ejecuta DOCTOR.ps1")
    ctrl = DesktopController(base, token)
    stop = threading.Event()
    start_tray(ctrl, stop.set)
    start_hotkeys(ctrl, s.voice.hotkey_toggle, s.voice.hotkey_push_to_talk)
    url = f"{base}/#token={token}"
    if getattr(args, "no_window", False):
        stop.wait()
        return
    try:
        import webview  # pywebview
    except ImportError:
        webbrowser.open(url)
        stop.wait()
        return
    ctrl.window = webview.create_window("J.A.R.V.I.S.", url, width=1480, height=920, min_size=(1024, 640),
                                        background_color="#02060c", text_select=True)

    def on_closing():
        # Closing the window minimises to tray; "Salir" in the tray quits.
        ctrl.window.hide()
        return False

    ctrl.window.events.closing += on_closing
    threading.Thread(target=lambda: (stop.wait(), ctrl.window.destroy()), daemon=True).start()
    webview.start(gui="edgechromium", private_mode=False, storage_path=None)
