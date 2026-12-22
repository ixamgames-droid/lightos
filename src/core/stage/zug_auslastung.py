"""Berechnung der Zugauslastung fuer Kettenzug-Planungshilfe."""

import math

_STUFEN_RANG = {"gruen": 0, "gelb": 1, "rot": 2, "abheben": 3}


def _pruefe_finite(wert: float, name: str) -> None:
    """Prueft, ob wert eine endliche Zahl (nicht bool) ist, sonst ValueError."""
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        raise ValueError(f"{name} muss eine Zahl sein, nicht bool.")
    if not math.isfinite(wert):
        raise ValueError(f"{name} muss eine endliche Zahl sein.")


def _bestimme_stufe(p: float) -> str:
    """Bestimmt die Auslastungsstufe anhand des ungerundeten Prozentsatzes p."""
    if p <= 80.0:
        return "gruen"
    if p <= 100.0:
        return "gelb"
    return "rot"


def auslastung(last_kg: float, nennlast_kg: float, *, faktor: float = 1.0) -> dict:
    """Berechnet die Auslastung eines einzelnen Aufhaengepunkts.

    Args:
        last_kg: Last in kg (darf negativ sein fuer Abheben).
        nennlast_kg: Nennlast des Zugs in kg (0 < nennlast_kg <= 100000).
        faktor: Sicherheitszuschlag (1 <= faktor <= 3).

    Returns:
        Dict mit "prozent" (float) und "stufe" (str).
    """
    _pruefe_finite(last_kg, "last_kg")
    _pruefe_finite(nennlast_kg, "nennlast_kg")
    _pruefe_finite(faktor, "faktor")

    if abs(last_kg) > 100000:
        raise ValueError("last_kg darf nicht groesser 100000 sein (absolut).")
    if not (0 < nennlast_kg <= 100000):
        raise ValueError("nennlast_kg muss > 0 und <= 100000 sein.")
    if not (1 <= faktor <= 3):
        raise ValueError("faktor muss zwischen 1 und 3 liegen.")

    if last_kg < 0:
        return {"prozent": 0.0, "stufe": "abheben"}

    p = last_kg * faktor / nennlast_kg * 100.0
    prozent = round(p, 1)
    stufe = _bestimme_stufe(p)
    return {"prozent": prozent, "stufe": stufe}


def auslastung_liste(lasten_kg: list[float], nennlast_kg: float, *, faktor: float = 1.0) -> dict:
    """Berechnet die Auslastung fuer eine Liste von Aufhaengepunkten.

    Args:
        lasten_kg: Liste von 1 bis 64 Lasten in kg.
        nennlast_kg: Nennlast des Zugs in kg.
        faktor: Sicherheitszuschlag (1 <= faktor <= 3).

    Returns:
        Dict mit "punkte" (Liste von dicts) und "schlimmste" (str).
    """
    if not isinstance(lasten_kg, list):
        raise ValueError("lasten_kg muss eine Liste sein.")
    if not (1 <= len(lasten_kg) <= 64):
        raise ValueError("lasten_kg muss 1 bis 64 Eintraege enthalten.")

    punkte = []
    for last in lasten_kg:
        _pruefe_finite(last, "last_kg")
        punkte.append(auslastung(last, nennlast_kg, faktor=faktor))

    schlimmste = max(punkte, key=lambda p: _STUFEN_RANG[p["stufe"]])["stufe"]
    return {"punkte": punkte, "schlimmste": schlimmste}
