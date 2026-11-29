"""UI-ADDRCONFLICT: Adresskonflikte sichtbar machen UND auflösen.

Bis hierher war der Konflikt eine Sackgasse: die Patch-Ansicht färbte die Zeilen
rot und schrieb „⚠ 2 Adresskonflikt(e)!" in die Werkzeugleiste, und
``validate_and_repair`` (Check 5) meldete beim Laden dasselbe — **report-only**,
weil eine automatische Umadressierung eine Show still anders klingen lassen
würde. Was fehlte, war der Schritt danach: *welche* Geräte, und wohin damit.

Dieser Dialog listet die überlappenden Paare mit vollen Bereichen und bietet je
Gerät die nächste freie Startadresse an. Die Rechnung dafür ist **nicht neu** —
sie kommt aus ``AppState.suggest_address`` (erste passende Lücke, sonst hinter
dem letzten belegten Kanal, ``None`` wenn es nicht mehr passt), derselben
Quelle, die auch der Patch-Dialog benutzt.

**Bewusst nicht drin: Löschen.** Das Item nennt „Re-Adressieren/Entfernen"; das
Entfernen gibt es in der Patch-Ansicht bereits mit Auswahl, Rückfrage und Undo.
Ein zweiter Löschweg in einem Aufräum-Dialog wäre der gefährlichere: hier klickt
man schnell, und ein Gerät ist kein Adressbereich, sondern hängt an Gruppen,
Szenen und Cues.
"""
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                               QPushButton, QTableWidget, QTableWidgetItem,
                               QHeaderView, QAbstractItemView)
from PySide6.QtCore import Qt


def find_conflict_pairs(fixtures) -> list[tuple]:
    """Überlappende Fixture-Paare im selben Universe — ``(a, b)`` je Paar.

    Dieselbe Bedingung wie ``PatchView._find_conflicts`` und
    ``sync.validate_and_repair`` Check 5, nur dass hier das PAAR erhalten
    bleibt: für die Anzeige ist „7 überlappt 12" die Aussage, nicht „7 und 12
    sind irgendwie beteiligt"."""
    paare = []
    liste = list(fixtures or [])
    for i, a in enumerate(liste):
        for b in liste[i + 1:]:
            if a.universe != b.universe:
                continue
            a_end = a.address + a.channel_count - 1
            b_end = b.address + b.channel_count - 1
            if a.address <= b_end and a_end >= b.address:
                paare.append((a, b))
    return paare


def _paare(lage: dict) -> list[tuple[int, int]]:
    """Überlappende fid-Paare aus ``{fid: [universe, adresse, kanaele]}``."""
    eintraege = sorted(lage.items())
    paare = []
    for i, (fa, (ua, aa, na)) in enumerate(eintraege):
        for fb, (ub, ab, nb) in eintraege[i + 1:]:
            if ua == ub and aa <= ab + nb - 1 and aa + na - 1 >= ab:
                paare.append((fa, fb))
    return paare


def _erste_luecke(universe, kanaele, spans) -> int | None:
    """Dieselbe Regel wie ``AppState.suggest_address`` (erste passende
    Lücke, sonst hinter dem letzten Kanal, ``None`` über 512) — nur gegen
    eine übergebene Belegung, damit der Plan durchgerechnet werden kann."""
    kanaele = max(1, int(kanaele))
    cursor = 1
    for start, ende in sorted(spans):
        if start - cursor >= kanaele:
            return cursor
        cursor = max(cursor, ende + 1)
    return cursor if cursor + kanaele - 1 <= 512 else None


