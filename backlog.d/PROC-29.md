ID: PROC-29
Prioritaet: P2
Status: review
Status-Notiz: Linux-CI-Zeitlimit 60 -> 90 min; PySide6/PySide6-Addons 6.12.1, SQLAlchemy 2.1.10 und Pillow 13.0.0 fest gepinnt
Titel: CI-Zeitlimit und feste Paketversionen: lokale Pruefumgebung und CI laufen nicht mehr still auseinander

**Herkunft:** Werkzeug-Pruefung 14.12.2026. Die Linux-CI brauchte zuletzt ~54 min; am 08.12. wurden zwei Laeufe mit 1371 bzw. 1372 gruenen Segmenten am Limit von 60 min abgebrochen (PR 1367, 1371). Ausserdem holte die CI bei jedem Lauf die neuesten Pakete (requirements nur mit `>=`): lokal lief PySide6 6.11.1 / SQLAlchemy 2.0, in der CI 6.12.1 / 2.1 — ein lokales gruenes Gate sagte damit wenig ueber Qt-Fehler in der CI.

**Entscheidung des Betreibers (Robin, 14.12.2026):** Limit anheben und die wichtigsten Pakete fest pinnen; Upgrades kommen kuenftig bewusst als PR.

**Geliefert:** `.github/workflows/ci.yml` Linux-Job `timeout-minutes: 90`. `requirements.txt`: `PySide6==6.12.1`, `PySide6-Addons==6.12.1`, `SQLAlchemy==2.1.10` (av war schon fest). `requirements-dev.txt`: `Pillow==13.0.0`. Lokale Pruefumgebung mit denselben Versionen neu aufgebaut.

**Erledigt wenn:** CI gruen mit den festen Versionen; Gate laeuft wieder deutlich unter dem Limit (PROC-28).
