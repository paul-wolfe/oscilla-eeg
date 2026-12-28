"""Oscilla EEG main window."""
from __future__ import annotations

import os
import sys
import time
import traceback
from datetime import datetime

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets

from . import APP_NAME, __version__
from . import quality as Q
from .device_manager import DeviceManager
from .hub import LslHub, SENSOR_ORDER, local_clock
from .recorder import Recorder
from .widgets import EEG_MAIN, BatteryIndicator, ChannelDialog, PlotPanel, QualityPill
from .workers import DEMO_ADDRESS

CONNECT_TIMEOUT_S = 40.0
MAX_RECONNECTS = 3


def app_data_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    d = os.path.join(base, "Oscilla EEG")
    os.makedirs(os.path.join(d, "logs"), exist_ok=True)
    return d


def resource_path(name: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    for cand in (os.path.join(base, "assets", name), os.path.join(base, "oscilla_eeg", "assets", name)):
        if os.path.exists(cand):
            return cand
    return ""


STYLE = """
QMainWindow, QWidget#central { background:#f8fafc; }
QGroupBox { font-weight:600; color:#0f172a; border:1px solid #e2e8f0; border-radius:10px;
            margin-top:14px; padding:10px 8px 8px 8px; background:white; }
QGroupBox::title { subcontrol-origin: margin; left:10px; padding:0 4px; }
QPushButton { padding:6px 12px; border-radius:6px; border:1px solid #cbd5e1; background:white; }
QPushButton:hover { background:#f1f5f9; }
QPushButton:disabled { color:#94a3b8; background:#f1f5f9; border-color:#e2e8f0; }
QPushButton#primary { background:#2563eb; color:white; border:none; font-weight:600; }
QPushButton#primary:hover { background:#1d4ed8; }
QPushButton#primary:disabled { background:#93c5fd; }
QPushButton#record { background:#dc2626; color:white; border:none; font-weight:700; font-size:15px; padding:10px; }
QPushButton#record:hover { background:#b91c1c; }
QPushButton#record:disabled { background:#fca5a5; }
QPushButton#stop { background:#0f172a; color:white; border:none; font-weight:700; font-size:15px; padding:10px; }
QPushButton#stop:disabled { background:#cbd5e1; }
QPushButton#marker { background:#f59e0b; color:#1f2937; border:none; font-weight:700; padding:8px; }
QPushButton#marker:disabled { background:#fde68a; color:#a8a29e; }
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit { padding:4px; border:1px solid #cbd5e1; border-radius:5px; background:white; }
QLabel#hint { color:#64748b; font-size:11px; }
QProgressBar { border:1px solid #cbd5e1; border-radius:5px; text-align:center; background:white; height:16px; }
QProgressBar::chunk { background:#dc2626; border-radius:4px; }

/* Dropdown lists and menus: hovered / selected row is light grey with the text still visible */
QComboBox QAbstractItemView, QListView, QListWidget, QMenu {
    background:white; color:#0f172a; border:1px solid #cbd5e1; outline:0;
    selection-background-color:#e2e8f0; selection-color:#0f172a;
}
QComboBox QAbstractItemView::item, QListView::item, QMenu::item { padding:5px 10px; min-height:22px; color:#0f172a; }
QComboBox QAbstractItemView::item:hover, QComboBox QAbstractItemView::item:selected,
QListView::item:hover, QListView::item:selected, QMenu::item:selected {
    background:#e2e8f0; color:#0f172a;
}
QToolTip { background:#0f172a; color:white; border:none; padding:5px; }
"""

# Appended to STYLE on small or heavily scaled screens (e.g. a 1080p laptop at 150%).
COMPACT_STYLE = """
QGroupBox { margin-top:10px; padding:6px 6px 5px 6px; }
QPushButton { padding:3px 9px; }
QPushButton#record, QPushButton#stop { font-size:13px; padding:5px; }
QPushButton#marker { padding:4px; }
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit { padding:2px; }
QLabel#hint { font-size:10px; }
QComboBox QAbstractItemView::item, QListView::item, QMenu::item { padding:3px 8px; min-height:18px; }
"""

# Compact mode is used automatically when the usable screen area (in scaled pixels) is smaller than this.
COMPACT_BELOW = (1280, 800)


class StatusDot(QtWidgets.QLabel):
    def set(self, color: str, text: str) -> None:
        self.setText(f"<span style='color:{color}; font-size:16px;'>&#9679;</span> {text}")


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        icon = resource_path("icon.ico") or resource_path("icon.png")
        if icon:
            self.setWindowIcon(QtGui.QIcon(icon))
        self.settings = QtCore.QSettings("Oscilla EEG", "Oscilla EEG")
        self.dm = DeviceManager(self)
        self.hub = LslHub(seconds=30.0)
        self.recorder: Recorder | None = None
        self._rec_closing_at = None
        self.selection: list = []
        self.connect_started = None
        self.connected = False
        self.reconnects = 0
        self.asked_channels = False
        self._marker_outlet = None
        self._log_path = os.path.join(app_data_dir(), "logs", datetime.now().strftime("session_%Y%m%d_%H%M%S.log"))

        self._build_ui()
        self._wire()
        self._load_settings()
        self._apply_ui_size()
        self._restore_window()
        self._set_state()

        self.poll_timer = QtCore.QTimer(self)
        self.poll_timer.timeout.connect(self._poll)
        self.poll_timer.start(30)
        self.plot_timer = QtCore.QTimer(self)
        self.plot_timer.timeout.connect(self._redraw)
        self.plot_timer.start(50)
        self.quality_timer = QtCore.QTimer(self)
        self.quality_timer.timeout.connect(self._update_quality)
        self.quality_timer.start(1000)

        QtCore.QTimer.singleShot(300, self.scan)

    # ================================================================ UI
    def _build_ui(self) -> None:
        central = QtWidgets.QWidget(objectName="central")
        self.setCentralWidget(central)
        root = QtWidgets.QHBoxLayout(central)
        root.setContentsMargins(10, 10, 10, 10)

        side_w = QtWidgets.QWidget()
        side = QtWidgets.QVBoxLayout(side_w)
        side.setContentsMargins(0, 0, 0, 0)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setWidget(side_w)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        # left column = scrolling settings + a pinned Record/Stop block that never scrolls out of view
        self._side_scroll = QtWidgets.QWidget()
        col = QtWidgets.QVBoxLayout(self._side_scroll)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        col.addWidget(scroll, 1)
        self._side_col = col
        self._side_scroll.setFixedWidth(410)
        root.addWidget(self._side_scroll)
        self._root_layout = root

        # ---- Headband
        g = QtWidgets.QGroupBox("Headband")
        f = QtWidgets.QVBoxLayout(g)
        row = QtWidgets.QHBoxLayout()
        self.device_combo = QtWidgets.QComboBox()
        self.device_combo.setMinimumWidth(180)
        row.addWidget(self.device_combo, 1)
        self.scan_btn = QtWidgets.QPushButton("Scan")
        self.scan_btn.setToolTip("Search for nearby Muse headbands (takes about 8 seconds)")
        row.addWidget(self.scan_btn)
        f.addLayout(row)
        self.connect_btn = QtWidgets.QPushButton("Connect", objectName="primary")
        f.addWidget(self.connect_btn)
        self.status = StatusDot()
        f.addWidget(self.status)
        self.info_lbl = QtWidgets.QLabel("", objectName="hint")
        f.addWidget(self.info_lbl)
        side.addWidget(g)

        # ---- Display
        g = QtWidgets.QGroupBox("Display")
        f = QtWidgets.QFormLayout(g)
        self.ui_combo = QtWidgets.QComboBox()
        self.ui_combo.addItem("Auto (fit screen)", "auto")
        self.ui_combo.addItem("Compact", "compact")
        self.ui_combo.addItem("Normal", "normal")
        self.ui_combo.setToolTip("Compact shrinks text, spacing and plot height for small or high-scaling screens.")
        f.addRow("Interface size", self.ui_combo)
        self.channels_btn = QtWidgets.QPushButton("Choose channels...")
        f.addRow(self.channels_btn)
        self.mode_combo = QtWidgets.QComboBox()
        self.mode_combo.addItems(["Signal (voltage)", "Spectrum (PSD)"])
        f.addRow("View", self.mode_combo)
        self.window_combo = QtWidgets.QComboBox()
        for s in (2, 5, 10, 20, 30):
            self.window_combo.addItem(f"{s} s", s)
        self.window_combo.setCurrentIndex(2)
        f.addRow("Time window", self.window_combo)
        self.scale_combo = QtWidgets.QComboBox()
        for lab, v in (("Auto", None), ("+/- 50 uV", 50), ("+/- 100 uV", 100), ("+/- 200 uV", 200), ("+/- 500 uV", 500)):
            self.scale_combo.addItem(lab, v)
        self.scale_combo.setCurrentIndex(2)
        f.addRow("EEG scale", self.scale_combo)
        self.clean_cb = QtWidgets.QCheckBox("Clean display (1-40 Hz, notch)")
        self.clean_cb.setChecked(True)
        self.clean_cb.setToolTip("Filters what you SEE only. Recorded data is always unfiltered.")
        f.addRow(self.clean_cb)
        self.mains_combo = QtWidgets.QComboBox()
        self.mains_combo.addItem("60 Hz (N. America)", 60.0)
        self.mains_combo.addItem("50 Hz (Europe/Asia)", 50.0)
        f.addRow("Mains power", self.mains_combo)
        side.addWidget(g)

        # ---- Recording
        g = QtWidgets.QGroupBox("Recording")
        f = QtWidgets.QFormLayout(g)
        frow = QtWidgets.QHBoxLayout()
        self.folder_edit = QtWidgets.QLineEdit()
        self.folder_edit.setPlaceholderText("Choose a folder...")
        frow.addWidget(self.folder_edit, 1)
        self.browse_btn = QtWidgets.QPushButton("Browse")
        frow.addWidget(self.browse_btn)
        f.addRow("Save to", frow)
        self.pid_edit = QtWidgets.QLineEdit()
        self.pid_edit.setPlaceholderText("e.g. P001")
        f.addRow("Participant", self.pid_edit)
        self.session_edit = QtWidgets.QLineEdit()
        self.session_edit.setPlaceholderText("e.g. baseline")
        f.addRow("Session", self.session_edit)
        self.notes_edit = QtWidgets.QLineEdit()
        self.notes_edit.setPlaceholderText("optional")
        f.addRow("Notes", self.notes_edit)

        self.until_stop_rb = QtWidgets.QRadioButton("Until I press Stop")
        self.fixed_rb = QtWidgets.QRadioButton("Fixed length")
        self.until_stop_rb.setChecked(True)
        drow = QtWidgets.QHBoxLayout()
        self.min_spin = QtWidgets.QSpinBox()
        self.min_spin.setRange(0, 600)
        self.min_spin.setValue(5)
        self.min_spin.setSuffix(" min")
        self.sec_spin = QtWidgets.QSpinBox()
        self.sec_spin.setRange(0, 59)
        self.sec_spin.setSuffix(" s")
        drow.addWidget(self.fixed_rb)
        drow.addWidget(self.min_spin)
        drow.addWidget(self.sec_spin)
        f.addRow(self.until_stop_rb)
        f.addRow(drow)

        side.addWidget(g)

        # pinned under the scroll area so Record / Stop are always visible, even on small screens
        pin = QtWidgets.QFrame(objectName="pinned")
        pl = QtWidgets.QVBoxLayout(pin)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(4)
        brow = QtWidgets.QHBoxLayout()
        self.record_btn = QtWidgets.QPushButton("Record", objectName="record")
        self.stop_btn = QtWidgets.QPushButton("Stop", objectName="stop")
        brow.addWidget(self.record_btn)
        brow.addWidget(self.stop_btn)
        pl.addLayout(brow)
        self.rec_lbl = QtWidgets.QLabel("Not recording")
        self.rec_lbl.setStyleSheet("font-weight:600;")
        pl.addWidget(self.rec_lbl)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.hide()
        pl.addWidget(self.progress)
        col.addWidget(pin)

        # ---- Markers (built here, placed under the plots so they are always visible)
        self.marker_bar = QtWidgets.QGroupBox("Event markers (available while recording)")
        f = QtWidgets.QHBoxLayout(self.marker_bar)
        self.marker_edit = QtWidgets.QLineEdit()
        self.marker_edit.setPlaceholderText("Label, e.g. eyes closed (optional)")
        f.addWidget(self.marker_edit, 2)
        self.marker_btn = QtWidgets.QPushButton("Add marker  (Ctrl+M)", objectName="marker")
        f.addWidget(self.marker_btn)
        self.marker_list = QtWidgets.QComboBox()
        self.marker_list.setPlaceholderText("No markers yet")
        self.marker_list.setMinimumWidth(220)
        f.addWidget(self.marker_list, 1)

        self.log_toggle = QtWidgets.QPushButton("Show technical log")
        self.log_toggle.setCheckable(True)
        side.addWidget(self.log_toggle)
        side.addStretch(1)

        # ---- Right side
        right = QtWidgets.QVBoxLayout()
        root.addLayout(right, 1)

        top = QtWidgets.QHBoxLayout()
        self.panel_btn = QtWidgets.QToolButton()
        self.panel_btn.setText("\u2039")  # single left-pointing angle quote
        self.panel_btn.setCheckable(True)
        self.panel_btn.setAutoRaise(True)
        self.panel_btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.panel_btn.setFixedSize(26, 30)
        self.panel_btn.setStyleSheet("QToolButton{font-size:22px;font-weight:700;color:#475569;border:none;border-radius:6px;}"
                                     "QToolButton:hover{background:#e2e8f0;}")
        self.panel_btn.setToolTip("Hide the left settings panel (Ctrl+B)")
        top.addWidget(self.panel_btn)
        icon_path = resource_path("icon.png")
        if icon_path:
            logo = QtWidgets.QLabel()
            logo.setPixmap(QtGui.QPixmap(icon_path).scaled(30, 30, QtCore.Qt.KeepAspectRatio,
                                                           QtCore.Qt.SmoothTransformation))
            top.addWidget(logo)
        title = QtWidgets.QLabel(APP_NAME)
        title.setStyleSheet("font-size:18px; font-weight:700; color:#0f172a;")
        top.addWidget(title)
        top.addStretch(1)
        self.battery = BatteryIndicator()
        top.addWidget(self.battery)
        right.addLayout(top)

        self.banner = QtWidgets.QLabel("")
        self.banner.setWordWrap(True)
        self.banner.hide()
        right.addWidget(self.banner)

        fit = QtWidgets.QGroupBox("Headband fit (EEG signal quality)")
        fl = QtWidgets.QHBoxLayout(fit)
        self.pills = {}
        for ch, nice in zip(EEG_MAIN, ["TP9  (left ear)", "AF7  (left forehead)", "AF8  (right forehead)", "TP10  (right ear)"]):
            p = QualityPill(nice)
            self.pills[ch] = p
            fl.addWidget(p)
        self.fit_help = QtWidgets.QLabel(
            "Wait about 10 s after putting the headband on. Aim for green on all four. "
            "Hover over a box for details.", objectName="hint")
        self.fit_help.setWordWrap(True)
        fl.addWidget(self.fit_help, 1)
        right.addWidget(fit)

        self.plots = PlotPanel()
        right.addWidget(self.plots, 1)
        right.addWidget(self.marker_bar)
        self.log_view = QtWidgets.QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(150)
        self.log_view.hide()
        right.addWidget(self.log_view)

        # Qt's Fusion style draws dropdown popups with its own menu-style delegate, which ignores the
        # stylesheet and paints the hovered row white. A plain list view honours the grey highlight.
        for cb in self.findChildren(QtWidgets.QComboBox):
            cb.setView(QtWidgets.QListView())
        self.statusBar().showMessage("Ready")
        self.setStyleSheet(STYLE)
        self.setMinimumSize(720, 480)

        QtWidgets.QShortcut(QtGui.QKeySequence("Ctrl+M"), self, activated=self.add_marker)
        QtWidgets.QShortcut(QtGui.QKeySequence("Ctrl+B"), self, activated=self.panel_btn.toggle)

    # ---------------------------------------------------------------- screen fit / compact mode
    def _screen_area(self) -> QtCore.QRect:
        scr = self.screen() or QtWidgets.QApplication.primaryScreen()
        return scr.availableGeometry()  # already in scaled (logical) pixels

    def _is_compact(self) -> bool:
        mode = self.ui_combo.currentData()
        if mode == "compact":
            return True
        if mode == "normal":
            return False
        a = self._screen_area()
        return a.width() < COMPACT_BELOW[0] or a.height() < COMPACT_BELOW[1]

    def _apply_ui_size(self) -> None:
        compact = self._is_compact()
        self.compact = compact
        app = QtWidgets.QApplication.instance()
        font = app.font()
        font.setPointSize(9 if compact else 10)
        app.setFont(font)
        self.setStyleSheet(STYLE + (COMPACT_STYLE if compact else ""))
        self._side_scroll.setFixedWidth(340 if compact else 410)
        self._root_layout.setContentsMargins(*(6, 6, 6, 6) if compact else (10, 10, 10, 10))
        self._root_layout.setSpacing(6 if compact else 10)
        self.fit_help.setVisible(not compact)
        self.log_view.setMaximumHeight(90 if compact else 150)
        self.plots.set_row_height(80 if compact else 110)

    def _restore_window(self) -> None:
        """Open at a size that fits this screen; remember size and position between sessions."""
        a = self._screen_area()
        geo = self.settings.value("geometry")
        restored = bool(geo) and self.restoreGeometry(geo)
        if restored and not self.isMaximized():
            # the saved size may come from a bigger screen or a different scale: keep it on this screen
            w = min(self.width(), a.width())
            h = min(self.height(), a.height())
            self.resize(w, h)
            fr = self.frameGeometry()
            fr.moveTopLeft(QtCore.QPoint(min(max(fr.left(), a.left()), a.right() - w + 1),
                                         min(max(fr.top(), a.top()), a.bottom() - h + 1)))
            self.move(fr.topLeft())
            return
        if restored:
            return
        w, h = 1280, 820
        if a.width() < w + 40 or a.height() < h + 40:  # default does not fit comfortably
            self.setWindowState(QtCore.Qt.WindowMaximized)
            return
        self.resize(w, h)
        self.move(a.left() + (a.width() - w) // 2, a.top() + (a.height() - h) // 2)

    def _toggle_panel(self, hidden: bool) -> None:
        self._side_scroll.setVisible(not hidden)
        self.panel_btn.setText("\u203a" if hidden else "\u2039")
        self.panel_btn.setToolTip("Show the left settings panel (Ctrl+B)" if hidden else "Hide the left settings panel (Ctrl+B)")

    def _wire(self) -> None:
        self.scan_btn.clicked.connect(self.scan)
        self.connect_btn.clicked.connect(self.toggle_connect)
        self.channels_btn.clicked.connect(self.choose_channels)
        self.mode_combo.currentIndexChanged.connect(lambda i: self.plots.set_mode("psd" if i == 1 else "signal"))
        self.window_combo.currentIndexChanged.connect(lambda _: setattr(self.plots, "window", float(self.window_combo.currentData())))
        self.scale_combo.currentIndexChanged.connect(lambda _: setattr(self.plots, "eeg_range", self.scale_combo.currentData()))
        self.clean_cb.toggled.connect(lambda v: setattr(self.plots, "clean", v))
        self.mains_combo.currentIndexChanged.connect(self._mains_changed)
        self.browse_btn.clicked.connect(self.browse)
        self.record_btn.clicked.connect(self.start_recording)
        self.stop_btn.clicked.connect(lambda: self.stop_recording("stopped by user"))
        self.marker_btn.clicked.connect(self.add_marker)
        self.marker_edit.returnPressed.connect(self.add_marker)
        self.log_toggle.toggled.connect(lambda v: (self.log_view.setVisible(v),
                                                   self.log_toggle.setText("Hide technical log" if v else "Show technical log")))
        self.fixed_rb.toggled.connect(self._set_state)
        self.ui_combo.currentIndexChanged.connect(lambda _: self._apply_ui_size())
        self.panel_btn.toggled.connect(self._toggle_panel)
        self.dm.log.connect(self.log)
        self.dm.error.connect(lambda m: (self.log("ERROR: " + m), self.show_banner(m, "error")))
        self.dm.devices_found.connect(self._devices_found)
        self.dm.scan_finished.connect(self._scan_finished)
        self.dm.stream_ended.connect(self._stream_ended)

    # ================================================================ settings
    def _load_settings(self) -> None:
        s = self.settings
        self.folder_edit.setText(s.value("folder", os.path.join(os.path.expanduser("~"), "Documents", "Oscilla EEG Recordings")))
        self._known = s.value("known_devices", [], type=list) or []
        self._fill_devices([])
        last = s.value("last_device", "")
        i = self.device_combo.findData(last)
        if i >= 0:
            self.device_combo.setCurrentIndex(i)
        mains = float(s.value("mains", 60.0))
        self.mains_combo.setCurrentIndex(0 if mains == 60.0 else 1)
        sel = s.value("selection", [], type=list) or []
        self.selection = [tuple(x.split("|", 1)) for x in sel if "|" in x]
        self.min_spin.setValue(int(s.value("dur_min", 5)))
        self.sec_spin.setValue(int(s.value("dur_sec", 0)))
        if s.value("fixed", False, type=bool):
            self.fixed_rb.setChecked(True)
        self.mode_combo.setCurrentIndex(int(s.value("mode", 0)))
        self.scale_combo.setCurrentIndex(int(s.value("scale", 2)))
        i = self.ui_combo.findData(s.value("ui_size", "auto"))
        self.ui_combo.setCurrentIndex(max(i, 0))
        self.panel_btn.setChecked(s.value("panel_hidden", False, type=bool))

    def _save_settings(self) -> None:
        s = self.settings
        s.setValue("folder", self.folder_edit.text())
        s.setValue("known_devices", self._known)
        s.setValue("last_device", self.device_combo.currentData() or "")
        s.setValue("mains", self.mains_combo.currentData())
        s.setValue("selection", [f"{k}|{c}" for k, c in self.selection])
        s.setValue("dur_min", self.min_spin.value())
        s.setValue("dur_sec", self.sec_spin.value())
        s.setValue("fixed", self.fixed_rb.isChecked())
        s.setValue("mode", self.mode_combo.currentIndex())
        s.setValue("scale", self.scale_combo.currentIndex())
        s.setValue("ui_size", self.ui_combo.currentData())
        s.setValue("panel_hidden", self.panel_btn.isChecked())
        s.setValue("geometry", self.saveGeometry())

    # ================================================================ helpers
    def log(self, msg: str) -> None:
        line = f"{datetime.now().strftime('%H:%M:%S')}  {msg}"
        self.log_view.appendPlainText(line)
        try:
            with open(self._log_path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:
            pass

    def show_banner(self, text: str, kind: str = "info") -> None:
        colors = {"info": ("#eff6ff", "#1e40af", "#bfdbfe"), "warn": ("#fffbeb", "#92400e", "#fde68a"),
                  "error": ("#fef2f2", "#991b1b", "#fecaca"), "ok": ("#f0fdf4", "#166534", "#bbf7d0")}
        bg, fg, bd = colors[kind]
        self.banner.setStyleSheet(f"background:{bg}; color:{fg}; border:1px solid {bd}; border-radius:8px; padding:8px; font-weight:600;")
        self.banner.setText(text)
        self.banner.show()

    def hide_banner(self) -> None:
        self.banner.hide()

    @property
    def recording(self) -> bool:
        return self.recorder is not None and not self.recorder.closed

    def _set_state(self, *_):
        streaming = self.dm.streaming or self.connected
        rec = self.recording
        self.scan_btn.setEnabled(not streaming and not self.dm.scanning)
        self.device_combo.setEnabled(not streaming)
        self.connect_btn.setText("Disconnect" if streaming else "Connect")
        self.connect_btn.setEnabled(not rec and self.device_combo.count() > 0)
        self.channels_btn.setEnabled(self.connected)
        self.record_btn.setEnabled(self.connected and not rec)
        self.stop_btn.setEnabled(rec)
        self.marker_btn.setEnabled(rec)
        for w in (self.folder_edit, self.browse_btn, self.pid_edit, self.session_edit, self.notes_edit,
                  self.until_stop_rb, self.fixed_rb):
            w.setEnabled(not rec)
        self.min_spin.setEnabled(not rec and self.fixed_rb.isChecked())
        self.sec_spin.setEnabled(not rec and self.fixed_rb.isChecked())
        if not streaming and not self.dm.scanning:
            self.status.set("#94a3b8", "Not connected")

    # ================================================================ devices
    def _fill_devices(self, found: list) -> None:
        current = self.device_combo.currentData()
        self.device_combo.clear()
        seen = set()
        for d in found:
            self.device_combo.addItem(f"{d['name']}  ({d['address']})", d["address"])
            seen.add(d["address"])
        for d in self._known:
            name, addr = d.split("|", 1) if "|" in d else ("Muse", d)
            if addr not in seen:
                self.device_combo.addItem(f"{name}  ({addr})  [not seen in last scan]", addr)
                seen.add(addr)
        self.device_combo.addItem("Demo headband (practice)", DEMO_ADDRESS)
        i = self.device_combo.findData(current)
        if i >= 0:
            self.device_combo.setCurrentIndex(i)
        elif found:
            self.device_combo.setCurrentIndex(0)

    def scan(self) -> None:
        if self.dm.scanning or self.dm.streaming:
            return
        self.status.set("#2563eb", "Scanning for headbands...")
        self.scan_btn.setEnabled(False)
        self.scan_btn.setText("Scanning...")
        self.log("Scanning for Muse headbands.")
        self.dm.scan(timeout=8.0)

    def _devices_found(self, devices: list) -> None:
        for d in devices:
            entry = f"{d['name']}|{d['address']}"
            self._known = [k for k in self._known if not k.endswith("|" + d["address"])]
            self._known.insert(0, entry)
        self._known = self._known[:10]
        self._fill_devices(devices)
        n = len(devices)
        self.statusBar().showMessage(f"Found {n} headband{'s' if n != 1 else ''}.", 6000)
        if n == 0:
            self.show_banner("No headbands found. Turn the headband on (lights blinking), make sure Bluetooth "
                             "is on, then press Scan again.", "warn")
        else:
            self.hide_banner()

    def _scan_finished(self) -> None:
        self.scan_btn.setText("Scan")
        self._set_state()

    # ================================================================ connection
    def toggle_connect(self) -> None:
        if self.dm.streaming or self.connected:
            self.disconnect_device()
        else:
            self.connect_device()

    def connect_device(self, reconnect: bool = False) -> None:
        addr = self.device_combo.currentData() if not reconnect else self.dm.address
        if not addr:
            return
        if self.dm.scanning:
            self.log("Scan cancelled to connect.")
            self.dm.cancel_scan()
        self.hub.close()
        self.connected = False
        self.connect_started = time.monotonic()
        self.status.set("#2563eb", "Reconnecting..." if reconnect else "Connecting...")
        if not reconnect:
            self.hide_banner()
            self.reconnects = 0
        self.plots.show_message("Connecting... this can take up to 20 seconds.")
        self.dm.start_stream(addr)
        self._set_state()

    def disconnect_device(self) -> None:
        if self.recording:
            r = QtWidgets.QMessageBox.question(self, "Stop recording?",
                                               "A recording is running. Stop it and disconnect?")
            if r != QtWidgets.QMessageBox.Yes:
                return
            self.stop_recording("disconnected by user", immediate=True)
        self.status.set("#64748b", "Disconnecting...")
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            self.dm.stop_stream()
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.hub.close()
        self.connected = False
        self.connect_started = None
        self.plots.set_channels([], {})
        self.plots.show_message("Connect a headband to see live data.")
        for p in self.pills.values():
            p.set_quality({"state": Q.WAIT})
        self.info_lbl.setText("")
        self.battery.set_level(None)
        self._set_state()

    def _stream_ended(self, user_requested: bool) -> None:
        if user_requested:
            self.log("Headband disconnected.")
            return
        self.log("Connection to the headband was lost.")
        self.connected = False
        if self.recording and self.reconnects < MAX_RECONNECTS:
            self.reconnects += 1
            self._marker("CONNECTION_LOST", auto=True)
            self.show_banner(f"Connection lost during recording. Reconnecting (attempt {self.reconnects} of "
                             f"{MAX_RECONNECTS}). The recording continues; the gap is marked in the file.", "warn")
            QtCore.QTimer.singleShot(1500, lambda: self.connect_device(reconnect=True))
            return
        if self.recording:
            self.stop_recording("connection lost", immediate=True)
        self.connect_started = None
        self.show_banner("Could not keep a connection to the headband. Check that it is on and charged, "
                         "bring it closer to the computer, then press Connect.", "error")
        self.hub.close()
        self.plots.set_channels([], {})
        self.plots.show_message("Disconnected.")
        self.battery.set_level(None)
        self._set_state()

    def _on_connected(self) -> None:
        was_reconnect = self.reconnects > 0 and self.recording
        self.connected = True
        self.connect_started = None
        addr = self.dm.address
        self.settings.setValue("last_device", addr)
        fs_map = {k: st.fs for k, st in self.hub.streams.items()}
        cmap = self.hub.channel_map()
        valid = [(k, c) for k, c in self.selection if c in cmap.get(k, [])]
        if not valid:
            valid = [("EEG", c) for c in EEG_MAIN if c in cmap.get("EEG", [])]
        self.selection = valid
        self.plots.set_channels(self.selection, fs_map)
        self.log("Connected. Streams: " + ", ".join(f"{k} ({len(v)} ch)" for k, v in cmap.items()))
        if was_reconnect:
            self._marker("RECONNECTED", auto=True)
            self.show_banner("Reconnected. Recording continues.", "ok")
            QtCore.QTimer.singleShot(5000, self.hide_banner)
        else:
            self.hide_banner()
        self._set_state()
        if not self.asked_channels and not was_reconnect:
            self.asked_channels = True
            QtCore.QTimer.singleShot(200, self.choose_channels)

    def choose_channels(self) -> None:
        cmap = self.hub.channel_map()
        if not cmap:
            return
        dlg = ChannelDialog(cmap, self.selection, self)
        if dlg.exec_() == QtWidgets.QDialog.Accepted:
            self.selection = dlg.selection()
            self.plots.set_channels(self.selection, {k: st.fs for k, st in self.hub.streams.items()})
            self._save_settings()

    def _mains_changed(self, *_):
        self.plots.mains = float(self.mains_combo.currentData())
        self.plots._sos.clear()

    # ================================================================ loop
    def _poll(self) -> None:
        if self.dm.streaming and not self.connected:
            if "EEG" not in self.hub.streams:
                self.hub.discover(want_device=self.dm.address, timeout=0.1)
            if "EEG" in self.hub.streams:
                QtCore.QTimer.singleShot(400, self._finish_discover)
                self.connected = True  # provisional; finalised below
                return
            if self.connect_started and time.monotonic() - self.connect_started > CONNECT_TIMEOUT_S:
                self.log("Timed out waiting for data.")
                self.dm.stop_stream(wait=3)
                self.connect_started = None
                self.show_banner("Could not connect. Make sure the headband is on and not connected to "
                                 "another device or the Muse phone app, then try again.", "error")
                self.plots.show_message("Not connected.")
                self._set_state()
            return
        if not self.connected:
            return
        chunks = self.hub.poll()
        if self.recording or (self.recorder is not None and self._rec_closing_at is not None):
            for key, data, ts in chunks:
                self.recorder.write(key, data, ts)
        self._check_recording()
        self._update_status()

    def _finish_discover(self) -> None:
        self.hub.discover(want_device=self.dm.address, timeout=0.3)
        self._on_connected()

    def _update_status(self) -> None:
        eeg = self.hub.streams.get("EEG")
        if eeg is None:
            return
        stale = time.monotonic() - eeg.last_rx
        if stale > 3:
            self.status.set("#ef4444", f"No data for {stale:.0f} s")
        elif self.recording:
            self.status.set("#dc2626", "Recording")
        else:
            label = "Demo headband" if self.dm.address == DEMO_ADDRESS else "Streaming live (not recording)"
            self.status.set("#22c55e", label)
        self.info_lbl.setText(f"EEG {eeg.rate:.0f} Hz")
        b = self.hub.streams.get("BATTERY")
        if b is not None and b.buf.size:
            self.battery.set_level(float(b.buf[0, -1]), age=time.monotonic() - b.last_rx)
        else:
            self.battery.set_level(None)  # the headband reports battery only every ~5 s

    def _redraw(self) -> None:
        if self.connected and self.hub.streams:
            self.plots.refresh(self.hub)

    def _update_quality(self) -> None:
        eeg = self.hub.streams.get("EEG")
        if not self.connected or eeg is None:
            return
        mains = float(self.mains_combo.currentData())
        results = {}
        for ch in eeg.channels:
            results[("EEG", ch)] = Q.assess(eeg.tail(ch, 4.0), eeg.fs, mains)
        for ch, pill in self.pills.items():
            pill.set_quality(results.get(("EEG", ch), {"state": Q.WAIT}))
        self.plots.set_quality(results)

    # ================================================================ recording
    def browse(self) -> None:
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Choose where to save recordings",
                                                       self.folder_edit.text() or os.path.expanduser("~"))
        if d:
            self.folder_edit.setText(d)
            self._save_settings()

    def start_recording(self) -> None:
        folder = self.folder_edit.text().strip()
        if not folder:
            self.browse()
            folder = self.folder_edit.text().strip()
            if not folder:
                return
        try:
            os.makedirs(folder, exist_ok=True)
            test = os.path.join(folder, ".oscilla_eeg_write_test")
            with open(test, "w") as fh:
                fh.write("ok")
            os.remove(test)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, "Cannot save here", f"This folder cannot be written to:\n{folder}\n\n{e}")
            return
        if not self.pid_edit.text().strip():
            r = QtWidgets.QMessageBox.question(self, "No participant ID",
                                               "No participant ID was entered. Record anyway?")
            if r != QtWidgets.QMessageBox.Yes:
                self.pid_edit.setFocus()
                return
        bad = [ch for ch, p in self.pills.items() if p.state.text() in ("Poor", "No signal")]
        if bad and self.dm.address != DEMO_ADDRESS:
            r = QtWidgets.QMessageBox.question(
                self, "Signal quality", f"These sensors look poor: {', '.join(c.replace('EEG_', '') for c in bad)}.\n"
                                        "Record anyway?")
            if r != QtWidgets.QMessageBox.Yes:
                return
        duration = None
        if self.fixed_rb.isChecked():
            duration = self.min_spin.value() * 60 + self.sec_spin.value()
            if duration <= 0:
                QtWidgets.QMessageBox.warning(self, "Length", "Set a recording length above zero.")
                return
        streams = {k: (st.fs, st.channels) for k, st in self.hub.streams.items()}
        try:
            self.recorder = Recorder(folder, self.pid_edit.text(), self.session_edit.text(), self.notes_edit.text(),
                                     self.dm.address, streams, local_clock(), duration,
                                     float(self.mains_combo.currentData()))
        except Exception as e:  # noqa: BLE001
            QtWidgets.QMessageBox.critical(self, "Could not start recording", str(e))
            return
        self._rec_closing_at = None
        self.reconnects = 0
        self.plots.markers = []
        self.marker_list.clear()
        self.progress.setVisible(duration is not None)
        self.progress.setValue(0)
        self.log(f"Recording started: {self.recorder.dir}")
        self.show_banner("Recording...", "error")
        self._save_settings()
        self._set_state()

    def stop_recording(self, reason: str = "stopped by user", immediate: bool = False) -> None:
        if not self.recording or self._rec_closing_at is not None:
            return
        now = local_clock()
        if self.recorder.end_lsl is None or now < self.recorder.end_lsl:
            self.recorder.end_lsl = now
        self._rec_reason = reason
        if immediate:
            self._close_recording()
        else:
            # keep pulling briefly so samples already in flight are saved
            self._rec_closing_at = time.monotonic()
            self.stop_btn.setEnabled(False)
            self.rec_lbl.setText("Saving...")

    def _check_recording(self) -> None:
        if self.recorder is None or self.recorder.closed:
            return
        r = self.recorder
        now = local_clock()
        if self._rec_closing_at is not None:
            if time.monotonic() - self._rec_closing_at > 0.8:
                self._close_recording()
            return
        elapsed = now - r.start_lsl
        if r.duration:
            remaining = max(r.duration - elapsed, 0)
            self.progress.setValue(int(100 * min(elapsed / r.duration, 1)))
            self.rec_lbl.setText(f"Recording  {self._fmt(elapsed)} / {self._fmt(r.duration)}  "
                                 f"({self._fmt(remaining)} left)")
            if now >= r.end_lsl:
                self._rec_reason = "planned duration reached"
                self._rec_closing_at = time.monotonic()
                self.rec_lbl.setText("Saving...")
        else:
            self.rec_lbl.setText(f"Recording  {self._fmt(elapsed)}")

    def _close_recording(self) -> None:
        r = self.recorder
        if r is None:
            return
        path = r.close(getattr(self, "_rec_reason", "stopped"))
        self._rec_closing_at = None
        self.progress.hide()
        n = r.samples.get("EEG", 0)
        secs = n / 256.0
        self.rec_lbl.setText(f"Saved {self._fmt(secs)} of EEG")
        self.log(f"Recording saved ({r.meta.get('stop_reason')}): {path}  samples={r.samples}")
        self.hide_banner()
        self._set_state()
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("Recording saved")
        box.setIcon(QtWidgets.QMessageBox.Information)
        box.setText(f"Saved {self._fmt(secs)} of data and {r.n_markers} marker(s).")
        box.setInformativeText(path)
        open_btn = box.addButton("Open folder", QtWidgets.QMessageBox.ActionRole)
        box.addButton(QtWidgets.QMessageBox.Ok)
        box.exec_()
        if box.clickedButton() is open_btn:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(path))

    @staticmethod
    def _fmt(s: float) -> str:
        s = int(round(s))
        return f"{s // 60:02d}:{s % 60:02d}" if s < 3600 else f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}"

    # ================================================================ markers
    def add_marker(self) -> None:
        if not self.recording or self._rec_closing_at is not None:
            return
        label = self.marker_edit.text().strip() or f"marker_{self.recorder.n_markers + 1}"
        self._marker(label)

    def _marker(self, label: str, auto: bool = False) -> None:
        t = local_clock()
        if self.recording:
            self.recorder.marker(label, t)
        self.plots.markers.append((t, label))
        self.plots.markers = self.plots.markers[-50:]
        rel = (t - self.recorder.start_lsl) if self.recording else 0
        n = self.recorder.n_markers if self.recording else 0
        self.marker_list.insertItem(0, f"#{n}  {self._fmt(rel)}  {label}")
        self.marker_list.setCurrentIndex(0)
        if not auto:
            self.statusBar().showMessage(f"Marker added: {label}", 3000)
        self._push_lsl_marker(label)
        self.log(f"Marker: {label}")

    def _push_lsl_marker(self, label: str) -> None:
        try:
            if self._marker_outlet is None:
                from mne_lsl.lsl import StreamInfo, StreamOutlet
                info = StreamInfo("Oscilla EEG Markers", "Markers", 1, 0.0, "string", "oscilla_eeg_markers")
                self._marker_outlet = StreamOutlet(info)
            self._marker_outlet.push_sample([label])
        except Exception as e:  # noqa: BLE001
            self.log(f"(LSL marker not sent: {e})")

    # ================================================================ close
    def closeEvent(self, ev: QtGui.QCloseEvent) -> None:
        if self.recording:
            r = QtWidgets.QMessageBox.question(self, "Quit?", "A recording is running. Stop it and quit?")
            if r != QtWidgets.QMessageBox.Yes:
                ev.ignore()
                return
            self.stop_recording("app closed", immediate=True)
        self._save_settings()
        self.poll_timer.stop()
        self.dm.shutdown()
        self.hub.close()
        ev.accept()


