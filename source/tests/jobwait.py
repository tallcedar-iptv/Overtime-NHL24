"""Tests wait for the job threads themselves, not only for the controller's busy flag.

The controller releases `busy` before it calls the job's `done()` (so `done()` may start the next job). A test that
only watched `busy` could continue while `done()` still ran. conftest wraps `jobs.run` to record every thread it
starts; `wait_jobs()` joins them, also those started by the end of another."""
import threading
import time

_threads = []
_lock = threading.Lock()


def record(thread):
    with _lock:
        _threads[:] = [t for t in _threads if t.is_alive()]
        _threads.append(thread)
    return thread


def wait_jobs(timeout=30):
    """Join every recorded job thread that is still alive until none is left (or `timeout` seconds pass)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        with _lock:
            alive = [t for t in _threads if t.is_alive() and t is not threading.current_thread()]
        if not alive:
            return True
        for t in alive:
            t.join(max(0.0, min(end - time.monotonic(), 1)))
    return False


def settle(ctl, timeout=30):
    """Wait until no job thread runs and the controller is not busy; asserts it."""
    end = time.monotonic() + timeout
    calm = 0
    while calm < 2 and time.monotonic() < end:
        wait_jobs(max(0.0, end - time.monotonic()))
        time.sleep(.005)
        calm = 0 if ctl.busy else calm + 1
    assert wait_jobs(0.1)
    assert not ctl.busy
