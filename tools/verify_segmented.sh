#!/usr/bin/env bash
# tools/verify_segmented.sh — Test-Gate in Segmenten (Linux-Pendant zu run_tests.ps1 -Isolate).
#
# WARUM ES DAS GIBT: Die volle Suite in EINEM pytest-Prozess starb auf Linux
# reproduzierbar bei ~69 % mit "Fatal Python error: Segmentation fault ...
# Garbage-collecting" — an wechselnden Dateien (test_snapshot_teardown_gc,
# test_sync_safe_subscribe), die isoliert gruen laufen. Ursache war also
# akkumulierender nativer Qt-Zustand, kein einzelner Test.
#
# Dieses Skript startet pro Testdatei einen eigenen pytest-Prozess. Nativer Zustand
# kann sich damit nicht ueber Dateigrenzen hinweg aufbauen. Langsamer als ein
# Sammellauf, dafuer aussagekraeftig — und es lokalisiert einen Crash auf die Datei.
#
# WARUM ES IM REPO LIEGT (XPLAT-11): bis 2026-07-29 lag es als bin/verify_segmented.sh
# ausserhalb des Repos, analog zu Davids run_tests.ps1. Das war der falsche Vergleich:
# run_tests.ps1 serialisiert Davids parallele Windows-Sessions und ist damit
# maschinenspezifisch — an diesem Skript hier ist nichts rechnerspezifisch. Die Folge
# war doppelt schaedlich: ein frischer Linux-Checkout hatte gar kein Gate fuer die
# volle Suite, und die beiden Runner drifteten auseinander (die Exit-Haertung aus
# XPLAT-08 landete nur in verify_loop.sh, weshalb ausgerechnet das real benutzte Gate
# 12 rote viz-Segmente meldete, die verify_loop.sh gruen sah).
#
#   ./tools/verify_segmented.sh                    alle Testdateien
#   ./tools/verify_segmented.sh -j 4               mit 4 parallelen Segmenten
#   ./tools/verify_segmented.sh tests/test_x.py    nur diese Dateien
#
# Ausgabe je Segment in $LIGHTOS_SEG_OUT (Default: .pytest_segments/ im Repo).
# Laufzeiten fuer "laengste zuerst" (PROC-28) in $LIGHTOS_SEG_ZEITEN (Default:
# <git-common-dir>/lightos_seg_zeiten.tsv, geschrieben nur nach einem vollen Lauf).
# Exit 0 = alles gruen. Sonst Anzahl roter Segmente.
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO" || { echo "[seg] FEHLER: Repo-Root nicht gefunden"; exit 2; }

# venv-Python finden: Linux/macOS zuerst, dann Windows-Git-Bash-Fallback
# (identische Reihenfolge wie tools/verify_loop.sh).
PY=""
for c in venv/bin/python venv/bin/python3 venv/Scripts/python.exe; do
    if [ -x "$c" ] || [ -f "$c" ]; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
    echo "[seg] FEHLER: venv-Python nicht gefunden (venv/bin/python). venv anlegen: python3 -m venv venv && venv/bin/pip install -r requirements.txt"
    exit 2
fi

# PROC-02c: die gemeinsame WebEngine-Absicherung beider Gate-Runner. Sie liegt
# in einer eigenen Datei, weil verify_loop.sh sie fuer gezielte Einzellaeufe
# genauso braucht — zwei Kopien derselben Sperre waeren die naechste XPLAT-11.
# shellcheck source=tools/_gate_webengine.sh
. "$REPO/tools/_gate_webengine.sh" || {
    echo "[seg] FEHLER: tools/_gate_webengine.sh fehlt oder ist fehlerhaft"; exit 2; }

JOBS=1
if [ "${1:-}" = "-j" ]; then JOBS="${2:-1}"; shift 2; fi

# XPLAT-36: das Zeitlimit je Segment. 300 s sind am VOLL-Lauf bemessen; sind
# Dateien genannt, gilt 600 s. Gemessen ist der Grund auf Windows (ruhiger
# Rechner -> CPU im Spartakt -> wartende WebEngine-Dateien brauchen allein das
# 1,5- bis 2,6-Fache ihrer Gate-Zeit; Zahlen im Kopf von verify_segmented.ps1).
# Hier steht dieselbe Regel, damit die beiden Runner nicht auseinanderlaufen
# (XPLAT-11) — auf Linux ist sie NICHT nachgemessen.
SEG_LIMIT=300
SEG_LIMIT_HINWEIS=""
if [ "$#" -gt 0 ]; then
  FILES=("$@")
  SEG_LIMIT_HINWEIS=" (Dateien genannt; im Voll-Lauf ${SEG_LIMIT} s)"
  SEG_LIMIT=600
