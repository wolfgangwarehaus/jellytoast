"""The Mac app keeps libmpv's own FFmpeg (packaging/pyinstaller/mac_libs.py)."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "mac_libs", _ROOT / "packaging" / "pyinstaller" / "mac_libs.py"
)
mac_libs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mac_libs)

_BREW = "/opt/homebrew/lib/"
_DEPS = {
    "/stage/libmpv.2.dylib": [_BREW + "libavfilter.12.dylib", _BREW + "libavcodec.63.dylib"],
    _BREW + "libavfilter.12.dylib": [_BREW + "libavcodec.63.dylib", "/usr/lib/libz.1.dylib"],
    # Two that load each other must not hang the walk.
    _BREW + "libavcodec.63.dylib": [_BREW + "libavfilter.12.dylib", None],
}


def _imports(path):
    return {(str(dep), dep) for dep in _DEPS.get(path, [])}


def test_libmpv_gets_its_own_ffmpeg_not_qts():
    # As PyInstaller hands them over: the links are in datas.
    binaries = [
        ("libmpv.2.dylib", "/stage/libmpv.2.dylib", "BINARY"),
        ("libavfilter.12.dylib", _BREW + "libavfilter.12.dylib", "BINARY"),
        ("PySide6/Qt/lib/libavcodec.63.dylib", "/site/PySide6/Qt/lib/libavcodec.63.dylib", "BINARY"),
    ]
    datas = [
        ("libavcodec.63.dylib", "PySide6/Qt/lib/libavcodec.63.dylib", "SYMLINK"),
        ("QtCore", "PySide6/Qt/lib/QtCore.framework/Versions/A/QtCore", "SYMLINK"),
        ("jellytoast/icon.svg", "/src/icon.svg", "DATA"),
    ]
    out, rest, names = mac_libs.keep_libmpv_libs(
        binaries, datas, ["/stage/libmpv.2.dylib"], _imports
    )
    assert names == ["libavcodec.63.dylib"]
    assert out == binaries[:2] + [("libavcodec.63.dylib", _BREW + "libavcodec.63.dylib", "BINARY")]
    assert rest == datas[1:]


def test_different_names_are_left_alone():
    # The App Store build: its FFmpeg 7.1 next to Qt's 9.0.
    binaries = [("libmpv.2.dylib", "/stage/libmpv.2.dylib", "BINARY")]
    datas = [("libavcodec.99.dylib", "PySide6/Qt/lib/libavcodec.99.dylib", "SYMLINK")]
    out, rest, names = mac_libs.keep_libmpv_libs(
        binaries, datas, ["/stage/libmpv.2.dylib"], _imports
    )
    assert (out, rest, names) == (binaries, datas, [])


def test_a_start_test_without_libmpv_fails(tmp_path):
    """Offscreen the app must exit and say why, not wait behind a message."""
    # As in a built app: PyInstaller's own message, the loader's as the cause.
    (tmp_path / "mpv.py").write_text(
        "raise OSError('Failed to load dynlib/dll') from OSError('Symbol not found: _av_x')\n"
    )
    env = {
        **os.environ,
        "PYTHONPATH": f"{tmp_path}{os.pathsep}{_ROOT}",
        "QT_QPA_PLATFORM": "offscreen",
        "HOME": str(tmp_path),
        "XDG_CONFIG_HOME": str(tmp_path / "cfg"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "TMPDIR": str(tmp_path),
        "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
        "JT_INSTANCE_KEY": "jt-test-no-mpv",
    }
    r = subprocess.run(
        [sys.executable, "-m", "jellytoast"],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60,
    )
    assert r.returncode == 1
    assert "requires libmpv" in r.stderr and "Symbol not found: _av_x" in r.stderr