class AddressConflictDialog(QDialog):
    """Konflikt-Liste mit „Verschieben"-Aktion je beteiligtem Gerät."""

    def __init__(self, state, parent=None):
        super().__init__(parent)
        self._state = state
        self.setWindowTitle("Adresskonflikte auflösen")
        self.resize(760, 420)
        lay = QVBoxLayout(self)

        self._lbl = QLabel()
        self._lbl.setWordWrap(True)
        lay.addWidget(self._lbl)

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(
            ["Gerät", "Universe", "Belegt", "Überlappt mit", "Vorschlag"])
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self._table, 1)

        zeile = QHBoxLayout()
        self._btn_move = QPushButton("Auf Vorschlag verschieben")
        self._btn_move.setToolTip(
            "Verschiebt das gewählte Gerät auf die nächste freie Startadresse "
            "in seinem Universe (rückgängig machbar).")
        self._btn_move.clicked.connect(self._verschieben)
        self._btn_move_all = QPushButton("Alle verschieben")
        self._btn_move_all.setToolTip(
            "Je überlappendem Paar weicht das Gerät mit der höheren Nummer "
            "(das später gepatchte); das ältere bleibt stehen. Nach jedem "
            "Schritt wird neu gerechnet, damit die Vorschläge sich nicht "
            "gegenseitig belegen.")
        self._btn_move_all.clicked.connect(self._alle_verschieben)
        btn_close = QPushButton("Schließen")
        btn_close.clicked.connect(self.accept)
        zeile.addWidget(self._btn_move)
        zeile.addWidget(self._btn_move_all)
        zeile.addStretch()
        zeile.addWidget(btn_close)
        lay.addLayout(zeile)

        self.refresh()

    # ── Inhalt ────────────────────────────────────────────────────────────
    @staticmethod
    def _plan(fixtures, vorschlag_fuer) -> list[tuple[int, int | None]]:
        """FM-83: ``[(fid, ziel)]`` in der Reihenfolge, in der „Alle
        verschieben“ arbeitet — durchgerechnet auf einer KOPIE der Belegung.

        Je überlappendem Paar weicht das Gerät mit der HÖHEREN Nummer (das
        später gepatchte); das ältere, korrekt sitzende bleibt stehen. Vorher
        ging die Liste nach Nummer von oben nach unten und verschob damit
        zuerst das Altgerät #1. Weil jeder Schritt auf der Kopie die Kanäle
        belegt, bekommen gleich große Geräte verschiedene Ziele statt alle
        dieselbe erste Lücke. ``ziel`` ``None`` = passt nicht mehr.

        ``vorschlag_fuer(universe, kanaele, spans)`` rechnet die erste freie
        Startadresse gegen die übergebenen Belegungen."""
        lage = {f.fid: [f.universe, f.address, f.channel_count]
                for f in fixtures}
        plan: list[tuple[int, int | None]] = []
        fest: set[int] = set()            # ohne Platz — nicht nochmal versuchen
        for _ in range(len(lage) + 1):
            paare = []
            for a, b in _paare(lage):
                paare.append(max(a, b))
            kandidaten = sorted(set(paare) - fest, reverse=True)
            if not kandidaten:
                break
            fid = kandidaten[0]
            u, _adr, n = lage[fid]
            spans = [(adr, adr + k - 1) for f2, (u2, adr, k) in lage.items()
                     if f2 != fid and u2 == u]
            ziel = vorschlag_fuer(u, n, spans)
            plan.append((fid, ziel))
            if ziel is None:
                fest.add(fid)
            else:
                lage[fid][1] = int(ziel)
        return plan

    def rows(self) -> list[dict]:
        """Die anzuzeigenden Zeilen — je beteiligtem Gerät eine.

        Getrennt von der Darstellung, damit der Test die Logik ohne Qt-Tabelle
        prüfen kann. ``weicht``: dieses Gerät verschiebt „Alle verschieben“;
        sein ``vorschlag`` ist das Ziel aus dem durchgerechneten Plan. Für ein
        Gerät, das bleibt, ist der Vorschlag die nächste freie Adresse, falls
        man es doch einzeln verschiebt."""
        try:
            fixtures = list(self._state.get_patched_fixtures())
        except Exception:
            return []
        zeilen = []
        gegner: dict[int, list[int]] = {}
        for a, b in find_conflict_pairs(fixtures):
            gegner.setdefault(a.fid, []).append(b.fid)
            gegner.setdefault(b.fid, []).append(a.fid)
        by_fid = {f.fid: f for f in fixtures}
        plan = dict(self._plan(fixtures, _erste_luecke))
        for fid in sorted(gegner):
            f = by_fid[fid]
            weicht = fid in plan
            if weicht:
                vorschlag = plan[fid]
            else:
                try:
                    vorschlag = self._state.suggest_address(
                        f.universe, f.channel_count, exclude_fid=f.fid)
                except Exception:
                    vorschlag = None
            zeilen.append({
                "fid": fid,
                "label": f"[{fid:03d}] {f.label}",
                "universe": f.universe,
                "belegt": f"{f.address}–{f.address + f.channel_count - 1}"
                          f" ({f.channel_count} Kan.)",
                "gegner": ", ".join(str(g) for g in sorted(set(gegner[fid]))),
                "vorschlag": vorschlag,
                "weicht": weicht,
            })
        return zeilen

    @staticmethod
    def vorschlag_text(z: dict) -> str:
        if not z["weicht"]:
            return (f"bleibt (älter) · einzeln: {z['vorschlag']}"
                    if z["vorschlag"] else "bleibt (älter)")
        return str(z["vorschlag"]) if z["vorschlag"] else "— kein Platz"

    def refresh(self):
        # FM-83: die Auswahl bleibt beim gewählten Gerät (oder an derselben
        # Stelle der Liste), statt nach jedem Schritt auf Zeile 1 zu springen.
        alt_fid = self._gewaehltes_fid()
        alt_zeile = self._table.currentRow()
        zeilen = self.rows()
        self._table.setRowCount(len(zeilen))
        for r, z in enumerate(zeilen):
            werte = [z["label"], str(z["universe"]), z["belegt"], z["gegner"],
                     self.vorschlag_text(z)]
            for c, wert in enumerate(werte):
                it = QTableWidgetItem(wert)
                it.setData(Qt.ItemDataRole.UserRole, z["fid"])
                self._table.setItem(r, c, it)
        if zeilen:
            self._lbl.setText(
                f"<b>{len(zeilen)} Gerät(e) überlappen sich.</b> Je Paar weicht "
                f"das Gerät mit der höheren Nummer (das später gepatchte); das "
                f"ältere bleibt stehen. Der Vorschlag ist die nächste freie "
                f"Startadresse im selben Universe — Verschieben lässt sich mit "
                f"Strg+Z zurücknehmen. Das Entfernen eines Geräts bleibt bewusst "
                f"in der Patch-Ansicht.")
            fids = [z["fid"] for z in zeilen]
            if alt_fid in fids:
                ziel = fids.index(alt_fid)
            elif alt_zeile >= 0:
                ziel = min(alt_zeile, len(zeilen) - 1)
            else:
                ziel = next((i for i, z in enumerate(zeilen) if z["weicht"]), 0)
            self._table.selectRow(ziel)
        else:
            self._lbl.setText("<b>Keine Adresskonflikte.</b>")
        hat = bool(zeilen)
        self._btn_move.setEnabled(hat)
        self._btn_move_all.setEnabled(any(z["weicht"] and z["vorschlag"]
                                          for z in zeilen))

    # ── Aktionen ──────────────────────────────────────────────────────────
    def _gewaehltes_fid(self):
        it = self._table.currentItem()
        return None if it is None else it.data(Qt.ItemDataRole.UserRole)

    def verschiebe_fid(self, fid) -> bool:
        """Ein Gerät auf seinen aktuellen Vorschlag verschieben. ``False``,
        wenn es keinen gibt (Universe voll) — dann bleibt alles, wie es war."""
        z = next((x for x in self.rows() if x["fid"] == fid), None)
        if z is None or not z["vorschlag"]:
            return False
        ziel = int(z["vorschlag"])
        f = next((x for x in self._state.get_patched_fixtures()
                  if x.fid == fid), None)
        # Der Plan-Vorschlag darf einen Platz nutzen, den ein anderes Gerät
        # erst im Durchlauf freimacht. Einzeln verschoben wäre der noch
        # belegt -> dann die heute freie Lücke.
        if f is not None and self._state.check_address_conflict(
                f.universe, ziel, f.channel_count, exclude_fid=fid):
            ziel = self._state.suggest_address(
                f.universe, f.channel_count, exclude_fid=fid)
            if not ziel:
                return False
        return bool(self._state.update_fixture(fid, address=int(ziel)))

    def _verschieben(self):
        fid = self._gewaehltes_fid()
        if fid is not None:
            self.verschiebe_fid(fid)
            self.refresh()

    def _alle_verschieben(self):
        """Von oben nach unten, mit Neuberechnung nach jedem Schritt.

        Ein Stapel vorab berechneter Vorschläge wäre falsch: der erste Umzug
        belegt Kanäle, die im zweiten Vorschlag noch als frei galten."""
        for _ in range(len(self.rows()) * 2 + 4):     # Schleifen-Riegel
            try:
                fixtures = list(self._state.get_patched_fixtures())
            except Exception:
                break
            # FM-83: der Plan nennt das später gepatchte Gerät je Paar.
            offen = [fid for fid, ziel in self._plan(fixtures, _erste_luecke)
                     if ziel]
            if not offen:
                break
            if not self.verschiebe_fid(offen[0]):
                break
        self.refresh()
