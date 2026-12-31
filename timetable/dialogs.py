"""Agenda editor and settings windows. These are normal windows, so they are clickable."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
    QApplication, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSlider, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from .agenda import format_short, parse_agenda
from .screens import screen_key
from .ride_audio import Pack, pack_dir
from .sessions import PALETTE, format_tasks, parse_tasks
from .settings import Settings
from .yamanote import STATIONS


class SessionDialog(QDialog):
    """Pick, create and edit sessions. Every edit is applied to the running timer straight away.

    This window only shows things and emits signals; the controller owns the data.
    """

    switch_requested = Signal(str)
    new_requested = Signal()
    duplicate_requested = Signal()
    rename_requested = Signal()
    delete_requested = Signal()
    agenda_changed = Signal(str)
    tasks_changed = Signal(str)
    color_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Sessions")
        self.resize(560, 560)

        self.combo = QComboBox()
        new, dup = QPushButton("New"), QPushButton("Duplicate")
        ren, dele = QPushButton("Rename"), QPushButton("Delete")
        top = QHBoxLayout()
        top.addWidget(QLabel("Choose your session"))
        top.addWidget(self.combo, 1)
        for b in (new, dup, ren, dele):
            top.addWidget(b)

        # colour swatches: pick this session's colour (shown on the HUD and in Stats)
        self.swatches: dict[str, QPushButton] = {}
        swatch_row = QHBoxLayout()
        swatch_row.addWidget(QLabel("Colour"))
        for hex_ in PALETTE:
            b = QPushButton()
            b.setCheckable(True)
            b.setFixedSize(26, 26)
            b.setToolTip(hex_)
            b.setStyleSheet(
                f"QPushButton {{ background: {hex_}; border: 2px solid transparent; border-radius: 13px; padding: 0; }}"
                "QPushButton:checked { border: 2px solid #e8eef6; }"
                "QPushButton:hover { border: 2px solid #8a98ac; }")
            b.clicked.connect(lambda _=False, c=hex_: self.color_changed.emit(c))
            self.swatches[hex_] = b
            swatch_row.addWidget(b)
        swatch_row.addStretch(1)

        mono = QFont("Cascadia Mono")
        mono.setStyleHint(QFont.Monospace)
        self.agenda = QPlainTextEdit()
        self.agenda.setFont(mono)
        self.tasks = QPlainTextEdit()
        self.tasks.setFont(mono)
        self.tasks.setPlaceholderText("Read chapter 3\nPractice problems\n[x] Already done")
        self.agenda_status, self.tasks_status = QLabel(), QLabel()

        self.tabs = QTabWidget()
        self.tabs.addTab(self._tab(
            "One interval per line: a name, then a length like 50m, 1h30m, 45s. "
            "A bare number means minutes. Lines starting with # are ignored.",
            self.agenda, self.agenda_status), "Agenda")
        self.tabs.addTab(self._tab(
            "Your to-do list for this session, one task per line. Start a line with [x] if it is done. "
            "Tick the next task from the HUD or with Ctrl+Alt+Enter.",
            self.tasks, self.tasks_status), "Tasks")

        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addLayout(swatch_row)
        lay.addWidget(self.tabs)

        self.combo.activated.connect(lambda i: self.switch_requested.emit(self.combo.itemData(i)))
        new.clicked.connect(self.new_requested)
        dup.clicked.connect(self.duplicate_requested)
        ren.clicked.connect(self.rename_requested)
        dele.clicked.connect(self.delete_requested)
        self.agenda.textChanged.connect(self._agenda_edited)
        self.tasks.textChanged.connect(self._tasks_edited)

    @staticmethod
    def _tab(hint: str, editor: QPlainTextEdit, status: QLabel) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        label = QLabel(hint)
        label.setWordWrap(True)
        lay.addWidget(label)
        lay.addWidget(editor)
        lay.addWidget(status)
        return page

    def refresh(self, store) -> None:
        """Show the store's current state without triggering edit signals."""
        self.combo.blockSignals(True)
        self.combo.clear()
        for session in store.sessions:
            self.combo.addItem(session.name, session.id)
        self.combo.setCurrentIndex(max(0, self.combo.findData(store.current_id)))
        self.combo.blockSignals(False)
        for hex_, b in self.swatches.items():
            b.setChecked(hex_ == store.current.color)
        self._set(self.agenda, store.current.agenda)
        self._set(self.tasks, format_tasks(store.current.tasks))
        self._update_status()

    @staticmethod
    def _set(editor: QPlainTextEdit, text: str) -> None:
        if editor.toPlainText() != text:
            editor.blockSignals(True)
            editor.setPlainText(text)
            editor.blockSignals(False)

    def _update_status(self) -> None:
        items = parse_agenda(self.agenda.toPlainText())
        total = sum(i.seconds for i in items)
        self.agenda_status.setText(f"{len(items)} intervals, {format_short(total)} total" if items else "No valid intervals yet")
        tasks = parse_tasks(self.tasks.toPlainText())
        done = sum(t.done for t in tasks)
        self.tasks_status.setText(f"{done} of {len(tasks)} done" if tasks else "No tasks")

    def _agenda_edited(self) -> None:
        self._update_status()
        self.agenda_changed.emit(self.agenda.toPlainText())

    def _tasks_edited(self) -> None:
        self._update_status()
        self.tasks_changed.emit(self.tasks.toPlainText())


