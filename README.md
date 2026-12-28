<div align="center">

<img src="oscilla_eeg/assets/icon.png" width="96" alt="Oscilla EEG icon">

# Oscilla EEG

**Point-and-click EEG recording for the Muse S Athena headband.**
Live signal quality, event markers and CSV export, with no command line.

[![Download](https://img.shields.io/github/v/release/paul-wolfe/oscilla-eeg?label=download&color=2563eb)](https://github.com/paul-wolfe/oscilla-eeg/releases/latest)
[![Tests](https://github.com/paul-wolfe/oscilla-eeg/actions/workflows/ci.yml/badge.svg)](https://github.com/paul-wolfe/oscilla-eeg/actions/workflows/ci.yml)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-lightgrey)
![Python](https://img.shields.io/badge/python-3.12-blue)
[![License: GPL v3](https://img.shields.io/badge/license-GPL--3.0-blue)](LICENSE)

<img src="docs/images/live-view.png" width="860" alt="Oscilla EEG live view with signal quality strip and four EEG channels">

</div>

Oscilla EEG is a desktop front end for [OpenMuse](https://github.com/DominiqueMakowski/OpenMuse). It was built so research assistants with no programming background can set up a headband, check signal quality, and record clean, timestamped EEG for a study.

## Download

**Most people only need this.** You do not need Python or any developer tools.

1. Open the [**latest release**](https://github.com/paul-wolfe/oscilla-eeg/releases/latest) and download `Oscilla-EEG-<version>-Windows-Setup.zip`.
2. Right-click the zip, choose **Extract All**, open the folder and double-click **Install.bat**.
3. Open **Oscilla EEG** from the Desktop shortcut. Choose *Demo headband (practice)* to try it without hardware.

No administrator rights are needed. The installer puts the app in `%LOCALAPPDATA%\Programs\Oscilla EEG`. The app is unsigned, so Windows SmartScreen may warn you: click **More info**, then **Run anyway**. A plain-language guide for new users is in the zip (`RA Quick Start.txt`).

## Features

| | |
|---|---|
| **Find and connect** | Scans for nearby headbands and lists them in a dropdown; remembers previous devices |
| **Live preview first** | Inspect the signal during setup, then press Record |
| **Signal quality** | Per-channel Good / Fair / Poor / No signal, plus a four-box headband-fit strip |
| **Channel picker** | Tick the channels to display (EEG, AUX, motion, optics, battery); everything is always recorded |
| **Signal or spectrum** | Switch between voltage traces and PSD, with adjustable window and scale |
| **Flexible recording** | Fixed length (auto-stops) or until you press Stop; CSV output, one folder per recording |
| **Event markers** | Button or `Ctrl+M`, drawn on the plots, saved to CSV and published as an LSL marker stream |
| **Robust** | Automatic reconnect if Bluetooth drops, with the gap marked in the data; battery indicator |
| **Fits small screens** | Auto compact layout for high-scaling laptops, collapsible side panel, Record / Stop always visible |
| **Training mode** | Built-in demo headband so new RAs can practice without hardware |

<table>
<tr>
<td width="50%"><img src="docs/images/recording.png" alt="Recording in progress with an event marker"><br><sub>Recording with an event marker</sub></td>
<td width="50%"><img src="docs/images/channel-picker.png" alt="Channel picker dialog"><br><sub>Channel picker</sub></td>
</tr>
</table>

## Signal quality

The Muse does not report electrode impedance over Bluetooth, so quality is **estimated from the signal itself** over the last 4 seconds (after a 1 Hz high-pass). Treat it as a practical fit indicator, not an impedance measurement.

| State | Rule (any condition) |
|---|---|
| No signal | RMS below 0.5 uV (flat) |
| Poor | RMS above 100 uV, 99% peak-to-peak above 400 uV, or mains power above 60% of 1-40 Hz power |
| Fair | RMS above 60 uV, peak-to-peak above 250 uV, or mains ratio above 15% |
| Good | otherwise |

Thresholds live in `THRESHOLDS` in [`oscilla_eeg/quality.py`](oscilla_eeg/quality.py) and are easy to tune on your own data.

## Recording format

One folder per recording, named `<participant>_<session>_<YYYYMMDD_HHMMSS>`:

```
P001_baseline_20261222_093015/
  ..._EEG.csv        EEG in microvolts, 256 Hz
  ..._ACCGYRO.csv    head motion
  ..._OPTICS.csv     optical (PPG) sensors
  ..._BATTERY.csv    battery level
  ..._markers.csv    event markers
  ..._session.json   participant, notes, device, sampling rates, channels, start/stop, stop reason
```

Sensor CSVs have columns `lsl_time, time_s, <channels>`. `time_s` is seconds since Record was pressed; `lsl_time` is the shared LSL clock for aligning with other LSL software. Saved data is **unfiltered**: the display filter only affects the screen.

## How it works

```mermaid
flowchart LR
    H[Muse S Athena] -- Bluetooth LE --> O[OpenMuse stream process]
    O -- LSL streams --> A[Oscilla EEG]
    A --> P[Live plots and quality]
    A --> R[CSV recorder]
    A -- LSL --> M[Marker stream]
```

OpenMuse's `find` and `stream` run in **separate processes**, so Bluetooth can never freeze the window and a stuck connection can always be killed. Oscilla EEG reads the LSL streams OpenMuse publishes, draws them with pyqtgraph, and writes the CSVs itself, which is why Record starts instantly without reconnecting the headband. OpenMuse is not modified.

**Stack:** Python 3.12, PyQt5, pyqtgraph, SciPy, [mne-lsl](https://mne.tools/mne-lsl/), PyInstaller.

## Project layout

```
Oscilla_EEG.py                 entry point
oscilla_eeg/app.py             main window and application logic
oscilla_eeg/widgets.py         channel picker, quality badges, plots
oscilla_eeg/hub.py             LSL inlets and rolling buffers
oscilla_eeg/device_manager.py  scan / stream child processes
oscilla_eeg/workers.py         child process entry points
oscilla_eeg/recorder.py        CSV writer
oscilla_eeg/quality.py         signal quality rules
oscilla_eeg/simulator.py       demo headband
installer/                     Install.bat, Uninstall.bat, RA Quick Start.txt
Oscilla_EEG.spec, build_exe.bat   exe build and packaging
tests/                         unit tests (no hardware needed)
```

## For developers

### Run from source

```
python -m venv .venv312
.venv312\Scripts\activate
pip install -r requirements.txt
python Oscilla_EEG.py
```

### Build the exe locally

Edit the `VENV=` line in `build_exe.bat` to point at your environment, then double-click it. It builds `dist\Oscilla EEG\Oscilla EEG.exe`, runs the self-test, and writes `Oscilla EEG Setup.zip`.

### Releases

Pushing a version tag builds the Windows installer on GitHub Actions and attaches it to a Release:

```
git tag v1.0
git push origin v1.0
```

### Tests

```
pip install pytest
python -m pytest tests
```

`Oscilla EEG.exe --selftest` runs a demo connection, a 3 s recording and a file check, and writes PASS or FAIL to `%LOCALAPPDATA%\Oscilla EEG\selftest.txt`.

## Known limitations

- Developed and tested against the **Muse S Athena** on **Windows**. Other Muse models and other operating systems are untested.
- Signal quality is an estimate (see above), not impedance.
- The exe is unsigned, so Windows SmartScreen warns on first run.

## Acknowledgements and disclaimer

Built on [OpenMuse](https://github.com/DominiqueMakowski/OpenMuse) by Dominique Makowski and contributors, which does all the Bluetooth and decoding work. Oscilla EEG is an independent project and is **not affiliated with or endorsed by Interaxon Inc.** Muse is a trademark of Interaxon. This software is for research use and is not a medical device.

## License and citation

Released under the [GNU GPL v3](LICENSE) (the PyQt5 dependency is GPL-licensed). Third-party components and their licenses are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). If you use Oscilla EEG in published work, please cite it using the "Cite this repository" button on GitHub (see [`CITATION.cff`](CITATION.cff)).
