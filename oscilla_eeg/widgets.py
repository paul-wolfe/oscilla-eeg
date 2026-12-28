"""Reusable widgets: channel picker dialog, quality badges, live plot panel."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PyQt5 import QtCore, QtGui, QtWidgets
from scipy.signal import butter, iirnotch, sosfiltfilt, tf2sos, welch

from . import quality as Q
from .hub import SENSOR_LABELS, SENSOR_ORDER

pg.setConfigOptions(antialias=True, background="w", foreground="#334155")

PALETTE = ["#2563eb", "#dc2626", "#059669", "#7c3aed", "#ea580c", "#0891b2",
           "#be185d", "#4d7c0f", "#a16207", "#475569"]
EEG_MAIN = ["EEG_TP9", "EEG_AF7", "EEG_AF8", "EEG_TP10"]


def is_eeg(key: str) -> bool:
    return key == "EEG"


# ------------------------------------------------------------------ dialog
class ChannelDialog(QtWidgets.QDialog):
    """Pick which channels to show, grouped by sensor."""

    def __init__(self, channel_map: dict, selected: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Choose channels to display")
        self.setMinimumWidth(420)
        self._boxes = []
        sel = set(map(tuple, selected))

        outer = QtWidgets.QVBoxLayout(self)
        intro = QtWidgets.QLabel(
            "Tick the channels you want to see. All channels are always recorded, "
            "whatever you pick here.")
        intro.setWordWrap(True)
        intro.setStyleSheet("color:#475569;")
        outer.addWidget(intro)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        inner = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(inner)
        for key in SENSOR_ORDER:
            if key not in channel_map:
                continue
            box = QtWidgets.QGroupBox(SENSOR_LABELS.get(key, key))
            grid = QtWidgets.QGridLayout(box)
            row_boxes = []
            for i, ch in enumerate(channel_map[key]):
                cb = QtWidgets.QCheckBox(ch.replace("EEG_", "").replace("OPTICS_", ""))
                cb.setToolTip(ch)
                cb.setChecked((key, ch) in sel)
                cb._id = (key, ch)
                grid.addWidget(cb, i // 4, i % 4)
                row_boxes.append(cb)
                self._boxes.append(cb)
            btns = QtWidgets.QHBoxLayout()
            for text, state in (("All", True), ("None", False)):
                b = QtWidgets.QPushButton(text)
                b.setFlat(True)
                b.setCursor(QtCore.Qt.PointingHandCursor)
                b.setStyleSheet("color:#2563eb;")
                b.clicked.connect(lambda _=False, bs=row_boxes, s=state: [x.setChecked(s) for x in bs])
                btns.addWidget(b)
            btns.addStretch(1)
            grid.addLayout(btns, (len(row_boxes) + 3) // 4, 0, 1, 4)
            lay.addWidget(box)
        lay.addStretch(1)
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)

        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText("Show selected")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        outer.addWidget(bb)
        avail = (parent.screen() if parent is not None else QtWidgets.QApplication.primaryScreen()).availableGeometry()
        self.resize(min(560, int(avail.width() * 0.9)), min(560, int(avail.height() * 0.85)))

    def selection(self) -> list:
        return [cb._id for cb in self._boxes if cb.isChecked()]


# ------------------------------------------------------------------ quality badge
class QualityPill(QtWidgets.QFrame):
    """Big coloured pill used in the 'headband fit' strip."""

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.setObjectName("pill")
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(0)
        self.name = QtWidgets.QLabel(name)
        self.name.setAlignment(QtCore.Qt.AlignCenter)
        self.name.setStyleSheet("font-weight:600;")
        self.state = QtWidgets.QLabel("Checking")
        self.state.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(self.name)
        lay.addWidget(self.state)
        self.set_quality({"state": Q.WAIT})

    def set_quality(self, q: dict) -> None:
        s = q.get("state", Q.WAIT)
        c = Q.COLORS[s]
        r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
        self.state.setText(Q.LABELS[s])
        self.setStyleSheet(
            f"#pill {{border:2px solid {c}; border-radius:10px; background:rgba({r},{g},{b},40);}}"
            f"QLabel {{color:#0f172a; background:transparent;}}")
        self.setToolTip(Q.describe(q))


class ChannelHeader(QtWidgets.QWidget):
    """Name + quality dot shown to the left of each plot."""

    def __init__(self, key: str, ch: str, color: str, parent=None):
        super().__init__(parent)
        self.setFixedWidth(118)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 0)
        lay.setSpacing(2)
        lay.addStretch(1)
        name = QtWidgets.QLabel(ch.replace("EEG_", "").replace("OPTICS_", ""))
        name.setStyleSheet(f"font-weight:600; color:{color};")
        name.setToolTip(f"{SENSOR_LABELS.get(key, key)}: {ch}")
        lay.addWidget(name)
        self.q = QtWidgets.QLabel("")
        self.q.setStyleSheet("color:#64748b; font-size:11px;")
        lay.addWidget(self.q)
        self.metric = QtWidgets.QLabel("")
        self.metric.setStyleSheet("color:#64748b; font-size:10px;")
        lay.addWidget(self.metric)
        lay.addStretch(1)
        self.has_quality = is_eeg(key)
        if self.has_quality:
            self.set_quality({"state": Q.WAIT})

    def set_quality(self, q: dict) -> None:
        if not self.has_quality:
            return
        s = q.get("state", Q.WAIT)
        self.q.setText(f"<span style='color:{Q.COLORS[s]}; font-size:14px;'>&#9679;</span> {Q.LABELS[s]}")
        self.metric.setText("" if s == Q.WAIT else f"RMS {q['rms']:.0f} uV")
        self.setToolTip(Q.describe(q))


# ------------------------------------------------------------------ battery
class BatteryIndicator(QtWidgets.QWidget):
    """Battery icon + percentage for the top bar. Amber below 30%, red below 15%."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.level = None
        self.age = 0.0
        self.setFixedHeight(28)
        self.setMinimumWidth(128)
        self.set_level(None)

    def set_level(self, level, age: float = 0.0) -> None:
        level = None if level is None or level != level else max(0.0, min(100.0, float(level)))
        if level == self.level and abs(age - self.age) < 5:
            return
        self.level, self.age = level, age
        if level is None:
            self.setToolTip("Battery level appears here a few seconds after the headband connects.")
        else:
            tip = f"Headband battery: {level:.0f}%"
            if level < 15:
                tip += "\nVery low. Charge the headband before the next session."
            elif level < 30:
                tip += "\nGetting low. Consider charging soon."
            if age > 30:
                tip += f"\n(last update {age:.0f} s ago)"
            self.setToolTip(tip)
        self.update()

    def sizeHint(self):
        return QtCore.QSize(132, 28)

    def paintEvent(self, _ev):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        lvl = self.level
        if lvl is None:
            col = QtGui.QColor("#94a3b8")
        elif lvl < 15:
            col = QtGui.QColor("#ef4444")
        elif lvl < 30:
            col = QtGui.QColor("#f59e0b")
        else:
            col = QtGui.QColor("#22c55e")
        h = self.height()
        bw, bh = 34, 16
        x0, y0 = 2, (h - bh) / 2
        body = QtCore.QRectF(x0, y0, bw, bh)
        p.setPen(QtGui.QPen(QtGui.QColor("#475569"), 1.6))
        p.setBrush(QtCore.Qt.NoBrush)
        p.drawRoundedRect(body, 3, 3)
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor("#475569"))
        p.drawRoundedRect(QtCore.QRectF(x0 + bw + 1, y0 + 4.5, 3, bh - 9), 1, 1)
        if lvl is not None:
            fill_w = max((bw - 5) * lvl / 100.0, 2.0)
            p.setBrush(col)
            p.drawRoundedRect(QtCore.QRectF(x0 + 2.5, y0 + 2.5, fill_w, bh - 5), 1.5, 1.5)
        f = self.font()
        f.setBold(True)
        f.setPointSize(11)
        p.setFont(f)
        p.setPen(QtGui.QColor("#0f172a") if lvl is not None else QtGui.QColor("#94a3b8"))
        text = "Battery --" if lvl is None else f"{lvl:.0f}%"
        p.drawText(QtCore.QRectF(x0 + bw + 10, 0, self.width() - bw - 14, h),
                   QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, text)


