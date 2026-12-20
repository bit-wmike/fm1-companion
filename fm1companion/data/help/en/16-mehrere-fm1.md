# Playing several FM-1 together

You can play several FM-1 from one of them – for example **Melodee plays two others** (one with SHRUB, one with h1).
This page says which connections can work and how the app helps. **None of this has been tried on real FM-1s yet**:
it follows the firmwares' own documentation. Please report what works.

## What cannot work: the TRS jack

The FM-1's 3.5 mm TRS jack is **MIDI input only**, whatever the firmware. No FM-1 can send MIDI out of it, so a TRS
cable between two FM-1s, a splitter or a “MIDI thru” over TRS does nothing. TRS is useful only *into* an FM-1, from a
USB-MIDI interface or a controller with a TRS (Type A) or DIN out.

## Without a computer

* **Bluetooth: Melodee 2 → SHRUB.** Melodee's Bluetooth CONNECT OUT finds another device that is visible; set SHRUB's
  Bluetooth to ON (visible). Melodee 2 can keep a computer and one device connected at the same time. Pairing has not
  been tried between these two.
* **USB host: Melodee 2 → h1.** Melodee's HOME › USB HOST makes its USB-C port a host, and it uses the **first** MIDI
  device it finds. The FM-1 gives the port **no power**: put a **powered USB hub** (or a powered OTG adapter) between
  the two. h1 has no Bluetooth, so h1 is the one on USB. While Melodee is a USB host, its USB audio is off.
* **Channels.** Melodee sends every MIDI track's notes (tracks 5–8, and tracks 1–4 set to MIDI) on that track's
  channel, on USB and Bluetooth together. Give each receiver its own channel: SHRUB's MIDI CH (not OMNI), h1's CHAN on
  its MIDI page. Keep Melodee's own synth tracks off those channels.
* **Clock.** Melodee with CLK INT sends its clock. SHRUB follows it. **h1 ignores MIDI clock**: its own loop,
  sequencer and arpeggiator run at h1's tempo – sequence h1 from a Melodee MIDI track instead, then its notes arrive in
  time.

## With the computer (the Pi) as the hub

Connect all three FM-1 to the computer, best through a **powered USB hub**, and leave Melodee's USB HOST off.

* On the page [MIDI](app://page/midi) › tab “Connections”, **“Melodee plays the other FM-1s”** connects Melodee's MIDI
  out to every other FM-1 it finds, after asking. The channel and clock rules above stay the same.
* The computer can also be the clock master: set Melodee to CLK USB and start the clock on the tab “Clock”. That clock
  goes to one port; with Melodee as the leader the others get Melodee's clock through the connections.
* Save the connections as a template on the same tab, so you can put them back with one click.

## Mixing and recording the sound

No FM-1 has an audio input, so no FM-1 can mix the others. Either take the three 3.5 mm audio outputs into a small
mixer, or record each FM-1 over USB audio on the computer: Melodee sends stereo or four stems, h1 sends ten channels
(the mix and four stereo stems); for SHRUB, USB audio to a computer is mentioned but its channels are not documented.
The page [Recording](app://page/recorder) records one FM-1 at a time.
