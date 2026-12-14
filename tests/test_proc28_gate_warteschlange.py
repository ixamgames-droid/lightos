"""PROC-28: das Gate verteilt seine Dateien ueber EINE Warteschlange.

Vorher bekam ``tools/verify_segmented.sh`` zwei feste Spuren: die WebEngine-
Dateien seriell, den Rest ueber eine feste ``xargs``-Liste. Gemessen (CI-Lauf
48185484090, -j 3) war die WebEngine-Spur nach ~20 min fertig, die anderen
nach ~54 min — ein Kern stand ~33 min leer. Jetzt reiht sich die WebEngine-Spur
nach ihren eigenen Dateien in die gemeinsame Warteschlange ein.

Geprueft wird **am laufenden Runner** mit Wegwerf-Testdateien in einem
temporaeren Verzeichnis (nie die volle Suite), wie in
``tests/test_gate_webengine_lane.py``:

* die WebEngine-Spur uebernimmt nach ihrem Ende gewoehnliche Dateien;
* nie zwei WebEngine-Dateien gleichzeitig, nie mehr als JOBS+1 Segmente;
* jede Datei genau einmal (Protokoll UND ``results.tsv``);
* Exit-Code, ROT/SEGV-Zeilen und FAILED-Zeilen wie beim seriellen Notweg;
* gemerkte Laufzeiten stellen die laengste Datei nach vorn.

Die Spur eines Segments erkennt der Test an der Spur-Shell: der pytest-Prozess
ist Kind von ``timeout``, dessen Elternprozess die Spur ist.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RUNNER = REPO / "tools" / "verify_segmented.sh"

_LAEUFT = (RUNNER.exists() and os.name != "nt"
           and shutil.which("bash") is not None
           and Path("/proc/self/stat").exists())
_GRUND = ("verify_segmented.sh ist das Linux-Gate; auf Windows faehrt "
          "verify_segmented.ps1 (dort ohne PROC-28-Warteschlange).")

# Der Runner erkennt WebEngine-Dateien per Textsuche. Zusammengesetzt, damit
# DIESE Datei selbst nicht als WebEngine-Segment zaehlt und im Gate in der
# schnellen Spur bleibt.
MARKER = '"""Zaehlt als WebEngine-Segment: ' + "QWebEngine" + 'View."""'
HARMLOS = '"""Gewoehnliches Segment ohne Szene."""'

VORLAGE = '''{marker}
import os, time

def _spur():
    # pytest -> Elternprozess timeout -> dessen Elternprozess ist die Spur.
    with open("/proc/%d/stat" % os.getppid()) as fh:
        return fh.read().rsplit(")", 1)[1].split()[1]

def test_spur():
    start = time.monotonic()
    time.sleep({schlaf})
    {koerper}
    with open({protokoll!r}, "a") as fh:
        fh.write("%s %s %.4f %.4f\\n" % ({name!r}, _spur(), start, time.monotonic()))
'''


def _umgebung(**extra):
    env = dict(os.environ)
    # Diese Datei kann selbst in einem Gate laufen: ein geerbtes "Sperre
    # gehalten" liesse die Unter-Runner an der WebEngine-Sperre vorbei.
    env.pop("LIGHTOS_WEBENGINE_LOCK_HELD", None)
    env.update(extra)
    return env


@unittest.skipUnless(_LAEUFT, _GRUND)
class WarteschlangeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="proc28_"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.protokoll = self.tmp / "spuren.txt"
        self.protokoll.write_text("", encoding="utf-8")
        self.zeiten = self.tmp / "zeiten.tsv"
        self._lauf = 0

    def _datei(self, name, marker=HARMLOS, schlaf=0.1, koerper="pass"):
        p = self.tmp / f"test_{name}.py"
        p.write_text(VORLAGE.format(marker=marker, schlaf=schlaf, koerper=koerper,
                                    protokoll=str(self.protokoll), name=name),
                     encoding="utf-8")
        return str(p)

    def _lauf_starten(self, dateien, jobs, **extra):
        self._lauf += 1
        out = self.tmp / f"out{self._lauf}"
        env = _umgebung(LIGHTOS_SEG_OUT=str(out),
                        LIGHTOS_WEBENGINE_LOCKFILE=str(self.tmp / ".webengine_lock"),
                        LIGHTOS_SEG_ZEITEN=str(self.zeiten),
                        LIGHTOS_SHOW_DB=str(self.tmp / "show.db"), **extra)
        erg = subprocess.run(["bash", str(RUNNER), "-j", str(jobs), *dateien],
                             cwd=str(REPO), env=env, capture_output=True,
                             text=True, encoding="utf-8", errors="replace",
                             timeout=300)
        return erg, out

    def _protokoll(self):
        zeilen = []
        for z in self.protokoll.read_text(encoding="utf-8").splitlines():
            name, spur, a, b = z.split()
            zeilen.append((name, spur, float(a), float(b)))
        return zeilen

    @staticmethod
    def _results(out):
        return [z.split("\t") for z in
                (out / "results.tsv").read_text(encoding="utf-8").splitlines()]

    def test_webengine_spur_uebernimmt_danach_gewoehnliche_dateien(self):
        web = self._datei("web0", MARKER, schlaf=0.05)
        rest = [self._datei(f"rest{i}", schlaf=1.0) for i in range(8)]
        erg, out = self._lauf_starten([web, *rest], jobs=2)
        self.assertEqual(erg.returncode, 0, erg.stdout + erg.stderr)
        prot = self._protokoll()
        spur_web = {s for n, s, _, _ in prot if n == "web0"}
        self.assertEqual(len(spur_web), 1)
        uebernommen = [n for n, s, _, _ in prot if s in spur_web and n != "web0"]
        self.assertTrue(uebernommen, "Die WebEngine-Spur stand nach ihrer Datei "
                        f"leer, statt Dateien zu uebernehmen: {prot}")
        # Drei Spuren insgesamt (2 gewoehnliche + WebEngine), nicht mehr.
        self.assertEqual(len({s for _, s, _, _ in prot}), 3, prot)

    def test_nie_zwei_webengine_gleichzeitig_und_hoechstens_jobs_plus_eins(self):
        jobs = 2
        web = [self._datei(f"web{i}", MARKER, schlaf=0.4) for i in range(3)]
        rest = [self._datei(f"rest{i}", schlaf=0.3) for i in range(9)]
        erg, out = self._lauf_starten([*rest[:4], *web, *rest[4:]], jobs=jobs)
        self.assertEqual(erg.returncode, 0, erg.stdout + erg.stderr)
        prot = self._protokoll()
        webs = [(a, b) for n, _, a, b in prot if n.startswith("web")]
        self.assertEqual(len(webs), 3)
        for i, x in enumerate(webs):
            for y in webs[i + 1:]:
                self.assertFalse(x[0] < y[1] and y[0] < x[1],
                                 f"zwei WebEngine-Segmente gleichzeitig: {prot}")
        # Hoechste Gleichzeitigkeit ueber alle Intervalle.
        ereignisse = sorted([(a, 1) for _, _, a, _ in prot]
                            + [(b, -1) for _, _, _, b in prot],
                            key=lambda e: (e[0], e[1]))
        jetzt = hoechst = 0
        for _, d in ereignisse:
            jetzt += d
            hoechst = max(hoechst, jetzt)
        self.assertLessEqual(hoechst, jobs + 1, prot)

    def test_jede_datei_genau_einmal(self):
        web = [self._datei(f"web{i}", MARKER, schlaf=0.0) for i in range(2)]
        rest = [self._datei(f"rest{i}", schlaf=0.0) for i in range(12)]
        alle = [*web, *rest]
        erg, out = self._lauf_starten(alle, jobs=3)
        self.assertEqual(erg.returncode, 0, erg.stdout + erg.stderr)
        namen = Counter(n for n, _, _, _ in self._protokoll())
        self.assertEqual(set(namen), {Path(p).stem[5:] for p in alle})
        self.assertTrue(all(v == 1 for v in namen.values()), namen)
        gefahren = Counter(f for _, f in self._results(out))
        self.assertEqual(gefahren, Counter(alle))
        self.assertIn(f"{len(alle)}/{len(alle)} Segmente gruen", erg.stdout)

    def test_genau_einmal_auch_mit_nicht_exklusivem_mkdir(self):
        """CI-Befund PR #1373: unter ubuntu-26.04 (uutils-coreutils) meldeten
        zwei gleichzeitige `mkdir` auf denselben Platz beide Erfolg, die erste
        Datei lief doppelt. Nachgestellt mit einem `mkdir` im PATH, das IMMER
        Erfolg meldet: die Belegung darf sich nicht auf `mkdir` verlassen."""
        attrappe = self.tmp / "bin"
        attrappe.mkdir()
        mk = attrappe / "mkdir"
        mk.write_text('#!/bin/sh\n'
                      'for a in "$@"; do case "$a" in -*) ;; *) '
                      '/bin/mkdir -p "$a" 2>/dev/null ;; esac; done\nexit 0\n',
                      encoding="utf-8")
        mk.chmod(0o755)
        rest = [self._datei(f"rest{i}", schlaf=0.05) for i in range(8)]
        alt = os.environ.get("PATH", "")
        os.environ["PATH"] = f"{attrappe}{os.pathsep}{alt}"
        try:
            erg, out = self._lauf_starten(rest, jobs=3)
        finally:
            os.environ["PATH"] = alt
        self.assertEqual(erg.returncode, 0, erg.stdout + erg.stderr)
        gefahren = Counter(f for _, f in self._results(out))
        self.assertEqual(gefahren, Counter(rest))

    def test_exit_code_und_zusammenfassung_wie_beim_seriellen_lauf(self):
        dateien = [
            self._datei("schnell", schlaf=0.0),
            self._datei("langsam", schlaf=1.0),
            self._datei("rot", koerper="assert False, 'absichtlich rot'"),
            self._datei("absturz", koerper="os.abort()"),
            self._datei("web", MARKER, schlaf=0.1),
        ]
        par, out_par = self._lauf_starten(dateien, jobs=3)
        ser, out_ser = self._lauf_starten(dateien, jobs=1)
        self.assertEqual(par.returncode, 2, par.stdout + par.stderr)
        self.assertEqual(par.returncode, ser.returncode)
        self.assertEqual(sorted(map(tuple, self._results(out_par))),
                         sorted(map(tuple, self._results(out_ser))))
        for erg in (par, ser):
            self.assertIn("3/5 Segmente gruen", erg.stdout)
            self.assertIn("ROT ", erg.stdout)
            self.assertIn("SEGV", erg.stdout)
            self.assertIn("Fehlgeschlagene Tests:", erg.stdout)
            self.assertIn("test_rot.py::test_spur", erg.stdout)
            self.assertNotIn("UNVOLLSTAENDIG", erg.stdout)

    def test_gemerkte_laufzeiten_stellen_die_laengste_datei_nach_vorn(self):
        dateien = [self._datei(f"d{i}", schlaf=0.3) for i in range(6)]
        # Die alphabetisch LETZTE Datei war im "letzten Lauf" die laengste.
        self.zeiten.write_text(
            "".join(f"{1.0 + i}\t{p}\n" for i, p in enumerate(dateien[:-1]))
            + f"99.0\t{dateien[-1]}\n", encoding="utf-8")
        erg, _ = self._lauf_starten(dateien, jobs=2, LIGHTOS_SEG_LAENGSTE_ZUERST="1")
        self.assertEqual(erg.returncode, 0, erg.stdout + erg.stderr)
        reihenfolge = [n for n, _, a, _ in sorted(self._protokoll(),
                                                   key=lambda z: z[2])]
        self.assertIn("d5", reihenfolge[:2], reihenfolge)
        # Nach dem Lauf stehen die neuen, gemessenen Zeiten in der Datei.
        neu = dict(reversed(z.split("\t")) for z in
                   self.zeiten.read_text(encoding="utf-8").splitlines())
        self.assertEqual(set(neu), set(dateien))
        self.assertLess(float(neu[dateien[-1]]), 50.0)

    def test_ohne_schalter_bleibt_die_reihenfolge_der_liste(self):
        """Standard: keine Sortierung nach gemerkten Zeiten (Gate 14.12.:
        die schwersten Dateien gleichzeitig am Anfang liessen
        test_anleitungsbilder ins Zeitlimit laufen)."""
        dateien = [self._datei(f"d{i}", schlaf=0.2) for i in range(4)]
        self.zeiten.write_text(
            "".join(f"{1.0 + i}\t{p}\n" for i, p in enumerate(dateien[:-1]))
            + f"99.0\t{dateien[-1]}\n", encoding="utf-8")
        erg, _ = self._lauf_starten(dateien, jobs=2)
        self.assertEqual(erg.returncode, 0, erg.stdout + erg.stderr)
        reihenfolge = [n for n, _, a, _ in sorted(self._protokoll(),
                                                   key=lambda z: z[2])]
        self.assertNotIn("d3", reihenfolge[:2], reihenfolge)

    def test_gezielter_lauf_ohne_eigene_zeitendatei_schreibt_nichts(self):
        """Ein Lauf mit genannten Dateien darf die gemerkten Zeiten des Gates
        (im gemeinsamen Git-Verzeichnis) nicht mit Wegwerf-Dateien fuellen."""
        datei = self._datei("einzeln", schlaf=0.0)
        env = _umgebung(LIGHTOS_SEG_OUT=str(self.tmp / "outx"),
                        LIGHTOS_WEBENGINE_LOCKFILE=str(self.tmp / ".webengine_lock"))
        env.pop("LIGHTOS_SEG_ZEITEN", None)
        common = subprocess.run(["git", "rev-parse", "--git-common-dir"],
                                cwd=str(REPO), capture_output=True, text=True,
                                encoding="utf-8", errors="replace").stdout.strip()
        ziel = (REPO / common).resolve() / "lightos_seg_zeiten.tsv" if common else None
        vorher = ziel.read_bytes() if ziel and ziel.exists() else None
        erg = subprocess.run(["bash", str(RUNNER), "-j", "2", datei],
                             cwd=str(REPO), env=env, capture_output=True,
                             text=True, encoding="utf-8", errors="replace",
                             timeout=120)
        self.assertEqual(erg.returncode, 0, erg.stdout + erg.stderr)
        if ziel is not None:
            nachher = ziel.read_bytes() if ziel.exists() else None
            self.assertEqual(vorher, nachher)


if __name__ == "__main__":
    unittest.main()
