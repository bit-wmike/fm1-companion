# Melodee 2 (beta)

**Melodee 2.0.0-beta.1** is a beta by Melodee's author that **changes how data is stored**: every synth is a module,
DRUM became kit synths and a 16-pad SAMPLER, and 2.0 does not read Melodee 1.x's records at all. Only Melodee's own
**web installer** (Advanced installs › Pre-release, in Chrome or Edge) converts a 1.x FM-1's projects and sounds during
the update, and it saves a 1.x backup to your computer first. Keep that file: it is your way back.

## What the app does with Melodee 2

* **It recognises it** and always says “Melodee 2 beta, read only”.
* **Backups: read only.** [Backups](app://page/backups) › “Back up now” works as before (the protocol only reads). The
  file is labelled as a Melodee 2 backup and holds 65 parts, the recorded SAMPLER kits included.
* **No restore.** The app does not restore any backup onto Melodee 2, and no Melodee 2 backup onto another firmware:
  Melodee 1.x cannot read 2.0's data, 2.0 does not read 1.x's, and restoring onto 2.0 has not been tried with this app.
  Melodee 2's own editor can restore its files.
* **No Studio.** The Studio's twin is Melodee 1.6. It does not fetch from a Melodee 2 FM-1, does not open its backups
  and never writes back to it.
* **No writes from the app's pages** (patterns, sounds, presets). MIDI works as usual.
* **The editor.** The page [Editor](app://page/editor) opens the editor from Melodee's repository at the FM-1's own
  version – for 2.0 that is the author's 2.0 editor. The editor on Melodee's web site is still 1.6.1's and must not be
  used with 2.0; the app never opens a 1.x editor for a 2.x FM-1, or the other way round.
* **No installation.** The app does not install Melodee 2 – its installer would not convert your data. Going back from
  2.0 to 1.x is untried; the app warns before you leave Melodee 2.

None of this has been tried on a real Melodee 2 FM-1 yet.
