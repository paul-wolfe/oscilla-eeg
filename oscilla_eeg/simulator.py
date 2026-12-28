"""A simulated Muse headband for training and testing without hardware.

Publishes LSL streams with the same names, types and channel labels as OpenMuse.
EEG has realistic offsets (~800 uV), alpha rhythm, and one deliberately noisy
channel so the quality indicators can be demonstrated.
"""
from __future__ import annotations

import time

import numpy as np

from . import lsl_setup

lsl_setup.configure()

from mne_lsl.lsl import StreamInfo, StreamOutlet, local_clock  # noqa: E402

DEVICE = "DEMO"

EEG = ["EEG_TP9", "EEG_AF7", "EEG_AF8", "EEG_TP10", "AUX_1", "AUX_2", "AUX_3", "AUX_4"]
ACCGYRO = ["ACC_X", "ACC_Y", "ACC_Z", "GYRO_X", "GYRO_Y", "GYRO_Z"]
OPTICS = ["OPTICS_LI_NIR", "OPTICS_RI_NIR", "OPTICS_LI_IR", "OPTICS_RI_IR"]


def _outlet(sensor, stype, names, fs):
    info = StreamInfo(f"Muse-{sensor} ({DEVICE})", stype, len(names), fs, "float32", f"{DEVICE}_{sensor.lower()}")
    info.desc.append_child_value("manufacturer", "Muse")
    info.desc.append_child_value("model", "Simulated")
    chans = info.desc.append_child("channels")
    for n in names:
        chans.append_child("channel").append_child_value("label", n)
    return StreamOutlet(info)


def _pink(rng, n, ch):
    white = rng.standard_normal((n, ch))
    f = np.fft.rfftfreq(n)
    f[0] = 1.0
    spec = np.fft.rfft(white, axis=0) / np.sqrt(f)[:, None]
    out = np.fft.irfft(spec, n=n, axis=0)
    return out / out.std(axis=0, keepdims=True)


def run_simulator(stop_event=None, duration: float | None = None) -> None:
    rng = np.random.default_rng()
    outs = {
        "EEG": (_outlet("EEG", "EEG", EEG, 256.0), 256.0),
        "ACCGYRO": (_outlet("ACCGYRO", "ACCGYRO", ACCGYRO, 52.0), 52.0),
        "OPTICS": (_outlet("OPTICS", "PPG", OPTICS, 64.0), 64.0),
    }
    batt = _outlet("BATTERY", "Battery", ["BATTERY_PERCENT"], 0.2)
    print("Simulated headband streaming (Demo mode).")

    t0 = local_clock()
    sent = {k: 0 for k in outs}
    last_batt = 0.0
    battery = 87.0
    offsets = np.array([780, 820, 805, 790, 0, 0, 0, 0], dtype=float)
    while True:
        if stop_event is not None and stop_event.is_set():
            break
        now = local_clock()
        if duration is not None and now - t0 > duration:
            break
        for key, (out, fs) in outs.items():
            target = int((now - t0) * fs)
            n = target - sent[key]
            if n < 2:
                continue
            idx = np.arange(sent[key], target)
            t = idx / fs
            if key == "EEG":
                x = 8 * _pink(rng, max(n, 16), 8)[:n]
                alpha = 12 * np.sin(2 * np.pi * 10 * t)[:, None] * (0.5 + 0.5 * np.sin(2 * np.pi * t / 20))[:, None]
                x[:, :4] += alpha
                # TP10 cycles through bad states every 30 s: line noise, then flat
                phase = (t % 30.0)
                line = 60 * np.sin(2 * np.pi * 60 * t) * ((phase > 10) & (phase < 18))
                x[:, 3] += line
                flat = (phase >= 20) & (phase < 25)
                x[flat, 3] = 0.0
                x[:, 4:] = 2 * rng.standard_normal((n, 4))
                x += offsets
                # occasional blink on frontal channels
                blink = np.exp(-(((t % 7.0) - 3.5) ** 2) / 0.01) * 150
                x[:, 1] += blink
                x[:, 2] += blink
            elif key == "ACCGYRO":
                x = np.zeros((n, 6))
                x[:, 2] = 1.0
                x += 0.01 * rng.standard_normal((n, 6))
                x[:, 3:] = 2 * np.sin(2 * np.pi * 0.2 * t)[:, None] + 0.5 * rng.standard_normal((n, 3))
            else:
                pulse = np.sin(2 * np.pi * 1.2 * t) ** 8
                x = 1000 + 30 * pulse[:, None] + 2 * rng.standard_normal((n, 4))
            stamps = t0 + idx / fs
            out.push_chunk(x.astype(np.float32), stamps)
            sent[key] = target
        if now - last_batt > 5.0:
            battery = max(battery - 0.1, 5)
            batt.push_sample(np.array([battery], dtype=np.float32), now)
            last_batt = now
        time.sleep(0.02)
    print("Simulated stream stopped.")