else
  mapfile -t FILES < <(find tests -name 'test_*.py' -type f | sort)
fi
export SEG_LIMIT

OUTDIR="${LIGHTOS_SEG_OUT:-$REPO/.pytest_segments}"
rm -rf "$OUTDIR"; mkdir -p "$OUTDIR"
# XPLAT-43: Startzeit fuer dauer_s in summary.json (s. Ende des Skripts).
SEG_START="${EPOCHREALTIME:-$(date +%s)}"

# ── Gate-Umgebung ───────────────────────────────────────────────────────────
# MUSS identisch zu tools/verify_loop.sh bleiben — test_gate_runner_parity.py
# nagelt das fest. Genau diese Drift war XPLAT-11.
export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-offscreen}"
export LIGHTOS_HARDEN_EXIT="${LIGHTOS_HARDEN_EXIT:-1}"

# XPLAT-27: Merkmal fuer die Kinder — "du laeufst als Segment eines Gate-Laufs".
# Bewusst HART gesetzt und nicht per ${VAR:-wert}: die Aussage gilt hier immer.
# Wofuer: ein Test, der selbst einen Runner startet, erzeugt im Volllauf ein
# Gate IM Gate (QA-53) und konnte das bisher gar nicht erkennen — es gab kein
# Merkmal. Hier gesetzt, damit beide Plattformen dasselbe anbieten; auf Windows
# steht die Entsprechung in verify_segmented.ps1.
export LIGHTOS_IM_SEGMENT=1

echo "[seg] ${#FILES[@]} Testdateien, $JOBS parallel, Ausgabe: $OUTDIR"
echo "[seg] Zeitlimit je Segment: ${SEG_LIMIT} s${SEG_LIMIT_HINWEIS}"

# XPLAT-17 / PROC-02c: was vor einem WebEngine-Segment passiert.
#
# Die serielle Spur aus XPLAT-16 serialisiert die pytest-Prozesse — aber nur die
# DIESES Laufs. Bis 2026-08-18 stand hier zusaetzlich ein Warten von bis zu 3 s
# auf die Bedingung `pgrep -u <uid> -x QtWebEngineProc`: rechnerweit, ueber alle
# Sitzungen hinweg.
#
# ★ GEMESSEN 2026-08-18, und die Messung hat diesen Waechter widerlegt:
#
#  1. Die EIGENEN Chromium-Kinder eines Segments sind nach spaetestens 0,037 s
#     weg (41 WebEngine-Dateien, je ein eigener Segmentlauf, Zuordnung ueber die
#     Prozessgruppe; Median 0,022 s). Sie waren schon tot, bevor `wait` auf den
#     pytest-Prozess zurueckkam. Das Warten hat also NIE auf eigene Kinder
#     gewartet.
#  2. Unter Parallellast wartete es folglich nur auf FREMDE Prozesse — und die
#     verschwinden nicht, weil wir warten. Mit drei nebenherlaufenden
#     WebEngine-Schleifen liefen 41 von 41 Segmenten in den Deckel (3 Laeufe,
#     41/41/41). Kosten: 123 s je Lauf. Wirkung: keine.
#
# Der Deckel "dynamisch" zu machen (Vorschlag (a) in PROC-02c) haette das
# schlimmer gemacht, nicht besser: laenger auf etwas warten, worauf man keinen
# Zugriff hat. Stattdessen jetzt zwei Dinge, beide in tools/_gate_webengine.sh:
#
#   * eine RECHNERWEITE Sperre, die genau EIN WebEngine-Segment gleichzeitig
#     zulaesst — ueber Worktrees, Sitzungen und auch ueber gezielte Einzellaeufe
#     hinweg (verify_loop.sh nimmt dieselbe). Das trifft die Ursache: zwei
#     gleichzeitig lebende WebGL-Kontexte.
#   * das Warten auf die EIGENE Prozessgruppe, und zwar BEVOR die Sperre
#     weitergereicht wird. So uebergibt kein Lauf die Sperre, waehrend seine
#     eigenen Chromium-Kinder noch leben.
#
# Die Zahl aus dem Befund bleibt messbar: `fremdes_chromium.txt` zaehlt weiter,
# wie viele WebEngine-Segmente mit lebenden FREMDEN Chromium-Prozessen starten —
# nur kostet dieser Zustand jetzt keine Wartezeit mehr, sondern wird gemeldet.
#
# ── Was von XPLAT-17 gilt und hier nicht verlorengehen darf ─────────────────
# Gemessen 2026-08-01 (6 volle Laeufe, 3210 Segment-Logs):
#  * Es gibt gar keinen "--type=gpu"-Hilfsprozess. QtWebEngine faehrt den
#    GPU-Dienst IM EIGENEN Prozess (waehrend eines Segments nachgezaehlt:
#    3x --type=zygote, 1x --type=renderer, 0x gpu). Die serielle Spur
#    serialisiert ihn damit bereits — zwei konkurrierende GPU-Prozesse ZWISCHEN
#    zwei Segmenten desselben Laufs kann es nicht geben. Deshalb war das alte
#    Warten schon innerhalb eines Laufs wirkungslos.
#  * Der verbliebene Ausfall ist ein Kontextverlust INNERHALB des Prozesses:
#      RasterDecoderImpl: Context lost during MakeCurrent
#      -> SharedImageStub: context already lost
#      -> THREE.WebGLRenderer: Error creating WebGL context.   (die FOLGE)
#    Dagegen hilft dem Gate kein Warten; der Ausweg liegt im Produkt — der
#    Szenen-Start-Waechter (VIZ-SCENE-SELFHEAL, visualizer_window.py) laedt die
#    Szene nach genau einem verlorenen Kontext neu, statt schwarz zu bleiben.
#
# ⚠️ EHRLICH ZUR MESSGRENZE (2026-08-18): der Ausfall selbst liess sich hier
# nicht reproduzieren. In 123 WebEngine-Segmenten unter Parallellast (3 volle
# Durchlaeufe der Spur) plus 175 rohen pytest-Laeufen der Lastarbeiter kam KEIN
# einziges rotes Segment vor — weder vor noch nach dieser Aenderung. Die
# Wirkung ist deshalb an der Deckel-/Nachbarschaftszahl belegt (41 von 41 auf
# 0), nicht an einer Rate roter Segmente. Wer sie messen will, braucht einen
# Rechner, auf dem der Kontextverlust wieder auftritt.

