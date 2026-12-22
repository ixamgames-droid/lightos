"""Bewegungsprofil (Trapez/Dreieck) fuer Hubachsen von Traversen und Bildschirmen.

Rein rechnerisch, ohne Qt-Abhaengigkeit, nur Standardbibliothek.
Wichtig: nur Anzeige/Planung; die echte Winde regelt ihre Fahrt selbst.
"""

import math
from math import isfinite, sqrt

# Sicherheitsdeckel gegen unsinnige Werte in der Visualisierung
_MAX_POSITION_M = 100.0
_MAX_GESCHW_M_S = 10.0
_MAX_BESCH_M_S2 = 20.0


def _ist_zahl(wert: object) -> bool:
    """True, wenn der Wert eine endliche reelle Zahl ist (bool zaehlt nicht)."""
    if isinstance(wert, bool):
        return False
    if not isinstance(wert, (int, float)):
        return False
    return isfinite(float(wert))


def _pruefe(start_m: float, ziel_m: float, v_max: float, a_max: float,
            t_s: float | None = None) -> None:
    """Prueft alle Eingaben; wirft ValueError mit deutscher Meldung.

    t_s ist optional, damit fahrzeit() nur die Fahrtdaten pruefen muss.
    """
    werte = (("start_m", start_m), ("ziel_m", ziel_m),
             ("v_max", v_max), ("a_max", a_max))
    if t_s is not None:
        werte = werte + (("t_s", t_s),)
    for name, wert in werte:
        if not _ist_zahl(wert):
            raise ValueError(f"{name} muss eine endliche Zahl sein, erhalten {wert!r}")
    if abs(start_m) > _MAX_POSITION_M or abs(ziel_m) > _MAX_POSITION_M:
        raise ValueError(
            f"Position ausserhalb des erlaubten Bereichs: "
            f"start_m={start_m}, ziel_m={ziel_m} (max. {_MAX_POSITION_M} m)")
    if v_max <= 0.0:
        raise ValueError(f"v_max muss groesser als 0 sein, erhalten {v_max}")
    if a_max <= 0.0:
        raise ValueError(f"a_max muss groesser als 0 sein, erhalten {a_max}")
    if v_max > _MAX_GESCHW_M_S:
        raise ValueError(
            f"v_max zu gross: {v_max} m/s (Deckel {_MAX_GESCHW_M_S} m/s)")
    if a_max > _MAX_BESCH_M_S2:
        raise ValueError(
            f"a_max zu gross: {a_max} m/s^2 (Deckel {_MAX_BESCH_M_S2} m/s^2)")


def _profil(start_m: float, ziel_m: float, v_max: float, a_max: float) -> tuple:
    """Berechnet die Profilparameter.

    Rueckgabe: (d, richtung, t_gesamt, t_beschl, s_beschl, v_spitze)
    Bei d == 0 sind alle Fahrwerte 0.0.
    """
    d = abs(ziel_m - start_m)
    richtung = 1.0 if ziel_m >= start_m else -1.0
    if d == 0.0:
        return 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
    # Dreieck, wenn die Strecke nicht fuer v_max reicht (Bremsweg frisst zu viel)
    if d < (v_max * v_max) / a_max:
        v_spitze = sqrt(d * a_max)
        t_beschl = v_spitze / a_max
        t_gesamt = 2.0 * sqrt(d / a_max)
        s_beschl = 0.5 * a_max * t_beschl * t_beschl
    else:
        v_spitze = v_max
        t_beschl = v_max / a_max
        t_gesamt = d / v_max + v_max / a_max
        s_beschl = 0.5 * v_max * t_beschl
    return d, richtung, t_gesamt, t_beschl, s_beschl, v_spitze


def fahrzeit(start_m: float, ziel_m: float, v_max: float, a_max: float) -> float:
    """Gesamtfahrtzeit (s) fuer eine Hubachse nach dem Trapezprofil.

    Bei d == 0 gilt 0.0, sonst Trapez T = d/v_max + v_max/a_max oder
    Dreieck T = 2*sqrt(d/a_max).

    Hinweis: nur Anzeige/Planung; die echte Winde regelt ihre Fahrt selbst.
    """
    _pruefe(start_m, ziel_m, v_max, a_max)
    d = abs(ziel_m - start_m)
    if d == 0.0:
        return 0.0
    _, _, t_gesamt, _, _, _ = _profil(start_m, ziel_m, v_max, a_max)
    return float(t_gesamt)


