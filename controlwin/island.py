"""Orol: ekranning tepa o'rtasida, telefon kamerasidek doim ko'rinib turadigan qora shakl va unda yashovchi avatar.

Ikki ko'rinishi bor: "mini" (bekor, tinglayapti, ishlayapti...) va "card" (yozish maydoni, javob, tasdiq).
Shakl prujina bilan kattalashadi va kichrayadi. Oynaning o'zi harakat paytida ko'chirilmaydi, shunda miltillamaydi.
"""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QElapsedTimer, QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QConicalGradient, QCursor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QToolButton,
                               QVBoxLayout, QWidget)

from . import desktop
from .avatar import Avatar, Spring
from .config import THINKING, Settings
from .camera_gaze import current_look
from .i18n import settings_lang, tr
from .style import BLACK, MUTED, RED, TEXT, icon, on_accent, shell_fill, shell_text

CARD, WINDOW = 470, 560         # kartaning va oynaning kengligi (ikki yonda yog'du uchun joy)
GLOW = 18                       # pastdagi yog'du uchun joy
EAR = 9                         # ekran chetiga silliq qo'shiladigan "quloq"
IDLE = (92, 32)
TITLES = {"connecting": "Ulanmoqda", "listening": "Tinglayapman", "working": "Ishlayapti", "paused": "Boshqaruv sizda"}


class AvatarView(QWidget):
    """Avatar alohida kichik bo'lakda: bekor turganda faqat shu joy qayta chiziladi."""

    def __init__(self, avatar: Avatar, parent=None):
        super().__init__(parent)
        self.avatar, self.center, self.size_ = avatar, QPointF(), 24.0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def place(self, x: float, y: float, size: float) -> None:
        self.size_ = size
        half = math.ceil(size * 0.78) + 1
        left, top = math.floor(x) - half, max(math.floor(y) - half, 0)
        self.center = QPointF(x - left, y - top)
        self.setGeometry(left, top, half * 2 + 1, math.floor(y) + half + 1 - top)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        self.avatar.paint(p, self.center.x(), self.center.y(), self.size_)


class Waves(QWidget):
    """Ovoz to'lqini: mikrofon yoki AI ovozining haqiqiy balandligi."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(30, 20)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.level, self.phase, self.color = 0.0, 0.0, QColor("#ffffff")
        self.bars = 5

    def advance(self, dt: float, level: float, color: QColor, bars: int = 5) -> None:
        self.level += (level - self.level) * min(1.0, dt * 14)
        self.phase += dt * (5 + self.level * 7)
        self.color = color
        self.bars = 9 if bars > 5 else 5
        self.setFixedSize(18 + self.bars * 5, 20)
        self.update()

    def paintEvent(self, event) -> None:
        from .music import equalizer_bars
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.color)
        heights = equalizer_bars(self.bars > 5, self.level, self.phase)
        width = max(self.width() - 4, 8) / max(len(heights), 1)
        for i, share in enumerate(heights):
            tall = 4 + 16 * share
            p.drawRoundedRect(QRectF(2 + i * width, 10 - tall / 2, max(width - 2.2, 2), tall), 1.5, 1.5)


class _Veil(QWidget):
    """Karta ochilayotganda ichidagi narsalar qora fondan asta paydo bo'ladi."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.alpha = 0.0

    def paintEvent(self, event) -> None:
        color = QColor(BLACK)
        color.setAlphaF(min(max(self.alpha, 0.0), 1.0))
        QPainter(self).fillRect(self.rect(), color)