run_one() {
    local f="$1"
    local safe="${f//\//_}"
    local log="$OUTDIR/${safe}.log"
    # ★ PROC-02c: die Spur kommt als ARGUMENT, nicht aus der Umgebung.
    #
    # Vorher stand hier `SEG_WEBENGINE`, gesetzt per `export` in der Spur —
    # und ein `export` erbt der pytest-Prozess mit. Startet ein Test darin
    # wieder einen Segment-Runner (tests/test_gate_webengine_lane.py und
    # tests/test_proc02c_webengine_sperre.py tun genau das), dann hielt der
    # INNERE Runner jede seiner Dateien fuer ein WebEngine-Segment — auch die
    # der schnellen Spur. Solange daran nur ein 3-s-Warten hing, fiel es nicht
    # auf; mit einer rechnerweiten Sperre haette es die schnelle Spur des
    # inneren Laufs serialisiert. Gefunden hat es der Test, nicht der Kopf:
    # er meldete "2 WebEngine-Segmente" fuer einen Lauf mit "0 WebEngine
    # seriell" in derselben Ausgabe.
    local web="${2:-0}"

    if [ "$web" = "1" ]; then
        webengine_sperre_nehmen
        case $? in
            1) echo "$f" >> "$OUTDIR/sperre_gewartet.txt" ;;
            3) echo "$f" >> "$OUTDIR/sperre_vergeblich.txt" ;;
        esac
        # Die Messgroesse aus PROC-02c, jetzt als reine Diagnose: laeuft JETZT
        # fremdes Chromium? Ein Nachbar, der ueber eines der beiden Gates geht,
        # kann das nicht mehr ausloesen — die Sperre haelt ihn auf. Bleibt die
        # Zahl gross, faehrt jemand pytest direkt (an beiden Gates vorbei) oder
        # es laeuft eine LightOS-Instanz.
        if pgrep -u "$(id -u)" -x QtWebEngineProc >/dev/null 2>&1; then
            echo "$f" >> "$OUTDIR/fremdes_chromium.txt"
        fi
    fi

    # PROC-28: Laufzeit je Datei, damit der naechste volle Lauf die laengsten
    # Dateien zuerst verteilen kann (s. "Warteschlange" weiter unten).
    local t0="${EPOCHREALTIME:-$(date +%s)}"

    # Im Hintergrund, um die Prozessgruppe des Segments zu erfahren — `timeout`
    # legt dafuer eine eigene an. `8>&-` schliesst den Sperr-Deskriptor im Kind:
    # sonst haelt ein geerbtes Duplikat die Sperre ueber das Segmentende hinaus
    # offen (flock loest erst, wenn die LETZTE Kopie zu ist).
    timeout "${SEG_LIMIT:-300}" "$PY" -m pytest "$f" -q --tb=short -rf -p no:cacheprovider \
        8>&- 9>&- > "$log" 2>&1 &
    local seg_pid=$! pgid=""
    [ "$web" = "1" ] && pgid="$(webengine_pgid "$seg_pid")"
    wait "$seg_pid"
    local rc=$?

    if [ "$web" = "1" ]; then
        # Erst warten, DANN freigeben — in dieser Reihenfolge liegt der Sinn:
        # sonst uebernaehme der naechste Lauf die Sperre, waehrend unsere
        # eigenen Chromium-Kinder noch leben.
        webengine_warte_auf_kinder "$pgid" || echo "$f" >> "$OUTDIR/kinder_deckel.txt"
        webengine_sperre_freigeben
    fi

    printf '%s\t%s\n' "$rc" "$f" >> "$OUTDIR/results.tsv"
    LC_ALL=C awk -v a="$t0" -v b="${EPOCHREALTIME:-$(date +%s)}" -v f="$f" \
        'BEGIN { gsub(",", ".", a); gsub(",", ".", b); printf "%.2f\t%s\n", b - a, f }' \
        >> "$OUTDIR/zeiten.tsv" 2>/dev/null
    case $rc in
        0)   printf '  \033[32m ok \033[0m %s\n' "$f" ;;
        124) printf '  \033[33mZEIT\033[0m %s (>%ss abgebrochen)\n' "$f" "${SEG_LIMIT:-300}" ;;
        13[0-9]|139) printf '  \033[31mSEGV\033[0m %s (Signal %s)\n' "$f" "$rc" ;;
        *)   printf '  \033[31mROT \033[0m %s (exit %s)\n' "$f" "$rc" ;;
    esac
}
export -f run_one webengine_sperre_nehmen webengine_sperre_freigeben \
          webengine_warte_auf_kinder webengine_pgid webengine_sperrdatei
