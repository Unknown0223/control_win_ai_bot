"""Sozlamalar oynasi: chapda jonli avatar va bo'limlar, o'ngda tanlangan bo'lim."""
from __future__ import annotations

import asyncio
import math
import re
import threading
import time

from PySide6.QtCore import QElapsedTimer, QPoint, QPointF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QCursor, QDesktopServices, QIcon, QKeySequence, QPainter
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QFormLayout, QGridLayout, QHBoxLayout,
                               QKeySequenceEdit, QLabel, QLineEdit, QPlainTextEdit, QProgressBar, QPushButton,
                               QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from . import __version__, desktop
from .audio import AudioError, Microphone, loudness
from .mic_guide import MIC_SETTINGS, SPEECH_SETTINGS, mic_button, microphone_guide, speech_button
from .avatar import COLORS, SHAPES, Avatar
from .config import DEFAULT_HOTKEY, PRESETS, SPEEDS, Settings, data_dir, hotkey_from_qt, hotkey_label
from .i18n import LANGS, color_title, settings_lang, shape_title, speed_title, tr
from .island import Waves
from .style import GREEN, MUTED, RED, TEXT, avatar_pixmap, icon, mark, on_accent


class LiveAvatar(QWidget):
    """Oynadagi katta avatar: kursorga qaraydi, tanlangan shakl va rangni darhol ko'rsatadi."""

    def __init__(self, shape: str, color: str, size: int = 92):
        super().__init__()
        self.avatar, self.size_ = Avatar(shape, color), size
        self.level, self.mood, self.until = 0.0, "idle", 0.0
        self.setFixedSize(round(size * 1.35), round(size * 1.35))
        self._clock = QElapsedTimer()
        self._clock.start()
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self._tick)

    def showEvent(self, event) -> None:
        self._clock.restart()
        self.timer.start()

    def hideEvent(self, event) -> None:
        self.timer.stop()

    def feel(self, mood: str, seconds: float = 2.2) -> None:
        self.mood, self.until = mood, time.monotonic() + seconds

    def _tick(self) -> None:
        if self.mood != "idle" and time.monotonic() > self.until:
            self.mood = "idle"
        self.avatar.set_mood(self.mood)
        middle = self.mapToGlobal(QPoint(self.width() // 2, self.height() // 2))
        dx, dy = QCursor.pos().x() - middle.x(), QCursor.pos().y() - middle.y()
        far = math.hypot(dx, dy)
        reach = math.tanh(far / 240) / far if far > 1 else 0
        self.avatar.step(min(self._clock.restart() / 1000, 0.1), (dx * reach, dy * reach), self.level)
        self.update()

    def mousePressEvent(self, event) -> None:
        self.avatar.poke()

    def paintEvent(self, event) -> None:
        middle = QPointF(self.width() / 2, self.height() / 2)
        self.avatar.paint(QPainter(self), middle.x(), middle.y(), self.size_)


def _note(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setObjectName("note")
    return _wide(label)


def _wide(label: QLabel) -> QLabel:
    """Matn mavjud kenglikni to'liq egallab, qatorlarga bo'linadi."""
    label.setWordWrap(True)
    policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
    policy.setHeightForWidth(True)
    label.setSizePolicy(policy)
    return label


class SettingsDialog(QDialog):
    tested = Signal(bool, str)
    examined = Signal(str)
    heard = Signal(float)

    PAGES = (("ai", "page_ai"), ("look", "page_look"), ("control", "page_control"), ("mic", "page_mic"),
             ("person", "page_person"))

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._lang_choice = settings.ui_lang if settings.ui_lang in LANGS else "auto"
        self.lang = settings_lang(self._lang_choice)
        self.setWindowTitle(tr("settings_title", self.lang))
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowTitleHint
                            | Qt.WindowType.WindowSystemMenuHint | Qt.WindowType.WindowMinimizeButtonHint
                            | Qt.WindowType.WindowCloseButtonHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedSize(740, 620)
        self._current = settings.provider
        self._keys, self._models = dict(settings.keys), dict(settings.models)
        self._urls, self._coords = dict(settings.base_urls), dict(settings.coords)
        self._shape, self._color = settings.avatar_shape, settings.avatar_color
        self._prints = [item for item in (settings.voice_prints or []) if item]
        self._microphone: Microphone | None = None
        self._enroll_mic: Microphone | None = None
        self._enroll_chunks: list[bytes] = []
        self._enroll_capture = None
        self._enroll_step = 0
        self._enroll_timer = QTimer(self, interval=50)
        self._enroll_timer.timeout.connect(self._enroll_tick)

        self.preview = LiveAvatar(self._shape, self._color)
        side = QVBoxLayout()
        side.setContentsMargins(14, 14, 14, 16)
        side.setSpacing(4)
        side.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignHCenter)
        side.addSpacing(8)
        self.pages = QStackedWidget()
        self.menu = QButtonGroup(self)
        self.menu_buttons = []
        for i, (kind, title) in enumerate(self.PAGES):
            button = QPushButton(tr(title, self.lang))
            self.menu_buttons.append(button)
            button.setObjectName("menu")
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setIcon(icon(kind))
            button.setIconSize(QSize(18, 18))
            self.menu.addButton(button, i)
            side.addWidget(button)
        side.addStretch(1)
        version = _note(f"Control Win {__version__}")
        version.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        side.addWidget(version)
        panel = QWidget()
        panel.setObjectName("side")
        panel.setFixedWidth(196)
        panel.setLayout(side)

        for build in (self._page_ai, self._page_look, self._page_control, self._page_voice, self._page_person):
            self.pages.addWidget(build())
        self.menu.idClicked.connect(self.pages.setCurrentIndex)
        self.menu.button(0).setChecked(True)

        self.save_button, self.cancel_button = QPushButton(tr("save", self.lang)), QPushButton(tr("cancel", self.lang))
        self.min_button = QPushButton("—")
        self.min_button.setAutoDefault(False)
        self.min_button.setFixedWidth(36)
        self.min_button.clicked.connect(self.showMinimized)
        self.save_button.setObjectName("primary")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._save)
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(self.min_button)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.save_button)
        right = QVBoxLayout()
        right.setContentsMargins(26, 22, 24, 18)
        right.addWidget(self.pages, 1)
        right.addLayout(buttons)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(panel)
        layout.addLayout(right, 1)

        self._style()
        self.provider.currentIndexChanged.connect(self._switch)
        self.tested.connect(self._show_result)
        self.heard.connect(self._voice_level)
        if not settings.ready():
            self.key.setFocus()
        self.finished.connect(lambda: (self._stop_microphone(), self._stop_enroll()))
        self._show()

    # --- bo'limlar -----------------------------------------------------------------------
    def _page(self, title: str, note: str = "") -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        body = QVBoxLayout(page)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(12)
        head = QLabel(title)
        head.setObjectName("head")
        body.addWidget(head)
        if note:
            body.addWidget(_note(note))
        return page, body

    @staticmethod
    def _form() -> QFormLayout:
        form = QFormLayout()
        form.setVerticalSpacing(11)
        form.setHorizontalSpacing(16)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        return form

    def _page_ai(self) -> QWidget:
        page, body = self._page(tr("page_ai", self.lang), tr("ai_note", self.lang))
        self.head_ai, self.note_ai = page.findChild(QLabel, "head"), body.itemAt(1).widget()
        self.provider = QComboBox()
        for name, preset in PRESETS.items():
            self.provider.addItem(preset["title"], name)
        self.provider.setCurrentIndex(list(PRESETS).index(self.settings.provider))
        self.note = _note()
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText(tr("key_placeholder", self.lang))
        self.get_key, self.test = QPushButton(tr("get_key", self.lang)), QPushButton(tr("test", self.lang))
        for button in (self.get_key, self.test):
            button.setAutoDefault(False)
        self.get_key.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(PRESETS[self._current]["key_url"])))
        self.test.clicked.connect(self._test)
        self.result = _wide(QLabel())
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        self.model, self.url = QLineEdit(), QLineEdit()
        self.coords = QComboBox()
        self.coords.addItem(tr("coords_norm", self.lang), "norm")
        self.coords.addItem(tr("coords_pixel", self.lang), "pixel")
        self.fallback = QCheckBox(tr("fallback", self.lang))
        self.fallback.setChecked(self.settings.fallback)

        form = self.form = self._form()
        form.addRow(tr("ai_model", self.lang), self.provider)
        form.addRow("", self.note)
        form.addRow(tr("api_key", self.lang), self.key)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.get_key)
        row.addWidget(self.test)
        row.addStretch(1)
        form.addRow("", row)
        form.addRow("", self.result)
        form.addRow(tr("model_name", self.lang), self.model)
        form.addRow(tr("api_url", self.lang), self.url)
        form.addRow(tr("coords", self.lang), self.coords)
        form.addRow("", self.fallback)
        body.addLayout(form)
        body.addStretch(1)
        return page

    def _page_look(self) -> QWidget:
        page, body = self._page(tr("page_look", self.lang), tr("look_note", self.lang))
        self.head_look, self.note_look = page.findChild(QLabel, "head"), body.itemAt(1).widget()
        lang_row = self._form()
        self.ui_lang = QComboBox()
        self.ui_lang.addItem(tr("lang_auto", self.lang), "auto")
        self.ui_lang.addItem("O'zbekcha", "uz")
        self.ui_lang.addItem("Русский", "ru")
        self.ui_lang.addItem("English", "en")
        index = max(self.ui_lang.findData(self._lang_choice), 0)
        self.ui_lang.setCurrentIndex(index)
        self.ui_lang.currentIndexChanged.connect(self._lang_changed)
        lang_row.addRow(tr("ui_lang", self.lang), self.ui_lang)
        self.lang_form = lang_row
        body.addLayout(lang_row)
        shapes = QGridLayout()
        shapes.setSpacing(8)
        self.shapes = QButtonGroup(self)
        for i, (name, (title, *_)) in enumerate(SHAPES.items()):
            button = QToolButton()
            button.setObjectName("shape")
            button.setCheckable(True)
            button.setChecked(name == self._shape)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setText(shape_title(name, self.lang))
            button.setIconSize(QSize(46, 46))
            button.setFixedSize(112, 84)
            button.setProperty("name", name)
            self.shapes.addButton(button, i)
            shapes.addWidget(button, i // 4, i % 4)
        self.shapes.buttonClicked.connect(lambda b: self._look(b.property("name"), self._color))
        body.addLayout(shapes)

        colors = QHBoxLayout()
        colors.setSpacing(10)
        self.colors = QButtonGroup(self)
        for value, title in COLORS.items():
            button = QToolButton()
            button.setCheckable(True)
            button.setChecked(value == self._color)
            button.setFixedSize(34, 34)
            title = color_title(value, self.lang)
            button.setToolTip(title)
            button.setAccessibleName(title)
            button.setProperty("name", value)
            button.setStyleSheet(f"QToolButton {{ background: {value}; border: 3px solid #14171e; border-radius: 17px; }}"
                                 f"QToolButton:checked, QToolButton:focus {{ border-color: {TEXT}; }}")
            self.colors.addButton(button)
            colors.addWidget(button)
        colors.addStretch(1)
        self.colors.buttonClicked.connect(lambda b: self._look(self._shape, b.property("name")))
        body.addSpacing(4)
        body.addLayout(colors)
        self.fullscreen = QCheckBox(tr("fullscreen", self.lang))
        self.fullscreen.setChecked(self.settings.hide_fullscreen)
        self.fullscreen.setVisible(desktop.IS_WIN)
        body.addSpacing(6)
        body.addWidget(self.fullscreen)
        skins = QHBoxLayout()
        skins.setSpacing(8)
        self.skins = QButtonGroup(self)
        self._skin = self.settings.island_skin
        for name in ("qora", "oq", "shisha", "tun"):
            button = QPushButton(tr("skin_" + name, self.lang))
            button.setCheckable(True)
            button.setChecked(name == self._skin)
            button.setProperty("name", name)
            self.skins.addButton(button)
            skins.addWidget(button)
        self.skins.buttonClicked.connect(lambda b: setattr(self, "_skin", b.property("name")))
        body.addLayout(skins)
        self.clock = QCheckBox(tr("show_clock", self.lang))
        self.clock.setChecked(self.settings.show_clock)
        self.equalizer = QCheckBox(tr("show_equalizer", self.lang))
        self.equalizer.setChecked(self.settings.show_equalizer)
        body.addWidget(self.clock)
        body.addWidget(self.equalizer)
        self.drag_note = _note(tr("drag_note", self.lang))
        body.addWidget(self.drag_note)
        body.addStretch(1)
        self._shape_icons()
        return page

    def _page_control(self) -> QWidget:
        page, body = self._page(tr("page_control", self.lang))
        self.head_control = page.findChild(QLabel, "head")
        speeds = QHBoxLayout()
        speeds.setSpacing(6)
        self.speeds = QButtonGroup(self)
        for name, title in SPEEDS.items():
            button = QPushButton(speed_title(name, self.lang))
            button.setObjectName("choice")
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setChecked(name == self.settings.speed)
            button.setProperty("name", name)
            self.speeds.addButton(button)
            speeds.addWidget(button, 1)
        self.hotkey = QKeySequenceEdit(QKeySequence(hotkey_label(self.settings.hotkey).replace("Win", "Meta")))
        self.hotkey.setMaximumSequenceLength(1)
        self.hotkey.setClearButtonEnabled(True)
        self.hotkey_note = _note()
        self.hotkey.keySequenceChanged.connect(lambda: self._hotkey_changed())
        self.confirm = QCheckBox(tr("confirm", self.lang))
        self.confirm.setChecked(self.settings.confirm_risky)
        self.dry_run = QCheckBox(tr("dry_run", self.lang))
        self.dry_run.setChecked(self.settings.dry_run)
        self.guide_mode = QCheckBox(tr("guide_mode", self.lang))
        self.guide_mode.setChecked(self.settings.guide_mode)
        self.autostart = QCheckBox(tr("autostart", self.lang))
        self.autostart.setChecked(desktop.autostart())
        self.autostart.setVisible(desktop.can_autostart())
        form = self._form()
        form.addRow(tr("speed", self.lang), speeds)
        form.addRow(tr("hotkey", self.lang), self.hotkey)
        form.addRow("", self.hotkey_note)
        self.control_form = form
        speed_item = form.itemAt(0, QFormLayout.ItemRole.LabelRole)
        self.speed_label = speed_item.widget() if speed_item else None
        body.addLayout(form)
        body.addWidget(self.confirm)
        body.addWidget(self.dry_run)
        body.addWidget(self.guide_mode)
        body.addWidget(self.autostart)
        body.addSpacing(6)
        self.control_note = _note(tr("control_note", self.lang))
        body.addWidget(self.control_note)
        body.addStretch(1)
        self._hotkey_changed()
        return page

    def _page_voice(self) -> QWidget:
        page, body = self._page(tr("page_mic", self.lang))
        self.head_mic = page.findChild(QLabel, "head")
        self.voice = QCheckBox(tr("voice_reply", self.lang))
        self.phones = QCheckBox(tr("phones", self.lang))
        self.wake = QCheckBox(tr("wake", self.lang))
        self.voice_lock = QCheckBox(tr("voice_lock", self.lang))
        self.camera_follow = QCheckBox(tr("camera_follow", self.lang))
        self.voice_lock.setChecked(self.settings.voice_lock)
        self.camera_follow.setChecked(self.settings.camera_follow)
        self.wake_name = QLineEdit(self.settings.wake_name)
        self.wake_name.setPlaceholderText("Yordamchi")
        self.voice.setChecked(self.settings.voice_reply)
        self.phones.setChecked(self.settings.headphones)
        self.wake.setChecked(self.settings.wake_listen)
        body.addWidget(self.voice)
        body.addWidget(self.phones)
        body.addWidget(self.wake)
        body.addWidget(self.voice_lock)
        body.addWidget(self.camera_follow)
        self.enroll = QPushButton(tr("enroll_voice", self.lang))
        self.enroll.setAutoDefault(False)
        self.enroll.clicked.connect(self._enroll_voice)
        body.addWidget(self.enroll)
        self.enroll_prompt = _note("")
        self.enroll_prompt.hide()
        body.addWidget(self.enroll_prompt)
        self.enroll_bar = QProgressBar()
        self.enroll_bar.setRange(0, 100)
        self.enroll_bar.setValue(0)
        self.enroll_bar.setTextVisible(True)
        self.enroll_bar.hide()
        body.addWidget(self.enroll_bar)
        form = self._form()
        form.addRow(tr("wake_name", self.lang), self.wake_name)
        self.voice_form = form
        body.addLayout(form)
        self.wake_note = _note(tr("wake_note", self.lang))
        body.addWidget(self.wake_note)
        self.mic_guide = _note(microphone_guide())
        self.mic_settings = QPushButton(mic_button())
        self.mic_settings.setAutoDefault(False)
        self.mic_settings.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(MIC_SETTINGS)))
        self.speech_settings = QPushButton(speech_button())
        self.speech_settings.setAutoDefault(False)
        self.speech_settings.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(SPEECH_SETTINGS)))
        body.addWidget(self.mic_guide)
        mic_row = QHBoxLayout()
        mic_row.setSpacing(8)
        mic_row.addWidget(self.mic_settings)
        mic_row.addWidget(self.speech_settings)
        mic_row.addStretch(1)
        body.addLayout(mic_row)
        body.addSpacing(8)
        self.mic_test = QPushButton(tr("mic_test", self.lang))
        self.mic_test.setIcon(icon("mic"))
        self.mic_test.setCheckable(True)
        self.mic_test.setAutoDefault(False)
        self.mic_test.clicked.connect(self._toggle_microphone)
        self.waves = Waves()
        self.waves.hide()
        self.mic_note = _note(tr("mic_note", self.lang))
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.mic_test)
        row.addWidget(self.waves)
        row.addStretch(1)
        body.addLayout(row)
        body.addWidget(self.mic_note)
        body.addStretch(1)
        return page

    def _page_person(self) -> QWidget:
        page, body = self._page(tr("page_person", self.lang), tr("person_note", self.lang))
        self.head_person, self.note_person = page.findChild(QLabel, "head"), body.itemAt(1).widget()
        self.custom = QPlainTextEdit(self.settings.custom_instructions)
        self.custom.setPlaceholderText(tr("person_placeholder", self.lang))
        self.custom.setFixedHeight(120)
        self.log = QCheckBox(tr("save_log", self.lang))
        self.log.setChecked(self.settings.save_log)
        folder = QPushButton(tr("open_folder", self.lang))
        self.folder_button = folder
        folder.setAutoDefault(False)
        folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(data_dir()))))
        self.examine = QPushButton(tr("diag", self.lang))
        self.examine.setAutoDefault(False)
        self.examine.setToolTip(tr("diag_tip", self.lang))
        self.examine.clicked.connect(self._examine)
        self.examined.connect(self._show_report)
        body.addWidget(self.custom)
        body.addWidget(self.log)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.examine)
        row.addWidget(folder)
        row.addStretch(1)
        body.addLayout(row)
        body.addStretch(1)
        return page

    # --- ko'rinish --------------------------------------------------------------------------
    def _style(self) -> None:
        accent = self._color
        tick = mark("belgi", on_accent(accent), [(11, 24), (19, 32), (34, 14)])
        arrow = mark("strelka", "#c9ced8", [(10, 17), (22, 29), (34, 17)])
        self.setStyleSheet(f"""
            QDialog {{ background: #14171e; }}
            #side {{ background: #0b0d12; }}
            QLabel, QCheckBox {{ color: {TEXT}; font-size: 13px; }}
            QCheckBox {{ spacing: 9px; padding: 2px 0; }}
            #head {{ font-size: 19px; font-weight: 600; }}
            #note {{ color: {MUTED}; font-size: 12px; }}
            QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid #5a6274; border-radius: 5px;
                background: #20242e; }}
            QCheckBox::indicator:checked {{ background: {accent}; border-color: {accent}; image: url({tick}); }}
            QCheckBox::indicator:focus {{ border-color: {TEXT}; }}
            QLineEdit, QPlainTextEdit, QComboBox, QKeySequenceEdit QLineEdit {{ background: #20242e; color: {TEXT};
                border: 1px solid #343a48; border-radius: 9px; padding: 7px 10px; font-size: 13px;
                selection-background-color: {accent}; selection-color: {on_accent(accent)}; }}
            QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border-color: {accent}; }}
            QComboBox::drop-down {{ border: none; width: 28px; }}
            QComboBox::down-arrow {{ image: url({arrow}); width: 13px; height: 13px; }}
            QComboBox QAbstractItemView {{ background: #20242e; color: {TEXT}; border: 1px solid #343a48;
                selection-background-color: {accent}; selection-color: {on_accent(accent)}; outline: none; }}
            QPushButton {{ background: #262b37; color: {TEXT}; border: 1px solid #343a48; border-radius: 9px;
                           padding: 7px 15px; font-size: 13px; }}
            QPushButton:hover, QPushButton:focus {{ border-color: {TEXT}; }}
            QPushButton:disabled {{ color: {MUTED}; }}
            QPushButton:checked {{ background: {accent}; border-color: {accent}; color: {on_accent(accent)}; }}
            #menu {{ background: transparent; border-color: transparent; text-align: left; padding: 9px 12px; }}
            #menu:hover, #menu:focus {{ background: #181c25; }}
            #menu:checked {{ background: #232835; color: {TEXT}; border-color: transparent; font-weight: 600; }}
            #shape {{ background: #1b1f28; color: {MUTED}; border: 2px solid transparent; border-radius: 13px;
                      font-size: 12px; padding: 6px 0 4px 0; }}
            #shape:hover {{ background: #232835; }}
            #shape:checked, #shape:focus {{ border-color: {accent}; color: {TEXT}; }}
            #primary {{ background: {accent}; color: {on_accent(accent)}; font-weight: 600; border-color: {accent}; }}
            #primary:hover, #primary:focus {{ border-color: {TEXT}; }}
        """)

    def _shape_icons(self) -> None:
        for button in self.shapes.buttons():
            button.setIcon(QIcon(avatar_pixmap(button.property("name"), self._color, 138, scale=0.84)))

    def _look(self, shape: str, color: str) -> None:
        recolored = color != self._color
        self._shape, self._color = shape, color
        self.preview.avatar.set_look(shape, color)
        self.preview.avatar.poke()
        if recolored:
            self._shape_icons()
            self._style()

    # --- tugma va mikrofon ---------------------------------------------------------------------
    def _hotkey(self) -> str:
        return hotkey_from_qt(self.hotkey.keySequence().toString(QKeySequence.SequenceFormat.PortableText))

    def _hotkey_changed(self) -> None:
        good = self._hotkey()
        empty = self.hotkey.keySequence().isEmpty()
        self.hotkey_note.setText(tr("hotkey_ok", self.lang) if good else
                                 tr("hotkey_empty", self.lang, hotkey=hotkey_label(DEFAULT_HOTKEY)) if empty else
                                 tr("hotkey_bad", self.lang))

    def _enroll_voice(self) -> None:
        from .voice_enroll import PhraseCapture, prompts
        self._stop_enroll()
        self._stop_microphone()
        self._enroll_lines = prompts(self.lang)
        self._enroll_step = 0
        self._enroll_backup = list(self._prints)
        self._prints = []
        self.enroll.setEnabled(False)
        self.enroll_prompt.show()
        self.enroll_bar.show()
        self._start_enroll_phrase()

    def _start_enroll_phrase(self) -> None:
        from .voice_enroll import PhraseCapture
        line = self._enroll_lines[self._enroll_step]
        total = len(self._enroll_lines)
        self.enroll_prompt.setText(tr("enroll_read", self.lang, n=self._enroll_step + 1, total=total, text=line))
        self.enroll_bar.setValue(0)
        self.mic_note.setText(tr("enroll_wait", self.lang))
        self._enroll_chunks = []
        self._enroll_capture = PhraseCapture()
        microphone = Microphone(self._enroll_chunks.append)
        try:
            microphone.start()
        except AudioError:
            self._finish_enroll(False)
            return
        self._enroll_mic = microphone
        self.preview.feel("listening", 3)
        self._enroll_timer.start()

    def _enroll_tick(self) -> None:
        from .voice_id import embed
        capture = self._enroll_capture
        if capture is None:
            return
        while self._enroll_chunks:
            capture.feed(self._enroll_chunks.pop(0))
        self.enroll_bar.setValue(capture.progress)
        if capture.too_short:
            self.mic_note.setText(tr("enroll_short", self.lang))
            self._restart_enroll_phrase()
            return
        if capture.timed_out:
            self._finish_enroll(False)
            return
        pcm = capture.utterance
        if not pcm:
            return
        print_ = embed(pcm)
        if not print_:
            self.mic_note.setText(tr("enroll_short", self.lang))
            self._restart_enroll_phrase()
            return
        self._prints.append(print_)
        self._enroll_step += 1
        if self._enroll_step >= len(self._enroll_lines):
            self._finish_enroll(True)
            return
        self._restart_enroll_phrase()

    def _restart_enroll_phrase(self) -> None:
        self._enroll_timer.stop()
        if self._enroll_mic:
            self._enroll_mic.stop()
            self._enroll_mic = None
        self._start_enroll_phrase()

    def _stop_enroll(self) -> None:
        self._enroll_timer.stop()
        if self._enroll_mic:
            self._enroll_mic.stop()
            self._enroll_mic = None
        self._enroll_capture = None
        self._enroll_chunks = []

    def _finish_enroll(self, ok: bool) -> None:
        self._stop_enroll()
        self.enroll.setEnabled(True)
        self.enroll_bar.setValue(100 if ok else 0)
        if ok:
            self._prints = self._prints[-4:]
            self.voice_lock.setChecked(True)
            self.enroll_prompt.setText(tr("enroll_done", self.lang))
            self.mic_note.setText(tr("enroll_done", self.lang))
        else:
            self._prints = list(getattr(self, "_enroll_backup", self._prints))
            self.enroll_prompt.hide()
            self.enroll_bar.hide()
            self.mic_note.setText(tr("enroll_fail", self.lang))

    def _toggle_microphone(self, on: bool) -> None:
        self._stop_microphone()
        if not on:
            return
        microphone = Microphone(lambda chunk: self.heard.emit(loudness(chunk)))
        try:
            microphone.start()
        except AudioError as error:
            self.mic_note.setText(str(error))
            self.preview.feel("error")
            self.mic_test.setChecked(False)
            return
        self._microphone = microphone
        self.mic_test.setText("To'xtatish")
        self.waves.show()

    def _stop_microphone(self) -> None:
        if self._microphone:
            self._microphone.stop()
            self._microphone = None
        self.mic_test.setText("Mikrofonni sinash")
        self.mic_test.setChecked(False)
        self.waves.hide()
        self.preview.level = 0.0

    def _voice_level(self, level: float) -> None:
        if self._microphone:
            self.preview.level = level
            self.preview.feel("listening", 0.5)
            self.waves.advance(0.1, level, QColor(self._color))

    # --- provayder --------------------------------------------------------------------------------
    def _store(self) -> None:
        name = self._current
        self._keys[Settings.key_group(name)] = re.sub(r"\s+", "", self.key.text())
        self._models[name] = "" if self.model.text().strip() == PRESETS[name]["model"] else self.model.text().strip()
        self._urls[name] = "" if self.url.text().strip() == PRESETS[name]["base_url"] else self.url.text().strip()
        self._coords[name] = "" if self.coords.currentData() == PRESETS[name]["coords"] else self.coords.currentData()

    def _show(self) -> None:
        name, preset = self._current, PRESETS[self._current]
        self.note.setText(preset["note"])
        self.key.setText(self._keys.get(Settings.key_group(name), ""))
        self.model.setText(self._models.get(name) or preset["model"])
        self.url.setText(self._urls.get(name) or preset["base_url"])
        self.coords.setCurrentIndex(self.coords.findData(self._coords.get(name) or preset["coords"]))
        self.get_key.setVisible(bool(preset["key_url"]))
        for widget in (self.url, self.coords):
            self.form.setRowVisible(widget, name == "custom")
        self.form.setRowVisible(self.fallback, preset["engine"] == "live")
        self.form.setRowVisible(self.result, False)

    def _switch(self) -> None:
        self._store()
        self._current = self.provider.currentData()
        self._show()

    def _draft(self) -> Settings:
        self._store()
        clean = lambda d: {k: v for k, v in d.items() if v}
        values = dict(self.settings.__dict__)
        values.update(provider=self._current, keys=clean(self._keys), models=clean(self._models),
                      base_urls=clean(self._urls), coords=clean(self._coords),
                      speed=self.speeds.checkedButton().property("name"), hotkey=self._hotkey() or DEFAULT_HOTKEY,
                      voice_reply=self.voice.isChecked(), headphones=self.phones.isChecked(),
                      confirm_risky=self.confirm.isChecked(), dry_run=self.dry_run.isChecked(),
                      guide_mode=self.guide_mode.isChecked(),
                      fallback=self.fallback.isChecked(),
                      save_log=self.log.isChecked(), custom_instructions=self.custom.toPlainText().strip(),
                      avatar_shape=self._shape, avatar_color=self._color, hide_fullscreen=self.fullscreen.isChecked(),
                      island_skin=self._skin, show_clock=self.clock.isChecked(),
                      show_equalizer=self.equalizer.isChecked(),
                      wake_listen=self.wake.isChecked(),
                      wake_name=(self.wake_name.text().strip() or "Yordamchi")[:40],
                      ui_lang=self.ui_lang.currentData() or "auto",
                      voice_lock=self.voice_lock.isChecked(),
                      camera_follow=self.camera_follow.isChecked(),
                      voice_prints=list(self._prints))
        return Settings(**values)

    def _lang_changed(self) -> None:
        self._lang_choice = self.ui_lang.currentData() or "auto"
        self.lang = settings_lang(self._lang_choice)
        self._retranslate()

    def _retranslate(self) -> None:
        lang = self.lang
        self.setWindowTitle(tr("settings_title", lang))
        for button, (_kind, key) in zip(self.menu_buttons, self.PAGES):
            button.setText(tr(key, lang))
        self.save_button.setText(tr("save", lang))
        self.cancel_button.setText(tr("cancel", lang))
        self.head_ai.setText(tr("page_ai", lang))
        self.note_ai.setText(tr("ai_note", lang))
        self.key.setPlaceholderText(tr("key_placeholder", lang))
        self.get_key.setText(tr("get_key", lang))
        self.test.setText(tr("test", lang))
        self.fallback.setText(tr("fallback", lang))
        self.coords.setItemText(0, tr("coords_norm", lang))
        self.coords.setItemText(1, tr("coords_pixel", lang))
        for field, key in ((self.provider, "ai_model"), (self.key, "api_key"), (self.model, "model_name"),
                           (self.url, "api_url"), (self.coords, "coords")):
            label = self.form.labelForField(field)
            if label:
                label.setText(tr(key, lang))
        self.head_look.setText(tr("page_look", lang))
        self.note_look.setText(tr("look_note", lang))
        self.ui_lang.setItemText(0, tr("lang_auto", lang))
        label = self.lang_form.labelForField(self.ui_lang)
        if label:
            label.setText(tr("ui_lang", lang))
        for button in self.shapes.buttons():
            button.setText(shape_title(button.property("name"), lang))
        for button in self.colors.buttons():
            title = color_title(button.property("name"), lang)
            button.setToolTip(title)
            button.setAccessibleName(title)
        self.fullscreen.setText(tr("fullscreen", lang))
        self.drag_note.setText(tr("drag_note", lang))
        self.head_control.setText(tr("page_control", lang))
        for button in self.speeds.buttons():
            button.setText(speed_title(button.property("name"), lang))
        for field, key in ((self.hotkey, "hotkey"),):
            label = self.control_form.labelForField(field)
            if label:
                label.setText(tr(key, lang))
        if self.speed_label:
            self.speed_label.setText(tr("speed", lang))
        self.confirm.setText(tr("confirm", lang))
        self.dry_run.setText(tr("dry_run", lang))
        self.guide_mode.setText(tr("guide_mode", lang))
        self.autostart.setText(tr("autostart", lang))
        self.control_note.setText(tr("control_note", lang))
        self.head_mic.setText(tr("page_mic", lang))
        self.voice.setText(tr("voice_reply", lang))
        self.phones.setText(tr("phones", lang))
        self.wake.setText(tr("wake", lang))
        self.voice_lock.setText(tr("voice_lock", lang))
        self.camera_follow.setText(tr("camera_follow", lang))
        self.enroll.setText(tr("enroll_voice", lang))
        if self.enroll_prompt.isVisible() and not self.enroll.isEnabled():
            from .voice_enroll import prompts
            lines = prompts(lang)
            if self._enroll_step < len(lines):
                self.enroll_prompt.setText(tr("enroll_read", lang, n=self._enroll_step + 1,
                                              total=len(lines), text=lines[self._enroll_step]))
        wake_label = self.voice_form.labelForField(self.wake_name)
        if wake_label:
            wake_label.setText(tr("wake_name", lang))
        self.wake_note.setText(tr("wake_note", lang))
        self.mic_test.setText(tr("mic_test", lang))
        self.mic_note.setText(tr("mic_note", lang))
        self.head_person.setText(tr("page_person", lang))
        self.note_person.setText(tr("person_note", lang))
        self.custom.setPlaceholderText(tr("person_placeholder", lang))
        self.log.setText(tr("save_log", lang))
        self.folder_button.setText(tr("open_folder", lang))
        self.examine.setText(tr("diag", lang))
        self.examine.setToolTip(tr("diag_tip", lang))
        self._hotkey_changed()

    def _test(self) -> None:
        draft = self._draft()
        if not draft.ready():
            self._show_result(False, tr("need_key", self.lang))
            return
        self.test.setEnabled(False)
        self.test.setText(tr("testing", self.lang))
        self.preview.feel("connecting", 90)

        def work():
            try:
                asyncio.run(check_provider(draft))
                self.tested.emit(True, tr("key_ok", self.lang))
            except Exception as error:      # har qanday xato foydalanuvchiga ko'rsatiladi
                self.tested.emit(False, str(error) or type(error).__name__)
        threading.Thread(target=work, daemon=True).start()

    def _examine(self) -> None:
        from .diag import save_report
        self.examine.setEnabled(False)
        self.examine.setText(tr("testing", self.lang))
        self.preview.feel("thinking", 60)
        threading.Thread(target=lambda: self.examined.emit(save_report()), daemon=True).start()

    def _show_report(self, path: str) -> None:
        self.examine.setEnabled(True)
        self.examine.setText(tr("diag", self.lang))
        self.preview.feel("done")
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _show_result(self, ok: bool, text: str) -> None:
        self.test.setEnabled(True)
        self.test.setText(tr("test", self.lang))
        self.result.setText(text)
        self.result.setStyleSheet(f"color: {GREEN if ok else RED};")
        self.form.setRowVisible(self.result, True)
        self.preview.feel("done" if ok else "error", 2.6)

    def _save(self) -> None:
        for name, value in self._draft().__dict__.items():
            setattr(self.settings, name, value)
        self.settings.save()
        try:
            desktop.set_autostart(self.autostart.isChecked())
        except OSError:         # tashkilot siyosati taqiqlagan bo'lishi mumkin: qolgan sozlamalar saqlandi
            pass
        self.accept()


async def check_provider(settings: Settings) -> None:
    """Bitta haqiqiy so'rov: kalit, model nomi, rasm va amal chaqirish birga sinaladi."""
    from .engine_live import test_live
    from .providers import make_provider
    from .screen import Frame
    preset = settings.preset()
    if preset["engine"] == "live":
        await test_live(settings, preset)
        return
    import numpy as np
    from PIL import Image
    image = Image.new("RGB", (320, 200), "#3366cc")
    provider = make_provider(preset, "Call the done tool with summary 'ok'.")
    try:
        provider.add_user("Test. Call done.", Frame(image, 0, 0, 320, 200, np.zeros((1, 1))))
        await asyncio.wait_for(provider.ask(), 60)
    finally:
        await provider.close()