class Island(QWidget):
    submitted = Signal(str)
    files_dropped = Signal(list)
    attach_clicked = Signal()
    mark_clicked = Signal()
    mic_toggled = Signal(bool)
    stop_clicked = Signal()
    pause_clicked = Signal()
    resume_clicked = Signal()
    settings_clicked = Signal()
    closed = Signal()               # karta yig'ildi: fokus oldingi ilovaga qaytishi kerak
    moved = Signal()

    def __init__(self, settings: Settings):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.settings = settings
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Control Win")
        self.setAcceptDrops(True)
        self.avatar = Avatar(settings.avatar_shape, settings.avatar_color)
        self.voice = lambda: (0.0, 0.0)         # (mikrofon, AI ovozi) balandligi: App ulaydi

        self.view, self.state, self.status_text = "mini", "off", ""
        self.mic_on = False
        self.mark_ready = False
        self.asleep = False
        self._answer = None
        self._flash, self._flash_until = "", 0.0
        self._keep_until = 0.0
        self._line, self._line_alpha = "", 0.0
        self._refused = False
        self._drag: tuple[QPoint, int, int] | None = None
        self._dragged = self._hover = self._focused = False
        self._away_until = 0.0
        self._left = self._top = 0              # oynaning o'zimiz qo'ygan joyi (tizim aytganidan ishonchliroq)
        self._slide: tuple[float, float, float, float, float] | None = None  # (x0, y0, x1, y1, vaqt)
        self._cursor, self._cursor_time = QPoint(), time.monotonic()
        self._forced_screen = None
        self._last_message, self._last_message_at = "", 0.0

        self.w, self.h = Spring(IDLE[0], 230, 23), Spring(IDLE[1], 230, 23)
        self.ax, self.ay, self.asize = Spring(0, 230, 23), Spring(IDLE[1] / 2 - 1, 230, 23), Spring(23, 230, 23)
        self.glow, self.fade = Spring(0.3, 50, 14), 0.0

        self._build()
        self.apply_style()
        self.apply_language()
        self._clock = QElapsedTimer()
        self._clock.start()
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self._tick)
        self._refresh()
        self._snap()

    # --- tuzilishi ----------------------------------------------------------------------
    def _button(self, kind: str, tip: str, action, size: int = 32, color: str = "#c9ced8", parent=None) -> QToolButton:
        button = QToolButton(parent)
        button.setIcon(icon(kind, color))
        button.setIconSize(QSize(18, 18))
        button.setFixedSize(size, size)
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        if action:
            button.clicked.connect(lambda: action())
        return button

    def _build(self) -> None:
        self.clip = QWidget(self)
        self.clip.setAcceptDrops(True)
        self.clip.installEventFilter(self)
        self.content = QWidget(self.clip)
        self.content.setAcceptDrops(True)
        self.content.installEventFilter(self)
        self.content.setFixedWidth(CARD)
        body = QVBoxLayout(self.content)
        body.setContentsMargins(16, 10, 12, 14)
        body.setSpacing(10)

        head = QHBoxLayout()
        head.setContentsMargins(58, 0, 0, 0)        # chapda avatar turadi
        head.setSpacing(4)
        head.addStrut(50)
        names = QVBoxLayout()
        names.setSpacing(1)
        self.title = QLabel("Control Win")
        self.title.setObjectName("title")
        self.status = QLabel()
        self.status.setObjectName("status")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        names.addStretch(1)
        names.addWidget(self.title)
        names.addWidget(self.status)
        names.addStretch(1)
        head.addLayout(names, 1)
        self.card_waves = Waves()
        self.stop_button = self._button("stop", "To'xtatish (Esc ikki marta)", self.stop_clicked.emit, color=RED)
        self.settings_button = self._button("settings", "Sozlamalar", self.settings_clicked.emit)
        self.mark_button = self._button("mark", "Belgilash", self.mark_clicked.emit)
        self.close_button = self._button("up", "Yig'ish (Esc)", self.collapse)
        self.clock = QLabel()
        self.clock.setObjectName("status")
        for widget in (self.clock, self.card_waves, self.mark_button, self.stop_button, self.settings_button, self.close_button):
            head.addWidget(widget)
        body.addLayout(head)

        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.message.setObjectName("message")
        self.message.hide()
        body.addWidget(self.message)

        self.confirm_box = QFrame()
        self.confirm_box.setObjectName("confirm")
        box = QVBoxLayout(self.confirm_box)
        box.setContentsMargins(14, 12, 12, 12)
        box.setSpacing(10)
        self.confirm_text = QLabel()
        self.confirm_text.setWordWrap(True)
        self.confirm_text.setTextFormat(Qt.TextFormat.PlainText)
        self.yes, self.no = QPushButton("Ha, bajar"), QPushButton("Yo'q")
        self.yes.setObjectName("primary")
        self.yes.clicked.connect(lambda: self._reply(True))
        self.no.clicked.connect(lambda: self._reply(False))
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        row.addWidget(self.no)
        row.addWidget(self.yes)
        box.addWidget(self.confirm_text)
        box.addLayout(row)
        self.confirm_box.hide()
        body.addWidget(self.confirm_box)

        self.resume = QPushButton("Davom etish")
        self.resume.setObjectName("primary")
        self.resume.clicked.connect(self.resume_clicked.emit)
        self.resume.hide()
        body.addWidget(self.resume)

        line = QHBoxLayout()
        line.setSpacing(6)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Nima qilay?")
        self.input.setAcceptDrops(False)
        self.input.installEventFilter(self)
        self.input.returnPressed.connect(self._submit)
        self.attach_button = self._button("attach", "Fayl yuborish", self.attach_clicked.emit, 36)
        self.mic = self._button("mic", "Ovoz bilan boshqarish", None, 36)
        self.mic.setCheckable(True)
        self.mic.clicked.connect(lambda _checked=False: self.mic_toggled.emit(self.mic.isChecked()))
        self.pause = self._button("pause", "Pauza", self.pause_clicked.emit, 36)
        self.send = self._button("send", "Yuborish (Enter)", self._submit, 36)
        self.send.setObjectName("send")
        line.addWidget(self.input, 1)
        line.addWidget(self.attach_button)
        line.addWidget(self.mic)
        line.addWidget(self.pause)
        line.addWidget(self.send)
        body.addLayout(line)
        self.veil = _Veil(self.clip)

        self.mini_main = self._button("mic", "Ovoz bilan boshqarish", self._mini_action, 26, parent=self)
        self.mini_stop = self._button("stop", "To'xtatish (Esc ikki marta)", self.stop_clicked.emit, 26, RED, self)
        self.mini_waves = Waves(self)
        self.avatar_view = AvatarView(self.avatar, self)
        self.setFixedWidth(WINDOW)

    def apply_style(self) -> None:
        s = self.settings
        accent = s.avatar_color
        ink = shell_text(s.island_skin)
        self.avatar.set_look(s.avatar_shape, accent)
        size = min(max(int(s.font_size), 11), 28)
        soft, softer = "rgba(255,255,255,26)", "rgba(255,255,255,16)"
        if s.island_skin == "oq":
            soft, softer = "rgba(20,22,28,22)", "rgba(20,22,28,14)"
        self.send.setIcon(icon("send", on_accent(accent)))
        self.mark_button.setVisible(True)
        self.clock.setVisible(bool(s.show_clock))
        self.setStyleSheet(f"""
            QLabel {{ color: {ink}; font-size: {size}px; background: transparent; }}
            #title {{ font-size: 14px; font-weight: 600; }}
            #status {{ font-size: 12px; color: {MUTED}; }}
            #confirm {{ background: {softer}; border: 1px solid rgba(255,176,32,120); border-radius: 14px; }}
            QLineEdit {{ background: {softer}; color: {ink}; border: 1px solid transparent; border-radius: 18px;
                         padding: 0 14px; min-height: 34px; font-size: 14px;
                         selection-background-color: {accent}; selection-color: {on_accent(accent)}; }}
            QLineEdit:focus {{ border-color: {accent}; }}
            QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 13px; }}
            QToolButton:hover {{ background: {soft}; }}
            QToolButton:focus {{ border-color: {accent}; }}
            QToolButton:checked {{ background: #d63a3a; }}
            #send {{ background: {accent}; border-radius: 18px; }}
            #send:hover {{ border-color: {ink}; }}
            QPushButton {{ background: {soft}; color: {ink}; border: 1px solid transparent; border-radius: 16px;
                           padding: 7px 18px; font-size: 13px; }}
            QPushButton:hover, QPushButton:focus {{ border-color: {ink}; }}
            QPushButton:disabled {{ color: {MUTED}; }}
            #primary {{ background: {accent}; color: {on_accent(accent)}; font-weight: 600; }}
            #primary:disabled {{ background: {soft}; color: {MUTED}; }}
        """)
        self._refresh()

    def set_asleep(self, on: bool) -> None:
        self.asleep = on
        self.avatar.force_sleep = on
        self._refresh()

    def apply_language(self) -> None:
        lang = settings_lang(self.settings.ui_lang)
        self.pause.setToolTip(tr("pause", lang))
        self.pause.setAccessibleName(tr("pause", lang))
        self.mic.setToolTip(tr("mic", lang))
        self.send.setToolTip(tr("send", lang))
        self.stop_button.setToolTip(tr("stop", lang))
        self.settings_button.setToolTip(tr("settings", lang))
        self.close_button.setToolTip(tr("collapse", lang))
        self.mark_button.setToolTip(tr("mark", lang))
        self.attach_button.setToolTip(tr("tray_file", lang))
        self.yes.setText(tr("yes", lang))
        self.no.setText(tr("no", lang))
        self.resume.setText(tr("resume", lang))
        self._refresh()

    # --- App chaqiradigan amallar ----------------------------------------------------------
    def set_state(self, state: str) -> None:
        before, self.state = self.state, state
        if state != "working":
            self.status_text = ""
        if before == "working" and state == "listening" and not self._flash and not self._refused:
            self._start_flash("done", 2.3)
        if state in ("connecting", "working"):
            self._flash, self._refused = "", False
        self._refresh()

    def set_status(self, text: str) -> None:
        self.status_text = text.strip()
        self._refresh()

    def set_mic(self, on: bool) -> None:
        self.mic_on = on
        self.mic.setChecked(on)
        self._refresh()

    def set_message(self, text: str, error: bool = False) -> None:
        text = text.strip()
        now = time.monotonic()
        if text and not error and text == self._last_message and now - self._last_message_at < 8:
            return
        if text:
            self._last_message, self._last_message_at = text, now
        self.message.setText(text if len(text) <= 700 else text[:700] + "...")
        self.message.setStyleSheet(f"color: {RED};" if error else "")
        self.message.setVisible(bool(text))
        if error:
            self._start_flash("error", 4.0)
        if text:
            self._keep_until = time.monotonic() + 5 + len(text) * 0.06 + (4 if error else 0)
            self.view = "card"
        self._refresh()

    def ask(self, reason: str, answer, x=None, y=None) -> None:
        self._answer = answer
        if x is not None and y is not None:
            self._near(int(x), int(y))
        self.confirm_text.setText(f"{tr('confirm_ask', settings_lang(self.settings.ui_lang))}\n{reason[:300]}")
        self.confirm_box.show()
        # Karta kutilmaganda ochiladi: shu lahzada bosilgan sichqoncha tasodifan rozilik bermasin.
        for button in (self.yes, self.no):
            button.setEnabled(False)
        QTimer.singleShot(600, lambda: [b.setEnabled(True) for b in (self.yes, self.no)])
        self.view = "card"
        self.show()
        self.raise_()
        self._refresh()

    def cancel_question(self) -> None:
        self._reply(False, by_user=False)

    def expand(self) -> None:
        """Kartani ochadi va yozish maydoniga fokus beradi."""
        self.view = "card"
        self._keep_until = time.monotonic() + 8     # tizim fokus bermasa ham bosib yozishga ulgursin
        self._refresh()
        self.show()
        self.raise_()
        self.activateWindow()
        desktop.force_foreground(int(self.winId()))
        self.input.setFocus()

    def collapse(self, give_back: bool = True) -> None:
        if self._answer or self.view == "mini":
            return
        self.view = "mini"
        self.input.clearFocus()
        self._refresh()
        if give_back:
            self.closed.emit()

    def has_focus(self) -> bool:
        return self.isActiveWindow()

    def _reply(self, value: bool, by_user: bool = True) -> None:
        answer, self._answer = self._answer, None
        self.confirm_box.hide()
        if answer:
            self._refused = by_user and not value
            self.view = "mini"
            answer(value)
            if by_user:
                self.closed.emit()
        self._refresh()

    def _submit(self) -> None:
        text = self.input.text().strip()
        if text:
            self.input.clear()
            self.message.hide()
            self.view = "mini"
            self._refresh()
            self.submitted.emit(text)

    def _mini_action(self) -> None:
        if self.state == "paused":
            self.resume_clicked.emit()
        else:
            self.mic_toggled.emit(not self.mic_on)

    def _start_flash(self, mood: str, seconds: float) -> None:
        self._flash, self._flash_until = mood, time.monotonic() + seconds

    # --- holatdan ko'rinishga ----------------------------------------------------------------
    @property
    def active(self) -> bool:
        return self.state in ("connecting", "working", "paused") or self.mic_on

    def mood(self) -> str:
        if self._answer:
            return "confirm"
        if self._flash:
            return self._flash
        if self.asleep:
            return "idle"
        if self.state == "paused":
            return "paused"
        if self.state == "connecting":
            return "connecting"
        if self.state == "working":
            return "thinking" if self.status_text == THINKING else "working"
        if self.voice()[1] > 0:
            return "speaking"
        return "listening" if self.mic_on else "idle"

    def _refresh(self) -> None:
        """Holat o'zgardi: yozuvlar, tugmalar va shaklning yangi o'lchami."""
        line = ""
        if self.active:
            lang = settings_lang(self.settings.ui_lang)
            titles = {"connecting": tr("title_connecting", lang), "listening": tr("title_listening", lang),
                      "working": tr("title_working", lang), "paused": tr("title_paused", lang)}
            line = titles.get(self.state, tr("title_listening", lang)) if self.state != "listening" or self.mic_on else ""
            if self.state == "off":
                line = tr("title_listening", lang)
            line = self.status_text or line
        sleep_title = tr("title_sleep", settings_lang(self.settings.ui_lang)) if self.asleep else ""
        self.status.setText(QFontMetricsF(self.status.font()).elidedText(
            tr("need_ok", settings_lang(self.settings.ui_lang)) if self._answer
            else sleep_title or line or tr("done_ready", settings_lang(self.settings.ui_lang)),
            Qt.TextElideMode.ElideRight, 230))
        self.stop_button.setVisible(self.active)
        from .music import player
        singing = bool(player.playing and self.settings.show_equalizer)
        self.card_waves.setVisible(self.mic_on or singing)
        self.resume.setVisible(self.state == "paused" and not self._answer)
        lang = settings_lang(self.settings.ui_lang)
        self.input.setPlaceholderText(tr("ask_mark", lang) if self.mark_ready
                                      else tr("ask_more", lang) if self.state in ("working", "paused")
                                      else tr("ask", lang))
        mini = self.view == "mini"
        text = line
        if text != self._line:
            self._line, self._line_alpha = text, 0.0
        paused = self.state == "paused"
        self.mini_main.setVisible(mini and (paused or self._hover and not self.active))
        kind = "play" if paused else "mic"
        self.mini_main.setIcon(icon(kind, "#ffffff"))
        self.mini_main.setToolTip("Davom etish" if paused else "Ovoz bilan boshqarish")
        self.mini_main.setAccessibleName(self.mini_main.toolTip())
        self.mini_stop.setVisible(mini and self.active)
        self.mini_waves.setVisible(mini and (self.mic_on or singing) and not paused)
        self.clip.setVisible(not mini)
        self._retarget()

    def _slots(self) -> int:
        """Mini ko'rinishda o'ngdagi tugma va to'lqin egallagan joy."""
        width = 0
        for widget in (self.mini_waves, self.mini_main, self.mini_stop):
            if not widget.isHidden():
                width += widget.width() + 4
        return width

    def _line_font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.Medium)
        return font

    def _retarget(self) -> None:
        if self.view == "card":
            self.content.layout().activate()
            height = self.content.layout().heightForWidth(CARD) if self.content.layout().hasHeightForWidth() \
                else self.content.sizeHint().height()
            self.goal = (CARD, max(height, self.content.minimumSizeHint().height()))
            self.content.setFixedHeight(self.goal[1])
            self.avatar_goal = (-CARD / 2 + 42, 35.0, 46.0)
        elif self._line:
            text = QFontMetricsF(self._line_font()).horizontalAdvance(self._line)
            width = min(max(44 + math.ceil(text) + 12 + self._slots(), 150), 380)
            self.goal = (width, 38)
            self.avatar_goal = (-width / 2 + 24, 18.5, 26.0)
        else:
            self.goal = IDLE
            self.avatar_goal = (0.0, IDLE[1] / 2 - 1, 23.0)
        # Oyna avval kattalashadi, kichrayish esa harakat tugagach bo'ladi.
        self._window_height(max(self.goal[1], round(self.h.value)))
        self._mask(True)
        self._fast()

    def _window_height(self, shape: int) -> None:
        if self.height() != shape + GLOW:
            self.setFixedHeight(shape + GLOW)
            self.move(self._left, self._top)

    def _put(self, left: int, top: int | None = None) -> None:
        before = self._docked()
        self._left = left
        if top is not None:
            self._top = top
        self.move(self._left, self._top)
        if before != self._docked():
            self._picture = None
            self.update()

    def _fast(self) -> None:
        if self.isVisible():
            self._pace(16)

    def _pace(self, interval: int) -> None:
        """Harakat paytida aniq va tez, bekor paytda siyrak taymer: noutbuk batareyasini tejaydi."""
        if self.timer.interval() != interval or not self.timer.isActive():
            self.timer.setTimerType(Qt.TimerType.PreciseTimer if interval < 20 else Qt.TimerType.CoarseTimer)
            self.timer.start(interval)

    def _snap(self) -> None:
        """Harakatsiz, darhol yakuniy shaklga o'tadi."""
        for spring, value in zip((self.w, self.h, self.ax, self.ay, self.asize), (*self.goal, *self.avatar_goal)):
            spring.value, spring.speed = float(value), 0.0
        self.fade = 1.0 if self.view == "card" else 0.0
        self._settle()

    def _settle(self) -> None:
        self._window_height(self.goal[1])
        self._layout()
        self._mask(False)
        self.update()

    # --- harakat -------------------------------------------------------------------------------
    def showEvent(self, event) -> None:
        self._clock.restart()
        self._fast()

    def hideEvent(self, event) -> None:
        self.timer.stop()

    def _tick(self) -> None:
        now, dt = time.monotonic(), min(self._clock.restart() / 1000, 0.1)
        cursor = QCursor.pos()
        if cursor != self._cursor:
            self._cursor, self._cursor_time = cursor, now
        if self._flash and now > self._flash_until:
            self._flash = ""
        self._slide_step(now)

        shape = self.shape_rect()
        hover = shape.adjusted(-4, 0, 4, 4).contains(cursor) or self._drag is not None
        if hover != self._hover:
            self._hover = hover
            if hover and self.view == "mini" and not self.active:
                self.avatar.poke()
            self._refresh()
        focused = self.isActiveWindow()
        if self._focused and not focused:           # foydalanuvchi boshqa oynaga o'tdi
            self._keep_until = min(self._keep_until, now + 0.15)
        self._focused = focused
        if self.view == "card" and not self._answer and not hover and now > self._keep_until \
                and not focused and self.state != "paused":
            self.collapse(give_back=False)

        mood = self.mood()
        self.avatar.force_sleep = self.asleep
        self.avatar.set_mood(mood)
        heard, said = self.voice()
        level = said if mood == "speaking" else heard if self.mic_on else 0.0
        eye = QPointF(shape.center().x() + self.ax.value, shape.top() + self.ay.value)
        if self.settings.camera_follow and not self.asleep:
            look = current_look()
        else:
            dx, dy = cursor.x() - eye.x(), cursor.y() - eye.y()
            far = math.hypot(dx, dy)
            reach = math.tanh(far / 260) / far if far > 1 else 0
            look = (dx * reach, dy * reach)
        still = 80.0 if self.asleep else now - self._cursor_time
        self.avatar.step(dt, look, level, still)

        moving = False
        springs = (self.w, self.h, self.ax, self.ay, self.asize)
        for _ in range(3):
            for spring, goal in zip(springs, (*self.goal, *self.avatar_goal)):
                spring.step(goal, dt / 3)
        for spring, goal in zip(springs, (*self.goal, *self.avatar_goal)):
            moving = moving or spring.moving(goal, 0.25)
        opened = self.view == "card"
        fade = min(max(self.fade + dt * (6.5 if opened and self.w.value > CARD * 0.8 else -9), 0), 1) if opened else 0.0
        alpha = min(self._line_alpha + dt * 6, 1.0)
        changed = moving or fade != self.fade or alpha != self._line_alpha
        self.fade, self._line_alpha = fade, alpha
        self.glow.step({"idle": 0.15 if self.avatar.asleep else 0.55, "paused": 0.45, "listening": 0.7 + level * 0.5,
                        "speaking": 0.7 + level * 0.5}.get(mood, 0.95), dt)

        from .music import player
        waves = self.card_waves if opened else self.mini_waves
        if self.settings.show_clock:
            from datetime import datetime
            self.clock.setText(datetime.now().strftime("%H:%M"))
        if player.playing and self.settings.show_equalizer:
            waves.advance(dt, player.level, self.avatar.color, bars=9)
            self.card_waves.advance(dt, player.level, self.avatar.color, bars=9)
        elif self.mic_on:
            waves.advance(dt, level, self.avatar.color)
        if changed or not self._still:
            self._layout()
        if moving:
            self._still = False
            self.update()
        elif not self._still:
            self._still = True
            self._settle()
        elif changed or mood not in ("idle", "paused") or self.glow.moving(0.55, 0.04) and not self.avatar.asleep:
            self.update()
        else:
            self.avatar_view.update()
        lively = moving or mood != "idle" or now - self._cursor_time < 1.0 or self._slide
        self._pace(16 if lively else 90 if self.avatar.asleep else 40)

    _still = True
    _picture: QPixmap | None = None

    def _layout(self) -> None:
        """Bolalar shakl chegarasidan chiqmaydi."""
        w, h, mid = self.w.value, self.h.value, WINDOW / 2
        left = round(mid - w / 2)
        self.avatar_view.place(mid + self.ax.value, self.ay.value, self.asize.value)
        if self.view == "card":
            rect = QRect(left + 1, 0, max(round(w) - 2, 1), max(round(h) - 1, 1))
            self.clip.setGeometry(rect)
            self.content.move(round((rect.width() - CARD) / 2), 0)
            self.veil.alpha = 1 - self.fade
            self.veil.setVisible(self.fade < 1)
            self.veil.setGeometry(self.clip.rect())
            self.veil.raise_()
        else:
            right = round(mid + w / 2) - 6
            for widget in (self.mini_stop, self.mini_main, self.mini_waves):
                if not widget.isHidden():
                    right -= widget.width() + (4 if widget is self.mini_waves else 0)
                    widget.move(right, round((h - widget.height()) / 2) - 1)
                    right -= 2

    def shape_rect(self) -> QRect:
        """Shaklning ekrandagi joyi (yog'dusiz)."""
        w, h = round(self.w.value), round(self.h.value)
        return QRect(self._left + (WINDOW - w) // 2, self._top, w, h)

    def spot(self) -> tuple[int, int, int]:
        """Oynaning chap va tepa chegarasi hamda kengligi."""
        return self._left, self._top, WINDOW

    def _mask(self, moving: bool) -> None:
        """Linux'da shaffof joylar ham bosishni ushlab qoladi, shuning uchun bosiladigan joy shaklga tenglanadi.

        Windows va macOS shaffof nuqtalardagi bosishni o'zi pastdagi ilovaga uzatadi.
        """
        if desktop.IS_LINUX:
            width = max(self.goal[0], round(self.w.value)) if moving else self.goal[0]
            height = max(self.goal[1], round(self.h.value)) if moving else self.goal[1]
            desktop.set_click_area(int(self.winId()), ((WINDOW - width) // 2, 0, width, height),
                                   self.devicePixelRatioF())

    # --- chizish ---------------------------------------------------------------------------------
    def _docked(self) -> bool:
        """Tepa chetiga yopishgan: quloqlar faqat shu holatda chiziladi."""
        return self._top <= self._screens().geometry().top() + 4

    def _outline(self) -> QPainterPath:
        w, h = self.w.value, self.h.value
        left, right = WINDOW / 2 - w / 2, WINDOW / 2 + w / 2
        r = min(h * 0.5, 15 + 11 * min(max((h - 38) / 90, 0), 1))
        if not self._docked():
            path = QPainterPath()
            path.addRoundedRect(QRectF(left, 0.6, w, max(h - 0.6, 1)), r, r)
            return path
        path = QPainterPath(QPointF(left - EAR, 0))
        path.quadTo(QPointF(left, 0), QPointF(left, EAR))
        path.lineTo(left, h - r)
        path.arcTo(QRectF(left, h - 2 * r, 2 * r, 2 * r), 180, 90)
        path.lineTo(right - r, h)
        path.arcTo(QRectF(right - 2 * r, h - 2 * r, 2 * r, 2 * r), 270, 90)
        path.lineTo(right, EAR)
        path.quadTo(QPointF(right, 0), QPointF(right + EAR, 0))
        return path

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        if not self.avatar_view.geometry().contains(event.rect()) or not self._still:
            self._picture = None
            self._paint(p)
            return
        # Faqat avatar qimirladi: fon har safar qaytadan chizilmaydi, protsessor dam oladi.
        if self._picture is None:
            ratio = self.devicePixelRatioF()
            self._picture = QPixmap(math.ceil(self.width() * ratio), math.ceil(self.height() * ratio))
            self._picture.setDevicePixelRatio(ratio)
            self._picture.fill(Qt.GlobalColor.transparent)
            painter = QPainter(self._picture)
            self._paint(painter)
            painter.end()
        p.drawPixmap(0, 0, self._picture)

    def _paint(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path, color = self._outline(), self.avatar.color
        glow = min(max(self.glow.value, 0), 1.2)
        shade = lambda alpha: QColor(color.red(), color.green(), color.blue(), min(round(alpha * glow), 255))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for width, alpha in ((22, 9), (15, 14), (9, 24), (5, 44)):
            p.setPen(QPen(shade(alpha), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                          Qt.PenJoinStyle.RoundJoin))
            p.drawPath(path)
        closed = QPainterPath(path)
        closed.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(shell_fill(self.settings.island_skin)))
        p.drawPath(closed)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self.mood() in ("working", "thinking", "connecting"):    # chegara bo'ylab yuguradigan nur
            sweep = QConicalGradient(QPointF(WINDOW / 2, 0 if self._docked() else self.h.value / 2),
                                     -(self.avatar.time * 150) % 180 + 180)
            bright = color.lighter(135)
            for stop, alpha in ((0.0, 255), (0.09, 130), (0.22, 70), (0.78, 70), (0.93, 110), (1.0, 255)):
                sweep.setColorAt(stop, QColor(bright.red(), bright.green(), bright.blue(), alpha))
            p.setPen(QPen(sweep, 1.7))
        else:
            p.setPen(QPen(shade(170), 1.3))
        p.drawPath(path)
        if self.view == "mini" and self._line:
            self._paint_line(p)

    def _paint_line(self, p: QPainter) -> None:
        w, h = self.w.value, self.h.value
        left = WINDOW / 2 - w / 2 + 44
        room = QRectF(left, 0, w - 44 - self._slots() - 8, h - 2)
        if room.width() < 12:
            return
        p.setFont(self._line_font())
        color = QColor(TEXT if self.active else MUTED)
        color.setAlphaF(self._line_alpha)
        p.setPen(color)
        text = QFontMetricsF(p.font()).elidedText(self._line, Qt.TextElideMode.ElideRight, room.width() + 2)
        p.drawText(room.translated(0, 3 * (1 - self._line_alpha)),
                   int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), text)

    # --- joylashuv -------------------------------------------------------------------------------
    def _screens(self):
        return self._forced_screen or self.screen() or QApplication.primaryScreen()

    def _range(self) -> tuple[int, int, int, int]:
        """Orol markazi turishi mumkin bo'lgan oraliq: karta doim shu monitorga sig'adi."""
        area = self._screens().availableGeometry()
        half = CARD // 2 + EAR
        low, high = area.left() + half, max(area.right() + 1 - half, area.left() + half)
        top, bottom = area.top(), max(area.bottom() + 1 - IDLE[1] - GLOW, area.top())
        return low, high, top, bottom

    def _home(self) -> tuple[int, int]:
        low, high, top, bottom = self._range()
        area = self._screens().geometry()
        x = min(max(area.left() + round(area.width() * self.settings.island_x), low), high)
        y = min(max(area.top() + round(area.height() * self.settings.island_y), top), bottom)
        return x, y

    def place(self) -> None:
        self._slide = None
        cx, cy = self._home()
        self._put(cx - WINDOW // 2, cy)
        self.moved.emit()

    def follow_screen(self, screen) -> None:
        """Faol oyna boshqa monitorga o'tsa, orol ham shu monitorga o'tadi."""
        if self._drag or not screen or self._screens() is screen:
            return
        self._forced_screen = screen
        handle = self.windowHandle()
        if handle:
            handle.setScreen(screen)
        self.place()

    def _slide_to(self, center: int, top: int | None = None) -> None:
        goal_y = self._top if top is None else top
        self._slide = (float(self._left), float(self._top), float(center - WINDOW // 2), float(goal_y), time.monotonic())
        self._fast()

    def _slide_step(self, now: float) -> None:
        if self._slide:
            x0, y0, x1, y1, began = self._slide
            part = min((now - began) / 0.13, 1.0)
            ease = 1 - (1 - part) ** 3
            self._put(round(x0 + (x1 - x0) * ease), round(y0 + (y1 - y0) * ease))
            if part >= 1:
                self._slide = None
                self.moved.emit()
        elif self._away_until and not self._answer and (now > self._away_until and self.state != "working" or self.view == "card"):
            self._away_until = 0.0
            cx, cy = self._home()
            self._slide_to(cx, cy)

    def _near(self, x: int, y: int) -> None:
        """Tasdiq kartasini nishon yoniga olib boradi, tugmani yopib qo'ymaydi."""
        low, high, top, bottom = self._range()
        cx = min(max(x + 80, low), high)
        cy = min(max(y - 40, top), bottom)
        self._slide_to(cx, cy)

    def avoid(self, x: int, y: int) -> bool:
        """(x, y) nuqta orol ostida bo'lsa, u yig'iladi yoki chetga suriladi. Koordinata Qt o'lchovida."""
        margin = 14
        if not self.isVisible():
            return False
        if not self.shape_rect().adjusted(-margin, -margin, margin, margin).contains(QPoint(x, y)):
            return False
        if self.view == "card" and not self._answer:
            self.view = "mini"
            self.input.clearFocus()
            self._refresh()
        self._snap()
        if self.shape_rect().adjusted(-margin, -margin, margin, margin).contains(QPoint(x, y)):
            low, high, top, bottom = self._range()
            corners = ((low, top), (high, top), (low, bottom), (high, bottom))
            cx, cy = max(corners, key=lambda p: (p[0] - x) ** 2 + (p[1] - y) ** 2)
            self._slide_to(cx, cy)
            self._away_until = time.monotonic() + 4
        return True

    # --- sichqoncha va klaviatura -------------------------------------------------------------------
    def eventFilter(self, watched, event) -> bool:
        kind = event.type()
        if kind in (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop) and event.mimeData().hasUrls():
            if kind == QEvent.Type.Drop:
                self.dropEvent(event)
            else:
                event.acceptProposedAction()
            return True
        return super().eventFilter(watched, event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.toLocalFile()]
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self._slide:
            point = event.globalPosition().toPoint()
            self._drag = (point, self._left, self._top)
            self._dragged = False
            self.avatar.poke()

    def mouseMoveEvent(self, event) -> None:
        if self._drag:
            now = event.globalPosition().toPoint()
            dx, dy = now.x() - self._drag[0].x(), now.y() - self._drag[0].y()
            if abs(dx) > 6 or abs(dy) > 6 or self._dragged:
                self._dragged = True
                virt = QApplication.primaryScreen().virtualGeometry()
                half = CARD // 2 + EAR
                low, high = virt.left() + half, max(virt.right() + 1 - half, virt.left() + half)
                top, bottom = virt.top(), max(virt.bottom() + 1 - IDLE[1] - GLOW, virt.top())
                left = min(max(self._drag[1] + dx + WINDOW // 2, low), high) - WINDOW // 2
                self._put(left, min(max(self._drag[2] + dy, top), bottom))
                landed = QApplication.screenAt(QPoint(self._left + WINDOW // 2, self._top + 8))
                if landed:
                    self._forced_screen = landed

    def mouseReleaseEvent(self, event) -> None:
        drag, self._drag = self._drag, None
        if not drag:
            return
        if self._dragged:
            area = self._screens().geometry()
            share_x = (self._left + WINDOW // 2 - area.left()) / max(area.width(), 1)
            share_y = (self._top - area.top()) / max(area.height(), 1)
            self.settings.island_x = 0.5 if abs(share_x - 0.5) < 0.05 else round(share_x, 4)
            self.settings.island_y = 0.0 if share_y < 0.04 else round(min(max(share_y, 0), 0.92), 4)
            self.settings.save()
        elif self.view == "mini":
            self.expand()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            if self.input.text():
                self.input.clear()
            else:
                self.collapse()
            return
        super().keyPressEvent(event)
