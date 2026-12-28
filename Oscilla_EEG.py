"""Entry point (used by the desktop shortcut and by PyInstaller)."""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from oscilla_eeg.app import main

    sys.exit(main())
