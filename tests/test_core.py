import json
import os
import time

import numpy as np
import pytest

from oscilla_eeg import quality as Q
from oscilla_eeg.recorder import Recorder


FS = 256.0


def _sig(kind, seconds=4.0, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * FS)) / FS
    base = 800.0
    if kind == "good":
        return base + 10 * np.sin(2 * np.pi * 10 * t) + 5 * rng.standard_normal(t.size)
    if kind == "flat":
        return np.full(t.size, base)
    if kind == "line":
        return base + 5 * rng.standard_normal(t.size) + 80 * np.sin(2 * np.pi * 60 * t)
    if kind == "big":
        return base + 300 * rng.standard_normal(t.size)
    raise ValueError(kind)


@pytest.mark.parametrize("kind,state", [("good", Q.GOOD), ("flat", Q.NONE), ("line", Q.POOR), ("big", Q.POOR)])
def test_quality_states(kind, state):
    assert Q.assess(_sig(kind), FS, 60.0)["state"] == state


def test_quality_needs_data():
    assert Q.assess(np.zeros(10), FS)["state"] == Q.WAIT


def test_recorder_trims_to_window(tmp_path):
    start = 100.0
    rec = Recorder(str(tmp_path), "P001", "base line", "n", "AA:BB", {"EEG": (FS, ["EEG_TP9", "EEG_AF7"])},
                   start, duration=2.0, mains=60.0)
    ts = start - 1 + np.arange(int(5 * FS)) / FS  # 1 s before to 4 s after start
    data = np.column_stack((np.arange(ts.size), -np.arange(ts.size))).astype(float)
    for i in range(0, ts.size, 32):
        rec.write("EEG", data[i:i + 32], ts[i:i + 32])
    rec.marker("go", start + 0.5)
    path = rec.close("test")
    base = os.path.basename(path)
    assert base.startswith("P001_base-line_")
    rows = np.loadtxt(os.path.join(path, f"{base}_EEG.csv"), delimiter=",", skiprows=1)
    assert rows.shape == (int(2 * FS), 4)
    assert rows[0, 1] >= 0 and rows[-1, 1] < 2.0
    meta = json.load(open(os.path.join(path, f"{base}_session.json")))
    assert meta["samples_written"]["EEG"] == int(2 * FS)
    assert meta["markers_written"] == 1
    m = open(os.path.join(path, f"{base}_markers.csv")).read().splitlines()
    assert m[1].split(",")[3] == "go"


def test_simulator_and_hub_roundtrip():
    import threading

    from oscilla_eeg.hub import LslHub
    from oscilla_eeg.simulator import run_simulator

    stop = threading.Event()
    th = threading.Thread(target=run_simulator, args=(stop,), daemon=True)
    th.start()
    hub = LslHub()
    t0 = time.time()
    while "EEG" not in hub.streams and time.time() - t0 < 10:
        hub.discover(want_device="DEMO", timeout=0.5)
    hub.discover(want_device="DEMO", timeout=0.5)
    assert {"EEG", "ACCGYRO", "OPTICS"} <= set(hub.streams)
    assert hub.streams["EEG"].channels[:4] == ["EEG_TP9", "EEG_AF7", "EEG_AF8", "EEG_TP10"]
    t1 = time.time()
    while time.time() - t1 < 2.5:
        hub.poll()
        time.sleep(0.05)
    ts = hub.streams["EEG"].ts
    rate = (ts.size - 1) / (ts[-1] - ts[0])
    assert abs(rate - 256) < 2, rate
    q = Q.assess(hub.streams["EEG"].tail("EEG_AF7", 2.0), 256.0)
    assert q["state"] in (Q.GOOD, Q.FAIR)
    stop.set()
    hub.close()
