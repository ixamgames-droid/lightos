"""VJ-20: Schrift auf Bildschirmen drehen — um Z, X, Y und kombiniert.

Zwei reine Teile, beide Qt-frei und ohne DMX/Ausgabe-Importe (der eigene
Ausgabeprozess VJ-12 rendert im Kindprozess mit demselben Modul):

* :func:`winkel` — Drehwinkel (Grad) je Achse aus einer :class:`Drehung`
  und der Beat-Position (bzw. der Uhr fuer „frei“). Kein Zustand: gleiche
  Beat-Position, gleicher Winkel.
* :func:`abbilden` — legt eine fertige Textmaske (einmal im GUI-Thread
  gebaut, ``src/ui/vj/text_maske``) gedreht und perspektivisch in einen
  Bereich ``b x h``. Je Bild nur eine Rueckwaerts-Abbildung in numpy
  (naechster Nachbar) ueber das umschliessende Rechteck des Textes.

**Tempo:** Die Beat-Modi rechnen mit der Phase des Bereichs (Takt x
``vj_tempo``) — 1 U je 4 Beats wird mit ``vj_tempo`` 192 (2x) zu 1 U je
2 Beats, mit 64 (½x) zu 1 U je 8 Beats. „frei“ rechnet in Umdrehungen je
Minute auf der Bereichs-Uhr (Sekunden x ``vj_tempo``), unabhaengig vom BPM.

**Bewegungskurven** (``modus``):

* ``gleich`` — gleichmaessig, ``beats`` je Umdrehung.
* ``bounce`` — je ``beats`` ein Schritt von ``anteil`` Umdrehungen, der AUF
  dem Beat startet, federnd ueberschwingt und vor dem naechsten Beat
  einrastet (:func:`feder`).
* ``schritt`` — ruckartig: je ``beats`` ein Sprung um ``anteil``.
* ``pendel`` — hin und her mit ``amplitude`` Grad; die Umkehrpunkte liegen
  auf den Beats (eine Halbschwingung je ``beats``).
* ``frei`` — gleichmaessig mit ``upm`` Umdrehungen je Minute.

**Lesbarkeit:** :func:`passung` waehlt EINE Groesse je (Achsen, Maske,
Bereich), in der der Text in jeder Stellung (auch mit Perspektive) ganz im
Bereich bleibt — er wird nicht abgeschnitten und pumpt nicht.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

#: Achsen-Kombinationen (Schluessel -> Anzeige). NUR ANHAENGEN.
ACHSEN: dict[str, str] = {
    "z": "Z (in der Ebene)", "x": "X (Kippen)", "y": "Y (Drehtür)",
    "xy": "X+Y (Taumeln)", "xyz": "X+Y+Z (Kreisel)",
}
#: Bewegungskurven (Schluessel -> Anzeige). NUR ANHAENGEN.
MODI: dict[str, str] = {
    "gleich": "Gleichmäßig", "bounce": "Bounce (federnd je Beat)",
    "schritt": "Ruckartig (Schritt je Beat)", "pendel": "Pendeln",
    "frei": "Frei (U/min)",
}
#: Anteil des Bereichs, den der gedrehte Text hoechstens fuellt.
RAND = 0.92
#: Abstand der Kamera in Vielfachen der drehenden Halb-Ausdehnung — 4 heisst:
#: die naechste Kante erscheint hoechstens 4/3-mal so gross.
KAMERA = 4.0
#: Feder des Bounce: Daempfung und Schwingungen je Schritt.
FEDER_D = 6.0
FEDER_W = 3.0 * math.pi


@dataclass(frozen=True)
class Drehung:
    achsen: str = "z"
    modus: str = "gleich"
    #: Beats je Umdrehung (gleich), je Schritt (bounce/schritt) bzw. je
    #: Halbschwingung (pendel).
    beats: float = 4.0
    #: Umdrehungen je Schritt (bounce/schritt).
    anteil: float = 0.25
    #: Ausschlag in Grad (pendel).
    amplitude: float = 30.0
    #: Umdrehungen je Minute (frei).
    upm: float = 20.0
    #: +1 = vorwaerts, -1 = rueckwaerts.
    richtung: int = 1

    def normalisiert(self) -> Drehung:
        def zahl(v, d, lo, hi):
            try:
                f = float(v)
            except (TypeError, ValueError):
                return d
            return d if not math.isfinite(f) else max(lo, min(hi, f))
        return Drehung(
            achsen=self.achsen if self.achsen in ACHSEN else "z",
            modus=self.modus if self.modus in MODI else "gleich",
            beats=zahl(self.beats, 4.0, 0.125, 64.0),
            anteil=zahl(self.anteil, 0.25, -4.0, 4.0),
            amplitude=zahl(self.amplitude, 30.0, 0.0, 180.0),
            upm=zahl(self.upm, 20.0, 0.0, 600.0),
            richtung=-1 if zahl(self.richtung, 1.0, -1.0, 1.0) < 0 else 1)

    def als_dict(self) -> dict:
        return asdict(self)


#: Voreinstellungen hinter den Textart-Werten (``vj_textart``, VJ-20). Der
#: Schluessel steht in ``bildschirm_profil.TEXTARTEN``; das Tempo regelt
#: zusaetzlich ``vj_tempo`` (½x = doppelt so viele Beats je Umdrehung).
VOREINSTELLUNGEN: dict[str, Drehung] = {
    "dreh_z": Drehung("z", "gleich", 4.0),
    "dreh_z_rueck": Drehung("z", "gleich", 4.0, richtung=-1),
    "dreh_z_bounce": Drehung("z", "bounce", 1.0, anteil=0.25),
    "dreh_z_schritt": Drehung("z", "schritt", 1.0, anteil=0.25),
    "dreh_z_pendel": Drehung("z", "pendel", 1.0, amplitude=30.0),
    "dreh_x": Drehung("x", "gleich", 4.0),
    "dreh_x_bounce": Drehung("x", "bounce", 1.0, anteil=0.5),
    "dreh_x_pendel": Drehung("x", "pendel", 1.0, amplitude=45.0),
    "dreh_y": Drehung("y", "gleich", 4.0),
    "dreh_y_rueck": Drehung("y", "gleich", 4.0, richtung=-1),
    "dreh_y_bounce": Drehung("y", "bounce", 1.0, anteil=0.5),
    "dreh_y_schritt": Drehung("y", "schritt", 1.0, anteil=0.5),
    "dreh_y_pendel": Drehung("y", "pendel", 1.0, amplitude=45.0),
    "dreh_xy": Drehung("xy", "gleich", 8.0),
    "dreh_xy_bounce": Drehung("xy", "bounce", 1.0, anteil=0.25),
    "dreh_xy_pendel": Drehung("xy", "pendel", 2.0, amplitude=25.0),
    "dreh_z_frei": Drehung("z", "frei", upm=20.0),
    "dreh_y_frei": Drehung("y", "frei", upm=20.0),
    "dreh_xyz_frei": Drehung("xyz", "frei", upm=12.0),
    "dreh_z_beat": Drehung("z", "gleich", 1.0),
}


def aus_dict(d) -> Drehung | None:
    """Drehung aus einem gespeicherten dict (z. B. Ebenen-Parameter); None/
    leer -> None (keine Drehung). Unbekannte Schluessel werden ignoriert."""
    if not isinstance(d, dict) or not d:
        return None
    felder = {k: d[k] for k in Drehung.__dataclass_fields__ if k in d}
    return Drehung(**felder).normalisiert()


def feder(f: float) -> float:
    """Bounce-Kurve 0..1 -> 0..1: Start 0, Ueberschwingen, Einrasten genau
    auf 1 am Ende (die Korrektur ``f * e^-D cos W`` schliesst die Luecke)."""
    f = min(1.0, max(0.0, float(f)))
    rest = math.exp(-FEDER_D) * math.cos(FEDER_W)
    return 1.0 - math.exp(-FEDER_D * f) * math.cos(FEDER_W * f) + f * rest


def grundwinkel(d: Drehung, beat: float, uhr: float = 0.0) -> float:
    """Hauptwinkel (Grad) der Bewegungskurve — ohne Achsenaufteilung."""
    r = -1.0 if d.richtung < 0 else 1.0
    if d.modus == "frei":
        return r * 360.0 * d.upm / 60.0 * float(uhr)
    b = float(beat) / d.beats
    if d.modus == "pendel":
        return r * d.amplitude * math.cos(math.pi * b)
    n = math.floor(b + 1e-9)
    if d.modus == "schritt":
        return r * 360.0 * d.anteil * n
    if d.modus == "bounce":
        return r * 360.0 * d.anteil * (n + feder(b - n))
    return r * 360.0 * b


def winkel(d: Drehung, beat: float, uhr: float = 0.0) -> tuple[float, float, float]:
    """``(x, y, z)`` in Grad. Kombinationen: X+Y taumelt (Y mit halbem
    Tempo; beim Pendeln um 90° versetzt = Wackeln im Kreis), X+Y+Z dazu Z
    mit einem Viertel."""
    w = grundwinkel(d, beat, uhr)
    if d.achsen == "x":
        return w, 0.0, 0.0
    if d.achsen == "y":
        return 0.0, w, 0.0
    if d.achsen in ("xy", "xyz"):
        if d.modus == "pendel":
            r = -1.0 if d.richtung < 0 else 1.0
            wy = r * d.amplitude * math.sin(math.pi * float(beat) / d.beats)
        else:
            wy = 0.5 * w
        return w, wy, (0.25 * w if d.achsen == "xyz" else 0.0)
    return 0.0, 0.0, w


def _matrix(ax: float, ay: float, az: float) -> np.ndarray:
    """Drehmatrix Rz @ Ry @ Rx (erst X, dann Y, dann Z), Grad."""
    a, b, c = (math.radians(v) for v in (ax, ay, az))
    ca, sa, cb, sb, cc, sc = (math.cos(a), math.sin(a), math.cos(b),
                              math.sin(b), math.cos(c), math.sin(c))
    rx = np.array([[1, 0, 0], [0, ca, -sa], [0, sa, ca]])
    ry = np.array([[cb, 0, sb], [0, 1, 0], [-sb, 0, cb]])
    rz = np.array([[cc, -sc, 0], [sc, cc, 0], [0, 0, 1]])
    return rz @ ry @ rx


def _kamera(achsen: str, w2: float, h2: float) -> float:
    """Kameraabstand: haengt an der Ausdehnung, die in die Tiefe dreht."""
    if achsen == "x":
        tiefe = h2
    elif achsen == "y":
        tiefe = w2
    elif achsen == "z":
        return math.inf
    else:
        tiefe = math.hypot(w2, h2)
    return KAMERA * max(1e-6, tiefe)


def passung(achsen: str, tb: float, th: float, b: int, h: int) -> float:
    """Faktor <= 1, mit dem ein Text ``tb x th`` (px) in JEDER Stellung ganz
    in den Bereich ``b x h`` passt (mit Rand :data:`RAND`)."""
    w2, h2 = tb / 2.0, th / 2.0
    rb, rh = RAND * b / 2.0, RAND * h / 2.0
    if achsen == "z":
        r = math.hypot(w2, h2)
        return min(1.0, rb / r, rh / r)
    k = KAMERA / (KAMERA - 1.0)               # groesste Vergroesserung
    # Die drehende Ausdehnung selbst waechst nur um cos/(1 - sin/K), hoechstens
    # 1/sqrt(1 - 1/K^2) (bei sin = 1/K) — ~3 % statt 33 % (Nachbesserung:
    # die Drehtuer Y zeigt langen Text so rund 29 % groesser).
    q = 1.0 / math.sqrt(1.0 - 1.0 / (KAMERA * KAMERA))
    if achsen == "x":                          # Breite waechst vorne, Hoehe <= h2*q
        return min(1.0, rb / (w2 * k), rh / (h2 * q))
    if achsen == "y":                          # Hoehe waechst vorne, Breite <= w2*q
        return min(1.0, rb / (w2 * q), rh / (h2 * k))
    r = math.hypot(w2, h2) * k
    return min(1.0, rb / r, rh / r)


def abbilden(maske: np.ndarray, b: int, h: int, tb: float, th: float,
             achsen: str, wx: float, wy: float, wz: float) -> np.ndarray | None:
    """Maske (H x W uint8) als Text der Groesse ``tb x th`` px, gedreht um
    ``(wx, wy, wz)`` Grad, in der Mitte eines ``b x h``-Bereichs. Rueckseite
    erscheint gespiegelt (wie ein echtes Schild). None = nichts sichtbar."""
    mh, mb = maske.shape[:2]
    if mh == 0 or mb == 0 or b <= 0 or h <= 0 or tb <= 0 or th <= 0:
        return None
    rot = _matrix(wx, wy, wz)
    e1, e2 = rot[:, 0], rot[:, 1]
    w2, h2 = tb / 2.0, th / 2.0
    d = _kamera(achsen, w2, h2)
    cx, cy = b / 2.0, h / 2.0
    # Ecken projizieren -> umschliessendes Rechteck (alle Punkte liegen vor
    # der Kamera: Tiefe <= Halb-Ausdehnung < d).
    ecken = np.array([[-w2, -h2], [w2, -h2], [w2, h2], [-w2, h2]])
    p = ecken[:, :1] * e1 + ecken[:, 1:] * e2
    if math.isinf(d):
        u, v = p[:, 0], p[:, 1]
    else:
        f = d / (d - p[:, 2])
        u, v = p[:, 0] * f, p[:, 1] * f
    x0 = max(0, int(math.floor(cx + u.min())))
    x1 = min(b, int(math.ceil(cx + u.max())) + 1)
    y0 = max(0, int(math.floor(cy + v.min())))
    y1 = min(h, int(math.ceil(cy + v.max())) + 1)
    if x0 >= x1 or y0 >= y1:
        return None
    uu = (np.arange(x0, x1, dtype=np.float32) + 0.5 - cx)[None, :]
    vv = (np.arange(y0, y1, dtype=np.float32) + 0.5 - cy)[:, None]
    n = np.cross(e1, e2)
    # Python-Zahlen statt numpy-float64: die Pixelgitter bleiben float32.
    e1, e2, n = ([float(v) for v in a] for a in (e1, e2, n))
    if math.isinf(d):
        if abs(n[2]) < 1e-6:
            return None
        # Parallelprojektion entlang Z: (u, v) = s e1xy + t e2xy
        det = e1[0] * e2[1] - e1[1] * e2[0]
        s = (uu * e2[1] - vv * e2[0]) / det
        t = (vv * e1[0] - uu * e1[1]) / det
        gut = None
    else:
        # Strahl von (0,0,d) durch (u,v,0) schneidet die Textebene n.X = 0.
        nenner = n[0] * uu + n[1] * vv - d * n[2]
        with np.errstate(divide="ignore", invalid="ignore"):
            lam = (-d * n[2]) / nenner
        # Punkte des Textes liegen hoechstens eine Halb-Ausdehnung (< d/4)
        # vor/hinter der Bildebene: lam in (3/4, 5/4). Groessere Werte sind
        # Strahlen fast parallel zur Ebene (Horizont) und nie Text.
        gut = np.isfinite(lam) & (lam > 0) & (lam < 2.0)
        lam = np.where(gut, lam, 0.0).astype(np.float32)
        xs, ys, zs = lam * uu, lam * vv, d * (1.0 - lam)
        s = xs * e1[0] + ys * e1[1] + zs * e1[2]
        t = xs * e2[0] + ys * e2[1] + zs * e2[2]
    mx = np.floor((s + w2) * (mb / tb)).astype(np.int32)
    my = np.floor((t + h2) * (mh / th)).astype(np.int32)
    innen = (mx >= 0) & (mx < mb) & (my >= 0) & (my < mh)
    if gut is not None:
        innen &= gut
    if not innen.any():
        return None
    # Ein Nachschlagen ueber die flache Maske; ausserhalb zeigt auf eine 0.
    flach = np.append(np.ascontiguousarray(maske).ravel(), np.uint8(0))
    teil = flach.take(np.where(innen, my * mb + mx, mh * mb))
    out = np.zeros((h, b), np.uint8)
    out[y0:y1, x0:x1] = teil
    return out


__all__ = ["ACHSEN", "Drehung", "MODI", "VOREINSTELLUNGEN", "abbilden", "aus_dict", "feder",
           "grundwinkel", "passung", "winkel"]
