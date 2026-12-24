"""The phone UI's shaders: every source has its compiled .qsb next to it,
and the .qsb is current (packages ship the .qsb; nothing compiles at
install time — dev/build_shaders.sh rebuilds them)."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SHADERS = Path(__file__).resolve().parents[1] / "jellytoast" / "quick" / "qml" / "shaders"
SOURCES = sorted([*SHADERS.glob("*.frag"), *SHADERS.glob("*.vert")])


def _qsb() -> str | None:
    venv = Path(sys.executable).parent / "pyside6-qsb"
    return str(venv) if venv.exists() else shutil.which("pyside6-qsb")


def test_there_are_shaders():
    assert SOURCES, "no shader sources found"


@pytest.mark.parametrize("src", SOURCES, ids=lambda p: p.name)
def test_every_shader_is_compiled(src):
    assert (src.parent / (src.name + ".qsb")).exists(), f"run dev/build_shaders.sh for {src.name}"


@pytest.mark.parametrize("src", SOURCES, ids=lambda p: p.name)
def test_compiled_shader_is_current(src):
    # By what it was built from: its bytes differ between Qt versions.
    built = dict(
        reversed(line.split(maxsplit=1))
        for line in (SHADERS / "sources.sha256").read_text().splitlines()
    )
    assert built.get(src.name) == hashlib.sha256(src.read_bytes()).hexdigest(), (
        f"{src.name}.qsb is stale — run dev/build_shaders.sh"
    )


@pytest.mark.parametrize("src", SOURCES, ids=lambda p: p.name)
def test_shader_still_compiles(src, tmp_path):
    qsb = _qsb()
    if qsb is None:
        pytest.skip("pyside6-qsb not available")
    out = tmp_path / (src.name + ".qsb")
    subprocess.run(
        [qsb, "--glsl", "100 es,300 es,120,150", "--hlsl", "50", "--msl", "12", "-o", str(out), str(src)],
        check=True,
        capture_output=True,
    )
    assert out.stat().st_size > 0