export PY OUTDIR

# ── Zwei Spuren: WebEngine seriell, Rest parallel ───────────────────────────
# WARUM (2026-08-01): Segmente, die eine echte three.js-Szene hochfahren,
# brauchen jeweils einen WebGL-Kontext. Laufen mehrere davon gleichzeitig,
# scheitert einer reproduzierbar mit
#   "THREE.WebGLRenderer: Error creating WebGL context"
# und faerbt das Gate rot — bei EINEM Fehlschlag pro Lauf, an wechselnden
# Dateien. Isoliert sind dieselben Dateien gruen (3/3 nachgemessen). Das ist
# also Kontext-Konkurrenz, kein Testfehler.
#
# Das ist gefaehrlicher als es klingt: Wer diese Rotfaerbung einmal als
# "das flackert halt" abtut, hat das Gate als Merge-Kriterium aufgegeben —
# ab dann sieht ein ECHTER roter Viz-Test genauso aus wie das Rauschen.
#
# Deshalb keine Wiederholungslogik (die wuerde echte Fehler mitheilen),
# sondern an die Ursache: WebEngine-Dateien laufen in einer eigenen Spur
# mit genau EINEM Prozess. Die Spur laeuft NEBEN der normalen, nicht davor
# oder danach — gemessen 208 s seriell gegen ~390 s Gesamt-Gate, die
# serielle Spur ist also nicht der kritische Pfad und kostet keine Zeit.
#
# ★ NACHTRAG 2026-08-01, XPLAT-17: das reicht NICHT — aber anders als zuerst
# gedacht. Der urspruengliche Eintrag sagte "Ursache weg", das war zu frueh
# geschlossen. Gemessen (6 volle Laeufe): 1 Ausfall, und zwar ein
# Kontextverlust IM EIGENEN Prozess, nicht zwischen zweien (Herleitung im
# XPLAT-17-Block weiter oben). Die Spur bleibt richtig und billig, sie
# kann diesen Rest aber prinzipiell nicht abfangen. Getroffen werden
# ausschliesslich Dateien, die view.show() aufrufen (5 der 29) — nur die
# realisieren eine echte Fensterflaeche.
#
# Marker ist der Import von QWebEngineView: den hat jede Datei, die eine
# Seite laden kann, und keine andere (test_viz12_service.py etwa arbeitet
# nur am Service und bleibt korrekt in der schnellen Spur).
WEB=(); REST=()
for f in "${FILES[@]}"; do
    if webengine_pfad "$f"; then WEB+=("$f"); else REST+=("$f"); fi
done

