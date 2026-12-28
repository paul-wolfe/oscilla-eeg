import multiprocessing
import sys

from oscilla_eeg.app import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
