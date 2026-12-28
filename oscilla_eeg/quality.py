"""Signal-quality heuristics for dry-electrode EEG (Muse).

The Muse does not report electrode impedance over Bluetooth, so quality is
estimated from the signal itself:

* flat or near-zero variation        -> "No signal" (electrode off the skin)
* very large amplitude or drift      -> "Poor"
* strong mains (50/60 Hz) pickup     -> "Fair" or "Poor"

These are practical rules of thumb, not a calibrated impedance measurement.
Thresholds are in microvolts and can be tuned in THRESHOLDS.
"""
from __future__ import annotations

import numpy as np
from scipy.signal import butter, sosfiltfilt, welch

GOOD, FAIR, POOR, NONE, WAIT = "good", "fair", "poor", "none", "wait"

LABELS = {GOOD: "Good", FAIR: "Fair", POOR: "Poor", NONE: "No signal", WAIT: "Checking"}
COLORS = {
    GOOD: "#22c55e",
    FAIR: "#eab308",
    POOR: "#ef4444",
    NONE: "#6b7280",
    WAIT: "#9ca3af",
}

THRESHOLDS = {
    "flat_rms": 0.5,       # below this: no signal
    "fair_rms": 60.0,
    "poor_rms": 100.0,
    "fair_p2p": 250.0,
    "poor_p2p": 400.0,
    "fair_line": 0.15,     # mains power / 1-40 Hz power
    "poor_line": 0.60,
}

_SOS_CACHE: dict = {}


def _highpass(fs: float) -> np.ndarray:
    if fs not in _SOS_CACHE:
        _SOS_CACHE[fs] = butter(2, 1.0, btype="highpass", fs=fs, output="sos")
    return _SOS_CACHE[fs]


def assess(x: np.ndarray, fs: float, mains: float = 60.0) -> dict:
    """Return {'state', 'rms', 'p2p', 'line_ratio'} for a short EEG segment (uV)."""
    x = np.asarray(x, dtype=float)
    out = {"state": WAIT, "rms": float("nan"), "p2p": float("nan"), "line_ratio": float("nan")}
    x = x[np.isfinite(x)]
    if x.size < int(1.5 * fs):
        return out

    x = x - x.mean()
    if np.ptp(x) < 1e-6:
        out.update(state=NONE, rms=0.0, p2p=0.0, line_ratio=0.0)
        return out

    xh = sosfiltfilt(_highpass(fs), x)
    rms = float(np.sqrt(np.mean(xh**2)))
    p2p = float(np.percentile(xh, 99.5) - np.percentile(xh, 0.5))

    nper = int(min(xh.size, fs))  # 1 s segments, 1 Hz resolution
    f, p = welch(xh, fs=fs, nperseg=nper, noverlap=nper // 2)
    broad = p[(f >= 1) & (f <= 40)].sum()
    line = p[(f >= mains - 2) & (f <= mains + 2)].sum() if mains < fs / 2 else 0.0
    ratio = float(line / max(broad, 1e-12))
    out.update(rms=rms, p2p=p2p, line_ratio=ratio)

    t = THRESHOLDS
    if rms < t["flat_rms"]:
        out["state"] = NONE
    elif rms > t["poor_rms"] or p2p > t["poor_p2p"] or ratio > t["poor_line"]:
        out["state"] = POOR
    elif rms > t["fair_rms"] or p2p > t["fair_p2p"] or ratio > t["fair_line"]:
        out["state"] = FAIR
    else:
        out["state"] = GOOD
    return out


TIPS = {
    GOOD: "Looks clean.",
    FAIR: "Usable. Check the fit and ask the participant to relax their face.",
    POOR: "Noisy or drifting. Adjust the headband, clear hair from the sensor, keep still.",
    NONE: "Flat signal. The sensor is probably not touching the skin.",
}


def describe(q: dict) -> str:
    if q.get("state") in (WAIT, None):
        return "Checking signal (needs a few seconds of data)."
    return (
        f"{LABELS[q['state']]}: {TIPS[q['state']]}\n"
        f"RMS {q['rms']:.1f} uV | peak-to-peak {q['p2p']:.0f} uV | "
        f"mains noise ratio {q['line_ratio']:.2f}"
    )