# ── PROC-28: Warteschlange statt fester xargs-Liste ─────────────────────────
# GEMESSEN (CI-Lauf 48185484090, Linux, -j 3): die WebEngine-Spur war mit ihren
# 80 Dateien nach ~20 min fertig, die drei xargs-Spuren mit dem Rest erst nach
# ~54 min. Danach stand ein Kern ~33 min leer — die serielle Spur war zwar
# nicht der kritische Pfad (s. o.), ihr Kern aber auch nicht mehr beschaeftigt.
#
# Jetzt holen sich alle Spuren ihre gewoehnlichen Dateien aus EINER gemeinsamen
# Warteschlange, und die WebEngine-Spur reiht sich dort ein, sobald ihre eigenen
# Dateien durch sind. Daraus folgt, und tests/test_proc28_gate_warteschlange.py
# haelt es fest:
#   * nie mehr als JOBS+1 Segmente gleichzeitig (JOBS gewoehnliche Spuren plus
#     die WebEngine-Spur, die danach eine gewoehnliche ist);
#   * nie zwei WebEngine-Dateien gleichzeitig — die laufen weiter nur in der
#     einen Spur, mit der rechnerweiten Sperre wie bisher;
#   * jede Datei genau einmal.
#
# Vergeben wird je Listenplatz per noclobber-Datei (`set -C`, O_EXCL in bash
# selbst): ein zweiter Versuch auf denselben Platz scheitert. Jede Spur geht die
# Liste in derselben Reihenfolge durch und nimmt den naechsten Platz, den sie
# bekommt. Bewusst OHNE flock: der Deskriptor einer Warteschlangen-Sperre waere
# ein weiterer, der in die pytest-Kinder vererbt werden koennte (PROC-02d), und
# noclobber gibt es auch in Git-Bash auf Windows. Bewusst OHNE externes
# `mkdir`: unter uutils-coreutils (ubuntu-26.04) war es nicht exklusiv.
#
# Reihenfolge: laengste Dateien zuerst, nach den Laufzeiten des letzten vollen
# Laufs (`zeiten.tsv` je Segment, beim Ende eines vollen Laufs nach
# $SEG_ZEITEN gemerkt). Ohne Vorlauf — wie in der CI, die frisch auscheckt —
# bleibt es bei der alphabetischen Reihenfolge; die Warteschlange allein holt
# den Leerlauf zurueck. Neue Dateien ohne gemessene Zeit kommen nach vorn: ihre
# Dauer ist unbekannt, und eine lange Datei am Ende ist genau der Leerlauf, den
# dieser Block vermeiden soll.
SEG_ZEITEN="${LIGHTOS_SEG_ZEITEN:-}"
if [ -z "$SEG_ZEITEN" ]; then
    _gitdir="$(git rev-parse --git-common-dir 2>/dev/null)" && [ -d "$_gitdir" ] \
        && SEG_ZEITEN="$(cd "$_gitdir" && pwd)/lightos_seg_zeiten.tsv"
fi

# Liest Dateinamen auf stdin, gibt sie laengste zuerst wieder aus.
nach_dauer_sortieren() {
    # Nur auf ausdruecklichen Wunsch (LIGHTOS_SEG_LAENGSTE_ZUERST=1): im Gate
    # vom 14.12. legte "laengste zuerst" die schwersten Dateien gleichzeitig an
    # den Anfang (zeitbomben_gate, fm69, anleitungsbilder) und
    # test_anleitungsbilder lief in sein Zeitlimit. Die Ersparnis von PROC-28
    # kommt aus der gemeinsamen Warteschlange (CI ohne gemerkte Zeiten: ~54 ->
    # ~43 min), nicht aus der Sortierung.
    if [ "${LIGHTOS_SEG_LAENGSTE_ZUERST:-0}" != "1" ] \
            || [ -z "$SEG_ZEITEN" ] || [ ! -s "$SEG_ZEITEN" ]; then cat; return; fi
    LC_ALL=C awk -F'\t' -v OFS='\t' '
        NR == FNR { d[$2] = $1; next }
        { print (($0 in d) ? d[$0] : 1e9), FNR, $0 }
    ' "$SEG_ZEITEN" - | LC_ALL=C sort -t "$(printf '\t')" -k1,1gr -k2,2n | cut -f3-
}

