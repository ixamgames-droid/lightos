"""RIG-2/VJ-3 — bewegte Lasten: LightOS gibt nichts an Antriebe aus.

Entscheidung vom 22.12.2026 (docs/KONZEPT_BEWEGTE_LASTEN.md): erst Planung und
Anzeige. Die Umrechnungen Hoehe/Winkel -> DMX-Wert duerfen deshalb nirgends
eingebunden sein. Wird dieser Test rot, fehlt nicht eine Ausnahme hier, sondern
das ausdrueckliche Ja des Projektinhabers zu Stufe C.
"""
from __future__ import annotations

import re
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
QUELLEN = {"hubprofil.py": "hoehe_zu_dmx", "kippachse.py": "winkel_zu_dmx"}


def verstoesse(dateien) -> list[str]:
    """``dateien``: Paare (Name, Text). Jede Nennung zaehlt, auch ueber
    ``getattr`` oder einen Umweg-Import."""
    muster = re.compile("|".join(QUELLEN.values()))
    return [f"{name}:{nr}" for name, text in dateien if Path(name).name not in QUELLEN
            for nr, zeile in enumerate(text.splitlines(), 1) if muster.search(zeile)]


def test_umrechnung_in_dmx_wird_nirgends_benutzt():
    for datei, funktion in QUELLEN.items():
        assert f"def {funktion}(" in (SRC / "core/stage" / datei).read_text(encoding="utf-8"), \
            "umbenannt? Dann hier nachziehen, sonst prueft der Test nichts"
    alle = [(str(p.relative_to(SRC)), p.read_text(encoding="utf-8")) for p in SRC.rglob("*.py")]
    assert len(alle) > 200
    assert verstoesse(alle) == []


def test_der_waechter_findet_einen_verstoss():
    boese = "from src.core.stage import hubprofil\nwert = getattr(hubprofil, 'hoehe_zu_dmx')(1, 0, 5)\n"
    assert verstoesse([("ui/x.py", boese)]) == ["ui/x.py:2"]
