ID: XPLAT-63
Prioritaet: P2
Status: todo
Nach: XPLAT-62
Titel: Eigenes LGPL-Build von FFmpeg/PyAV fuer das Setup, damit Video auf der Matrix auch im Installer laeuft

**Herkunft:** FM-81 (02.12.2026). Die PyPI-Wheels von PyAV 18.1.1 enthalten neben FFmpeg (LGPL) auch libx264 und libx265 (GPL-2.0-or-later); PyAV steht deshalb in `fremdkomponenten.NICHT_IM_BUNDLE` und `bundle_inhalt.EXCLUDES`, Video gibt es nur bei Installation aus dem Quelltext. **Entscheidung des Projektinhabers vom 02.12.2026:** eigenes Build nur mit LGPL-Teilen (Variante b).

**Ziel:**
1. FFmpeg ohne `--enable-gpl`/`--enable-nonfree` bauen, nur mit den Teilen, die das Abspielen braucht (eingebaute Decoder fuer H.264/HEVC/VP8/VP9/AV1-dav1d/MPEG-4/MJPEG, Demuxer mp4/mov/mkv/webm/avi/mpeg-ps/-ts, swscale); keine Encoder-Bibliotheken wie x264/x265. Konfiguration und Quellstand festhalten (LGPL verlangt Quellangebot bzw. Hinweis, wie die Bibliothek ersetzt werden kann — dynamisch gelinkt lassen).
2. PyAV aus dem Quelltext gegen dieses FFmpeg bauen (Wheel je Plattform: Windows x64, Windows ARM64, Linux x64) im GitHub-Workflow, als Artefakt ablegen; das Setup nimmt dieses Wheel statt des PyPI-Wheels.
3. Pruefung im Workflow: die gebaute FFmpeg-Konfiguration meldet keine GPL-Teile (`avcodec_configuration()`/`avcodec_license()` = LGPL), keine x264/x265-Bibliothek im Paket; Video-Test aus `tests/test_fm81_video.py` laeuft mit dem gebauten Wheel.
4. `fremdkomponenten.NICHT_IM_BUNDLE`/`bundle_inhalt.EXCLUDES` fuer PyAV aufheben, sobald das LGPL-Wheel benutzt wird; `THIRD_PARTY_NOTICES.md` um FFmpeg (LGPL) mit Quellangabe ergaenzen.

**Erledigt, wenn:** das Windows-Setup (x64 und ARM64) ein Video auf der Matrix abspielt, die mitgelieferte FFmpeg-Lizenz LGPL meldet, keine GPL-Bibliothek im Setup liegt (automatische Pruefung im Workflow) und die Lizenzhinweise vollstaendig sind.