def _install_crash_handler() -> None:
    def hook(etype, value, tb):
        text = "".join(traceback.format_exception(etype, value, tb))
        path = os.path.join(app_data_dir(), "logs", "crash.log")
        try:
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(f"\n==== {datetime.now().isoformat()} ====\n{text}")
        except OSError:
            pass
        try:
            QtWidgets.QMessageBox.critical(None, "Unexpected error",
                                           f"Something went wrong:\n{value}\n\nDetails were saved to:\n{path}")
        except Exception:
            pass

    sys.excepthook = hook


def main() -> int:
    for stream in ("stdout", "stderr"):
        if getattr(sys, stream) is None:  # windowed exe
            setattr(sys, stream, open(os.devnull, "w"))
    if hasattr(QtCore.Qt, "AA_EnableHighDpiScaling"):
        QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling, True)
        QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_UseHighDpiPixmaps, True)
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    # Highlight colour for every widget that uses the palette (lists, menus, text selection):
    # light grey background, dark text, so selected text is never hidden.
    pal = app.palette()
    pal.setColor(QtGui.QPalette.Highlight, QtGui.QColor("#e2e8f0"))
    pal.setColor(QtGui.QPalette.HighlightedText, QtGui.QColor("#0f172a"))
    app.setPalette(pal)
    if sys.platform == "win32":  # taskbar shows our icon instead of grouping under python
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("OscillaEEG.Recorder")
        except Exception:  # noqa: BLE001
            pass
    _install_crash_handler()
    w = MainWindow()
    w.show()
    if "--selftest" in sys.argv:
        QtCore.QTimer.singleShot(500, lambda: _SelfTest(w))
    return app.exec_()


