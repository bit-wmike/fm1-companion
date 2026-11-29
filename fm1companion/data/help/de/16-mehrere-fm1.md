# Mehrere FM-1 zusammen spielen

Mehrere FM-1 lassen sich von einem aus spielen – zum Beispiel **Melodee spielt zwei andere** (eines mit SHRUB, eines
mit h1). Diese Seite sagt, welche Verbindungen gehen können und wie die App hilft. **Nichts davon wurde bisher an
echten FM-1 ausprobiert**: Es folgt der Dokumentation der Firmwares. Bitte berichte, was funktioniert.

## Was nicht geht: die TRS-Buchse

Die 3,5-mm-TRS-Buchse des FM-1 ist **nur ein MIDI-Eingang**, mit jeder Firmware. Kein FM-1 kann dort MIDI senden – ein
TRS-Kabel zwischen zwei FM-1, ein Verteiler oder ein „MIDI-Thru“ über TRS bewirken nichts. TRS nützt nur *in* ein FM-1
hinein, von einem USB-MIDI-Interface oder einem Controller mit TRS-Ausgang (Typ A) oder DIN-Ausgang.

## Ohne Computer

* **Bluetooth: Melodee 2 → SHRUB.** Melodees Bluetooth CONNECT OUT findet ein anderes sichtbares Gerät; stelle SHRUBs
  Bluetooth auf ON (sichtbar). Melodee 2 hält einen Computer und ein Gerät gleichzeitig verbunden. Das Koppeln dieser
  beiden wurde nicht ausprobiert.
* **USB-Host: Melodee 2 → h1.** HOME › USB HOST macht Melodees USB-C-Anschluss zum Host; es nimmt das **erste**
  MIDI-Gerät, das es findet. Das FM-1 liefert an dem Anschluss **keinen Strom**: Setze einen **USB-Hub mit eigenem
  Netzteil** (oder einen OTG-Adapter mit Stromversorgung) dazwischen. h1 hat kein Bluetooth, deshalb kommt h1 an USB.
  Solange Melodee USB-Host ist, ist sein USB-Audio aus.
* **Kanäle.** Melodee sendet die Noten jeder MIDI-Spur (Spuren 5–8 und Spuren 1–4 als MIDI-Spur) auf dem Kanal dieser
  Spur, über USB und Bluetooth gleichzeitig. Gib jedem Empfänger einen eigenen Kanal: SHRUBs MIDI CH (nicht OMNI), bei
  h1 CHAN auf seiner MIDI-Seite. Halte Melodees eigene Synth-Spuren von diesen Kanälen fern.
* **Takt.** Melodee mit CLK INT sendet seinen Takt. SHRUB folgt ihm. **h1 ignoriert den MIDI-Takt**: Sein Looper,
  Sequencer und Arpeggiator laufen in h1s eigenem Tempo – spiele h1 lieber von einer MIDI-Spur von Melodee aus, dann
  kommen die Noten im Takt an.

## Mit dem Computer (dem Pi) als Verteiler

Schließe alle drei FM-1 am Computer an, am besten über einen **USB-Hub mit eigenem Netzteil**, und lass Melodees USB
HOST aus.

* Auf der Seite [MIDI](app://page/midi) › Reiter „Verbindungen“ verbindet **„Melodee spielt die anderen FM-1“** nach
  einer Rückfrage Melodees MIDI-Ausgang mit jedem anderen gefundenen FM-1. Die Regeln für Kanäle und Takt oben gelten
  weiter.
* Der Computer kann auch den Takt vorgeben: Stelle Melodee auf CLK USB und starte den Takt im Reiter „Takt“. Dieser Takt
  geht an einen Anschluss; führt Melodee, bekommen die anderen Melodees Takt über die Verbindungen.
* Speichere die Verbindungen im selben Reiter als Vorlage, dann stellst du sie mit einem Klick wieder her.

## Den Klang mischen und aufnehmen

Kein FM-1 hat einen Audioeingang, also kann keines die anderen mischen. Führe entweder die drei 3,5-mm-Audioausgänge in
ein kleines Mischpult, oder nimm jedes FM-1 über USB-Audio am Computer auf: Melodee liefert Stereo oder vier Spuren, h1
zehn Kanäle (die Summe und vier Stereospuren); bei SHRUB wird USB-Audio zum Computer erwähnt, seine Kanäle sind nicht
dokumentiert. Die Seite [Aufnahme](app://page/recorder) nimmt jeweils ein FM-1 auf.