if [ "$JOBS" -gt 1 ]; then
    QUEUE_DIR="$OUTDIR/.warteschlange"
    mkdir -p "$QUEUE_DIR"
    if [ "${#REST[@]}" -gt 0 ]; then
        mapfile -t REST < <(printf '%s\n' "${REST[@]}" | nach_dauer_sortieren)
    fi
    if [ "${#WEB[@]}" -gt 0 ]; then
        mapfile -t WEB < <(printf '%s\n' "${WEB[@]}" | nach_dauer_sortieren)
    fi

    # Eine Spur arbeitet die gemeinsame Warteschlange ab, bis sie leer ist.
    warteschlange_abarbeiten() {
        local i
        for i in "${!REST[@]}"; do
            # Belegen per noclobber (`set -C`): bash oeffnet die Datei mit
            # O_EXCL, das ist atomar und braucht kein externes Programm. Ein
            # externes `mkdir` reicht NICHT: auf ubuntu-26.04 (uutils-coreutils)
            # meldeten zwei gleichzeitige `mkdir` auf denselben Platz beide
            # Erfolg, die erste Datei lief doppelt (CI, PR #1373).
            ( set -C; : > "$QUEUE_DIR/$i" ) 2>/dev/null || continue
            run_one "${REST[$i]}" 0
        done
    }

    echo "[seg] Spuren: ${#REST[@]} parallel ($JOBS), ${#WEB[@]} WebEngine seriell"
    [ "${#WEB[@]}" -gt 0 ] && [ "${#REST[@]}" -gt 0 ] && \
        echo "[seg]   (PROC-28: die WebEngine-Spur uebernimmt danach Dateien aus der Warteschlange)"
    pids=()
    if [ "${#WEB[@]}" -gt 0 ]; then
        ( for f in "${WEB[@]}"; do run_one "$f" 1; done
          warteschlange_abarbeiten ) &
        pids+=("$!")
    fi
    if [ "${#REST[@]}" -gt 0 ]; then
        for ((s = 0; s < JOBS; s++)); do
            warteschlange_abarbeiten &
            pids+=("$!")
        done
    fi
    for p in "${pids[@]}"; do wait "$p"; done
else
    # Serieller Notweg (-j 1): die Spur-Trennung entfaellt hier,
    # die WebEngine-Absicherung nicht — sie gilt rechnerweit und haengt nicht
    # daran, wie DIESER Lauf seine Segmente verteilt.
    for f in "${FILES[@]}"; do
        if webengine_pfad "$f"; then run_one "$f" 1; else run_one "$f" 0; fi
    done
fi

# PROC-28: Laufzeiten fuer die Reihenfolge des naechsten Laufs merken — nur nach
# einem VOLLEN Lauf (oder wenn LIGHTOS_SEG_ZEITEN ausdruecklich gesetzt ist).
# Ein gezielter Lauf mit Wegwerf-Dateien aus einem Test soll die gemerkten
# Zeiten des Gates nicht verbiegen. Alte Werte bleiben stehen, solange die Datei
# noch existiert; geschrieben wird ueber eine Zwischendatei plus `mv`, damit
# zwei Gates in verschiedenen Worktrees einander nie eine halbe Datei
# hinterlassen. Scheitert das, aendert es am Ergebnis nichts.
if [ -n "$SEG_ZEITEN" ] && [ -s "$OUTDIR/zeiten.tsv" ] \
        && { [ "$#" -eq 0 ] || [ -n "${LIGHTOS_SEG_ZEITEN:-}" ]; }; then
    _tmp="$SEG_ZEITEN.$$.tmp"
    if { [ -f "$SEG_ZEITEN" ] && cat "$SEG_ZEITEN"; cat "$OUTDIR/zeiten.tsv"; } 2>/dev/null \
        | LC_ALL=C awk -F'\t' -v OFS='\t' 'NF >= 2 { d[$2] = $1; if (!($2 in o)) { o[$2] = ++n; k[n] = $2 } }
              END { for (i = 1; i <= n; i++) print d[k[i]], k[i] }' \
        | while IFS=$'\t' read -r d f; do [ -f "$f" ] && printf '%s\t%s\n' "$d" "$f"; done \
        > "$_tmp" 2>/dev/null; then
        mv -f "$_tmp" "$SEG_ZEITEN" 2>/dev/null || rm -f "$_tmp"
    else
        rm -f "$_tmp"
    fi
fi

echo
BAD=$(awk -F'\t' '$1!=0' "$OUTDIR/results.tsv" 2>/dev/null | wc -l)
TOT=$(wc -l < "$OUTDIR/results.tsv" 2>/dev/null || echo 0)
if [ -f "$OUTDIR/sperre_gewartet.txt" ]; then
    echo "[seg] $(wc -l < "$OUTDIR/sperre_gewartet.txt") WebEngine-Segmente warteten auf die rechnerweite"
    echo "[seg]   Sperre (.webengine_lock). Das ist der Normalfall bei paralleler Arbeit —"
    echo "[seg]   sie warten, statt sich gegenseitig den WebGL-Kontext wegzunehmen."
fi
if [ -f "$OUTDIR/sperre_vergeblich.txt" ]; then
    echo "[seg] ⚠ $(wc -l < "$OUTDIR/sperre_vergeblich.txt") WebEngine-Segmente bekamen die Sperre nicht"
    echo "[seg]   und liefen UNGESPERRT. Haengt ein Prozess auf .webengine_lock?"
