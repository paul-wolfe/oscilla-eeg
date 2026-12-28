"""Finds the Muse LSL streams published by OpenMuse and keeps rolling buffers."""
from __future__ import annotations

import re
import time
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from . import lsl_setup

lsl_setup.configure()

from mne_lsl.lsl import StreamInlet, local_clock, resolve_streams  # noqa: E402

__all__ = ["LslHub", "StreamState", "local_clock", "SENSOR_ORDER", "SENSOR_LABELS"]

SENSOR_ORDER = ["EEG", "ACCGYRO", "OPTICS", "BATTERY"]
SENSOR_LABELS = {
    "EEG": "EEG",
    "ACCGYRO": "Motion (accelerometer / gyroscope)",
    "OPTICS": "Optics (PPG / fNIRS)",
    "BATTERY": "Battery",
}
_STYPE_TO_KEY = {"EEG": "EEG", "ACCGYRO": "ACCGYRO", "PPG": "OPTICS", "Battery": "BATTERY"}


@dataclass
class StreamState:
    key: str
    name: str
    fs: float
    channels: list
    inlet: object
    capacity: int
    buf: np.ndarray = field(init=False)
    ts: np.ndarray = field(init=False)
    count: int = 0
    last_rx: float = 0.0
    _hist: deque = field(default_factory=deque)

    def __post_init__(self):
        self.buf = np.zeros((len(self.channels), 0))
        self.ts = np.zeros(0)
        self.last_rx = time.monotonic()

    def append(self, data: np.ndarray, ts: np.ndarray) -> None:
        d = np.asarray(data, dtype=float).T
        self.buf = np.concatenate((self.buf, d), axis=1)[:, -self.capacity:]
        self.ts = np.concatenate((self.ts, ts))[-self.capacity:]
        self.count += ts.size
        now = time.monotonic()
        self.last_rx = now
        self._hist.append((now, ts.size))
        while self._hist and now - self._hist[0][0] > 3.0:
            self._hist.popleft()

    @property
    def rate(self) -> float:
        """Measured samples per second over the last ~3 s."""
        if len(self._hist) < 2 or time.monotonic() - self.last_rx > 2.0:
            return 0.0
        span = self._hist[-1][0] - self._hist[0][0]
        if span <= 0:
            return 0.0
        return sum(n for _, n in list(self._hist)[1:]) / span

    def tail(self, channel: str, seconds: float) -> np.ndarray:
        i = self.channels.index(channel)
        n = max(int(seconds * self.fs), 1)
        return self.buf[i, -n:]


class LslHub:
    """Owns the LSL inlets for one headband."""

    def __init__(self, seconds: float = 30.0):
        self.seconds = seconds
        self.streams: dict = {}
        self.device_id = None

    @staticmethod
    def device_id_from_name(name: str) -> str:
        m = re.search(r"\((.*)\)\s*$", name)
        return m.group(1) if m else name

    def discover(self, want_device: str | None = None, timeout: float = 0.3) -> list:
        """Open any new Muse streams. Returns the list of newly opened sensor keys."""
        try:
            infos = resolve_streams(timeout=timeout)
        except Exception:
            return []
        groups: dict = {}
        for info in infos:
            if info.name.startswith("Muse-"):
                groups.setdefault(self.device_id_from_name(info.name), []).append(info)
        if not groups:
            return []
        if self.device_id is None:
            if want_device:
                norm = want_device.replace(":", "").replace("-", "").upper()
                match = [g for g in groups if g.replace(":", "").replace("-", "").upper() == norm
                         or norm in g.replace(":", "").replace("-", "").upper()]
                if not match and len(groups) > 1:
                    return []
                self.device_id = (match or sorted(groups))[0]
            else:
                self.device_id = sorted(groups)[0]
        opened = []
        for info in groups.get(self.device_id, []):
            key = _STYPE_TO_KEY.get(info.stype)
            if key is None or key in self.streams:
                continue
            try:
                inlet = StreamInlet(info, max_buffered=60)
                inlet.open_stream(timeout=3.0)
                names = inlet.get_sinfo().get_channel_names()
            except Exception:
                continue
            if not names or len(names) != info.n_channels:
                names = [f"{key}_{i + 1}" for i in range(info.n_channels)]
            fs = float(info.sfreq)
            cap = int(fs * self.seconds) if fs >= 1 else 64
            self.streams[key] = StreamState(key, info.name, fs, list(names), inlet, cap)
            opened.append(key)
        return opened

    def poll(self) -> list:
        """Pull everything new. Returns [(key, data[n, ch], ts[n]), ...]."""
        out = []
        for key, st in self.streams.items():
            try:
                data, ts = st.inlet.pull_chunk(timeout=0.0)
            except Exception:
                continue
            if ts is not None and len(ts):
                data = np.asarray(data, dtype=float)
                ts = np.asarray(ts, dtype=float)
                st.append(data, ts)
                out.append((key, data, ts))
        return out

    def channel_map(self) -> dict:
        return {k: list(self.streams[k].channels) for k in SENSOR_ORDER if k in self.streams}

    def close(self) -> None:
        for st in self.streams.values():
            try:
                st.inlet.close_stream()
            except Exception:
                pass
        self.streams.clear()
        self.device_id = None