def position(start_m: float, ziel_m: float, t_s: float,
             v_max: float, a_max: float) -> float:
    """Position der Hubachse (m) zur Zeit t_s nach dem Trapezprofil.

    t_s <= 0 liefert start_m, t_s >= T liefert ziel_m exakt (kein Rundungsrest).
    Dazwischen: Beschleunigungsphase s = a*t^2/2, Konstantphase linear,
    Bremsphase symmetrisch s = d - a*(T-t)^2/2. Rueckgabe: start_m + Richtung*s.
    Die Funktion ist stetig und monoton, es wird nie ueber das Ziel hinausgefahren.

    Hinweis: nur Anzeige/Planung; die echte Winde regelt ihre Fahrt selbst.
    """
    _pruefe(start_m, ziel_m, v_max, a_max, t_s)
    d, richtung, t_gesamt, t_beschl, s_beschl, v_spitze = _profil(
        start_m, ziel_m, v_max, a_max)
    if d == 0.0 or t_s <= 0.0:
        return float(start_m)
    if t_s >= t_gesamt:
        return float(ziel_m)
    if t_s <= t_beschl:
        s = 0.5 * a_max * t_s * t_s
    elif t_s <= t_gesamt - t_beschl:
        s = s_beschl + v_spitze * (t_s - t_beschl)
    else:
        s = d - 0.5 * a_max * (t_gesamt - t_s) * (t_gesamt - t_s)
    # Sicherung gegen kleine Rundungsueberschreitungen (Stetigkeit/Monotonie)
    s = min(max(s, 0.0), d)
    return float(start_m + richtung * s)





def _pruefe_spanne(min_m: float, max_m: float) -> None:
    """Prueft, dass min_m < max_m, beide endlich und Spanne <= 100 m."""
    if not math.isfinite(min_m) or not math.isfinite(max_m):
        raise ValueError("min_m und max_m muessen endlich sein.")
    if min_m >= max_m:
        raise ValueError("min_m muss kleiner als max_m sein.")
    if max_m - min_m > 100.0:
        raise ValueError("Spanne max_m - min_m darf 100 m nicht ueberschreiten.")


def hoehe_zu_dmx(hoehe_m: float, min_m: float, max_m: float) -> tuple[int, int]:
    """Wandelt eine Hoehe in Metern in einen 16-Bit-DMX-Wert (grob, fein) um.

    Die Hoehe wird auf [min_m, max_m] begrenzt (Clamping).
    Der 16-Bit-Wert wird auf 0..65535 gerundet und in grob (//256) und
    fein (%256) aufgeteilt.
    """
    _pruefe_spanne(min_m, max_m)
    if not math.isfinite(hoehe_m):
        raise ValueError("hoehe_m muss endlich sein.")
    h = max(min_m, min(max_m, hoehe_m))
    wert = round((h - min_m) / (max_m - min_m) * 65535)
    grob = wert // 256
    fein = wert % 256
    return (grob, fein)


def dmx_zu_hoehe(grob: int, fein: int, min_m: float, max_m: float) -> float:
    """Wandelt einen 16-Bit-DMX-Wert (grob, fein) in eine Hoehe in Metern zurueck.

    grob und fein muessen int-Werte im Bereich 0..255 sein (bool nicht erlaubt).
    Die Rueckgabe liegt in [min_m, max_m].
    """
    _pruefe_spanne(min_m, max_m)
    if isinstance(grob, bool) or not isinstance(grob, int) or not (0 <= grob <= 255):
        raise ValueError("grob muss ein int-Wert zwischen 0 und 255 sein.")
    if isinstance(fein, bool) or not isinstance(fein, int) or not (0 <= fein <= 255):
        raise ValueError("fein muss ein int-Wert zwischen 0 und 255 sein.")
    wert = grob * 256 + fein
    return min_m + wert / 65535 * (max_m - min_m)



def fahrt_pruefen(start_m: float, ziel_m: float, cue_zeit_s: float, v_max: float, a_max: float) -> dict:
    """Prueft, ob die Cue-Zeit fuer die Fahrt ausreicht.

    Gibt zurueck: {"ok": bool, "noetig_s": float, "text": str}.
    """
    if isinstance(cue_zeit_s, bool) or not isinstance(cue_zeit_s, (int, float)):
        raise ValueError("cue_zeit_s muss eine Zahl sein.")
    if not isfinite(cue_zeit_s):
        raise ValueError("cue_zeit_s muss endlich sein.")
    if cue_zeit_s < 0:
        raise ValueError("cue_zeit_s muss >= 0 sein.")

    T = fahrzeit(start_m, ziel_m, v_max, a_max)
    ok = T <= cue_zeit_s + 1e-9
    noetig_s = round(T, 3)
    text = "" if ok else f"Fahrt braucht mindestens {T:.1f} s, Cue hat {cue_zeit_s:.1f} s"
    return {"ok": ok, "noetig_s": noetig_s, "text": text}
