"""Child-process workers.

Bluetooth (bleak + asyncio) runs in separate processes so it can never freeze
or crash the window, and so a stuck connection can always be killed.
These functions must stay at module level so Windows can spawn them.
"""
from __future__ import annotations

import sys
import threading
import time

DEMO_ADDRESS = "DEMO"


class _QueueWriter:
    """Sends print() output from the child to the GUI log."""

    def __init__(self, q, prefix=""):
        self.q = q
        self.prefix = prefix
        self._buf = ""

    def write(self, s):
        self._buf += str(s)
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            if line.strip():
                try:
                    self.q.put(("log", self.prefix + line.rstrip()))
                except Exception:
                    pass
        return len(s)

    def flush(self):
        pass

    def isatty(self):
        return False


def _redirect(q, prefix):
    w = _QueueWriter(q, prefix)
    sys.stdout = w
    sys.stderr = w


def scan_worker(q, timeout: float) -> None:
    _redirect(q, "")
    try:
        from OpenMuse.muse import find_muse

        devices = find_muse(timeout=timeout, verbose=True)
        q.put(("devices", [{"name": d.get("name") or "Muse", "address": d["address"]} for d in devices]))
    except Exception as e:  # noqa: BLE001
        q.put(("devices", []))
        q.put(("error", f"Scan failed: {e}. Is Bluetooth turned on?"))


def _watch_stop(stop_event) -> None:
    """When the GUI asks to stop, raise KeyboardInterrupt in the main thread.

    OpenMuse treats Ctrl+C as a clean shutdown, so the headband is disconnected properly.
    """
    import _thread

    stop_event.wait()
    _thread.interrupt_main()


def stream_worker(q, stop_event, address: str, sensors, preset: str) -> None:
    _redirect(q, "")
    threading.Thread(target=_watch_stop, args=(stop_event,), daemon=True).start()
    try:
        if address == DEMO_ADDRESS:
            from .simulator import run_simulator

            run_simulator(stop_event)
        else:
            from OpenMuse.stream import stream

            stream(address=address, preset=preset, sensors=sensors, verbose=True)
    except KeyboardInterrupt:
        pass
    except Exception as e:  # noqa: BLE001
        q.put(("error", f"Stream error: {e}"))
    finally:
        try:
            q.put(("stream_ended", None))
        except Exception:
            pass
        time.sleep(0.2)
