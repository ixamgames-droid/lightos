"""XPLAT-47: Was der Windows-Build ausser dem Python-Code mitliefert.

Eine reine Datenliste plus ein Sammler — bewusst OHNE PyInstaller-Import, damit
``tests/test_xplat47_windows_setup.py`` sie auf Linux pruefen kann.
``LightOS.spec`` importiert dieses Modul und reicht ``datas(repo)`` an
``Analysis(datas=…)`` weiter.

Anordnung: jede Datei landet im Bundle (``sys._MEIPASS``, der ``_internal``-
Ordner neben ``LightOS.exe``) unter DEMSELBEN relativen Pfad wie im Repo. Darauf
verlaesst sich ``src.core.paths.programm_datei`` — und die Stellen, die noch
``__file__``-relativ lesen (``visualizer_window.HTML_PATH``,
``src/web/app.py`` templates + static): PyInstaller setzt ``__file__`` gefrorener Module
auf ``<_MEIPASS>/<paket>/<modul>.py(c)``, ``dirname`` trifft also denselben Ordner.

★ Nur Dateien, die Git kennt (``git ls-files``): ``fixtures/`` und ``data/``
koennen auf einem Entwicklungsrechner private Laufzeitdaten enthalten
(``data/*.db``, ``data/*.json`` sind gitignored). Ein lokaler Build darf die nie
in ein Setup packen. Ohne Git (entpacktes Archiv) faellt der Sammler auf das
Dateisystem zurueck und laesst dabei ``__pycache__`` und ``*.pyc`` weg.

DEMO-8: die EINE Ausnahme sind die Demo-Shows. Sie werden beim Bauen erzeugt
(``packaging/demo_shows.py`` -> ``demo_shows/``), sind bewusst nicht
eingecheckt und kommen ueber ``erzeugte_dateien`` ins Bundle — und zwar nur,
was ihr Verzeichnis ``demos.json`` nennt. Eine zufaellig in den Ordner gelegte
Show reist so nicht mit.
"""
from __future__ import annotations

import json
import os
import subprocess

#: Ordner (relativ zum Repo), die vollstaendig mitkommen.
DATENORDNER: tuple[str, ...] = (
    "assets",                      # Icons, Theme, VC-Galerie, three.js
    "fixtures/bibliothek",         # eigene Geraete-Bibliothek (FM-56)
    "data/controller_library",     # Controller-Vorlagen (NICHT data/ insgesamt!)
    "src/ui/visualizer",           # stage_scene.html, three_local.js, scene_src/
    "src/web/templates",           # Web-Remote
    "src/web/static",              # Web-Remote: socket.io.min.js lokal (WEB-06)
    "examples",                    # Beispielskripte (README verweist darauf)
    "licenses",                    # Lizenztexte der Fremd-Komponenten
)

#: Einzeldateien (relativ zum Repo).
EINZELDATEIEN: tuple[str, ...] = (
    "THIRD_PARTY_NOTICES.md",
    "LICENSE",                     # LIZ-1: Lizenztext (Dialog „Lizenztext anzeigen“)
    # main.py als DATEI: audio_recorder liest APP_VERSION daraus (Rueckfall
    # ueber ``__main__`` existiert, die Datei ist der Normalweg).
    "main.py",
)

#: DEMO-8: beim Bauen ERZEUGTE Ordner (nicht in Git) mit einem Verzeichnis
#: ``demos.json``; mitgeliefert wird nur, was dort steht.
ERZEUGTE_ORDNER: tuple[str, ...] = (
    "demo_shows",                  # packaging/demo_shows.py
)
_ERZEUGT_INDEX = "demos.json"

#: Dateien, die erst der Build erzeugt (nicht in Git) — sie kommen mit, wenn es
#: sie gibt. STAB-33: ``build_info.json`` (Commit/Datum des Builds), geschrieben
#: von ``packaging/windows/build_info.py`` vor dem PyInstaller-Lauf. Bewusst
#: NICHT in ``dateien()``: jene Liste bleibt "nur, was Git kennt".
GENERIERTE_DATEIEN: tuple[str, ...] = (
    "build_info.json",
)

#: Dateiendungen, die nie ins Bundle gehoeren.
_AUSLASSEN_ENDUNGEN = (".pyc", ".pyo")


