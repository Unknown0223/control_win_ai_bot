"""Dasturni yig'adi: orol, global tugmalar, seans va tizim belgisi."""
from __future__ import annotations

import sys
import threading
import time

from PySide6.QtCore import QLockFile, QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QMessageBox, QSystemTrayIcon

from . import desktop
from .browser_ext import browser_bridge, install_extension
from .camera_gaze import camera_should_run, start as start_camera, stop as stop_camera
from .config import Settings, action_mode_notice, data_dir, hotkey_label
from .i18n import settings_lang, tr
from .control import HumanWatcher
from .island import Island
from .overlay import Halo, Overlay, SelectLayer
from .screen import Screen
from .session import Events, Session
from .settings_ui import SettingsDialog
from .speech_local import heard_sleep, speak, warmup_uzbek_voice
from .style import app_icon, safe_color
from .tools import Hooks
from .wake import WakeListen, should_listen_wake

CALL = "chaqiruv"         # ikkinchi marta ochilgan nusxa shu fayl orqali birinchisini chaqiradi


class Bridge(QObject, Events, Hooks):
    """Seans oqimidan keladigan hamma narsani Qt oqimiga signal orqali o'tkazadi."""
    sig = Signal(str, object)
    room = Signal(int, int, object)
    question = Signal(object, object)

    def __init__(self, session_stop):
        super().__init__()
        self._stopped = session_stop

    def state(self, name): self.sig.emit("state", name)
    def status(self, text): self.sig.emit("status", text)
    def message(self, text, partial=False): self.sig.emit("message", text)
    def heard(self, text): self.sig.emit("heard", text)
    def error(self, text): self.sig.emit("error", text)
    def usage(self, tokens): self.sig.emit("usage", tokens)
    def mic(self, on): self.sig.emit("mic", on)
    def closed(self): self.sig.emit("closed", None)
    def annotate(self, item): self.sig.emit("annotate", item)
    def clear(self): self.sig.emit("clear", None)
    def style(self, values): self.sig.emit("style", values)
    def clicked(self): self.sig.emit("clicked", None)

    def make_room(self, x, y) -> None:
        """Orol chetga surilguncha kutadi, lekin UI band bo'lsa agent qotib qolmaydi."""
        done = threading.Event()
        self.room.emit(x, y, done)
        done.wait(0.5)

    def confirm(self, text, x=None, y=None) -> bool:
        box: list[bool] = []
        done = threading.Event()

        def answer(value: bool) -> None:
            box.append(value)
            done.set()
        self.question.emit((text, x, y), answer)
        while not done.wait(0.1):
            if self._stopped():
                return False
        return box[0]


