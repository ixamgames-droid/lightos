"""VJ-1e: welcher Monitor zeigt welchen Bildschirm? — Qt-frei.

Regeln (Bauplan VJ-1, Schritt 4):

* Gewaehlt wird nach dem **Anschlussnamen** (``QScreen.name()``, z. B.
  ``HDMI-1``). Hersteller und Seriennummer werden nie gespeichert.
* Der **Primaerschirm ist nie Ziel** — dort sitzt die Bedienung. Ein
  Vollbild darauf saehe aus wie ein Absturz und verdeckte BLACKOUT.
* **Fehlt** der gespeicherte Monitor (abgezogen, Beamer aus), gibt es KEIN
  Ziel: das Fenster bleibt versteckt und springt nie auf einen anderen
  Schirm, schon gar nicht auf den Bedienschirm. Kommt ein Schirm mit dem
  Namen zurueck, wird er wieder Ziel.

Die Qt-Seite (``bildschirm_fenster``) baut aus ``QGuiApplication.screens()``
eine Liste :class:`SchirmInfo` und fragt :func:`ziel`.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SchirmInfo:
    name: str
    primaer: bool = False
    breite: int = 0
    hoehe: int = 0

    @property
    def anzeige(self) -> str:
        groesse = f" ({self.breite}×{self.hoehe})" if self.breite and self.hoehe else ""
        return f"{self.name}{groesse}" + (" — Bedienschirm" if self.primaer else "")


def ziel(wunsch: str, schirme) -> SchirmInfo | None:
    """Zielschirm fuer den gespeicherten Anschlussnamen ``wunsch``.

    ``None``, wenn nichts gewaehlt ist, der Monitor fehlt oder er der
    Primaerschirm ist. Nie ein Ersatzschirm."""
    name = str(wunsch or "").strip()
    if not name:
        return None
    for s in schirme or ():
        if s.name == name:
            return None if s.primaer else s
    return None


def waehlbare(schirme) -> list[SchirmInfo]:
    """Schirme, die man einem Bildschirm zuweisen kann (ohne Primaerschirm)."""
    return [s for s in schirme or () if not s.primaer and s.name]


def vorschlag(schirme, belegt=()) -> str:
    """Anschlussname fuer einen neuen Bildschirm: der erste waehlbare Schirm,
    den noch kein anderer Bildschirm nutzt; sonst leer (nicht zugewiesen)."""
    besetzt = {str(b) for b in belegt or ()}
    for s in waehlbare(schirme):
        if s.name not in besetzt:
            return s.name
    return ""


def status_text(wunsch: str, schirme) -> str:
    """Kurzer Satz fuer Dialog und Tooltip."""
    name = str(wunsch or "").strip()
    if not name:
        return "Kein Monitor gewählt"
    for s in schirme or ():
        if s.name == name:
            if s.primaer:
                return f"{name} ist der Bedienschirm — dort keine Ausgabe"
            return f"{name} angeschlossen"
    return f"{name} fehlt — Ausgabe versteckt, bis er wieder da ist"


# ── Doppelt belegte Monitore (VJ-1, Rest aus Teil 6) ─────────────────────────

def belegt_von(name: str, fid: int, belegung) -> int | None:
    """Welcher ANDERE Bildschirm zeigt schon auf Monitor ``name``?

    ``belegung`` — Paare ``(fid, monitorname)`` der Fenster, die gerade im
    Vollbild stehen. Ergebnis die fid des ersten anderen oder ``None``. Ein
    zweites Fenster legt sich so nie ueber das erste: es wartet, bis der
    Monitor frei ist."""
    name = str(name or "").strip()
    if not name:
        return None
    for andere, monitor in belegung or ():
        if int(andere) != int(fid) and str(monitor or "").strip() == name:
            return int(andere)
    return None


def doppelt_belegt(zuordnung) -> dict[str, list]:
    """Monitore, die mehreren Bildschirmen zugewiesen sind.

    ``zuordnung`` — Paare ``(schluessel, monitorname)`` (z. B. Beschriftung).
    Ergebnis ``{monitor: [schluessel, …]}`` nur fuer Monitore mit mehr als
    einem Bildschirm; leere Namen zaehlen nicht."""
    je: dict[str, list] = {}
    for schluessel, monitor in zuordnung or ():
        name = str(monitor or "").strip()
        if name:
            je.setdefault(name, []).append(schluessel)
    return {m: l for m, l in je.items() if len(l) > 1}


def doppelt_warnung(zuordnung) -> str:
    """Kurze Warnung fuer den Dialog; leer, wenn kein Monitor doppelt ist."""
    doppelt = doppelt_belegt(zuordnung)
    if not doppelt:
        return ""
    teile = [f"{m} ({', '.join(str(x) for x in l)})" for m, l in doppelt.items()]
    return ("Achtung: mehrere Bildschirme auf demselben Monitor — "
            + "; ".join(teile)
            + ". Es zeigt nur der zuerst eingeschaltete, die anderen warten.")