fi
if [ -f "$OUTDIR/fremdes_chromium.txt" ]; then
    echo "[seg] HINWEIS (PROC-02c): $(wc -l < "$OUTDIR/fremdes_chromium.txt") WebEngine-Segmente starteten,"
    echo "[seg]   waehrend FREMDE Chromium-Prozesse liefen. Ein Nachbar, der ueber eines"
    echo "[seg]   der beiden Gates geht, wird von der Sperre aufgehalten — bleibt also:"
    echo "[seg]   eine laufende LightOS-Instanz, jemand mit direktem pytest, ein Lauf mit"
    echo "[seg]   LIGHTOS_VERIFY_SINGLE, oder ein Nachbar, dem die Sperre abgelaufen ist"
    echo "[seg]   (der meldet das seinerseits). Die vollstaendige Liste steht im Kopf von"
    echo "[seg]   tools/_gate_webengine.sh — sie ist ausdruecklich nicht leer."
    echo "[seg]   (Vor PROC-02c kostete dieser Zustand 3 s Wartezeit je Segment und"
    echo "[seg]   bewirkte nichts; gemessen 41 von 41 Segmenten unter Parallellast.)"
fi
if [ -f "$OUTDIR/kinder_deckel.txt" ]; then
    echo "[seg] ⚠ $(wc -l < "$OUTDIR/kinder_deckel.txt") WebEngine-Segmente hatten nach dem Deckel noch"
    echo "[seg]   EIGENE Chromium-Kinder. Gemessen sind die sonst nach <0,04 s weg —"
    echo "[seg]   diese Zeile sollte praktisch nie erscheinen."
fi
echo "[seg] $((TOT-BAD))/$TOT Segmente gruen"
# ★ QA-53: Die Abschlusszahl gegen die WIRKLICH gefahrene Dateizahl halten.
#
# Am 2026-08-06 meldete dieser Lauf „68/69 Segmente gruen", gefahren wurden 584
# Dateien. Die Vermutung damals — ein Zaehler aus der parallelen Spur erreicht
# den Elternprozess nicht — war falsch. TOT zaehlt die Zeilen in results.tsv,
# und ein ZWEITER Lauf im selben Repo beginnt mit `rm -rf "$OUTDIR"`: er raeumt
# die Zeilen des ersten weg, der zaehlt danach nur noch seinen Rest. Wer die
# Zahl liest, haelt einen Volllauf fuer einen Teillauf — und uebersieht, dass
# die roten Zeilen darunter womoeglich aus einem FREMDEN Lauf stammen.
#
# Die Ursache ist mit dem DRYRUN-Ausstieg in verify_loop.sh behoben; diese
# Pruefung bleibt, weil zwei Sitzungen auf einem Rechner denselben Fall jederzeit
# wieder erzeugen koennen (COORDINATION.md). Sie rechnet nichts gruen: sie sagt
# nur, dass die Zahl daneben nicht zu trauen ist.
UNVOLLSTAENDIG=0
if [ "$TOT" -ne "${#FILES[@]}" ]; then
    UNVOLLSTAENDIG=1
    echo "[seg] ⚠ WARNUNG: results.tsv hat $TOT Zeilen, gefahren wurden ${#FILES[@]} Dateien."
    echo "[seg]   Die Zahl oben ist damit UNVOLLSTAENDIG — vermutlich hat ein zweiter"
    echo "[seg]   Lauf im selben Repo das Ausgabeverzeichnis geleert ($OUTDIR)."
    echo "[seg]   Rote Zeilen koennen aus dem fremden Lauf stammen. Vor dem Deuten:"
    echo "[seg]   nachsehen, ob nebenher eine zweite Suite lief (QA-53)."
    echo "[seg]   Dieser Lauf gilt als NICHT bestanden — s. Exit-Code unten."
