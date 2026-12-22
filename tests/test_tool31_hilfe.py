"""TOOL-31: ``--help`` und Tippfehler starten kein Werkzeug.

Geprueft wird der echte Aufruf als Kindprozess; ein Lauf, der trotzdem
losliefe, braeuchte Fenster oder schriebe Bilder ins Repo.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"


def _aufruf(name: str, *args: str):
    return subprocess.run([sys.executable, str(TOOLS / name), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=60, cwd=TOOLS.parent,
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})


@pytest.mark.parametrize("name", ["capture_test123_tempo_guide.py", "gen_vc_gallery.py",
                                  "render_apc_pages.py", "render_neue_demo_pages.py"])
def test_hilfe_und_tippfehler_starten_nichts(name):
    r = _aufruf(name, "--help")
    assert r.returncode == 0, r.stderr[-500:]
    assert "usage:" in r.stdout and "STAB-39" not in r.stderr
    r = _aufruf(name, "--hlep")
    assert r.returncode == 2 and "--hlep" in r.stderr


def test_kein_werkzeug_liest_seine_kommandozeile_nicht():
    """Neue Skripte: argparse, sys.argv oder ``nur_hilfe``. Die Show-Generatoren
    (``build_*``) sind ausgenommen, sie bauen in ihre eigene Zieldatei."""
    ohne = [p.name for p in TOOLS.glob("*.py")
            if not p.name.startswith(("_", "build_"))
            and "__main__" in (t := p.read_text(encoding="utf-8"))
            and not any(w in t for w in ("argparse", "sys.argv", "nur_hilfe("))]
    assert ohne == []
