"""VJ-1e: welcher Monitor zeigt welchen Bildschirm? — Qt-frei.

Regeln (Bauplan VJ-1, Schritt 4; VJ-16):

* Gewaehlt wird nach dem **Anschlussnamen** (``QScreen.name()``, z. B.
  ``HDMI-1``). Hersteller, Modell und Seriennummer werden nie gespeichert
  (das Modell erscheint nur in der Anzeige).
* **Gleiche Anschlussnamen (VJ-16):** Melden mehrere Schirme denselben
  Namen (zwei Xephyr-``-screen``, X11-Zaphod: beide „default“), bekommt
  jeder eine eindeutige **Kennung** — Name plus Lage ``HDMI-1@1920,0``,
  bei gleicher Lage zusaetzlich die laufende Nummer ``…#2``. Gespeichert
  wird die Kennung; ein eindeutiger Name bleibt wie bisher nur der Name.
* **Rangfolge** beim Wiederfinden (:func:`treffer`): 1. genau gleiche
  Kennung (die laufende Nummer zaehlt nicht, wenn sie den Primaerschirm
  trifft — sie haengt an der Reihenfolge), 2. gleicher Name und gleiche
  Lage, eindeutig unter den Nicht-Primaerschirmen, 3. nur bei Alt-Angaben
  ohne Lage: der erste Nicht-Primaerschirm mit dem Namen (wie bisher, nur
  dass ein gleichnamiger Primaerschirm nicht mehr alles blockiert). Passt
  eine neue Angabe danach nicht, gibt es KEIN Ziel (Meldung „neu waehlen“)
  — nie den gleichnamigen Nachbarn als Ersatz.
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

import re
from dataclasses import dataclass

_KENNUNG = re.compile(r"^(?P<name>.*?)@(?P<x>-?\d+),(?P<y>-?\d+)(?:#(?P<nr>\d+))?$")


@dataclass(frozen=True)
class SchirmInfo:
    name: str
    primaer: bool = False
    breite: int = 0
    hoehe: int = 0
    #: Lage auf dem Gesamt-Desktop (``QScreen.geometry().topLeft()``).
    x: int = 0
    y: int = 0
    #: Nur zur Anzeige, wird nie gespeichert.
    modell: str = ""

    @property
    def anzeige(self) -> str:
        groesse = f" ({self.breite}×{self.hoehe})" if self.breite and self.hoehe else ""
        return f"{self.name}{groesse}" + (" — Bedienschirm" if self.primaer else "")


# ── Kennungen (VJ-16) ────────────────────────────────────────────────────────

def kennungen(schirme) -> list[str]:
    """Eindeutige Kennung je Schirm, in Reihenfolge von ``schirme``.

    Eindeutiger Name -> der Name (wie vor VJ-16). Doppelter Name ->
    ``Name@x,y``; teilen sich mehrere auch die Lage, ``Name@x,y#n`` mit
    der laufenden Nummer unter diesen (ab 1)."""
    liste = list(schirme or ())
    je_name: dict[str, int] = {}
    je_lage: dict[tuple, int] = {}
    for s in liste:
        je_name[s.name] = je_name.get(s.name, 0) + 1
        k = (s.name, s.x, s.y)
        je_lage[k] = je_lage.get(k, 0) + 1
    out, gezaehlt = [], {}
    for s in liste:
        if je_name[s.name] <= 1:
            out.append(s.name)
            continue
        k = (s.name, s.x, s.y)
        basis = f"{s.name}@{s.x},{s.y}"
        if je_lage[k] > 1:
            gezaehlt[k] = gezaehlt.get(k, 0) + 1
            basis += f"#{gezaehlt[k]}"
        out.append(basis)
    return out


def kennung_von(info, schirme) -> str:
    """Kennung von ``info`` innerhalb von ``schirme`` (sonst der Name)."""
    liste = list(schirme or ())
    for s, k in zip(liste, kennungen(liste)):
        if s is info:
            return k
    for s, k in zip(liste, kennungen(liste)):
        if s == info:
            return k
    return getattr(info, "name", "") or ""


def zerlegen(wunsch: str) -> tuple[str, tuple | None, int | None]:
    """``"HDMI-1@1920,0#2"`` -> ``("HDMI-1", (1920, 0), 2)``; Alt-Angabe
    ``"HDMI-1"`` -> ``("HDMI-1", None, None)``."""
    text = str(wunsch or "").strip()
    m = _KENNUNG.match(text)
    if not m or not m.group("name"):
        return text, None, None
    nr = m.group("nr")
    return m.group("name"), (int(m.group("x")), int(m.group("y"))), (int(nr) if nr else None)


def treffer(wunsch: str, schirme) -> SchirmInfo | None:
    """Der Schirm, den ``wunsch`` meint — auch der Primaerschirm (fuer die
    Meldung). Rangfolge siehe Modulkopf; ``None`` = fehlt oder mehrdeutig."""
    text = str(wunsch or "").strip()
    if not text:
        return None
    liste = list(schirme or ())
    name, lage, nr = zerlegen(text)
    for s, k in zip(liste, kennungen(liste)):           # 1. genau
        # Die laufende Nummer haengt an der Reihenfolge — trifft sie den
        # Primaerschirm, entscheiden die weiteren Stufen.
        if k == text and not (s.primaer and nr is not None):
            return s
    gleich = [s for s in liste if s.name == name]
    if not gleich:
        return None
    frei = [s for s in gleich if not s.primaer]
    if lage is not None:                                 # 2. Name + Lage
        am_ort = [s for s in frei if (s.x, s.y) == lage]
        if len(am_ort) == 1:
            return am_ort[0]
        if not am_ort and not frei and nr is None:
            # nur noch der gleichnamige Primaerschirm (fuer die Meldung).
            # Mit laufender Nummer (gleiche Lage, Zaphod/Xephyr) ist der
            # Primaerschirm dort nur die Bedienung — der gemeinte fehlt.
            prim = [s for s in gleich if (s.x, s.y) == lage]
            return prim[0] if prim else None
        return None
    return frei[0] if frei else gleich[0]                # 3. Alt-Angabe


def mehrdeutig(wunsch: str, schirme) -> bool:
    """Gleichnamige Monitore sind da, aber keiner passt sicher zur Angabe
    (Lage geaendert oder der gemeinte Monitor fehlt) — neu waehlen."""
    text = str(wunsch or "").strip()
    if not text or treffer(text, schirme) is not None:
        return False
    name, _lage, _nr = zerlegen(text)
    return any(s.name == name and not s.primaer for s in schirme or ())


def ziel(wunsch: str, schirme) -> SchirmInfo | None:
    """Zielschirm fuer die gespeicherte Angabe ``wunsch`` (Name oder Kennung).

    ``None``, wenn nichts gewaehlt ist, der Monitor fehlt, mehrdeutig ist
    oder der Primaerschirm ist. Nie ein Ersatzschirm."""
    s = treffer(wunsch, schirme)
    return None if s is None or s.primaer else s


def lage_wort(info, schirme) -> str:
    """Lage relativ zum Primaerschirm: rechts/links/oben/unten (leer, wenn
    gleich oder kein Primaerschirm bekannt)."""
    prim = next((s for s in schirme or () if s.primaer), None)
    if prim is None or prim is info:
        return ""
    dx, dy = info.x - prim.x, info.y - prim.y
    if dx == 0 and dy == 0:
        return ""
    if abs(dx) >= abs(dy):
        return "rechts" if dx > 0 else "links"
    return "unten" if dy > 0 else "oben"


def beschriftung(info, schirme) -> str:
    """Eindeutige Anzeige fuer den Dialog, z. B.
    ``HDMI-1 · DELL U2419H · 1920×1080 · rechts`` — bei gleichen Namen
    immer mit Lage-Koordinaten und ggf. ``Nr. 2``."""
    liste = list(schirme or ())
    teile = [info.name or "?"]
    if info.modell:
        teile.append(info.modell)
    if info.breite and info.hoehe:
        teile.append(f"{info.breite}×{info.hoehe}")
    wort = lage_wort(info, liste)
    doppelt = sum(1 for s in liste if s.name == info.name) > 1
    if doppelt:
        _n, lage, nr = zerlegen(kennung_von(info, liste))
        ort = f"@ {lage[0]},{lage[1]}" if lage else ""
        if wort:
            ort = f"{wort} {ort}".strip()
        if nr:
            ort = f"{ort} Nr. {nr}".strip()
        if ort:
            teile.append(ort)
    elif wort:
        teile.append(wort)
    text = " · ".join(teile)
    return text + (" — Bedienschirm" if info.primaer else "")


def waehlbare(schirme) -> list[SchirmInfo]:
    """Schirme, die man einem Bildschirm zuweisen kann (ohne Primaerschirm)."""
    return [s for s in schirme or () if not s.primaer and s.name]


def vorschlag(schirme, belegt=()) -> str:
    """Anschlussname fuer einen neuen Bildschirm: der erste waehlbare Schirm,
    den noch kein anderer Bildschirm nutzt; sonst leer (nicht zugewiesen)."""
    liste = list(schirme or ())
    besetzt = set()
    for b in belegt or ():
        t = treffer(str(b or ""), liste)
        besetzt.add(kennung_von(t, liste) if t is not None else str(b))
    for s in waehlbare(liste):
        k = kennung_von(s, liste)
        if k not in besetzt:
            return k
    return ""


def status_text(wunsch: str, schirme) -> str:
    """Kurzer Satz fuer Dialog und Tooltip."""
    name = str(wunsch or "").strip()
    if not name:
        return "Kein Monitor gewählt"
    s = treffer(name, schirme)
    if s is not None:
        if s.primaer:
            return f"{name} ist der Bedienschirm — dort keine Ausgabe"
        return f"{name} angeschlossen"
    if mehrdeutig(name, schirme):
        return (f"{name} nicht eindeutig zu finden — gleichnamiger Monitor an "
                "anderer Stelle, bitte neu wählen; Ausgabe versteckt")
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
