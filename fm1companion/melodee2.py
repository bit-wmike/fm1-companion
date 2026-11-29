# SPDX-License-Identifier: GPL-3.0-only
"""Melodee 2 (2.0.0-beta.1 on): what the suite does differently for it, and why.

Source: keremimo/melodee v2.0.0-beta.1 (tag commit 089fa15, 2026-11-23): docs/RELEASE_2.0.0-beta.1.md, web/fm1backup.js,
firmware/src/editor.c (ED_INFO: "MELODEE " MELODEE_VERSION), firmware/src/editor_backup.c (ED_BK_IDS),
firmware/src/melodee.c (MELODEE_VERSION "v2.0.0-beta.1"). In short:

* **A new storage format.** "Firmware 2.0 does not read Melodee 1.x's records at all." Only the author's web installer
  (Pre-release channel) converts a 1.x FM-1's data during the update; ``tools/fm1_install.py`` – the way this app
  installs – does not convert. Going back to 1.x is untried, and 1.x may write over 2.0's records.
* **The same backup protocol and file.** Commands 65/66/67 and the "felucca-backup" JSON, version 1, as before. The
  inventory grows to 65 objects: 0..28, the projects 64..91 and the recorded SAMPLER kits 92..99 ("KIT2" blobs, up to
  88 + 108 × 4056 bytes each). Preset banks are "UPB3" (the records, then the synths they name by ID).
* **The editor of the web site is still 1.6.1's** and must not be used with a 2.0 FM-1 ("It does not know 2.0's synth
  IDs"). 2.0's own editor is in the repository's ``web/`` folder at the tag (not yet on the site).
* **A beta.** Run on one development unit; most new things only in automated tests.

What the suite does with it, until a hardware test says more:

* recognises it by its INFO ("MELODEE v2…") and says everywhere that it is a beta;
* makes **read-only** backups of it, labelled "Melodee 2" (the protocol only reads; the file is the one 2.0's editor
  reads);
* restores **nothing** onto it and nothing of it onto another firmware: a 1.x backup on 2.x (the format differs),
  a 2.x backup on 1.x (1.x cannot read it), and 2.x on 2.x (the app's restore was never run against 2.0);
* sends it no request that writes (transport.Link.request: only the reads listed in ``read_only``);
* never lets the Melodee 1.6 Studio twin open a Melodee 2 backup or write back to a Melodee 2 FM-1;
* offers the editor only in the matching generation (2.x: the editor of the device's own tag);
* does not install Melodee 2 itself (it would skip the conversion), and warns before leaving it.

Pure (no Qt, no MIDI dependency).
"""
from __future__ import annotations

import re

from .i18n import _

GATE = "melodee2"                  # protocol.gate_name for a Melodee 2 FM-1 (Info.firmware_name stays "melodee")
MAJOR = 2
TESTED_ON_HARDWARE = False         # nothing of this has run against a real Melodee 2 FM-1 through the app

_VER = re.compile(r"v?(\d+)\.(\d+)(?:\.(\d+))?(?:[- ]?(rc|beta|alpha)\.?(\d+))?", re.I)

# web/fm1backup.js BACKUP_IDS_KITS, firmware/src/editor_backup.c ED_BK_IDS (REC_STORE: rec_store.c is in every FM-1
# build, melodee.c)
IDS = [*range(29), *range(64, 92), *range(92, 100)]
KITS = frozenset(range(92, 100))
KIT_MAX = 88 + 108 * 4056          # fm1backup.js KIT_MAX (rec_store.c REC_BOX_HEAD + the FM-1's whole store)
UPB3 = b"UPB3"                     # a Melodee 2 preset bank's magic (fm1backup.js 0x33425055, little-endian)

# The editor commands a Melodee 2 FM-1 is sent by the app: those that only read (firmware/src/editor.c at the tag).
# Anything else – SET, the patterns, the samples, the user presets, the library's writes, BACKUP_PUT – is refused before
# it is sent (transport.Link.request -> UnsupportedCommand(GATE)).
READ_COMMANDS = frozenset({
    1,      # INFO
    2,      # GET (a parameter's value)
    5,      # DESC (a parameter's description)
    15,     # SMP_INFO (2.0: "no sample slots")
    16,     # UP_LIST (the user presets' names)
    25,     # PING
    65,     # BACKUP_LIST (stops playback, stages the running music; changes none of the user's data – as on 1.6)
    66,     # BACKUP_GET
})


