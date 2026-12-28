"""Writes a recording session to CSV.

Each session gets its own folder:

    <output>/<participant>_<session>_<YYYYMMDD_HHMMSS>/
        ..._EEG.csv       lsl_time, time_s, EEG_TP9, EEG_AF7, ...
        ..._ACCGYRO.csv
        ..._OPTICS.csv
        ..._BATTERY.csv
        ..._markers.csv   lsl_time, time_s, wall_clock, label
        ..._session.json  participant, notes, device, channels, sampling rates, start/stop

time_s is seconds since Record was pressed. lsl_time is the shared LSL clock,
which lets you align with other LSL software (e.g. a stimulus program).
"""
from __future__ import annotations

import csv
import json
import os
import re
from datetime import datetime

import numpy as np


def safe_name(s: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "-", (s or "").strip()).strip("-")
    return s


class Recorder:
    def __init__(self, folder: str, participant: str, session: str, notes: str,
                 device: str, streams: dict, start_lsl: float, duration: float | None,
                 mains: float):
        """streams: {key: (fs, [channel names])}"""
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        parts = [p for p in (safe_name(participant), safe_name(session)) if p]
        self.base = "_".join(parts + [stamp]) if parts else f"recording_{stamp}"
        self.dir = os.path.join(folder, self.base)
        os.makedirs(self.dir, exist_ok=False)
        self.start_lsl = start_lsl
        self.end_lsl = start_lsl + duration if duration else None
        self.duration = duration
        self.samples = {k: 0 for k in streams}
        self.n_markers = 0
        self._files = {}
        self._writers = {}
        for key, (fs, chans) in streams.items():
            f = open(os.path.join(self.dir, f"{self.base}_{key}.csv"), "w", newline="", encoding="utf-8")
            w = csv.writer(f)
            w.writerow(["lsl_time", "time_s", *chans])
            self._files[key] = f
            self._writers[key] = w
        mf = open(os.path.join(self.dir, f"{self.base}_markers.csv"), "w", newline="", encoding="utf-8")
        self._files["_markers"] = mf
        self._mw = csv.writer(mf)
        self._mw.writerow(["lsl_time", "time_s", "wall_clock", "label"])
        self.meta = {
            "app": "Oscilla EEG",
            "participant": participant,
            "session": session,
            "notes": notes,
            "device": device,
            "start_wall_clock": datetime.now().isoformat(timespec="seconds"),
            "start_lsl_time": start_lsl,
            "planned_duration_s": duration,
            "mains_hz": mains,
            "streams": {k: {"sampling_rate_hz": fs, "channels": list(ch)} for k, (fs, ch) in streams.items()},
            "units": {"EEG": "microvolts", "ACC": "g", "GYRO": "deg/s"},
        }
        self._write_meta()
        self.closed = False

    def _write_meta(self) -> None:
        with open(os.path.join(self.dir, f"{self.base}_session.json"), "w", encoding="utf-8") as f:
            json.dump(self.meta, f, indent=2)

    def write(self, key: str, data: np.ndarray, ts: np.ndarray) -> None:
        if self.closed or key not in self._writers:
            return
        keep = ts >= self.start_lsl
        if self.end_lsl is not None:
            keep &= ts < self.end_lsl
        if not keep.any():
            return
        ts = ts[keep]
        data = data[keep]
        rel = ts - self.start_lsl
        rows = np.column_stack((ts, rel, data))
        fmt = ["%.6f", "%.6f"] + ["%.4f"] * data.shape[1]
        f = self._files[key]
        np.savetxt(f, rows, fmt=fmt, delimiter=",")
        self.samples[key] += ts.size

    def marker(self, label: str, lsl_time: float) -> None:
        if self.closed:
            return
        self._mw.writerow([f"{lsl_time:.6f}", f"{lsl_time - self.start_lsl:.6f}",
                           datetime.now().isoformat(timespec="milliseconds"), label])
        self._files["_markers"].flush()
        self.n_markers += 1

    def finished_by_duration(self, newest_lsl: float) -> bool:
        return self.end_lsl is not None and newest_lsl >= self.end_lsl

    def close(self, reason: str = "stopped") -> str:
        if self.closed:
            return self.dir
        self.closed = True
        for f in self._files.values():
            try:
                f.close()
            except Exception:
                pass
        self.meta["stop_wall_clock"] = datetime.now().isoformat(timespec="seconds")
        self.meta["stop_reason"] = reason
        self.meta["samples_written"] = self.samples
        self.meta["markers_written"] = self.n_markers
        self._write_meta()
        return self.dir
