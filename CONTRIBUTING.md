# Contributing

Bug reports and pull requests are welcome.

- **Bugs:** open an issue and attach the newest log from `%LOCALAPPDATA%\Oscilla EEG\logs`. Do not attach recordings that contain participant data.
- **Development setup:** see "Run from source" in the README.
- **Tests:** `python -m pytest tests` (headless, uses the built-in demo headband, no hardware needed).
- **Scope:** the app is a front end for [OpenMuse](https://github.com/DominiqueMakowski/OpenMuse). Changes to device communication belong upstream.