class App(QObject):
    hotkey = Signal()
    escape = Signal()
    wake_heard = Signal(str)
    wake_command = Signal(str)

    def __init__(self, qt: QApplication):
        super().__init__()
        self.qt = qt
        self.settings = Settings.load()
        self.screen = Screen()
        self.session: Session | None = None
        self.last_window = 0
        self.dialog: SettingsDialog | None = None
        self.bridge = Bridge(lambda: self.session is None or self.session.controller.stop.is_set())
        self.bridge.sig.connect(self._event, Qt.ConnectionType.QueuedConnection)
        self.bridge.room.connect(self._make_room, Qt.ConnectionType.QueuedConnection)
        self.bridge.question.connect(self._question, Qt.ConnectionType.QueuedConnection)

        self.island = Island(self.settings)
        self.island.voice = lambda: self.session.voice_levels() if self.session and self.session.alive else (0.0, 0.0)
        self.overlay, self.halo = Overlay(self.settings), Halo(self.settings)
        self.selector = SelectLayer(self.settings)
        self.selector.marked.connect(self._marked)
        self._selection = None
        self.island.submitted.connect(self.submit)
        self.island.files_dropped.connect(self._files_dropped)
        self.island.attach_clicked.connect(self._pick_files)
        self.island.mark_clicked.connect(self._start_mark)
        self.island.mic_toggled.connect(self.toggle_mic)
        self.island.stop_clicked.connect(self._stop_clicked)
        self.island.pause_clicked.connect(self.sleep)
        self.island.resume_clicked.connect(self._resume)
        self.island.settings_clicked.connect(self.open_settings)
        self.island.closed.connect(self._give_focus_back)
        self.island.moved.connect(self._island_moved)
        self.hidden = bool(self.settings.start_hidden)
        self.asleep = False
        self.wake = WakeListen(self.settings, self.wake_heard.emit, self.wake_command.emit,
                               is_asleep=lambda: self.asleep, on_wake=self._wake_from_sleep)
        for screen in qt.screens():
            screen.geometryChanged.connect(lambda *_: self.island.place())
            screen.availableGeometryChanged.connect(lambda *_: self.island.place())
        qt.primaryScreenChanged.connect(lambda *_: self.island.place())
        self.hotkey.connect(self.toggle)
        self.escape.connect(self.stop)
        self.wake_heard.connect(self.island.set_message)
        self.wake_command.connect(self.submit)

        # Global tugmalarni kuzatuvchi doim ishlaydi; agent boshqaruvchisi seans bilan almashadi.
        self.watcher = HumanWatcher(self, self.settings.hotkey, self.hotkey.emit, self._emergency, self._typing)
        self.own_focus, self.focus_left = False, 0.0
        qt.focusWindowChanged.connect(self._own_focus)
        self.watcher.start()
        self.tray = self._make_tray()
        self.focus_timer = QTimer(self, interval=350)
        self.focus_timer.timeout.connect(self._track_focus)
        self.focus_timer.start()

    # HumanWatcher uchun: hozir agent yozyaptimi?
    def agent_typing(self) -> bool:
        return self.session is not None and self.session.controller.agent_typing()

    def agent_escaped(self) -> bool:
        return self.session is not None and self.session.controller.agent_escaped()

    def _emergency(self) -> None:
        if self.session:
            self.session.controller.stop.set()      # UI band bo'lsa ham agent shu zahoti to'xtaydi
        self.escape.emit()

    def _typing(self) -> None:
        # Orolda bosilgan oxirgi Enter boshqa ilovada yozish hisoblanmaydi.
        if self.session and not self.own_focus and time.monotonic() - self.focus_left > 0.7:
            self.session.human_typing()

    def _own_focus(self, window) -> None:
        self.own_focus = window is not None
        if window is None:
            self.focus_left = time.monotonic()

    def _make_tray(self):
        picture = app_icon(self.settings.avatar_shape, self.settings.avatar_color)
        self.qt.setWindowIcon(picture)
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(picture, self)
        menu = QMenu()
        lang = settings_lang(self.settings.ui_lang)
        menu.addAction(tr("tray_command", lang), self.show)
        self._hide_action = menu.addAction(tr("tray_hide", lang), self._toggle_hidden)
        menu.addAction(tr("tray_settings", lang), self.open_settings)
        menu.addAction(tr("tray_extension", lang), self.install_browser_extension)
        menu.addAction(tr("tray_file", lang), self._pick_files)
        menu.addSeparator()
        menu.addAction(tr("tray_quit", lang), self.quit)
        self._menu = menu
        tray.setContextMenu(menu)
        tray.setToolTip("Control Win")
        tray.activated.connect(lambda why: why == QSystemTrayIcon.ActivationReason.Trigger and self.toggle())
        tray.show()
        return tray

    # --- oyna ------------------------------------------------------------------------
    def start(self, quietly: bool = False) -> None:
        (data_dir() / CALL).unlink(missing_ok=True)
        self.last_window = desktop.foreground_handle()
        desktop.warm_up()
        for widget in (self.island, self.overlay, self.halo):
            desktop.hide_from_capture(int(widget.winId()))
        self.island.place()
        if self.hidden:
            self.island.hide()
        else:
            self.island.show()
        self._ask_microphone()
        self._start_browser_bridge()
        self._camera_sync()
        self._wake_sync()
        if not self.settings.ready():
            QTimer.singleShot(500, self.open_settings)
        elif not quietly and not self.settings.start_hidden:
            self.show()

    def show(self) -> None:
        """Orolni ochadi va yozish maydoniga fokus beradi."""
        self._set_hidden(False)
        self.island.expand()

    def _set_hidden(self, on: bool) -> None:
        self.hidden = on
        if self.tray:
            lang = settings_lang(self.settings.ui_lang)
            self._hide_action.setText(tr("tray_show" if on else "tray_hide", lang))
        if not on:
            self._follow_work_monitor()
            if not self.island.isVisible():
                self.island.place()
        self.island.setVisible(not on)
        self._island_moved()
        self._wake_sync()
        self._camera_sync()

    def _toggle_hidden(self) -> None:
        if not self.hidden:
            self.stop()
            self.island.collapse(give_back=False)
        self._set_hidden(not self.hidden)

    def _island_moved(self) -> None:
        """AI ko'radigan kadrlarda orolning harakati ekran o'zgarishi hisoblanmasin."""
        if not self.island.isVisible():
            self.screen.own = None
            return
        x_scale, y_scale = self._scale()
        left, top, width = self.island.spot()
        self.screen.own = (round(left / x_scale), round(top / y_scale), round(width / x_scale), round(56 / y_scale))

    def _give_focus_back(self) -> None:
        desktop.restore_foreground(self.last_window)

    def toggle(self) -> None:
        if self.island.view == "card" and self.island.has_focus():
            self.island.collapse()
            return
        if self.session and self.session.alive and self.island.state == "working":
            self.session.human_typing()     # AI matn yozayotgan bo'lsa, harflar orolga tushmasin
        self.show()

    def quit(self) -> None:
        self.wake.stop()
        stop_camera()
        self.stop()
        from .music import player
        player.stop()
        browser_bridge.stop()
        self.watcher.close()
        if self.session:
            self.session.join(3)
        self.qt.quit()

    def _track_focus(self) -> None:
        if QApplication.activeWindow() is None:
            self.last_window = desktop.foreground_handle() or self.last_window
        call = data_dir() / CALL
        if call.exists():
            call.unlink(missing_ok=True)
            self.show()
        self._follow_work_monitor()
        if self.hidden:
            return
        busy = self.island.active or self.island.view == "card"
        away = self.settings.hide_fullscreen and not busy and desktop.fullscreen_app()
        if away == self.island.isVisible():
            self.island.setVisible(not away)
            self._camera_sync()
        if not away:
            desktop.keep_on_top(int(self.island.winId()))

    def _start_browser_bridge(self) -> None:
        install_extension()
        try:
            browser_bridge.start()
        except OSError:
            pass

    def install_browser_extension(self) -> None:
        """Kengaytma papkasini ochadi. Chrome va Yandex bir marta shu papkani yuklaydi."""
        import os
        import subprocess
        folder = install_extension()
        exe = desktop.default_browser_exe()
        page = "browser://extensions" if exe and exe.lower().endswith("browser.exe") else "chrome://extensions"
        if exe:
            subprocess.Popen(desktop._browser_launch(exe) + [page], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if folder.exists():
            os.startfile(folder)  # noqa: S606 - foydalanuvchi kengaytma papkasini ko'radi
        self.island.set_message(tr("ext_hint", settings_lang(self.settings.ui_lang)))

    def open_settings(self) -> None:
        if self.dialog:
            self.dialog.raise_()
            return
        self.stop()
        self.island.collapse(give_back=False)
        self.dialog = SettingsDialog(self.settings)
        desktop.hide_from_capture(int(self.dialog.winId()))     # kalit suratga tushmasin
        self.dialog.finished.connect(self._settings_closed)
        self.dialog.show()
        self.dialog.activateWindow()

    def _settings_closed(self, result: int) -> None:
        self.dialog = None
        if not result:
            return
        self.island.apply_style()
        self.island.apply_language()
        self.watcher.set_hotkey(self.settings.hotkey)
        picture = app_icon(self.settings.avatar_shape, self.settings.avatar_color)
        self.qt.setWindowIcon(picture)
        if self.tray:
            self.tray.setIcon(picture)
        self._camera_sync()
        self._wake_sync()
        if self.settings.ready():
            self.show()
            name = self.settings.wake_name or "Yordamchi"
            lang = settings_lang(self.settings.ui_lang)
            notice = action_mode_notice(self.settings, lang)
            self.island.set_message(notice or tr("ready", lang, name=name, hotkey=hotkey_label(self.settings.hotkey)))

    # --- seans -----------------------------------------------------------------------
    def _ensure_session(self) -> bool:
        if not self.settings.ready():
            self.open_settings()
            return False
        if self.session and self.session.alive and not self.session.controller.stop.is_set():
            return True
        if self.session:
            self.session.join(3)
        self.session = Session(self.settings, self.bridge, self.bridge, self.screen)
        self.session.start()
        notice = action_mode_notice(self.settings, settings_lang(self.settings.ui_lang))
        if notice:
            self.island.set_message(notice)
        return True

    def submit(self, text: str) -> None:
        if heard_sleep(text):
            self.sleep()
            return
        if self.asleep:
            name = self.settings.wake_name or "Yordamchi"
            self.island.set_message(tr("sleeping", settings_lang(self.settings.ui_lang), name=name))
            return
        if self.hidden:
            self._set_hidden(False)
        from .music import find_song, player, wants_song
        if wants_song(text):
            song = find_song(text)
            if song:
                player.play(song)
                self.island.set_message(song.stem)
                speak(song.stem)
                return
        if not self._ensure_session():
            self.island.input.setText(text)
            return
        self.island.cancel_question()
        self.island.input.clearFocus()
        self._give_focus_back()
        from .select import take_task
        text = take_task(text)
        self.island.mark_ready = False
        QTimer.singleShot(120, lambda: self.session and self.session.send_text(text))

    def _start_mark(self) -> None:
        self.island.collapse(give_back=False)
        self.selector.begin("box")
        self.island.set_message(tr("mark_hint", settings_lang(self.settings.ui_lang)))

    def _marked(self, shape: str, x: int, y: int, x2: int, y2: int) -> None:
        from .select import hold
        hold(shape, x, y, x2, y2)
        self.island.mark_ready = True
        self.overlay.add({"shape": shape, "x": x, "y": y, "x2": x2, "y2": y2, "seconds": 20})
        self.show()
        lang = settings_lang(self.settings.ui_lang)
        self.island.input.setPlaceholderText(tr("ask_mark", lang))
        self.island.set_message(tr("mark_done", lang))

    def _pick_files(self) -> None:
        if self.hidden:
            self._set_hidden(False)
        paths, _ = QFileDialog.getOpenFileNames(self.island, tr("tray_file", settings_lang(self.settings.ui_lang)))
        if paths:
            self._files_dropped(paths)

    def _files_dropped(self, paths: list) -> None:
        from .files import read_user_file
        if self.hidden:
            self._set_hidden(False)
        chunks = [read_user_file(path) for path in paths[:4]]
        self.island.expand()
        self.island.set_message(chunks[0].split("\n", 1)[0] + " o'qildi.")
        self.submit("Foydalanuvchi fayl yubordi. O'qi va javob ber:\n\n" + "\n\n".join(chunks))

    def toggle_mic(self, on: bool = False) -> None:
        if on and self.asleep:
            name = self.settings.wake_name or "Yordamchi"
            self.island.set_mic(False)
            self.island.set_message(tr("sleeping", settings_lang(self.settings.ui_lang), name=name))
            return
        if on and self.hidden:
            self._set_hidden(False)
        if on and not self._ensure_session():
            self.island.set_mic(False)
            return
        if self.session:
            self.session.set_mic(on)
        self._wake_sync()
        if on:
            self.island.collapse(give_back=False)
        if on or self.island.view == "mini":
            self._give_focus_back()

    def _ask_microphone(self) -> None:
        from .audio import AudioError, Microphone
        try:
            mic = Microphone(lambda chunk: None)
            mic.start()
            mic.stop()
        except AudioError:
            self.island.set_message(tr("mic_denied", settings_lang(self.settings.ui_lang)), error=True)

    def sleep(self) -> None:
        self.asleep = True
        self.stop()
        self.island.set_mic(False)
        self.island.set_asleep(True)
        if self.settings.start_hidden:
            self._set_hidden(True)
        name = self.settings.wake_name or "Yordamchi"
        self.island.set_message(tr("sleeping", settings_lang(self.settings.ui_lang), name=name))
        self._wake_sync()
        self._camera_sync()

    def _wake_from_sleep(self) -> None:
        self.asleep = False
        self.island.set_asleep(False)
        self._set_hidden(False)

    def _camera_sync(self) -> None:
        visible = self.island.isVisible()
        if camera_should_run(camera_follow=self.settings.camera_follow, hidden=self.hidden,
                             asleep=self.asleep) and visible:
            start_camera(int(self.settings.camera_index or 0))
        else:
            stop_camera()

    def stop(self) -> None:
        if self.session and self.session.alive:
            self.session.stop()
        self.island.cancel_question()
        self.overlay.clear()
        self.halo.set_active(False)

    def _stop_clicked(self) -> None:
        self.stop()
        self._give_focus_back()

    def _resume(self) -> None:
        self.island.collapse(give_back=False)
        self._give_focus_back()
        QTimer.singleShot(150, lambda: self.session and self.session.resume())

    # --- seansdan kelgan xabarlar -----------------------------------------------------
    def _event(self, kind: str, value) -> None:
        if kind == "state":
            self.island.set_state(value)
            self.halo.set_active(value == "working")
            self._wake_sync()
        elif kind == "status":
            self.island.set_status(value)
        elif kind == "message":
            self.island.set_message(value)
            live = self.session and getattr(self.session, "_live", False)
            if self.settings.voice_reply and value and not live:
                speak(value)
        elif kind == "heard":
            self.island.set_status(value)
            self.island.set_message(value)
        elif kind == "error":
            self.island.set_message(value, error=True)
        elif kind == "usage":
            self.island.title.setToolTip(f"Oxirgi javob: {value} token")
        elif kind == "mic":
            self.island.set_mic(bool(value))
        elif kind == "clicked":
            self.halo.click()
        elif kind == "annotate":
            x_scale, y_scale = self._scale()
            item = dict(value, x=value["x"] * x_scale, y=value["y"] * y_scale)
            if "x2" in value:
                item.update(x2=value["x2"] * x_scale, y2=value["y2"] * y_scale)
            self.overlay.add(item)
        elif kind == "clear":
            self.overlay.clear()
        elif kind == "style":
            s = self.settings
            s.background = safe_color(value.get("background"), s.background)
            s.text_color = safe_color(value.get("text_color"), s.text_color)
            try:
                s.font_size = min(max(int(value.get("font_size") or s.font_size), 11), 28)
            except (TypeError, ValueError):
                pass
            s.save()
            self.island.apply_style()
            self.overlay.update()
        elif kind == "closed":
            if self.session and self.session.loop and self.session.loop.is_closed():
                self.island.set_mic(False)
                self.island.set_state("off")
                self.island.cancel_question()
                self.halo.set_active(False)
                self._wake_sync()

    def _qt_screen(self):
        monitor = self.screen.monitor()
        cx = monitor["left"] + monitor["width"] // 2
        cy = monitor["top"] + monitor["height"] // 2
        for screen in self.qt.screens():
            geo = screen.geometry()
            # Qt mantiqiy o'lchov, mss haqiqiy piksel: markaz shu monitor ichida bo'lishi kerak.
            ratio = max(screen.devicePixelRatio(), 1)
            if geo.left() <= cx / ratio <= geo.right() and geo.top() <= cy / ratio <= geo.bottom():
                return screen
            if geo.contains(QPoint(cx, cy)):
                return screen
        return self.qt.primaryScreen()

    def _scale(self) -> tuple[float, float]:
        """Haqiqiy piksel -> Qt o'lchovi (Windows masshtabi 125%, 150% uchun)."""
        geometry, monitor = self._qt_screen().geometry(), self.screen.monitor()
        return geometry.width() / max(monitor["width"], 1), geometry.height() / max(monitor["height"], 1)

    def _follow_work_monitor(self) -> None:
        self.screen.follow_active()
        if not self.settings.follow_monitor or self.island._drag:
            return
        self.island.follow_screen(self._qt_screen())

    def _wake_sync(self) -> None:
        alive = self.session is not None and self.session.alive
        working = self.island.state in ("working", "connecting")
        speaking = bool(alive and self.session.speaker and self.session.speaker.playing)
        listen = should_listen_wake(
            wake_listen=self.settings.wake_listen, asleep=self.asleep, hidden=self.hidden,
            session_alive=alive, mic_on=bool(alive and self.session.mic_on), working=working,
            speaking=speaking)
        if listen:
            self.wake.start()
        else:
            self.wake.stop()
            if speaking:
                QTimer.singleShot(400, self._wake_sync)

    def _make_room(self, x: int, y: int, done: threading.Event) -> None:
        x_scale, y_scale = self._scale()
        moved = self.island.avoid(round(x * x_scale), round(y * y_scale))
        QTimer.singleShot(210 if moved else 0, done.set)    # oyna tizimda ham ko'chib bo'lsin

    def _question(self, payload, answer) -> None:
        self._set_hidden(False)
        if isinstance(payload, tuple):
            reason, x, y = payload
        else:
            reason, x, y = payload, None, None
        if x is not None and y is not None:
            x_scale, y_scale = self._scale()
            x, y = round(x * x_scale), round(y * y_scale)
        self.island.ask(reason, answer, x, y)


def main() -> int:
    from .speech_local import ensure_stdio
    from .screen import make_dpi_aware
    ensure_stdio()
    make_dpi_aware()
    if "--tekshir" in sys.argv:
        from .diag import save_report
        save_report()
        return 0
    if "--mikrofon" in sys.argv:
        from .audio import AudioError, Microphone
        try:
            mic = Microphone(lambda chunk: None)
            mic.start()
            mic.stop()
        except AudioError:
            pass
        return 0
    qt = QApplication(sys.argv)
    qt.setStyle("Fusion")
    qt.setApplicationName("Control Win")
    qt.setQuitOnLastWindowClosed(False)

    lock = QLockFile(str(data_dir() / "ochiq.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        (data_dir() / CALL).touch()         # ochiq turgan nusxa o'zini ko'rsatadi
        return 0

    def crash(kind, error, trace) -> None:
        import traceback
        (data_dir() / "xato.log").write_text("".join(traceback.format_exception(kind, error, trace)), "utf-8")
        sys.__excepthook__(kind, error, trace)
    sys.excepthook = crash
    try:
        app = App(qt)
    except Exception as error:      # ekran yoki klaviaturaga ruxsat berilmagan
        QMessageBox.critical(None, "Control Win", f"Dastur ochilmadi: {error}")
        raise
    app.start(quietly="--fon" in sys.argv)
    warmup_uzbek_voice()
    return qt.exec()
