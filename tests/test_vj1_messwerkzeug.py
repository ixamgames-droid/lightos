"""VJ-1a: Messwerkzeug ``tools/vj_messung.py``.

* Ohne ``LIGHTOS_ECHTE_AUSGABE=1`` nie Vollbild — auch nicht mit ``--vollbild``
  (conftest setzt die Variable fuer die Ausgabe-Attrappen, hier wird sie
  ausdruecklich entfernt).
* Offscreen laeuft das Werkzeug kurz durch und liefert Kennzahlen.

Gegenprobe: liefert ``anzeige_modus`` ohne die Freigabe-Pruefung "vollbild",
geht das Fenster ins Vollbild und ``test_ohne_freigabe_kein_vollbild`` wird rot.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                                    # noqa: E402

_WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _werkzeug():
    pfad = os.path.join(_WURZEL, "tools", "vj_messung.py")
    spec = importlib.util.spec_from_file_location("vj_messung_test", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def vm():
    return _werkzeug()


def test_ohne_freigabe_kein_vollbild(vm, monkeypatch):
    monkeypatch.delenv("LIGHTOS_ECHTE_AUSGABE", raising=False)
    assert not vm.vollbild_erlaubt()
    assert vm.anzeige_modus(True) == "fenster"
    erg = vm.messe_anzeige(0.1, 64, 36, vollbild_gewuenscht=True)
    assert erg["modus"] == "fenster"
    assert erg["vollbild"] is False


def test_falscher_wert_gibt_nicht_frei(vm, monkeypatch):
    for wert in ("0", "ja", "true", ""):
        monkeypatch.setenv("LIGHTOS_ECHTE_AUSGABE", wert)
        assert vm.anzeige_modus(True) == "fenster"


def test_mit_freigabe_nur_auf_wunsch_vollbild(vm, monkeypatch):
    monkeypatch.setenv("LIGHTOS_ECHTE_AUSGABE", "1")
    assert vm.anzeige_modus(False) == "fenster"
    assert vm.anzeige_modus(True) == "vollbild"


def test_fenstertitel_nennt_probelauf(vm, monkeypatch):
    monkeypatch.delenv("LIGHTOS_ECHTE_AUSGABE", raising=False)
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    f = vm.erzeuge_fenster(64, 36, True)
    try:
        assert "PROBELAUF" in f.windowTitle()
        assert not f.isFullScreen()
    finally:
        f.deleteLater()
        app.processEvents()


def test_offscreen_lauf_endet_sauber(vm, monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("LIGHTOS_ECHTE_AUSGABE", raising=False)
    # Klein halten: nur zwei Inhalte und eine Groesse.
    monkeypatch.setattr(vm, "MESS_INHALTE", ("tunnel", "matrix_chase"))
    monkeypatch.setattr(vm, "GROESSEN", ((64, 36),))
    ziel = tmp_path / "m.json"
    rc = vm.main(["--dauer", "0.1", "--bilder", "2", "--anzeigen", "--vollbild",
                  "--json", str(ziel)])
    assert rc == 0
    daten = json.loads(ziel.read_text(encoding="utf-8"))
    assert {r["inhalt"] for r in daten["render"]} == {"tunnel", "matrix_chase", "2x2 (4 Inhalte)",
                                                    "Clip 3 Ebenen"}  # VJ-5
    assert all(r["n"] >= 1 for r in daten["render"])
    assert daten["jitter"][0]["last"] == "ohne Renderer"
    assert daten["jitter"][1]["render_fps"] >= 0
    assert daten["anzeige"]["vollbild"] is False
    aus = capsys.readouterr()
    assert "| tunnel | 64x36 |" in aus.out
    assert "kein Vollbild" in aus.err


def test_werkzeug_importiert_kein_qt_ohne_anzeige():
    import subprocess
    code = ("import sys, importlib.util; "
            f"spec = importlib.util.spec_from_file_location('vm', {os.path.join(_WURZEL, 'tools', 'vj_messung.py')!r}); "
            "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); "
            "print([n for n in sys.modules if n.startswith('PySide6')])")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", cwd=_WURZEL, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "[]"
