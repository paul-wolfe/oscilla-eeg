# Third-party software

Oscilla EEG is released under the GNU GPL v3 (see `LICENSE`). It uses, and the Windows installer bundles, the following open-source components. Each remains under its own license.

| Component | Use | License (as declared by the project) |
|---|---|---|
| [OpenMuse](https://github.com/DominiqueMakowski/OpenMuse) | Muse device communication and decoding | MIT (declared in its `pyproject.toml`) |
| [PyQt5](https://www.riverbankcomputing.com/software/pyqt/) | User interface | GPL v3 |
| [pyqtgraph](https://www.pyqtgraph.org/) | Plotting | MIT |
| [mne-lsl](https://mne.tools/mne-lsl/) and liblsl | Lab Streaming Layer | BSD-3-Clause / MIT |
| [MNE-Python](https://mne.tools/) | Dependency of mne-lsl | BSD-3-Clause |
| [bleak](https://github.com/hbldh/bleak) | Bluetooth LE | MIT |
| [NumPy](https://numpy.org/), [SciPy](https://scipy.org/), [pandas](https://pandas.pydata.org/) | Numerics | BSD-3-Clause |
| [vispy](https://vispy.org/) | Dependency of mne-lsl | BSD-3-Clause |
| [PyInstaller](https://pyinstaller.org/) | Packaging the exe | GPL v2+ with a bootloader exception |

License names are given as understood at release time; check each project for its authoritative text.
