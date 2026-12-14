ID: PROC-29
Prioritaet: P2
Status: review
Status-Notiz: Linux-CI-Zeitlimit 60 -> 90 min; PySide6/PySide6-Addons 6.12.1, SQLAlchemy 2.1.10 und Pillow 13.0.0 fest gepinnt
Titel: CI-Zeitlimit und feste Paketversionen: lokale Pruefumgebung und CI laufen nicht mehr still auseinander

**Herkunft:** Werkzeug-Pruefung 14.12.2026. Die Linux-CI brauchte zuletzt ~54 min; am 08.12. wurden zwei Laeufe mit 1371 bzw. 1372 gruenen Segmenten am Limit von 60 min abgebrochen (PR 1367, 1371). Ausserdem holte die CI bei jedem Lauf die neuesten Pakete (requirements nur mit `>=`): lokal lief PySide6 6.11.1 / SQLAlchemy 2.0, in der CI 6.12.1 / 2.1 — ein lokales gruenes Gate sagte damit wenig ueber Qt-Fehler in der CI.

**Entscheidung des Betreibers (Robin, 14.12.2026):** Limit anheben und die wichtigsten Pakete fest pinnen; Upgrades kommen kuenftig bewusst als PR.

**Geliefert:** `.github/workflows/ci.yml` Linux-Job `timeout-minutes: 90`. `requirements.txt`: `PySide6==6.12.1`, `PySide6-Addons==6.12.1`, `SQLAlchemy==2.1.10` (av war schon fest). `requirements-dev.txt`: `Pillow==13.0.0`. Lokale Pruefumgebung mit denselben Versionen neu aufgebaut.

**Erledigt wenn:** CI gruen mit den festen Versionen; Gate laeuft wieder deutlich unter dem Limit (PROC-28).

**Nachtrag 14.12. abends:** Das Gate mit den neuen Versionen (PySide6 6.12.1) war bis auf 5 Szenen-Tests der 3D-Ansicht grün (1369/1374). Diese stürzten lokal mit Signal 133 ab (Chromium-CHECK). Ursache: QtWebEngine 6.12 nutzt unter `QT_QPA_PLATFORM=offscreen` auf einem Rechner mit echter GPU den nativen GBM-Compositor, der ohne XCB/GLX-Verbindung abbricht, sobald ein gezeigter View rastert (6.11 fiel still auf Software zurück). Fix in `tests/conftest.py`: unter Linux + offscreen `QTWEBENGINE_FORCE_USE_GBM=0` als Vorgabe; WebGL bleibt aktiv, die Tests laufen echt durch (nicht übersprungen), mit 6.11 und 6.12 grün. Die CI war nie betroffen (eigene SwiftShader-Flags, keine GPU). Die echte App unter X11 nimmt diesen Pfad nicht; am echten Desktop noch nicht eigens nachgeprüft.
