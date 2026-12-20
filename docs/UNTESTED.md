# What is tested and what is not – an honest list (as of 2.7.0)

The suite was mostly built and tested in a development environment **without an FM-1**: against simulated
FM-1 (Melodee, SLOOP, generic), against the test devices from the Melodee and SLOOP editors, against self-built
loader simulations, against the Unbricker's mock and with firmware source code compiled for this purpose. These
tests show that the app follows the documented protocols – **not** that every device behaves exactly as
documented.

**If you try a function on real hardware, please write a test report** (issue template
"Hardware test report"). Only with a backup and at your own risk.

UI names in this list are the English labels of the app (the German UI uses the translations from
`fm1companion/locale/de/`).

## Used on real hardware (as of 2.7.0)

So far on **two** FM-1 of one owner – an earlier unit (flash chip 0x856014) and, for one installation, a newer one
(logo on the front, UC25HQ80 0xB36014) – on **one** Raspberry Pi 5 (Raspberry Pi OS Bookworm):

| Function | Status |
|---|---|
| Connecting, detecting Melodee, editor protocol | used, works |
| **Firmware update Melodee 1.6.0-rc.8 → 1.6.0 through the suite** (Firmware+ › Install) | done once, worked |
| **Firmware switch KARMA 3.0.5 → original V15 → Skiff 2.7** through two self-powered USB hubs, careful mode (2026-11-18) | done once, worked; flight logs of both steps: 1244 and 2348 requests, no repeated request, no send failure, the FM-1 was back at the same USB path after every restart (update loader of the original firmware, V15, Felucca loader, Skiff). The kernel reported one `device descriptor read/64, error -71` at one re-connection and recovered by itself. The switch went on by itself after the V15 step |
| Earlier switches on the same unit, directly at the Pi (2026-11-05): KARMA 3.0.3 and Melodee 1.6.1 via V15, V16 via V15, V15, JIANT V10.6c | known only from the device profile's history, which the app writes when an installation ends with the expected identity. No flight log, and nobody wrote down how the FM-1 behaved – so these do not count as a test report (in that session the app also split the one FM-1 into two profiles; fixed in 2.6.1) |
| Detecting KARMA 3.0.5 (INFO "FELUCCA KARMA 3.0.5") and Skiff 2.7 (FM-1_727, INFO "FELUCCA v2.7") | seen once each, 2026-11-18 |
| Full backup (read-only): Melodee; **KARMA 3.0.5** (14 objects, 0–9 and 32–35, twice, identical); **Skiff 2.7** (29 objects, 0–9 and 16–34, commands 34–36, twice, identical; on a freshly installed Skiff, so only three objects had content) | Melodee in use; KARMA and Skiff once each, 2026-11-18 |
| MIDI (monitor, keyboard, connections) | basic functions in use |
| Studio (fetch backup, play on screen) | basic functions in use; **fetch from a Skiff 2.7 FM-1 with the Skiff 2.2 twin** once (2026-11-18: opens with the version warning, projects empty on the fresh firmware) |
| USB: the same path on every re-enumeration; the original firmware reports a serial number of the unit's own (two units: two different numbers), the Felucca-family firmwares none | seen on this one Pi (through the hubs and directly) on 2026-11-18. Other computers, hubs and USB controllers: not known |
| A newer FM-1 (logo on the front) **as delivered**, read-only (2026-11-18) | one unit seen: USB 4c4a:c755, product "FM-1", it answers the update handshake as `FM-1_015`. So a factory build that calls itself version 15 runs on a newer unit. That is **not** a test of the public V15 package on such a unit: that package was never written to one |
| **First installation on a newer FM-1** (2026-11-18): that unit, from its factory firmware (identity `FM-1_015`) to **Skiff 2.7**, directly at the Pi, careful mode off, no V15 step | done once, worked; flight log: 2348 requests, no repeated request, no send failure, writing 53 s, `FM-1_727` back after 8.5 s. Saving works on the chip: backup → a change on the unit, SAVE, power off and on → the next backup differs in objects 0, 1 and 6, all with a valid CRC32. **Scope: one unit, one firmware (Skiff 2.7), one computer.** Says nothing about any other firmware or version on this chip, about writing the public V15 package to such a unit, about the recovery in ROM boot mode there, or about m-bootloader. In that session the app afterwards took the unit for the owner's other FM-1 (fixed in 2.6.1: profiles) |
| SLOOP 3 3.4.0 (installed outside the app) and m-bootloader 2.4's MIDI MODE on the earlier unit (2026-11-18), **read only** | seen once: recognition, the bundled editor connected, one SLOOP 3 backup, the installation refused – see “SLOOP 3 and m-bootloader” below. Nothing written |
| FM1 Open V14 (installed outside the app) on the earlier unit (2026-11-19): its sample protocol, **from a script** with the app's own `fm1open.py`, not through the app's pages | run twice: probe, bank read, a new bank written and read back identical; once: a saved `.fm1s` bank restored – see “FM1 Open” below |
| **The bundled tools through the app** (M-Flasher, m-bootloader, SLOOP 3; 2026-11-20 to 2026-11-22) | earlier unit: whole-flash backups and write-backs (also of the whole boot area, byte-identical afterwards), m-bootloader install and removal, SLOOP 3 over MIDI MODE (twice, with the check read), Skiff 2.7 through download mode from SLOOP 3, "Back to …" a backup from before m-bootloader; newer unit: whole-flash backups and an imported M-Flasher dump, nothing written. Details: "M-Flasher through the app" below |
| System check | detects patterns taken from real Pi 5 logs (USB controller crash at the FM-1's audio start, fluidsynth.service occupies the HDMI sound card) |

That is **two** devices of one owner, **three** installations with logs, **one** computer. **Not** run on hardware:
writing back from the Studio, restoring a backup, and on a newer FM-1 anything but that one Skiff installation. (Here "a backup" is one made through the editor protocol; whole-flash write-backs through M-Flasher did run, see the row above, and so did reading a newer unit's flash.) Everything else in this list counts as
untested, even if it runs cleanly in the simulation.

### Per step – what the app shows before the click

Every installation plan and the confirmations of the recovery, the factory voices and "own file" carry one line:
"Tested on a real FM-1 so far: … . This step (…): only in the simulation." It comes from this
table, which exists a second time in the code (`fm1companion/flash/tested.py`); `tests/test_flash_audit.py` fails
when the two differ. Change a row only after a hardware test report, and change both. "yes" means: run **once**, on
one FM-1 at one Raspberry Pi 5, with logs – not "proven". (`new_chip_skiff`: Skiff 2.7 once, on one newer unit,
without a V15 step.)

| Step (`tested.py` key) | Run on a real FM-1 by this app |
|---|---|
| `update_melodee` – an update within Melodee | yes |
| `update_same` – an update within another firmware than Melodee | no |
| `switch` – a switch to another firmware | yes |
| `v15_step` – the intermediate step via the original V15 | yes |
| `chain_continue` – continuing a switch after the V15 step | no |
| `to_stock` – going back to the original firmware | no |
| `v16` – the original firmware V16 | no |
| `own_file` – installing your own .fwsc file | no |
| `resume` – finishing an interrupted installation | no |
| `resources` – rewriting font and factory sounds | no |
| `two_devices` – several FM-1 connected at once | no |
| `usb_hub` – installing through a USB hub (careful mode) | yes |
| `factory_voices` – restoring the factory voices of the original V15 | no |
| `rom_restore` – writing in ROM boot mode (recovery stage 2) | no |
| `new_chip_skiff` – installing Skiff on a newer FM-1 (logo on the front, flash UC25HQ80) | yes |
| `new_chip` – anything else on a newer FM-1 (logo on the front, flash UC25HQ80) | no |

Why three rows stay "no" although something happened: `chain_continue` is the separate *Continue* after an
interruption – in the run of 2026-11-18 the switch went on by itself after the V15 step, *Continue* was not used.
`to_stock` and `v16`: the profile history of 2026-11-05 records a V16 and a V15 installation as finished, but
without a log or a report. `usb_hub`: the run had no dropout, so careful mode's automatic resume never had to act –
that part is still simulation only.

## Not tested on real hardware

### Flashing and rescue (highest risk)

| Function | Status |
|---|---|
| Installing a different firmware (switch Melodee ↔ SLOOP ↔ Skiff …) | one switch on hardware (KARMA 3.0.5 → Skiff 2.7 via V15, see above); every other pair: simulation only |
| V15 intermediate step when switching firmware (always, except updates within the same firmware), *Continue* / *Dismiss* after the V15 step | the V15 step ran once on hardware as part of that switch; *Continue* / *Dismiss*: simulation only. The policy follows what firmware authors ask for (start from V15); that the two-step path itself is safer than a direct switch between two Felucca-family firmwares is **not** shown by any test – the V15 step is a write without start protection, and it does not remove the old firmware's saved data |
| Installing KARMA (built-in, packages pinned from its GitHub Pages site) | simulation only; the pinned checksums were compared with the files in a clone of KARMA's repository (all seven versions match), the download URLs themselves (commit-pinned raw files) are not fetched in CI |
| Cancel during the check of the package (step 1) on a Felucca-family firmware; a lost last answer of step 1 (answered again, or reported as "nothing written") | simulation only, behaviour of the device taken from Melodee's `ota.c`. With the original firmware as the running firmware Cancel is switched off once the update has started – its step 1 is not known |
| The start identity is compared with the plan when writing starts (`expect_identity`) | simulation only |
| Back to the original (V15, V16) | simulation only as a tested step. The device profile's history of 2026-11-05 records a V16 and a V15 installation on the owner's FM-1 as finished – no log, no report |
| Way back from V16 (via V15) | simulation only; whether a real V16 accepts a step back to V15 is unconfirmed (the same history shows V15 installed four minutes after V16, which fits, but nobody recorded what the FM-1 did) |
| Resuming after a power cut / aborted installation, CHECK HEAD detection (FAILED −5) and the way out the app names | simulation only; after a dropout the app says where the FM-1 *probably* is – it does not look again by itself |
| Finishing an interrupted installation (update mode, rescue level 1) | simulation only |
| Rewriting font & factory sounds (Melodee's resource tool) | only against the demo and source code; with 1.6.0 the update loader reports the resources as complete by itself |
| Installing your own `.fwsc` file | simulation only |
| **Telling two FM-1 apart** (2.6.1, after pi finding 35: the earlier unit, restored to Skiff 2.7 with M-Flasher, was connected silently as the newer one at the newer one's USB port) | logic only (unit tests replaying the owner's two profiles; nothing of this ran on hardware). How it works: the *unit ID* – the original firmware's USB serial number, which equals M-Flasher's “unit id” and survives every flash (two units measured, 2026-11-18), and m-bootloader's unit ID – is learned into the profile whenever it is seen (also in the V15 step of a switch, where another unit's ID now stops the switch before the target is written). A profile with a unit ID matches only that ID. A unit without a unit ID (the Felucca family) is compared with every profile; only positive evidence rules one out: another unit ID, a flash chip that was *read* as the other one, or that profile's unit being connected at another port right now. Firmware, identity, USB port and an answer from an earlier plug-in are no evidence. Two or more candidates: the app asks at every plug-in – owners of two FM-1 on Felucca-family firmwares get the question every time. Unanswered: no profile changes, no write, the strictest rule of the candidates. Answered only: every write names the unit and its revision first. ROM boot mode reads only the flash chip, not the unit ID: not used for matching. The app's own installation at a USB port still names the unit at its first re-appearance there (then the write confirmation applies). Byte order of m-bootloader's unit ID against the serial number: both are accepted, not checked |
| Pinning the target device via the USB path after the restart, two FM-1 at the same time | pinning by USB path: held in the one switch on hardware (same path at every restart, one Pi 5, through two hubs). Two FM-1 at the same time: simulation only. Telling two FM-1 apart by the original firmware's serial number: two units showed two different numbers; the matching rules of the app (a profile learns the number, the app asks instead of guessing) are tested as logic only. Whether the update loaders report the unit's own number is not known |
| Downloads: https only, size limit, a download that breaks off | only against fake servers in the tests |
| **Rescue level 2** (ROM boot mode: write back V15, repair settings, full backup) | only with the Unbricker's mock; pkexec, kernel module `sg`, jl-uboot-tool and handing the files over to the user never on a device. The Unbricker itself has been used on real devices by its community, its embedding in the app has not |
| **"Is my FM-1 clean?"** | quick check (command 82) only against the demo and the Melodee source code; dump check only with model dumps built from real packages, never with a real 1 MiB dump; reading in ROM boot mode only with the mock |
| **Clean up leftovers** (erase V16 leftovers in 0x93000–0xA8FFF sector by sector, expert mode, `flash/restzone.py`) | only with the Unbricker's mock. That the WL82 loader really limits "erase sector" to 4 KiB is an assumption – otherwise the block check after each sector stops |
| **The newer FM-1** (logo on the front, flash UC25HQ80 0xB36014): the table of minimum versions (`data/hardware.json`), the question about the unit, the blocker / confirmation in the plan, the flash ID read in ROM boot mode or from a firmware's identity answer | **one installation ran on one newer unit** (Skiff 2.7, 2026-11-18, see "Used on real hardware") – the only measured row of the table; the unit as delivered identifies as `FM-1_015`, which says nothing about the public V15 package on such a unit. The minimum versions are read from the firmwares' sources and release notes (commits named in the table), not measured; the plan's rule is tested as pure logic and in the UI test; that the original V15 works on these units is what other projects write (Felucca, ChoralRoot, TransitFM1, the Unbricker), not something this app has seen; about V16 on these units nothing is known. Whether a logo on the front always means the newer chip is the community's rule of thumb, not a fact from M-VAVE |
| Rescue level 2 on the newer chip: the bundled Unbricker 1.2.1 (upstream a1eaf4d) accepts 0xB36014 | upstream's own tests with its mock only (they run in this suite); the app never wrote in ROM boot mode on either chip |
| An identity answer that carries the flash ID (fm1-base builds of 2026-11-05/06: AMB-1 1.3.1, LOOM-8 0.13 …) is recognised as an FM-1 again and the ID is kept | only with answers built in the tests after felucca-bsp's `ota.c` |
| Rescue level 3 (Transporter with XIAO RP2040) | instructions only; the Pico-instead-of-XIAO variant is unverified |
| V16 specifics (first-start formatting, boot head with the original loader) | only in the emulator or open; test plan: help page "V16 – note" and docs/flash-protocol.md §17 |

### FM1 Open

**On a real FM-1, from a script (2026-11-19):** the owner's earlier unit with M-VAVE's FM1 Open V14 (installed
outside the app: original V15 first, then M-VAVE's Workbench with “Force flash”), at one Raspberry Pi 5. **Not through
the app's pages:** a script used the app's own module `fm1companion/fm1open.py`, with the app closed. This table exists
a second time in the code (`FM1OPEN_HARDWARE` in `fm1companion/flash/tested.py`); `tests/test_fm1open_quick.py` fails
when the two differ.

| What (`tested.py` key) | On a real FM-1 |
|---|---|
| `fm1open_probe` – FM1 Open's sample protocol: the probe | run twice: answered with version 4 and a capacity of 446464 bytes |
| `fm1open_bank_read` – reading the sample bank | run twice: the factory bank, then the bank written before, read and saved as `.fm1s` |
| `fm1open_bank_write` – writing a new sample bank and reading it back | run twice: a new bank of 7 samples, then one of 8, written and read back identical; the bank's status was “ready” afterwards |
| `fm1open_bank_restore` – restoring a saved .fm1s sample bank and reading it back | run once: the factory bank saved before as `.fm1s` written back, read back identical, status “ready” afterwards |
| `fm1open_samples_page` – the FM1 Open box on the page “Samples & Kits” | not run (the same module, but the page itself was not clicked through on the device) |
| `fm1open_backup` – an FM1 Open backup (projects, DX7 library banks, sample bank) | not run (only with the twin) |
| `fm1open_restore` – restoring an FM1 Open backup / writing back from the Studio | not run (only with the twin) |

Seen with the app on the same unit, read only: FM1 Open V14 is USB `3654:7756`, product "FM1 Community", manufacturer
"Jieli Technology", bcdDevice 0.01, with a serial number of the unit's own – the very number the unit reported under
the original firmware – and it answers the update handshake as `FM-1_8000014`. From the M-VAVE Workbench's force flash
under a running Skiff 2.7: refused at once, nothing written (the Felucca-family firmware drops the package).

### SLOOP 3 and m-bootloader

**With the app on a real FM-1, once (2026-11-18):** the owner's earlier unit (flash 0x856014), SLOOP 3 3.4.0-beta and
m-bootloader 2.4 installed on it outside the app, at one Raspberry Pi 5 (Raspberry Pi OS Bookworm, Qt 6.4.2), **read
only**. This table exists a second time in the code (`SLOOP3_HARDWARE` in `fm1companion/flash/tested.py`);
`tests/test_flash_audit.py` fails when the two differ.

| What (`tested.py` key) | On a real FM-1 with this app |
|---|---|
| `sloop3_connect` – recognising SLOOP 3 3.4.0 and connecting its bundled editor (3.4.0) | seen once: recognised by its own INFO (USB `1209:0001` "FM-1 SLOOP 3"); the bundled 3.4.0 editor showed "Connected: SLOOP 3.4.0, protocol 2" with live values, on Qt 6.4.2 (Chromium 102). Its tabs and editing were not gone through |
| `sloop3_backup` – a SLOOP 3 backup (read only) | seen once: `sloop3-backup` with 6 parts (objects 0–5), every CRC-32 valid, the empty sample slots listed as not included; nothing on the FM-1 changed |
| `mboot_recognise` – recognising m-bootloader 2.4's MIDI MODE (not as a Felucca update loader) | seen once: USB `1209:0002` "FM-1 Update" (bcdDevice 2.00) – the same USB ID as a Felucca update loader – taken as MIDI MODE by its answer to 0x12, which also gave the flash ID 0x856014 (stored with the device) |
| `sloop3_refusal` – refusing an installation under a running SLOOP 3 | seen once: "Install on active FM-1" (Skiff 2.7 chosen) refused at once, nothing was sent. (The button is now off in that state, the refusal stays as a second check) |
| `sloop3_restore` – restoring a SLOOP 3 backup | not run (writes) – stand-in only, see below |
| `mboot_flash_copy` – the flash backup in MIDI MODE | not run – stand-in only, see below |
| `sloop3_writing` – anything else that writes to a SLOOP 3 or m-bootloader unit (the M-Flasher and MIDI MODE flows: see “M-Flasher through the app”) | not run (those flows: some ran on 2026-11-21, see that table) |
| `sloop3_new_chip` – SLOOP 3 or m-bootloader on a newer FM-1 (logo on the front) | not run by this app (outside it: one owner report, below) |

**Owner report, outside this app (2026-11-19, `OWNER_REPORTS` in `fm1companion/flash/tested.py`):** on one newer
FM-1 (flash 0xB36014) m-bootloader 2.4-395e6cc was installed with M-Flasher and boots (its menu shows FLASH B36014),
SLOOP 3 v3.4.0 was installed with the author's installer page, and a change saved in SLOOP 3 survived a power cycle.
On that report `data/hardware.json` now counts m-bootloader from 2.4 and SLOOP 3 from 3.4.0 as knowing the newer chip
(older versions stay risky). So on a known newer unit the app offers the installer page in MIDI MODE only when m-bootloader
answers 2.4 (or later); its read-only flash copy is offered in MIDI MODE whatever the revision or version.
None of this was run by the app on that unit.

The run also showed a profile mix-up: after the owner answered "Which FM-1 is this?" for the SLOOP 3 unit, the profile
of the other FM-1 (not plugged in) had lost its firmware. Fixed afterwards (2.6.1: a unit that answers nothing changes
no profile's firmware, and the USB name "FM-1 SLOOP 3" counts as SLOOP 3); the fix itself was not run on hardware.

Everything else below ran **only against stand-ins**: **the PC twin** = SLOOP 3's own `host/twin.c`
("serve": `fw/main.c` 3.3.7 on a simulated FM-1 with the published application area, built from the tag) and
**m-bootloader's code** = its `src/midi_update.c` and `src/core.c` of 2.4, compiled for the PC with a flash file behind
it. Neither is in the repository; the tests in the repository use `tests/fake_sloop3.py` (which replays the twin's
recorded answers) and `tests/fake_mboot.py` (written from m-bootloader's specification).

**Seen on the same FM-1, outside the app (2026-11-18):** m-bootloader 2.4 installed with M-Flasher 0.12.1, SLOOP 3
3.4.0-beta with the author's installer page in Chromium. MIDI MODE is USB `1209:0002`, product "FM-1 Update",
bcdDevice 2.00 – the same USB ID as the Felucca family's update loaders, only name and device version differ. SLOOP 3
is `1209:0001`, "FM-1 SLOOP 3", bcdDevice 3.10, MIDI port "FM-1 SLOOP 3 MIDI 1". So the names the app relies on are
confirmed.

| Function | Status |
|---|---|
| Telling MIDI MODE from a Felucca update loader (same USB ID): product name exactly "FM-1 Update", bcdDevice 2.00 where the system tells it, the handshake answer, and the answer to 0x12; a port that looks like MIDI MODE and does not answer 0x12 gets nothing sent either | the real unit in MIDI MODE was told apart once (`mboot_recognise` above); a port that does not answer 0x12, and other loaders: unit tests only |
| A SLOOP 3 unit beside another FM-1 (no USB serial number, no identity): the owner is asked which unit it is when the profile at that USB port last ran another firmware | the question came once on the real unit (2026-11-18) and named the right profile; the other profile lost its firmware then (see above, fixed afterwards: unit test and replay with the real device layer only) |
| SLOOP 3 3.4.0: its own editor (bundled beside the one of 3.3.x), backup round trip | PC twin of 3.4.0, in the app's window on Qt 6.11 |
| Recognising SLOOP 3 (its INFO; the Felucca probes stay unanswered and change nothing) | seen once on the real unit (`sloop3_connect` above); that the probes change nothing: PC twin only (all five probes unanswered, INFO before and after the same) |
| SLOOP 3's bundled web editor on the Editor page (connect, lists, LIVE state, all 13 tabs, no JavaScript error, only its own protocol goes out) | PC twin, in the app's window on Qt 6.11 (`tests/ui_sloop3_test.py` with `SLOOP3_DEVICE_CMD`); in the repository with the fake. On the real unit with Qt 6.4.2 / Chromium 102 once: connected, live values (`sloop3_connect` above) – the tabs one by one, and the CSS fallback, were not checked there |
| Editing in the editor beyond opening the tabs (drawing notes, writing samples, kits, the FM6 bank, projects) | not driven by the app's tests; the author's own `tests/editor_e2e.js` does that in Chromium against the same twin |
| Recording a sample with the microphone in the bundled editor | not available (the web view grants no microphone); a file can be dropped |
| `sloop3-backup`: read, restore of sounds, FM6 bank, SYN kits and project, read back and compared | reading: once on the real unit (`sloop3_backup` above). The restore: PC twin only (`tests/test_sloop3.py` with `SLOOP3_TWIN_CMD`: back up, change, restore, back up again); in the repository with the fake. Reading while SLOOP 3 plays on a real FM-1: unknown – stop playback |
| Samples of SLOOP 3 in a backup | not possible over its protocol (no read command); only in a flash backup |
| Samples out of a flash copy (Backups › Flash backups › “Samples to the library”, or a file M-Flasher saved): USR1–USR4 at 0xA0000 / 0xB4000 / 0xC8000 / 0xE7000 (SLOOP 3 3.4.0 `fw/main.c` and SLOOP 2.8 `eng_sample.c`: the same places and format) to WAV | synthetic 1 MiB images built with the app's own slot writer (`tests/test_sloop_wave_b.py`, UI test); **no real flash copy and no real M-Flasher file was tried**. That this region of a raw chip copy is not enciphered is read from SLOOP 3's source (`flash_plain_from(0x93000)`), not seen |
| Flash backups listed on the Backups page (date, size, chip, file against its description) | the app's own files from `mboot.save_backup` and from the M-Flasher backup (same description, format 2); a `.bin` without a description is listed as “not checked”. Writing one back: see “M-Flasher through the app” below |
| FM-1 status for SLOOP 3 (LIVE op 0, read only, every 2 s while the page is open) | the request is the one the bundled editor polls; that editor showed live values on the real unit once (`sloop3_connect`). The app's own polling: the fake (3.4.0 layout) and the twin's recorded 3.3.7 answer only – **not on a real FM-1** |
| FM-1 status for SLOOP 2.7+ (LIVE 77 op 0) | the SLOOP 2.8.4 / 2.8.5 Studio twins' own answer (`tests/test_studio.py`) and the demo device; not on a real FM-1. Not sent to other firmwares (77 means something else there) or to SLOOP forks |
| `.s3b` (the SLOOP 3 editor's backup file) in and out on the Backups page | written and read as `web/src/files.js` of 3.4.0 does (round trip, a pre-3.3.5 file with several projects); no `.s3b` saved by the real editor was tried, and the editor's “Restore” of an app-written `.s3b` was not tried |
| Automatic backup for SLOOP 3 | **off by default** (owner decision pending: reading while SLOOP 3 plays is untested on hardware); switched on: unit test with the fake only |
| Browse & Compare for SLOOP 3 backups (project header, your 32 sounds, FM6 voices, SYN kits, settings; compared part by part and sound by sound) | offline, from the layouts in SLOOP 3's source (`app/usersnd.h`, `app/xbank.h`, `fw/main.c` ED_HOME) and the twin's recorded files |
| Recognising m-bootloader's MIDI MODE (0x12) and the flash chip (JEDEC ID → hardware revision) | the earlier chip (0x856014) once on the real unit (`mboot_recognise` above); the newer chip's ID: m-bootloader's code on the PC only |
| Flash backup in MIDI MODE (0x23 reads, compared with the chip's CRC-32 from 0x24) | not run on the real unit (`mboot_flash_copy`); m-bootloader's code on the PC: 1 MiB read, identical to the flash file. Speed and reliability over real USB: unknown. m-bootloader versions before the read commands (the installer page mentions some that do not answer reads): the app then reports “does not answer” and saves nothing |
| 0x12 sent to an update loader that is not m-bootloader | not sent by design: only a port named exactly "FM-1 Update" is asked (Felucca-family loaders are "<Name> Update"). What M-VAVE's or a Felucca loader would do with 0x12 was not tried |
| Installing SLOOP 3 | **not done by the app** (the author's installer page). The app bundles the SLOOP 3 3.4.0 area (checksum checked) for a later version, but does not write it yet. m-bootloader: see “M-Flasher through the app” below (Recovery › Tools, step 3) |
| Bundled M-Flasher 0.12.1 (Recovery › Tools: checksum, version in use, “Which FM-1 does M-Flasher see?” = `m-flasher find`; the parser of `info`, `backup`, the restore plan and its question) | runner, parser, time limits, lock and checksum refusal: against a fake M-Flasher only (`tests/fake_mflasher.py`, synthetic values). The real binary was **not** run by the app or by its tests, on no computer. M-Flasher itself ran on the owner's Pi by hand (2026-11-18/19). The udev rule and `sg` autoload: package contents and installer logic tested, not on a Pi |
| Update check and “Update” for M-Flasher, m-bootloader, SLOOP 3 | logic only (unit tests with made-up release lists and downloads; GitHub's API was not reachable from the development machine). The automatic check's schedule (daily / weekly / at start / off) and its switches: unit and UI tests |
| The blocker for the newer hardware revision (no installer page offered; explicit confirmation when unknown) | page logic only (`tests/ui_sloop3_test.py`) |
| Installing another firmware from m-bootloader's MIDI MODE with the app's installer | **refused by the app** (it tells MIDI MODE from an update loader by 0x12; “Install on active FM-1” is off there, and the installer and Recovery › “Finish installation” refuse it again); page logic, UI test and unit test only – not pressed on the real unit. m-bootloader's README lists the browser installers it was tested with |

### Studio

| Function | Status |
|---|---|
| **Writing back to the FM-1** (Studio › Write back to the FM-1) | simulation only (safety backup first, version check) |
| Sound fidelity of the twin compared with the device | firmware code identical, timing and overload behaviour not |
| **Skiff twin** (2.2, 2.1.1: fetch from a Skiff FM-1, open a Skiff backup, write back) | only against the twin itself and the suite's own code (simulation); never a write-back to a real Skiff FM-1. *Fetch* ran once against a real Skiff 2.7 FM-1 with the 2.2 twin (freshly installed firmware, empty projects) |
| Skiff 2.x backups in the backup layer (29 objects with the pattern bank) | backups of the Skiff twin, and two backups of a real Skiff 2.7 FM-1 (2026-11-18, nearly empty: fresh firmware). Restoring one to a device: never |
| **JIANT FM twin** (V10.6z2, V10.60, V10.61: fetch from a JIANT FM-1, open a JIANT backup, write back) | only against the twin itself and the suite's own code (simulation); never against a real JIANT FM-1 or a backup made by a real device or JIANT's web editor |
| JIANT backups in the backup layer (43 objects: 0–10, the songs' sections 40–71; 35 objects from V10.6p) | only with backups of the JIANT twin; the device detection by INFO "JIANT …" and identity FM-1_909 only in tests |
| **SLOOP twin** (2.8.5, 2.8.4: fetch from a SLOOP FM-1, open a SLOOP backup, write back) | only against the twin itself, the demo device and the suite's own code (simulation); never against a real SLOOP FM-1 or a backup made by SLOOP's web editor on a real device |
| **CoralFlower twin** (0.7.1, 0.7: fetch from a CoralFlower FM-1, open a CoralFlower backup, write back with RESTART) | only against the twin itself and the suite's own code (simulation); never against a real CoralFlower FM-1 or a backup made by a real device or CoralFlower's web installer |
| CoralFlower backups in the backup layer (26 objects: 6–11, 30, 31, 50–67; 8, 14, 17 in 0.1–0.4.2) | only with backups of the CoralFlower twin; the restart after a restore (RESTART 72) and the device detection by INFO "CoralFlower …" and identity FM-1_930 only in tests |
| **KARMA twin** (3.1, 3.0.5: fetch from a KARMA FM-1, open a KARMA backup, write back) | only against the twin itself and the suite's own code (simulation); never against a real KARMA FM-1 (the backup of a real KARMA 3.0.5 was made, not opened in the twin as a test) |
| KARMA backups in the backup layer (SLOOP's protocol and format, 14 objects; FUN7 projects; SLOOP backups onto KARMA) | backups of the KARMA twin, and two backups of a real KARMA 3.0.5 FM-1 (2026-11-18, 14 objects each, identical); the detection by INFO "FELUCCA KARMA 3.0.5" was seen on that device. Restoring, FUN7 projects, SLOOP backups onto KARMA: only in tests |
| **Felucca twin** (1.8.1, 1.8.0: fetch from a Felucca FM-1, open a Felucca backup, write back) | only against the twin itself and the suite's own code (simulation); never against a real Felucca FM-1 or a backup made by Felucca's own web editor on a device |
| Felucca recognition next to SLOOP (INFO "FELUCCA v…" vs "FELUCCA SLOOP …", FM-1_900 / FM-1_9XY) and the Felucca twin for Felucca forks (with a warning) | only in tests (fake INFO links, remembered identities); no fork device tried |
| **ChoralRoot FM-1 twin** (0.39, 0.38: fetch from a ChoralRoot FM-1, open a ChoralRoot backup, write back with RESTART) | only against the twin itself and the suite's own code (simulation); never against a real ChoralRoot FM-1 or a backup made by ChoralRoot's installer on a device |
| ChoralRoot backups in the backup layer (34 objects; 28 / 27 / 17 of 0.14–0.21: loop slots 40–49, no projects, no samples) and the detection by INFO "ChoralRoot …" / identity FM-1_920 | only with backups of the ChoralRoot twin and in tests |
| ORBIT backups (SLOOP's protocol and format, refused on SLOOP / KARMA and the other way round), Hortator's own INFO, GR!MM's identity FM-1_966 | only in tests (fake links and files); no ORBIT, Hortator or GR!MM device tried |
| **X0X twin** (1.2.1, 1.2.0: fetch from an X0X FM-1, open an X0X backup or `.x0b` file, write back whole with SEL on the device) | only against the twin itself and the suite's own code (simulation); never against a real X0X FM-1 |
| **LOOM-8 twin** (0.14, 0.13.1: fm1-base's image `.loom8`, write back whole with SEL) | only against the twin itself; never against a real LOOM-8 FM-1 (no INFO: the device is known by the profile's firmware only) |
| **FoMni and AMB-1 twins** (no backup over USB: play, export, studio states) | only the twins themselves; never compared with a real device |
| **FM1 Open twin** (V14, M-VAVE's simulator code: fetch from an FM1 Open FM-1, open an FM1 Open backup, write back) | only against the twin itself and the suite's own code (simulation); never against a real FM-1 with FM1 Open. Its open engine stands in for the device's binary engine (M-VAVE's simulator does the same): sound may differ from the device |
| FM1 Open backups (`fm1openbk.py`: its file protocol, the working project, 16 slots read by loading them, 4 DX7 library banks, the sample bank; *Back up now* on the Overview and the Backups page) | only with the twin; on a real FM1 Open only its sample-bank transfer ran (see “FM1 Open” above). That a real FM1 Open answers the identity FM-1_8000014 to the update handshake in normal operation was seen once (2026-11-19) |
| **The FM1 Open twin as the stand-in for the original V15/V16** (note in the Studio, no fetch / write back) | only the page logic, with a simulated device |
| **Original V15: restore factory voices** (FM Voices › Original V15: restore factory voices …: all 128 voices in A–D overwritten, commands 33/34 on object 5 as M-VAVE's `sdk/WebUpdate.js` restoreFactory; the current voices cannot be saved first) | only against a simulated V15 built from that code; never on a real FM-1 |

### M-Flasher through the app (whole-flash backup and write-back)

`fm1companion/tools/flashjob.py`, buttons on Recovery › Tools and Backups › Flash backups. **Run on real hardware
through the app on 2026-11-20** (the owner, PR #27, ONE Raspberry Pi 5, TWO units one after the other at the same USB
port; `OWNER_REPORTS["app_flows_pi"]`), and step 3 on **2026-11-21** (PR #28, the same Pi 5 and units:
download mode, restart, m-bootloader install and removal on the earlier unit, the plan block, the newer-unit
refusal; `OWNER_REPORTS["app_step3_pi"]`; nothing writing on the newer unit), and step 4 on **2026-11-21** (PR #29,
the earlier unit only: SLOOP 3 over MIDI MODE, Skiff through download mode, a write-back with the boot area;
`OWNER_REPORTS["app_step4_pi"]`; nothing written on the newer unit). Everything else only against `tests/fake_mflasher.py` (M-Flasher 0.12.1's line
formats, synthetic unit ids, a pseudo-random 1 MiB "flash"). `TOOLS_HARDWARE` in `fm1companion/flash/tested.py`
repeats this table; `tests/test_tools_flash.py` keeps the two in sync.

| Kind | Status |
|---|---|
| `mf_download_mode` – sending the FM-1 into download mode through M-Flasher | run on hardware (2026-11-20): the app's soft key from Melodee 1.6.1 (earlier unit) and from SLOOP 3 3.4.0 (newer unit, m-bootloader) |
| `mf_backup` – the whole-flash backup through M-Flasher (read twice) | run on hardware (2026-11-20): both units – soft key, REC at power-on, m-bootloader's menu – each byte-identical with a backup M-Flasher made by hand |
| `mf_restore` – writing a whole-flash backup back through M-Flasher – so far on an earlier unit only: small changes, and twice the boot area with a large difference (149 and 146 sectors), byte-identical afterwards | run on hardware (2026-11-20), narrow: earlier unit (0x856014, original boot area, Melodee 1.6.1), an image made by the app, three runs of 1 sector (once "nothing to write"), verified; the foreign-unit refusal seen; SIGTERM and closing the window blocked while writing. On 2026-11-21 (step 4) once with the boot area and a large difference: the app's backup from before m-bootloader (Melodee 1.6.1, original boot area) written back over Skiff 2.7 with m-bootloader, 149 sectors, unit put into download mode by hand (REC); verified, and an M-Flasher backup by hand afterwards was byte-identical with the image. On 2026-11-22 (retest) once more through “Back to …”: 146 sectors with the boot area, byte-identical afterwards. Not run: a real logout, an image with M-Flasher's own .json |
| `mf_new_chip_backup` – the whole-flash backup on a newer FM-1 (logo on the front, flash UC25HQ80) | run on hardware (2026-11-20): one newer unit, three ways (soft key, REC, menu) |
| `mf_new_chip_restore` – writing a whole-flash backup back on a newer FM-1 (logo on the front, flash UC25HQ80) | not run |
| `mf_download_button` – the button “Into download mode” and “Restart the FM-1” on their own (both units) | run on hardware (2026-11-21, one Pi 5): “Into download mode” from Melodee 1.6.1 (earlier unit) and from SLOOP 3 3.4.0 (newer unit, m-bootloader), “Restart the FM-1” on both; no “Which FM-1 is this?” afterwards |
| `mf_bootloader_install` – installing m-bootloader through M-Flasher (bootloader --file) – so far twice, on an earlier unit with the original boot area | run on hardware (2026-11-21), narrow: earlier unit 0x856014, original boot area, Melodee 1.6.1, m-bootloader 2.4-395e6cc, twice (step 3, and as step 1 of the SLOOP 3 chain in step 4); 4 sectors, gate answered, fresh read as expected; in step 4 the PLAY menu came up afterwards (MIDI MODE chosen) |
| `mf_bootloader_remove` – putting back the original boot area through M-Flasher (bootloader --stock with M-VAVE's V15 package) – so far once, on an earlier unit; the whole flash was byte-identical with the state before the install afterwards | run on hardware (2026-11-21), narrow: the same earlier unit, once; afterwards an M-Flasher backup by hand was byte-identical with the state before the install (so its original boot area is V15's) |
| `mf_newer_removal_refused` – refusing the removal on a newer FM-1 (no M-Flasher call) | run on hardware (2026-11-21): seen on the newer unit, no M-Flasher call; offering a backup was not seen (none was in the app then) |
| `plan_boot_block` – the installation plan blocked by the boot-area rule (m-bootloader, CHECK HEAD) | run on hardware (2026-11-21): Skiff on the earlier unit with m-bootloader – blocked with the way out, nothing written |
| `mf_new_chip_bootloader` – installing or removing m-bootloader on a newer FM-1 (logo on the front, flash UC25HQ80) through this app | not run (the removal is refused there by design; the install through the app was not tried) |
| `mf_firmware` – installing a firmware through download mode (M-Flasher firmware, the boot area kept) on an FM-1 with m-bootloader – so far once, on an earlier unit (SLOOP 3 to Skiff 2.7); M-Flasher's warning that the installed firmware keeps its data in other places, and the app's second question about it, have not appeared on a real FM-1 yet | run on hardware (2026-11-21), narrow: earlier unit 0x856014 with m-bootloader 2.4, SLOOP 3 3.4.0 to Skiff 2.7, once; 143 sectors 0x04000–0x92FFF, gate answered, fresh read as expected, m-bootloader still there. M-Flasher's data-places warning did not come (SLOOP 3 to Skiff), so that path and its second question were not seen on hardware |
| `mf_new_chip_firmware` – installing a firmware through download mode on a newer FM-1 (logo on the front, flash UC25HQ80) | not run |
| `mboot_sloop3_install` – installing SLOOP 3 over m-bootloader's MIDI MODE through this app (the whole flash read twice in MIDI MODE first) – so far twice, on an earlier unit, from Melodee 1.6.1, with the app's own check afterwards (“Check SLOOP 3 in the flash”) | run on hardware (2026-11-21), narrow: earlier unit 0x856014, from Melodee 1.6.1 as a chain (m-bootloader by the app first, then MIDI MODE by hand), two MIDI MODE reads each confirmed by the chip's CRC-32 (about 38 s), 116 sectors written and read back by m-bootloader in 24.8 s, SLOOP 3 3.4.0 started. SLOOP 3's first start then set up its storage in the data area (0x7A000–0x95FFF changed – the old firmware's presets were gone; the app now says so). The app's own check read afterwards failed because it was offered before the app had recognised SLOOP 3 (fixed: it waits now, and can be started later). Retest 2026-11-22: installed once more the same way; the check read waited for SLOOP 3 and passed, and passed again when started later from Recovery › Tools (10 s each) |
| `way_back` – the “Back to …” choice (it only starts the actions above, one after the other) – so far once, on an earlier unit: back to its whole-flash backup from before m-bootloader | run on hardware (2026-11-22, retest), narrow: earlier unit, from SLOOP 3 back to the app's backup from before m-bootloader (Melodee 1.6.1, original boot area; pre-selected and marked “recommended”), 146 sectors with the boot area, verified, and an M-Flasher backup by hand afterwards byte-identical. The other targets only looked at; on the newer unit the honest “no backup from before m-bootloader” note, then an imported M-Flasher dump offered as such – nothing written there |

**Owner, outside the app (2026-11-18/19, `OWNER_REPORTS["mflasher_by_hand"]`):** M-Flasher 0.12.1 by hand in a
terminal on a Raspberry Pi 5 – `download-mode`, `info`, `backup` twice with the same SHA-256, and `restore` of a whole
flash backup onto the same unit (147 and 174 sectors, "Done: everything written is verified (the chip's CRC32
matches)", then `--restart`) on the earlier unit; on the newer unit two backups and the m-bootloader install. That is
evidence for the tool and for the line formats the app parses – not for the app's flows: the owner passed `--yes`,
the app never does (it answers M-Flasher's question itself, after its own checks), and the prompt and the "Nothing
written." path were not seen on hardware.

**Owner, outside the app (2026-11-18/19, `OWNER_REPORTS["mboot_by_hand"]`):** `m-flasher bootloader --file
fm1-uboot.boot` (m-bootloader 2.4-395e6cc, 4 sectors 0x00000–0x03FFF, verified) on both units, and the way back to the
original boot area by hand (`bootloader --stock` with the V15 package, and whole-flash restores). Evidence for the
tool and its line formats – not for the app's install/removal flows (step 3), which never ran on a real FM-1.

Step 3 against the stand-in only (`tests/test_tools_boot.py`): the install and the removal write only the boot area
(any announced range outside 0x00000–0x03FFF, another note, a WARNING, a second plan line, another unit or chip →
stdin closed, nothing written); a newer unit gets only an m-bootloader build marked "yes" in `data/hardware.json`
(2.4-395e6cc); no whole-flash backup, two units or a declined dialog → nothing written; the app killed after "yes"
→ M-Flasher writes the boot area to its end, the record says so; the planner refuses Felucca-family targets on a
changed boot area (CHECK HEAD) and asks for the original boot area after FM1 Open. Not tried: any of it on a real
FM-1, the V15 boot area on a unit sold with V16, SLOOP 3 starting from the original bootloader. After the review (2026-11-20, stand-in only): the removal is refused on a newer unit and names (and offers) a
pre-m-bootloader backup; Restart is refused while a write record is open and checks the unit id; the install's boot
area is composed as M-Flasher does (gate: exactly the differing sectors; verify: the whole 0x00000–0x03FFF – a stale
sector fails); m-bootloader on a newer unit only as the listed build 2.4-395e6cc. The composed boot area on V15's
equals the owner's measured change (15 096 bytes, 0x00020–0x03FFF) – a calculation, not a run.

Step 4 against stand-ins only (`tests/test_tools_firmware.py`, `tests/test_sloop3_install.py`; `mf_firmware`,
`mf_new_chip_firmware`, `mboot_sloop3_install`, `way_back` above): **firmware through download mode** – M-Flasher's
`firmware` writes only from 0x04000 to the package's end (the fake does what ops.rs `plan_firmware` does); any range
below 0x04000 or not the app's own diff, another note or title, a second plan line, a WARNING other than the
data-places one, another unit or chip → stdin closed, nothing written; the data-places warning written only after
its own second confirmation and in a second session showing that very text; no m-bootloader in M-Flasher's reading
or in the backup → refused; a newer unit only with the hardware rule; the app killed after "yes" → M-Flasher writes
to its end, the record says so; the planner offers the route instead of the CHECK HEAD block (m-bootloader + a
Felucca-family switch, or a running SLOOP 3) and keeps blocking elsewhere. **SLOOP 3 over MIDI MODE** – the package
byte for byte the one the installer page's own fwpkg.js builds (node), installed through m-bootloader's own
`midi_update.c` compiled for a PC and through `tests/fake_mboot.py` with its failure modes (CRC mismatch, wrong key,
silence, refusal before and while writing; wrong chip, RAM stage, unknown unit refused before anything is read);
the whole flash read twice in MIDI MODE before. **"Back to …"** – the targets and routes per unit. On a real FM-1
since (2026-11-21/22, earlier unit, rows above): the SLOOP 3 install twice, the firmware route once. Not tried yet:
M-Flasher's data-places warning, anything of step 4 on the newer unit, and "Back to …" targets other than a
whole-flash backup. (The retest of 2026-11-22 ran the verify read after the SLOOP 3 install and a "Back to …"
write-back – rows above.) Seen on hardware: SLOOP 3's first start writes its own data beyond the
package (the verify read compares only up to the package's end).

Added after the review (2026-11-19), against the stand-in only: the app is killed (SIGKILL) right after "yes" and the fake still writes to its end; the write record is on disk before "yes" and the next start asks; the foreign factory sector is refused; an image swapped during the dialog is not what is written; no soft key to an SMK-37, an update loader or a unit the app did not recognise. Not tried: logout, `systemd-inhibit` and SIGTERM during a real write.

What the tests prove against the stand-in: the double read (one image kept, the description's keys, staging removed,
restart only when the app sent the unit into download mode); every refusal writes nothing – reads that differ, a read
M-Flasher did not confirm against the chip's CRC-32, several units, a unit beside another one, no unit (guide), `sg`
missing, another profile's unit, an image of another unit or another chip, a damaged or anonymous image, a unit the
app does not know, no write-verified binary, no automatic backup, the danger dialog declined, cancel and time-out
before M-Flasher's question; M-Flasher's question answered "yes" only when unit id, flash ID, chip key and the
planned sectors equal the app's plan (stdin closed on another unit or chip in that session, an extra range, a
warning, a plan for another unit's backup); a write that is killed, does not read back or ends without M-Flasher's
"Done" line is reported with the backup made before, and the unit is left in download mode. Not known: the timing on
real USB (the fake answers at once), and how M-Flasher behaves when stdin is closed exactly while it prints.

### Backups, presets, projects, samples
- Restoring a backup to the device (full and partial).
- Real SLOOP: backup (commands 34–36). Real SLOOP and Skiff: sample upload, "stop song" behaviour. (The backup of a
  real Skiff 2.7 ran once, see above.)
- Writing, renaming, deleting a preset and loading it onto a track on real Melodee; FM6_PUT and DX7 SysEx to the
  original firmware.
- Writing a pattern/song (Compose, From MIDI File) on a real device. After 2.6.2 the app sends Compose's 12-byte step
  (TRACK_STEP 30) only to Melodee and to Felucca, Skiff and JIANT when their INFO carries Felucca's "motion + chance"
  tag (a plain "FELUCCA v…" may be a SLOOP fork built with --release), and PATTERN 73 / BANK_SONG 74 only to Melodee:
  on SLOOP 2 / KARMA those are DSYN_GET / DSYN_PUT, on Felucca and JIANT 73 is MENU_SET (before, Compose's pattern
  choice changed Felucca's display settings), on Felucca 74 FM6B_BEGIN, on Skiff 74 KIT_GET. Checked in the sources
  and against the SLOOP 2.8.5 twin, not on real devices.
- FM1 Open sample protocol: reconstructed from the source code; on a real FM-1 only from a script with the app's own
  code (see “FM1 Open” above), not yet through the page “Samples & Kits”.

### Melodee 2 beta, SHRUB, h1 (added 2026-11-29)

Nothing in this section has run on a real FM-1 through the app. Written from Melodee 2.0.0-beta.1's source (tag commit
089fa15), h1 v0.4.0's source (commit d239dbf, fm1-base 548a2b0) and, for SHRUB (closed source), only from third-party
notes. The tests use synthetic devices and files.

| Function | Status |
|---|---|
| Recognising Melodee 2 by its INFO ("MELODEE v2…"), the label "Melodee 2 beta, read only" | not run on hardware |
| Read-only backup of Melodee 2 (65 objects, kits 92–99 up to 438 KB each) | not run on hardware |
| Refusing every restore onto Melodee 2 and of a Melodee 2 backup; the transport's read-only gate (`melodee2.read_only`) | checked against a fake device only |
| Studio: no fetch from, no opening of, no write-back to Melodee 2 | checked in tests only |
| Editor page: Melodee 2's own editor from the repository at the device's tag | not run (that editor is not on Melodee's site yet) |
| Recognising h1 by its update ID `FM-1_481XXYYZZ` and its USB name "h1 FM-1" | not run on hardware |
| Recognising SHRUB | not possible yet: its USB name is not documented (`devices.USB_PRODUCT_NAMES` has an empty row for it) |
| MIDI › Connections › “Melodee plays the other FM-1s” (Melodee's MIDI out to the other FM-1s) | checked against parsed `aconnect` output only |

### Audio, desktop, installation
- Recording via PipeWire/ALSA from the FM-1, clock-accurate recording with a real MIDI clock.
- FluidSynth sound module: command line and router rules only tested against a dummy.
- Plasma 5/6, Wayland, Breeze: mostly offscreen rendering.
- Graphical installer (.run) only in unattended mode; pkexec/kdialog/zenity paths not.
- `.deb`: built and installed with `dpkg --root` into a test directory.

### Network
- Catalog enrichment via the GitHub REST API and release lists run in the tests against recorded
  responses; online emulators and editors only against a local test page.

## Recommended order for a first test of your own

1. Plug in the FM-1 → is the firmware detected correctly?
2. **Back up now** (read-only) → open it in the backup browser: do presets and projects look plausible?
3. Open the editor, read presets (read-only).
4. Only then writing actions, start small: one preset into an empty slot (check undo).
5. Firmware: first an update **within the same** firmware family (e.g. a newer Melodee version).
6. Firmware switch, back to the original and anything in ROM boot mode only after 1–5 went cleanly – ideally
   with a device whose loss you can live with, and with the rescue tools at hand.

## Known gaps (deliberately not built)
- The project view only understands Melodee projects (SLOOP/Skiff only detected).
- On Melodee there are no sample slots (removed by the developer) – kits can only be built, not uploaded.
- MIDI export does not compute ARP, strum, chance and motion.
- Clean up leftovers only erases V16 leftovers in 0x93000–0xA8FFF if a known firmware with V15 layout is in the
  app area; other foreign leftovers are only shown by the dump check.
