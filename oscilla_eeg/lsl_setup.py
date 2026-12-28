"""Quiet liblsl (no IPv6 warnings, no console spam).

Must run before mne_lsl is imported for the first time in a process.
"""
import atexit
import os
import tempfile

_done = False


def configure() -> None:
    global _done
    if _done:
        return
    _done = True
    if "LSLAPICFG" in os.environ:
        return
    try:
        fd, path = tempfile.mkstemp(prefix="lsl_api_", suffix=".cfg")
        with os.fdopen(fd, "w", encoding="ascii") as fh:
            fh.write("[ports]\nIPv6 = disable\n\n[log]\nlevel = -1\n")
    except OSError:
        return
    os.environ["LSLAPICFG"] = path

    def _cleanup() -> None:
        try:
            os.remove(path)
        except OSError:
            pass

    atexit.register(_cleanup)