fi
if [ "$BAD" -gt 0 ]; then
    echo "[seg] Rote Segmente:"
    awk -F'\t' '$1!=0 {printf "  exit %-4s %s\n", $1, $2}' "$OUTDIR/results.tsv"
    echo
    # XPLAT-17: die EINE bekannte Fremd-Ursache beim Namen nennen.
    #
    # Das Segment bleibt rot und der Exit-Code ungleich 0 — hier wird nichts
    # gruen gerechnet und nichts wiederholt. Der Name ist der ganze Zweck:
    # ohne ihn steht der Mensch vor einem namenlosen roten Viz-Segment und muss
    # raten, ob es der bekannte Kontextverlust ist oder ein echter Fehler. Und
    # "im Zweifel Rauschen" ist genau die Gewoehnung, hinter der sich XPLAT-09
    # neun Testdateien lang versteckt hat.
    SIG=""
    while IFS=$'\t' read -r rc f; do
        [ "${rc:-0}" = "0" ] && continue
        lg="$OUTDIR/${f//\//_}.log"
        # ★ KORREKTUR 2026-08-01 (noch am selben Tag): hier stand ein UND auf
        # beide Zeilen -- Kontextverlust UND "Error creating WebGL context".
        # Das war falsch, und zwar aus einem Grund, der im Item selbst schon
        # stand: die WebGL-Zeile ist die FOLGE, nicht die Ursache, und sie
        # erscheint NICHT immer. Gemessen an einem dritten Ausfall desselben
        # Tages (test_viz14_place_ghost_scene.py): Kontextverlust im Log,
        # three.js schwieg, die Szene kam nur nicht hoch (Timeout auf
        # __lightosAppReady) -- die Signatur griff nicht.
        #
        # Das ist die GEFAEHRLICHERE Richtung: eine zu enge Erkennung sagt
        # "keine Signatur, also ein echter Fehler" und gibt damit falsche
        # Sicherheit -- genau die Verwechslung, gegen die sie gebaut wurde.
        # Erkannt wird deshalb die URSACHE, unabhaengig von ihrer Folge.
        if grep -qE 'Context lost during MakeCurrent|context already lost' "$lg" 2>/dev/null; then
            SIG="$SIG  $f"$'\n'
        fi
    done < "$OUTDIR/results.tsv"
    if [ -n "$SIG" ]; then
        echo "[seg] XPLAT-17-Signatur — GPU-Kontextverlust im eigenen Prozess:"
        printf '%s' "$SIG"
        echo "[seg]   'Context lost during MakeCurrent' + 'Error creating WebGL context'"
        echo "[seg]   Gemessen: 1 Ausfall in 6 vollen Laeufen (2026-08-01)."
        echo "[seg]   Gegenprobe: ./tools/verify_loop.sh <datei> — bleibt sie isoliert"
        echo "[seg]   gruen, war es dieser Fall. ROT bleibt trotzdem ROT."
        echo
    fi
    # Wichtig fuer die Triage: steht hier nichts, ist KEIN Test fehlgeschlagen —
    # dann sind die roten Segmente native Abbau-Crashes (QA-24). Das ist aber nur
    # eine Dringlichkeits-Einstufung, keine Entwarnung: XPLAT-09 versteckte sich
    # neun Dateien lang genau hinter dieser Lesart.
    echo "[seg] Fehlgeschlagene Tests:"
    grep -h '^FAILED' "$OUTDIR"/*.log 2>/dev/null | sed 's/^/  /' | sort -u
fi
# ── XPLAT-43: maschinenlesbare Bilanz ───────────────────────────────────────
# $OUTDIR/summary.json mit denselben Feldern wie verify_segmented.ps1 (commit,
# plattform, python, arch, gruen/rot/crash/timeout, toleriert[], gesamt,
# dauer_s, zeitstempel). Grundlage, um ueber Wochen zu sehen, welche Dateien
# wo abstuerzen oder haengen.
#
# ★ Der Exit-Code haengt NICHT daran: scheitert das Schreiben, steht hier eine
# Warnung und der Lauf endet genauso wie ohne die Datei. `toleriert` bleibt
# auf Linux leer — dieser Runner zaehlt jeden rc != 0 rot (XPLAT-27/29).
if ! "$PY" "$REPO/tools/_gate_summary.py" --out "$OUTDIR" \
        --gesamt "${#FILES[@]}" --start "$SEG_START" 8>&- 9>&-; then
    echo "[seg] WARNUNG (XPLAT-43): summary.json nicht geschrieben — Exit-Code unberuehrt."
fi
# ★★ QA-53: Eine unvollstaendige Ergebnisliste darf NICHT gruen sein.
#
# `BAD` zaehlt die roten Zeilen in results.tsv — aus derselben Datei, die ein
# zweiter Lauf per `rm -rf` wegraeumt. Mit ihr verschwinden auch die ROTEN
# Zeilen: BAD wird 0, der Exit-Code 0, und das Gate meldet **gruen, obwohl
# Segmente rot waren**. Das ist die gefaehrlichere Haelfte des Befunds — die
# falsche Zahl sieht man, das falsche Gruen nicht.
#
# Deshalb hier „im Zweifel rot": wer nicht weiss, ob alles gelaufen ist, hat
# kein bestandenes Gate, sondern ein kaputtes Messgeraet.
if [ "$UNVOLLSTAENDIG" -eq 1 ] && [ "$BAD" -eq 0 ]; then
    echo "[seg] Ergebnisliste unvollstaendig -> KEIN Gruen (QA-53)."
    exit 1
fi
exit "$BAD"
