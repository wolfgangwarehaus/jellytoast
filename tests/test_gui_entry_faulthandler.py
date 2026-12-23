"""GUI-subsystem entry hardening — the silent Windows no-launch bug.

The pipx gui-script (``jellytoast.exe`` on Windows, pythonw generally)
runs with ``sys.stderr = None``; ``faulthandler.enable()`` raises
``RuntimeError`` there, which killed the app inside ``main()`` before
``app.exec()`` with no window and no error output (2026-06-10 Windows
round; the bare ``enable()`` shipped 2026-06-07, two days after the
last verified Windows install). ``_enable_faulthandler`` must tolerate
every stderr shape the entry point can meet.
"""

from __future__ import annotations

import faulthandler
import logging
import sys

import pytest

from jellytoast import boot_env
from jellytoast.app import _enable_faulthandler


def test_none_stderr_does_not_raise(monkeypatch):
    # The GUI-subsystem shape: no stderr at all. The old bare
    # faulthandler.enable() raised RuntimeError here.
    monkeypatch.setattr(sys, "stderr", None)
    _enable_faulthandler()  # must simply return


def test_fileno_less_stderr_does_not_raise(monkeypatch):
    # A replaced stream without a real file descriptor (test capture,
    # embedded hosts) — enable() raises from fileno(); must be swallowed.
    class _NoFileno:
        def write(self, *_a):
            return 0

    monkeypatch.setattr(sys, "stderr", _NoFileno())
    _enable_faulthandler()  # must not propagate


def test_real_stderr_enables(monkeypatch, capfd):
    # Sanity: with a real fd-backed stderr the crash hook does engage.
    was_enabled = faulthandler.is_enabled()
    monkeypatch.setattr(sys, "stderr", sys.__stderr__)
    try:
        _enable_faulthandler()
        assert faulthandler.is_enabled()
    finally:
        # Restore whatever pytest's own faulthandler plugin had set up.
        if not was_enabled:
            faulthandler.disable()


@pytest.mark.parametrize("windowed", [True, False], ids=["crash.log", "stderr"])
@pytest.mark.parametrize("platform, all_threads", [("win32", False), ("linux", True)])
def test_windows_never_dumps_running_threads(
    monkeypatch, tmp_path, platform, all_threads, windowed
):
    # On Windows the hook also runs for exceptions a library handles itself
    # (LuaJIT in libmpv); walking the other, running threads then crashed the
    # app at startup, 7 times in 120.
    calls = []
    monkeypatch.setattr(faulthandler, "enable", lambda *a, **kw: calls.append(kw))
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(boot_env, "_diag_log_dir", lambda: str(tmp_path))
    monkeypatch.setattr(boot_env, "_CRASH_LOG_FH", None)
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    if windowed:
        monkeypatch.setattr(sys, "stderr", None)
    try:
        _enable_faulthandler()
    finally:
        for h in [h for h in root.handlers if h not in before]:
            root.removeHandler(h)
            h.close()
        root.setLevel(level)
        if boot_env._CRASH_LOG_FH is not None:
            boot_env._CRASH_LOG_FH.close()
    assert [c["all_threads"] for c in calls] == [all_threads]
