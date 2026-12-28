"""Starts, watches and stops the scan / stream child processes for the GUI."""
from __future__ import annotations

import multiprocessing as mp
import queue as _queue

from PyQt5 import QtCore

from .workers import DEMO_ADDRESS, scan_worker, stream_worker

_CTX = mp.get_context("spawn")


class DeviceManager(QtCore.QObject):
    log = QtCore.pyqtSignal(str)
    error = QtCore.pyqtSignal(str)
    devices_found = QtCore.pyqtSignal(list)
    scan_finished = QtCore.pyqtSignal()
    stream_ended = QtCore.pyqtSignal(bool)  # True if the user asked for it

    def __init__(self, parent=None):
        super().__init__(parent)
        self._q = _CTX.Queue()
        self._scan_proc = None
        self._stream_proc = None
        self._stop_event = None
        self._user_stop = False
        self.address = None
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self._drain)
        self._timer.start(100)

    # ---------- scanning ----------
    @property
    def scanning(self) -> bool:
        return self._scan_proc is not None and self._scan_proc.is_alive()

    def scan(self, timeout: float = 8.0) -> None:
        if self.scanning:
            return
        self._scan_proc = _CTX.Process(target=scan_worker, args=(self._q, timeout), daemon=True)
        self._scan_proc.start()

    def cancel_scan(self) -> None:
        if self.scanning:
            self._scan_proc.terminate()
            self._scan_proc.join(2)
        self._scan_proc = None
        self.scan_finished.emit()

    # ---------- streaming ----------
    @property
    def streaming(self) -> bool:
        return self._stream_proc is not None and self._stream_proc.is_alive()

    def start_stream(self, address: str, sensors=None, preset: str = "p1041") -> None:
        if self.streaming:
            return
        self.address = address
        self._user_stop = False
        self._stop_event = _CTX.Event()
        self._stream_proc = _CTX.Process(
            target=stream_worker,
            args=(self._q, self._stop_event, address, sensors, preset),
            daemon=True,
        )
        self._stream_proc.start()
        self.log.emit("Connecting to demo headband..." if address == DEMO_ADDRESS
                      else f"Connecting to {address}...")

    def stop_stream(self, wait: float = 6.0) -> None:
        if self._stream_proc is None:
            return
        self._user_stop = True
        if self._stop_event is not None:
            self._stop_event.set()
        self._stream_proc.join(wait)
        if self._stream_proc.is_alive():
            self.log.emit("Headband did not disconnect cleanly; forcing stop.")
            self._stream_proc.terminate()
            self._stream_proc.join(2)
        self._stream_proc = None
        self._drain()

    def shutdown(self) -> None:
        self.stop_stream(wait=4.0)
        if self.scanning:
            self._scan_proc.terminate()

    # ---------- messages from children ----------
    def _drain(self) -> None:
        while True:
            try:
                kind, payload = self._q.get_nowait()
            except _queue.Empty:
                break
            except Exception:
                break
            if kind == "log":
                self.log.emit(payload)
            elif kind == "error":
                self.error.emit(payload)
            elif kind == "devices":
                self.devices_found.emit(payload)
            elif kind == "stream_ended":
                pass
        if self._scan_proc is not None and not self._scan_proc.is_alive():
            self._scan_proc = None
            self.scan_finished.emit()
        if self._stream_proc is not None and not self._stream_proc.is_alive():
            self._stream_proc = None
            self.stream_ended.emit(self._user_stop)