def _git_dateien(repo: str, rel: str) -> list[str] | None:
    try:
        aus = subprocess.run(["git", "ls-files", "-z", "--", rel], cwd=repo,
                             capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    dateien = [d for d in aus.stdout.decode("utf-8").split("\0") if d]
    return dateien or None


def _walk_dateien(repo: str, rel: str) -> list[str]:
    basis = os.path.join(repo, *rel.split("/"))
    if os.path.isfile(basis):
        return [rel]
    aus = []
    for wurzel, dirs, dateien in os.walk(basis):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for d in dateien:
            pfad = os.path.relpath(os.path.join(wurzel, d), repo)
            aus.append(pfad.replace(os.sep, "/"))
    return sorted(aus)


def dateien(repo: str) -> list[str]:
    """Alle mitzuliefernden Dateien, relativ zum Repo, mit ``/``."""
    aus: list[str] = []
    for rel in DATENORDNER + EINZELDATEIEN:
        liste = _git_dateien(repo, rel)
        if liste is None:
            liste = _walk_dateien(repo, rel)
        aus.extend(d for d in liste if not d.endswith(_AUSLASSEN_ENDUNGEN))
    return sorted(set(aus))


def erzeugte_dateien(repo: str) -> list[str]:
    """DEMO-8: beim Bauen erzeugte Dateien (relativ, mit ``/``) — je Ordner
    das Verzeichnis und die darin genannten ``.lshow``. Fehlt der Ordner (das
    Bau-Skript lief nicht), ist die Liste leer: der Build bleibt moeglich, der
    Selbsttest der gepackten exe meldet die fehlenden Demos."""
    aus: list[str] = []
    for rel in ERZEUGTE_ORDNER:
        basis = os.path.join(repo, *rel.split("/"))
        try:
            with open(os.path.join(basis, _ERZEUGT_INDEX), encoding="utf-8") as f:
                daten = json.load(f)
        except (OSError, ValueError):
            continue
        eintraege = daten.get("demos") if isinstance(daten, dict) else None
        namen = [str(e.get("datei") or "") for e in (eintraege or [])
                 if isinstance(e, dict)]
        gefunden = [n for n in namen
                    if n.endswith(".lshow") and n == os.path.basename(n)
                    and os.path.isfile(os.path.join(basis, n))]
        if gefunden:
            aus.extend(f"{rel}/{n}" for n in gefunden)
            aus.append(f"{rel}/{_ERZEUGT_INDEX}")
    return sorted(set(aus))


def datas(repo: str) -> list[tuple[str, str]]:
    """``[(quelldatei_absolut, zielordner_im_bundle), …]`` fuer PyInstaller."""
    aus = []
    for rel in dateien(repo) + erzeugte_dateien(repo):
        quelle = os.path.join(repo, *rel.split("/"))
        if not os.path.isfile(quelle):      # in Git, aber lokal geloescht
            continue
        ziel = os.path.dirname(rel) or "."
        aus.append((quelle, ziel))
    for rel in GENERIERTE_DATEIEN:
        quelle = os.path.join(repo, *rel.split("/"))
        if os.path.isfile(quelle):
            aus.append((quelle, os.path.dirname(rel) or "."))
    return aus


#: Module, die PyInstaller nicht selbst findet (Laden per Name zur Laufzeit).
HIDDEN_IMPORTS: tuple[str, ...] = (
    # Flask-SocketIO(async_mode="threading") laedt den Treiber per Name.
    "engineio.async_drivers.threading",
    "sqlalchemy.dialects.sqlite",
    "serial.tools.list_ports",
    # OUT-76: uDMX-Adapter. ``udmx._usb_laden`` importiert pyusb und
    # libusb_package erst bei Bedarf, in einer Funktion; pyusb waehlt sein
    # Backend zur Laufzeit. Ausdruecklich genannt, damit ein Setup ohne sie
    # schon am Manifest auffaellt und nicht erst beim Klick auf „Verbinden“.
    "usb.core",
    "usb.util",
    "usb.backend.libusb1",
    "libusb_package",
)

#: OUT-76: Pakete, deren mitgelieferte DLLs ins Bundle gehoeren — jeweils in
#: den ORDNER DES PAKETS (``_internal/<paket>/``), dort sucht das Paket selbst.
#: ``libusb_package`` bringt ``libusb-1.0.dll`` mit (LGPL 2.1): als eigene
#: Datei, nicht in LightOS.exe eingebaut, also austauschbar — das verlangt die
#: Lizenz. ★ Keine Treiber: eine DLL im Programmordner ist eine Bibliothek.
DYNAMISCHE_BIBLIOTHEKEN: tuple[str, ...] = (
    "libusb_package",
)

#: LIZ-2: Pakete, deren Python-Module NICHT ins Archiv von LightOS.exe kommen,
#: sondern als ``.py``-Dateien in den Programmordner (PyInstaller,
#: ``module_collection_mode``). Qt und PySide6 stehen unter der LGPL; die
#: verlangt, dass der Nutzer die Bibliothek austauschen kann. Die DLLs sind
#: ohnehin eigene Dateien — so sind es die wenigen Python-Dateien auch.
OFFEN_MITLIEFERN: tuple[tuple[str, str], ...] = (
    ("PySide6", "py"),
    ("shiboken6", "py"),
)

#: Grosse, nur optionale Pakete, die nie ins Setup sollen (BPM-Generator-
#: Engines librosa/Beat This!, s. requirements.txt) plus Test-/Tk-Ballast.
#: FM-81: ``av`` (PyAV, Video auf der Matrix) — die PyPI-Wheels bringen
#: libx264/libx265 (GPL) mit; Grund in ``fremdkomponenten.NICHT_IM_BUNDLE``.
#: ``matrix_media`` importiert es erst im Video-Thread und meldet sein Fehlen.
EXCLUDES: tuple[str, ...] = (
    "av",
    "tkinter",
    "torch",
    "librosa",
    "beat_this",
    "numba",
    "llvmlite",
    "pytest",
    "tests",
)