# ------------------------------------------------------------------ plots
class PlotPanel(QtWidgets.QWidget):
    """Stacked live plots, one per selected channel. Signal or PSD view."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = "signal"
        self.window = 10.0
        self.clean = True
        self.mains = 60.0
        self.eeg_range = None  # None = auto, else +/- uV
        self.rows = []  # dicts
        self.row_height = 110  # minimum height of each plot row (smaller in compact mode)
        self.markers = []  # (lsl_time, label)
        self._sos = {}

        self._scroll = QtWidgets.QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self._inner = QtWidgets.QWidget()
        self._grid = QtWidgets.QGridLayout(self._inner)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(2)
        self._scroll.setWidget(self._inner)

        self._empty = QtWidgets.QLabel("Connect a headband to see live data.")
        self._empty.setAlignment(QtCore.Qt.AlignCenter)
        self._empty.setStyleSheet("color:#94a3b8; font-size:16px;")

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._empty)
        lay.addWidget(self._scroll)
        self._scroll.hide()

    # ----- layout
    def set_channels(self, selection: list, fs_map: dict) -> None:
        for r in self.rows:
            r["header"].deleteLater()
            r["plot"].deleteLater()
        self.rows = []
        while self._grid.count():
            self._grid.takeAt(0)
        first = None
        for i, (key, ch) in enumerate(selection):
            color = PALETTE[i % len(PALETTE)]
            header = ChannelHeader(key, ch, color)
            pw = pg.PlotWidget()
            pw.setMinimumHeight(self.row_height)
            pw.setMenuEnabled(False)
            pw.hideButtons()
            pw.showGrid(x=True, y=True, alpha=0.25)
            pw.getPlotItem().getViewBox().setMouseEnabled(x=False, y=False)
            pw.getAxis("left").setWidth(48)
            curve = pw.plot(pen=pg.mkPen(color, width=1.2))
            if first is None:
                first = pw
            else:
                pw.setXLink(first)
            self._grid.addWidget(header, i, 0)
            self._grid.addWidget(pw, i, 1)
            self.rows.append({"key": key, "ch": ch, "header": header, "plot": pw, "curve": curve,
                              "fs": fs_map.get(key, 1.0), "lines": [], "band": None})
        self._grid.setColumnStretch(1, 1)
        has = bool(self.rows)
        self._empty.setVisible(not has)
        self._scroll.setVisible(has)
        if not has:
            self._empty.setText("No channels selected. Click 'Choose channels'.")
        self._apply_mode_axes()

    def set_row_height(self, h: int) -> None:
        self.row_height = int(h)
        for r in self.rows:
            r["plot"].setMinimumHeight(self.row_height)

    def show_message(self, text: str) -> None:
        self._empty.setText(text)
        if not self.rows:
            self._empty.show()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self._apply_mode_axes()

    def _apply_mode_axes(self) -> None:
        last = len(self.rows) - 1
        for i, r in enumerate(self.rows):
            p = r["plot"]
            for ln in r["lines"]:
                p.removeItem(ln)
            r["lines"] = []
            if r["band"] is not None:
                p.removeItem(r["band"])
                r["band"] = None
            if self.mode == "psd":
                p.setXLink(None)
                p.setLogMode(x=False, y=True)
                p.setLabel("bottom", "Frequency (Hz)" if i == last else None)
                if is_eeg(r["key"]):
                    band = pg.LinearRegionItem((8, 12), movable=False, brush=(37, 99, 235, 25), pen=pg.mkPen(None))
                    p.addItem(band)
                    r["band"] = band
            else:
                if i > 0:
                    p.setXLink(self.rows[0]["plot"])
                p.setLogMode(x=False, y=False)
                p.setLabel("bottom", "Seconds (0 = now)" if i == last else None)
            p.getAxis("bottom").setStyle(showValues=(i == last or self.mode == "psd"))

    # ----- filtering
    def _eeg_sos(self, fs: float):
        key = (fs, self.mains)
        if key not in self._sos:
            bp = butter(2, [1.0, 40.0], btype="bandpass", fs=fs, output="sos")
            if self.mains < fs / 2:
                b, a = iirnotch(self.mains, 30.0, fs)
                bp = np.vstack((bp, tf2sos(b, a)))
            self._sos[key] = bp
        return self._sos[key]

    def _prep(self, key: str, x: np.ndarray, fs: float) -> np.ndarray:
        x = np.asarray(x, dtype=float)
        if x.size == 0:
            return x
        if is_eeg(key) and self.clean and fs >= 100 and x.size > 3 * 18:
            try:
                return sosfiltfilt(self._eeg_sos(fs), x - np.median(x))
            except ValueError:
                pass
        return x - np.median(x) if key in ("EEG", "OPTICS") else x

    # ----- drawing
    def refresh(self, hub) -> None:
        if not self.rows:
            return
        for r in self.rows:
            st = hub.streams.get(r["key"])
            if st is None or r["ch"] not in st.channels or st.ts.size == 0:
                r["curve"].setData([], [])
                continue
            fs = st.fs
            if self.mode == "signal":
                n = max(int(self.window * fs), 2)
                i = st.channels.index(r["ch"])
                y = st.buf[i, -n:]
                t = st.ts[-y.size:]
                t = t - st.ts[-1]
                y = self._prep(r["key"], y, fs)
                r["curve"].setData(t, y)
                p = r["plot"]
                p.setXRange(-self.window, 0, padding=0)
                if is_eeg(r["key"]) and self.eeg_range and self.clean:
                    p.setYRange(-self.eeg_range, self.eeg_range, padding=0)
                else:
                    p.enableAutoRange(axis="y")
                self._draw_markers(r, st.ts[-1])
            else:
                if fs < 8:
                    r["curve"].setData([], [])
                    continue
                y = st.tail(r["ch"], min(self.window, 8.0))
                if y.size < int(2 * fs):
                    continue
                y = y - np.mean(y)
                f, pxx = welch(y, fs=fs, nperseg=int(2 * fs), noverlap=int(fs))
                fmax = 60.0 if is_eeg(r["key"]) else fs / 2
                m = (f >= 0.5) & (f <= fmax)
                r["curve"].setData(f[m], np.maximum(pxx[m], 1e-6))
                r["plot"].setXRange(0, fmax, padding=0)
                r["plot"].enableAutoRange(axis="y")

    def _draw_markers(self, r, now_lsl: float) -> None:
        p = r["plot"]
        visible = [(t - now_lsl, lab) for t, lab in self.markers if -self.window <= t - now_lsl <= 0]
        while len(r["lines"]) < len(visible):
            ln = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen("#f59e0b", width=2, style=QtCore.Qt.DashLine),
                                 label="", labelOpts={"position": 0.9, "color": "#b45309", "fill": (255, 255, 255, 200)})
            p.addItem(ln)
            r["lines"].append(ln)
        for k, ln in enumerate(r["lines"]):
            if k < len(visible):
                x, lab = visible[k]
                ln.setPos(x)
                ln.label.setFormat(lab if r is self.rows[0] else "")
                ln.show()
            else:
                ln.hide()

    def set_quality(self, results: dict) -> None:
        for r in self.rows:
            if (r["key"], r["ch"]) in results:
                r["header"].set_quality(results[(r["key"], r["ch"])])
