# Melodee 2 (Beta)

**Melodee 2.0.0-beta.1** ist eine Beta von Melodees Autor, die **die Speicherung der Daten ändert**: Jeder Synth ist ein
Modul, aus DRUM wurden Kit-Synths und ein SAMPLER mit 16 Pads, und 2.0 liest die Daten von Melodee 1.x überhaupt nicht.
Nur Melodees eigener **Web-Installer** (Advanced installs › Pre-release, in Chrome oder Edge) wandelt die Projekte und
Klänge eines FM-1 mit 1.x beim Update um, und er speichert vorher ein 1.x-Backup auf deinem Computer. Bewahre diese
Datei auf: Sie ist dein Weg zurück.

## Was die App mit Melodee 2 macht

* **Sie erkennt es** und schreibt immer „Melodee 2 Beta, nur lesen“ dazu.
* **Backups: nur lesend.** [Backups](app://page/backups) › „Backup jetzt“ geht wie bisher (das Protokoll liest
  nur). Die Datei ist als Melodee-2-Backup gekennzeichnet und hat 65 Teile, die aufgenommenen SAMPLER-Kits
  eingeschlossen.
* **Keine Wiederherstellung.** Die App spielt kein Backup auf Melodee 2 zurück und kein Melodee-2-Backup auf eine
  andere Firmware: Melodee 1.x kann die Daten von 2.0 nicht lesen, 2.0 die von 1.x nicht, und das Zurückspielen auf 2.0
  wurde mit dieser App nicht ausprobiert. Melodee 2s eigener Editor kann seine Dateien zurückspielen.
* **Kein Studio.** Der Zwilling im Studio ist Melodee 1.6. Er holt nichts von einem FM-1 mit Melodee 2, öffnet dessen
  Backups nicht und schreibt nie darauf zurück.
* **Keine Schreibzugriffe von den Seiten der App** (Patterns, Klänge, Presets). MIDI funktioniert wie gewohnt.
* **Der Editor.** Die Seite [Editor](app://page/editor) öffnet den Editor aus Melodees Repository in der Version des
  FM-1 – bei 2.0 ist das der 2.0-Editor des Autors. Der Editor auf Melodees Website ist noch der von 1.6.1 und darf nicht
  mit 2.0 benutzt werden; die App öffnet nie einen 1.x-Editor für ein FM-1 mit 2.x oder umgekehrt.
* **Keine Installation.** Die App installiert Melodee 2 nicht – ihr Installer würde deine Daten nicht umwandeln. Der Weg
  von 2.0 zurück zu 1.x ist unerprobt; die App warnt, bevor du Melodee 2 verlässt.

Nichts davon wurde bisher an einem echten FM-1 mit Melodee 2 ausprobiert.