class _SelfTest(QtCore.QObject):
    """Oscilla EEG.exe --selftest : demo connect, 3 s recording, file check, exit.

    Result is written to %LOCALAPPDATA%\\Oscilla EEG\\selftest.txt (exit code 0 = pass).
    """

    def __init__(self, w: MainWindow):
        super().__init__(w)
        import tempfile

        self.w = w
        self.t0 = time.monotonic()
        self.step = "connect"
        self.dir = tempfile.mkdtemp(prefix="oscilla_eeg_selftest_")
        QtWidgets.QMessageBox.exec_ = lambda *_: 0
        QtWidgets.QMessageBox.question = staticmethod(lambda *a, **k: QtWidgets.QMessageBox.Yes)
        w.asked_channels = True
        w.device_combo.setCurrentIndex(w.device_combo.findData(DEMO_ADDRESS))
        w.connect_device()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(250)

    def tick(self) -> None:
        w = self.w
        if time.monotonic() - self.t0 > 60:
            return self.finish(False, f"timed out at step '{self.step}'")
        if self.step == "connect" and w.connected and w.plots.rows:
            self.step, self.t_conn = "settle", time.monotonic()
        elif self.step == "settle" and time.monotonic() - self.t_conn > 3:
            w.folder_edit.setText(self.dir)
            w.pid_edit.setText("SELFTEST")
            w.fixed_rb.setChecked(True)
            w.min_spin.setValue(0)
            w.sec_spin.setValue(3)
            w.start_recording()
            QtCore.QTimer.singleShot(1500, w.add_marker)
            self.step = "record"
        elif self.step == "record" and w.recorder is not None and w.recorder.closed:
            r = w.recorder
            n = r.samples.get("EEG", 0)
            ok = n == 3 * 256 and r.n_markers == 1 and os.path.exists(os.path.join(r.dir, f"{r.base}_EEG.csv"))
            self.finish(ok, f"EEG samples {n} (expected 768), markers {r.n_markers}, folder {r.dir}")

    def finish(self, ok: bool, detail: str) -> None:
        self.timer.stop()
        msg = f"{'PASS' if ok else 'FAIL'}: {detail}"
        try:
            with open(os.path.join(app_data_dir(), "selftest.txt"), "w", encoding="utf-8") as fh:
                fh.write(msg + "\n")
        except OSError:
            pass
        self.w.log("Self-test " + msg)
        self.w.dm.shutdown()
        QtWidgets.QApplication.instance().exit(0 if ok else 1)