def version_key(s: str) -> tuple | None:
    """'MELODEE v2.0.0-beta.1' -> (2, 0, 0, 1, 1); a final version -> (x, y, z, 3, 0); none -> None"""
    m = _VER.search(s or "")
    if not m:
        return None
    a, b, c, pre, n = m.groups()
    rank = {"alpha": 0, "beta": 1, "rc": 2}.get((pre or "").lower(), 3)
    return (int(a), int(b), int(c or 0), rank, int(n or 0))


def is_2(version: str) -> bool:
    """does an INFO string (or a backup's firmware field) name Melodee 2 or newer? '' / no Melodee -> False"""
    if "melodee" not in (version or "").lower():
        return False
    k = version_key(version)
    return k is not None and k[0] >= MAJOR


def is_1(version: str) -> bool:
    """a Melodee 1.x INFO string (known version)?"""
    if "melodee" not in (version or "").lower():
        return False
    k = version_key(version)
    return k is not None and k[0] < MAJOR


def tag_is_2(tag: str) -> bool:
    """a Melodee release tag ('v2.0.0-beta.1') of the 2.x line?"""
    k = version_key(tag)
    return k is not None and k[0] >= MAJOR


def read_only(cmd: int, args=()) -> bool:
    """may the app send this editor request to a Melodee 2 FM-1? Only reads (see READ_COMMANDS); TRACK (27) only
    without an argument (with one it selects the track), AUDIO_STATS (72) only without its reset flag, RESOURCES (82)
    only its status ([0])."""
    a = list(args or ())
    if cmd in READ_COMMANDS:
        return True
    if cmd == 27:
        return not a
    if cmd == 72:
        return not (a and a[0] & 1)
    if cmd == 82:
        return a == [0]
    return False


def max_size(oid: int) -> int:
    """the largest object a Melodee 2 backup may hold (web/fm1backup.js maxSize)"""
    if oid in KITS:
        return KIT_MAX
    if oid == 0 or 2 <= oid <= 5 or 64 <= oid < 92:
        return 27936
    return 81920 if oid >= 32 else 3840


# ------------------------------------------------------------------ backups
def archive_is_2(firmware: str = "", companion: dict | None = None, objects=()) -> bool:
    """does a Felucca-format backup come from Melodee 2? Its firmware field or the app's companion block names it, or
    its inventory does (the kit objects 92..99 in Melodee 2's own inventory, or its 65 objects), or a preset bank
    carries 2.0's UPB3 magic. objects: dicts with "id" (and "bytes" where known)."""
    c = companion if isinstance(companion, dict) else {}

    def text(v) -> str:                 # (a hand-edited file may hold anything in its companion block)
        return v if isinstance(v, str) else ""
    for v in (text(firmware), text(c.get("firmware_version")), text(c.get("version_string"))):
        if is_2(v):
            return True
    if text(c.get("firmware")).lower() == GATE or text(c.get("generation")) == GATE:
        return True
    objs = list(objects or ())
    try:
        ids = [int(o["id"]) for o in objs]
    except (KeyError, TypeError, ValueError):
        return False
    if ids == IDS:
        return True
    if set(ids) <= set(IDS) and any(i in KITS for i in ids):
        return True
    for o in objs:
        b = o.get("bytes") if isinstance(o, dict) else None
        if isinstance(b, (bytes, bytearray)) and 6 <= int(o["id"]) <= 28 and o["id"] != 8 and b[:4] == UPB3:
            return True
    return False


def is_archive_2(archive) -> bool:
    """archive_is_2 for a backup.Archive (only the Felucca format: SLOOP's and the others' files are no Melodee's)"""
    if archive is None or getattr(archive, "sloop", False) or getattr(archive, "sloop3", False) \
            or getattr(archive, "fm1open", False) or getattr(archive, "image", ""):
        return False
    return archive_is_2(getattr(archive, "firmware", "") or "", getattr(archive, "companion", None) or {},
                        getattr(archive, "objects", ()) or ())


BACKUP_LABEL = _("Melodee 2 backup (beta, read only in this app)")