class SettingsDialog(QDialog):
    changed = Signal()

    def __init__(self, s: Settings, test_sound, parent: QWidget | None = None):
        super().__init__(parent)
        self.s = s
        self.setWindowTitle("Timetable settings")
        form = QFormLayout(self)
        form.setContentsMargins(22, 18, 22, 18)
        form.setVerticalSpacing(10)

        self.dock = QComboBox()
        self.dock.addItems(["Top", "Bottom"])
        self.dock.setCurrentIndex(0 if s.dock == "top" else 1)
        self.monitor = QComboBox()
        self.monitor.addItem("Primary (automatic)", "")
        for scr in QApplication.screens():
            g = scr.geometry()
            self.monitor.addItem(f"{scr.name()}  ({g.width()}x{g.height()})", screen_key(scr))
        self.monitor.setCurrentIndex(max(0, self.monitor.findData(s.monitor)))
        self.margin = self._spin(0, 300, s.margin, " px")
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(0, 100)
        self.opacity.setValue(int(s.opacity * 100))
        self.compact_opacity = QSlider(Qt.Horizontal)
        self.compact_opacity.setRange(0, 100)
        self.compact_opacity.setValue(int(s.compact_opacity * 100))
        self.accent = QPushButton()
        self._paint_accent()
        self.label_len = self._spin(4, 60, s.compact_label_len, " chars")
        self.passed = QCheckBox("Show total passed time")
        self.passed.setChecked(s.show_passed)
        self.remaining = QCheckBox("Show total remaining time")
        self.remaining.setChecked(s.show_remaining)
        self.on_top = QCheckBox("Keep above other windows")
        self.on_top.setChecked(s.keep_on_top)
        self.warn = self._spin(0, 600, s.warn_seconds, " s (0 = off)")

        self.ding = QCheckBox("Play a ding at the end of each interval")
        self.ding.setChecked(s.ding_enabled)
        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(int(s.volume * 100))
        self.sound = QLineEdit(s.sound_file)
        self.sound.setPlaceholderText("Default ding (or choose a .wav file)")
        browse, test = QPushButton("Browse..."), QPushButton("Test")
        row = QHBoxLayout()
        row.addWidget(self.sound)
        row.addWidget(browse)
        row.addWidget(test)
        self.ride = QCheckBox("Ride Along: every focus interval is a Yamanote Line ride")
        self.ride.setChecked(s.ride_enabled)
        self.ride_station = QComboBox()
        for st in STATIONS:
            self.ride_station.addItem(f"{st.code}  {st.jp}  {st.en}", st.code)
        self.ride_station.setCurrentIndex(max(0, self.ride_station.findData(s.ride_station)))
        self.ride_direction = QComboBox()
        self.ride_direction.addItem("Outer loop  外回り (clockwise)", "outer")
        self.ride_direction.addItem("Inner loop  内回り (counter-clockwise)", "inner")
        self.ride_direction.setCurrentIndex(0 if s.ride_direction == "outer" else 1)
        self.ride_online = QCheckBox("Use live train positions (needs your own free ODPT key)")
        self.ride_online.setChecked(s.ride_online)
        self.ride_key = QLineEdit(s.ride_odpt_key)
        self.ride_key.setEchoMode(QLineEdit.Password)
        self.ride_key.setPlaceholderText("ODPT key from developer.odpt.org")
        live_test = QPushButton("Test connection")
        self.ride_follow = QCheckBox("Follow the real train: the interval lasts until it reaches your stop")
        self.ride_follow.setChecked(s.ride_follow)
        self.ride_sound = QCheckBox("Play station melodies, door chimes and announcements")
        self.ride_sound.setChecked(s.ride_sound)
        self.ride_voice = QComboBox()
        for label, key in (("Spoken English", "en"), ("Spoken Japanese", "ja"), ("Chime only", "off")):
            self.ride_voice.addItem(label, key)
        self.ride_voice.setCurrentIndex(max(0, self.ride_voice.findData(s.ride_voice)))
        voice_test = QPushButton("Test announcement")
        folder = QPushButton("Open sound pack folder")
        self.pack_info = QLabel(Pack().summary())
        self.pack_info.setProperty("muted", True)
        folder.clicked.connect(self._open_pack_folder)
        voice_test.clicked.connect(self._test_voice)
        live_test.clicked.connect(self._test_live)
        self.autostart = QCheckBox("Start with Windows")
        self.autostart.setChecked(s.autostart)

        form.addRow("Dock edge", self.dock)
        form.addRow("Monitor", self.monitor)
        form.addRow("Edge margin", self.margin)
        form.addRow("Background opacity (full)", self.opacity)
        form.addRow("Background opacity (compact)", self.compact_opacity)
        form.addRow("Accent colour", self.accent)
        form.addRow("Compact label length", self.label_len)
        form.addRow(self.passed)
        form.addRow(self.remaining)
        form.addRow(self.on_top)
        form.addRow("Warning pulse", self.warn)
        form.addRow(self.ding)
        form.addRow("Volume", self.volume)
        form.addRow("Custom sound", row)
        form.addRow(self.autostart)
        form.addRow(self.ride)
        form.addRow("Board at", self.ride_station)
        form.addRow("Direction", self.ride_direction)
        form.addRow(self.ride_online)
        form.addRow("ODPT key", self.ride_key)
        form.addRow(live_test)
        form.addRow(self.ride_follow)
        form.addRow(self.ride_sound)
        form.addRow("Announcements", self.ride_voice)
        form.addRow(voice_test)
        form.addRow(folder, self.pack_info)

        for sig in (self.dock.currentIndexChanged, self.monitor.currentIndexChanged, self.margin.valueChanged, self.opacity.valueChanged, self.compact_opacity.valueChanged,
                    self.label_len.valueChanged, self.passed.toggled, self.remaining.toggled,
                    self.on_top.toggled, self.warn.valueChanged, self.ding.toggled,
                    self.volume.valueChanged, self.sound.editingFinished, self.autostart.toggled,
                    self.ride.toggled, self.ride_station.currentIndexChanged, self.ride_direction.currentIndexChanged,
                    self.ride_sound.toggled, self.ride_follow.toggled, self.ride_online.toggled, self.ride_key.editingFinished, self.ride_voice.currentIndexChanged):
            sig.connect(self._apply)
        self.accent.clicked.connect(self._pick_colour)
        browse.clicked.connect(self._browse)
        test.clicked.connect(test_sound)

    def _test_live(self) -> None:
        from PySide6.QtWidgets import QApplication, QMessageBox

        from .live import LiveFeed, odpt_key

        class _Typed:  # the key as typed, even before it is saved
            ride_odpt_key = self.ride_key.text()

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            result = LiveFeed(lambda: odpt_key(_Typed)).poll()
        finally:
            QApplication.restoreOverrideCursor()
        QMessageBox.information(self, "Live train data", result)

    def _test_voice(self) -> None:
        from PySide6.QtWidgets import QApplication, QMessageBox

        from .ride_audio import voice_check

        lang = self.ride_voice.currentData()
        if lang == "off":
            QMessageBox.information(self, "Announcements", "Announcements are set to chime only. Pick Spoken English or Spoken Japanese first.")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            result = voice_check(lang)
        finally:
            QApplication.restoreOverrideCursor()
        QMessageBox.information(self, "Announcements", result)

    @staticmethod
    def _spin(lo, hi, val, suffix) -> QSpinBox:
        sp = QSpinBox()
        sp.setRange(lo, hi)
        sp.setValue(val)
        sp.setSuffix(suffix)
        return sp

    def _paint_accent(self) -> None:
        self.accent.setText(self.s.accent)
        self.accent.setStyleSheet(f"background:{self.s.accent}; color:#000; padding:4px 12px;")

    def _pick_colour(self) -> None:
        c = QColorDialog.getColor(QColor(self.s.accent), self, "Accent colour")
        if c.isValid():
            self.s.accent = c.name()
            self._paint_accent()
            self.changed.emit()

    def _open_pack_folder(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl.fromLocalFile(str(pack_dir())))

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose a ding sound", "", "WAV audio (*.wav)")
        if path:
            self.sound.setText(path)
            self._apply()

    def _apply(self) -> None:
        s = self.s
        s.dock = "top" if self.dock.currentIndex() == 0 else "bottom"
        s.monitor = self.monitor.currentData() or ""
        s.margin = self.margin.value()
        s.opacity = self.opacity.value() / 100
        s.compact_opacity = self.compact_opacity.value() / 100
        s.compact_label_len = self.label_len.value()
        s.show_passed, s.show_remaining = self.passed.isChecked(), self.remaining.isChecked()
        s.keep_on_top = self.on_top.isChecked()
        s.warn_seconds = self.warn.value()
        s.ding_enabled = self.ding.isChecked()
        s.volume = self.volume.value() / 100
        s.sound_file = self.sound.text().strip()
        s.autostart = self.autostart.isChecked()
        s.ride_enabled = self.ride.isChecked()
        s.ride_station = self.ride_station.currentData()
        s.ride_direction = self.ride_direction.currentData()
        s.ride_sound = self.ride_sound.isChecked()
        s.ride_online = self.ride_online.isChecked()
        s.ride_odpt_key = self.ride_key.text().strip()
        s.ride_follow = self.ride_follow.isChecked()
        s.ride_voice = self.ride_voice.currentData()
        self.changed.emit()