def restore_reason(archive, device_version: str = "") -> str:
    """why this backup must not go onto a device that answered INFO `device_version` ("" = no Melodee 2 objection).
    Refused: a Melodee 2 backup anywhere, and anything onto a Melodee 2 FM-1 – before anything is written."""
    dev2 = is_2(device_version)
    arch2 = is_archive_2(archive)
    if not dev2 and not arch2:
        return ""
    if arch2 and not dev2:
        return _("This is a Melodee 2 backup (beta). Melodee 2 stores projects, sounds and kits in a new format that "
                 "Melodee 1.x and the other firmwares cannot read, so the app does not write it to {device}. Nothing "
                 "was written. The backup stays safe in the list; it goes back onto a Melodee 2 FM-1 with Melodee 2's "
                 "own editor.").format(device=device_version or _("this firmware"))
    if dev2 and not arch2:
        return _("The FM-1 runs {device}, a beta with a new storage format: it does not read the projects and sounds of "
                 "Melodee 1.x or of other firmwares, so the app does not write this backup to it. Nothing was "
                 "written. Only Melodee's web installer (Pre-release channel) converts 1.x data, during the update "
                 "itself.").format(device=device_version)
    return _("The FM-1 runs {device}, a beta. Writing a backup back onto Melodee 2 has not been tried with this app "
             "on any FM-1, so the app does not do it yet. Nothing was written. Melodee 2's own editor (in the "
             "firmware's repository, folder web/) can restore this file.").format(device=device_version)


# ------------------------------------------------------------------ texts
BETA_NOTE = _("Melodee 2 is a beta with a new storage format. The app reads it (backups) but writes nothing to it.")


def label(version: str) -> str:
    """a short display name for a Melodee 2 INFO string: 'MELODEE v2.0.0-beta.1' -> 'Melodee 2.0.0-beta.1 (Melodee 2
    beta, read only)'"""
    m = _VER.search(version or "")
    v = m.group(0).lstrip("vV") if m else ""
    return _("Melodee {version} (Melodee 2 beta, read only)").format(version=v)


CONNECTED = _("FM-1 connected – {firmware}. Melodee 2 is a beta with a new storage format. The app makes read-only "
              "backups of it (labelled “Melodee 2”), but its own pages write nothing to it: no restore, no Studio "
              "write-back, no pattern or sound changes. The page “Editor” opens Melodee 2's own editor (the "
              "author's). MIDI works as usual.")
WRITE_REFUSED = _("Melodee 2 (beta) is read only in this app: nothing is written to it until the app has been tried "
                  "with it on a real FM-1.")
STUDIO_REFUSED = _("The Studio's Melodee twin is Melodee 1.6. Melodee 2 (beta) stores its projects in a new format the "
                   "twin cannot read, so the Studio does not fetch from a Melodee 2 FM-1, does not open its backups and "
                   "does not write back to it.")
EDITOR_WRONG_GENERATION = _("The editor of Melodee {editor} does not fit this FM-1, which runs {device}: Melodee 1.x "
                            "and Melodee 2 store their data differently, and the 1.6 editor does not know 2.0's synth "
                            "IDs. The app does not open it.")
EDITOR_BETA = _("Melodee 2 (beta): this is the editor from Melodee's repository at the device's own version – the "
                "author's editor for 2.0, not yet on Melodee's web site.")
INSTALL_REFUSED = _("The app does not install Melodee 2 (beta). It changes how data is stored, and only Melodee's own "
                    "web installer (Advanced installs › Pre-release, in Chrome or Edge) converts your projects and "
                    "sounds during the update – the app's installer would leave them unread. Use the web installer and "
                    "keep the backup it saves.")
LEAVE_2 = _("<b>Leaving Melodee 2 (beta):</b> going back from 2.0 has not been tried by Melodee's author. Melodee 1.x "
            "cannot read what 2.0 saved and may write over it. The app's backups of Melodee 2 cannot be restored onto "
            "1.x – for the way back, use the 1.x backup that Melodee's web installer saved before the update, with "
            "1.6.1's editor.")
LEAVE_2_LOST = _("Projects, sounds and kits saved by Melodee 2 cannot be used by the older firmware.")
CONFIRM_LEAVE_2 = _("I understand: the way back from Melodee 2 is untried, and its data cannot be used by the other "
                    "firmware")
