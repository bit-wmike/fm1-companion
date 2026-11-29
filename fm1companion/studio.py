# SPDX-License-Identifier: GPL-3.0-only
"""Studio: the FM-1's digital twin in the suite.

The FM-1 is the instrument, the suite is the studio. The twin is **the same firmware** as on the device
(Melodee's, Skiff's, JIANT FM's, SLOOP's, CoralFlower's or KARMA's own C code, compiled to WebAssembly for the
computer, see tools/build_sims.py --target melodee-studio / skiff-studio / jiant-studio / sloop-studio /
coralflower-studio / karma-studio and tools/studio/<firmware>_studio.c): the same engines, effects,
the same mixer and sequencer, plus the NOR flash (settings, projects, user presets) and the editor SysEx protocol over
the firmware's USB path.
It runs in QtWebEngine (web worker; sound via AudioWorklet -> Chromium -> PipeWire = the Pi's speakers) and
talks to the outside exactly like a real FM-1: ``Studio.link`` is a ``transport.Link`` – backup.read/restore,
presets, project writing, playback.py etc. work unchanged.

Layers (kept open for further firmwares/emulators with little effort):

* ``TwinBuild``   – a bundled twin: ``sims/<firmware>-studio/<version>/`` with manifest.json
                    (several versions side by side; ``builds()``, ``pick_build()`` picks a match or the nearest)
* ``TwinBackend`` – where the twin runs. ``WebEngineBackend`` (runtime: QtWebEngine), ``NodeBackend`` (only
                    tests/development, needs node). A later backend (e.g. fm1-emu: CPU emulation of real
                    .fwsc packages) only has to provide the same methods.
* ``StudioTransport`` – ``transport.Transport`` over a backend (for ``Link``)
* ``Studio``      – the facade for the UI and tools

API (``Studio``)::

    st = Studio.create(version="v1.6.0-rc.8")           # or Studio.for_version(device_version)
    st.open_from_backup(path | bytes | dict | Archive)  # load a complete backup via the editor protocol
    st.open_from_device(link)                           # read a backup from the real FM-1, then load it
    st.link                                             # link to the twin (as to a real FM-1)
    st.play(how="play"|"song") / st.stop()              # transport (PLAY key or song chain, editor stop)
    st.load_project(slot)                               # load a project (Melodee 1..32, Skiff A..D, JIANT's and SLOOP's sections A..D, KARMA's parts A..D)
    st.start_audio() / st.stop_audio()                  # real-time sound (WebEngine: default output)
    st.render_wav(path, seconds=None, until_end=False, stems=False, start="play", source="live", fmt="f32")
                                                        # offline, faster than real time -> RenderResult; every pass
                                                        # (mix, stems) starts from ONE snapshot; st.cancel_render()
    st.save_state(path=None, profile=None) / st.load_state(path=None, profile=None)
                                                        # the whole flash (= everything the device keeps)
    st.backup() -> Archive                              # backup OF THE TWIN (e.g. back onto the FM-1)
    st.write_to_device(link)                            # write this backup to the real FM-1
    st.version_info() / st.check_versions(device=..., backup=...) -> VersionCheck (warning in German)
    st.set_clock(run)                                   # pause/run the twin's clock (worker 'clock')
    st.flash_sum() / st.set_flash(bytes)                # detect changes, restore an intermediate state
    st.play_midi(data)                                  # channel message without waiting (MIDI keyboard)
    open_from_backup(..., tolerant=True)                # skip rejected parts -> st.rejected

UI: ui/studio_service.py (the app's service, virtual device) and ui/pages/studio.py ("Studio" page).

Limits: see the build's NOTICE and ``LIMITS`` below.
"""
from __future__ import annotations

import base64
import contextlib
import datetime as dt
import hashlib
import json
import queue
import re
import shutil
import struct
import subprocess
import threading
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import fwfamily
from .i18n import N_, _
from .transport import Transport, Link, LinkError
from .protocol import Cmd, parse_info, v14

SIMS_DIR = Path(__file__).resolve().parent / "sims"
HOST_DIR = SIMS_DIR / "_studio"
STATE_NAME = "Studio-Stand.fm1studio"
STUDIO_ABI = 1
FS = 44100

# panel.c: the keys by label (PANEL_DEFAULT; the twin resolves a learned panel itself)
B = {"FX": 0, "SCL": 1, "ENV": 2, "LFO": 3, "EDIT": 4, "GLO": 5, "HOME": 6, "SAVE": 7, "ARP": 8, "SEQ": 9,
     "PLAY": 10, "REC": 11}

LIMITS = _(
    "The twin computes without a CPU limit: under overload the device drops voices (overload shedding), the "
    "twin never does. Floating-point parts (FM6 voice pairs, which CPU1 computes on the device, effect filters) "
    "may differ in the last bits (inaudible). No BLE, no USB host, no firmware update in the twin. The resource "
    "arena has the size of the host tests (at least that of the device). Stems come from several runs with muted "
    "tracks (track solo, with its share of the shared effects), all from the same starting point, so they line up "
    "in time; because of the master dynamics and shared effects the sum of the stems is not the mix.")


class StudioError(Exception):
    pass


class StudioCancelled(StudioError):
    """an export the user cancelled (render_wav after cancel_render): nothing of it is left on disk"""


# the firmwares with a studio twin: key -> display name, the name its editor INFO reports before the version
# (Skiff answers like Felucca, "FELUCCA v2.2"; JIANT "JIANT V10.60"), the number of tracks and project slots (stems, the
# project list; JIANT's four are the current song's sections A..D). The key is what the device layer calls the firmware
# (protocol.Info.firmware_name; the catalog's "jiant-fm" starts with it)
FIRMWARES = {
    # "song_end": can an export "whole song to the end" end by itself? True: the transport stops at the end of the
    # song chain (Melodee). "maybe": the firmware has a song, and it stops only if that song is set to play once
    # rather than loop (Skiff's SONG ONCE, SLOOP's song order …) – in the audit's runs none of them stopped, the
    # export ran to its time limit. Missing: no song the twin could play to an end (a loop, a pattern, it plays itself)
    "melodee": {"name": "Melodee", "info": "MELODEE", "tracks": 4, "projects": 32, "song_end": True},
    "skiff": {"song_end": "maybe", "name": "Skiff", "info": "FELUCCA", "tracks": 6, "projects": 4, "samples": True},
    "jiant": {"song_end": "maybe", "name": "JIANT FM", "info": "JIANT", "tracks": 6, "projects": 4},
    # SLOOP answers INFO "FELUCCA SLOOP 2.8.5" (its version string, the build's firmware_version, is "SLOOP 2.8.5": the
    # build's version is "2.8.5"); 4 tracks, the sections A..D; its own backup protocol and file format (sloopbk.py),
    # which backup.py picks by itself
    "sloop": {"song_end": "maybe", "name": "SLOOP", "info": "FELUCCA SLOOP", "tracks": 4, "projects": 4, "backup": "sloop"},
    # CoralFlower answers INFO "CoralFlower 0.7.1"; its parts (stems): chords, bass, the LAYER, drums; no project slots
    # (the sequencer's eight patterns and song are one store, backup objects 50..55); its settings are object 30
    "coralflower": {"song_end": "maybe", "name": "CoralFlower", "info": "CoralFlower", "tracks": 4, "projects": 0, "settings_id": 30,
                    "restart": True},
    # KARMA (a SLOOP fork) answers INFO "FELUCCA KARMA 3.1" (its version string "KARMA 3.1": the twin's version 3.1);
    # three synth tracks and the drum track; its four projects are the song's parts A..D. It speaks SLOOP's backup
    # protocol (sloopbk.py)
    "karma": {"song_end": "maybe", "name": "KARMA", "info": "FELUCCA KARMA", "tracks": 4, "projects": 4, "backup": "sloop"},
    # Felucca itself answers INFO "FELUCCA v1.8.1" (no other name; protocol.Info.firmware_name "felucca"); 4 tracks, the
    # projects A..D; its 13-object inventory (backup.FELUCCA_IDS). A fork that answers the same way, or one chosen for the
    # device from the catalog ("felucca-mpe"), gets this twin with a warning (felucca_fork_note). "samples": the twin keeps
    # the sample slots USR1..USR3 (its glue's flash hooks): the tolerant load takes them too, so writing back keeps them
    "felucca": {"song_end": "maybe", "name": "Felucca", "info": "FELUCCA", "tracks": 4, "projects": 4, "samples": True},
    # M-VAVE's FM1 Open (V14) has no editor INFO: the device is known by its package identity (FM-1_8000014); 8 tracks,
    # 16 project slots; its own file transfer protocol and backup file (fm1openbk.py). The original firmware V15/V16
    # (closed source, no backup protocol) opens this twin as a stand-in, with a note (STAND_IN_NOTE)
    "fm1-open": {"name": "FM1 Open", "info": "FM1 OPEN", "tracks": 8, "projects": 16, "backup": "fm1open",
                 "stand_in": ("stock-v15", "stock-v16")},
    # ChoralRoot FM-1 answers INFO "ChoralRoot 0.39" (a single-core package "ChoralRoot 0.39 1-core"); its parts (stems):
    # the chord and the bass; no project slots (its ten loop slots, backup objects 40..49, are loaded on the panel); it
    # reads a restore at its next start (RESTART, as CoralFlower)
    "choralroot": {"name": "ChoralRoot", "info": "ChoralRoot", "tracks": 2, "projects": 0, "restart": True},
    # X0X answers INFO "X0X 1.2.1 BETA" (the twin's version 1.2.1); its parts (stems): the 909, the 808, 303 A, 303 B,
    # BREAK; one project (no slots); its own backup protocol and image (x0xbk.py), taken whole; its settings are object 0
    "x0x": {"song_end": "maybe", "name": "X0X", "info": "X0X", "tracks": 5, "projects": 0, "backup": "x0x", "settings_id": 0},
    # AMB-1 (on fm1-base) plays itself; the stems are its four layers (pad, bells, bass, pulse); no project slots. It has
    # no editor (no INFO) and no backup over USB ("backup": None): the twin starts from its own flash or a studio
    # state, never from or onto an FM-1
    "amb-1": {"name": "AMB-1", "info": "AMB-1", "tracks": 4, "projects": 0, "backup": None},
    # FoMni (FoMni-1, on X0X's platform): a chord harp; the stems are its harp voices 1 and 2, the chord with the bass and
    # the rhythm; no project slots. Like AMB-1: no editor (no INFO) and no backup over USB
    "fomni": {"name": "FoMni", "info": "FoMni-1", "tracks": 4, "projects": 0, "backup": None},
    # LOOM-8 (on fm1-base): eight tracks (the stems); its three projects are no slots the twin loads (its own page);
    # fm1-base has no editor (no INFO: "editor" False, the device's version is not asked for); its backup is fm1-base's
    # image ("LM8B", x0xbk.py), taken whole: the user presets and the three projects
    "loom-8": {"name": "LOOM-8", "info": "LOOM-8", "tracks": 8, "projects": 0, "backup": "loom-8", "editor": False,
               "settings_id": None},
}

# the twin a device whose own firmware has none opens instead (the original V15/V16 -> FM1 Open), and why it differs
STAND_IN_NOTE = N_(
    "Your FM-1 runs M-VAVE's original firmware {device}. Its code is not open, so there is no twin of it: the studio "
    "runs M-VAVE's open firmware FM1 Open {twin} instead – with the same 128 factory DX7 voices (taken from the V15 "
    "package), but a different firmware: its own operation, 8 tracks and 16 projects, its own sample bank, and the "
    "open engine of M-VAVE's browser simulator instead of the device's. Sound and functions may differ. The original "
    "firmware has no backup protocol: nothing can be fetched from it or written back to it.")


def stand_in_for(device_key: str) -> str:
    """the twin firmware a device firmware without its own twin opens ("stock-v15" -> "fm1-open"; "" none)"""
    k = (device_key or "").lower()
    return next((fw for fw, spec in FIRMWARES.items() if k in spec.get("stand_in", ())), "")


def no_backup(key: str) -> bool:
    """a firmware without a backup over USB (AMB-1, FoMni): its twin is never loaded from an FM-1 nor written onto one"""
    return key in FIRMWARES and "backup" in FIRMWARES[key] and FIRMWARES[key]["backup"] is None


def _no_backup_error(key: str) -> StudioError:
    return StudioError(_("{firmware} has no backup over USB: its twin cannot be loaded from an FM-1 or a backup, nor "
                         "written onto one. Play it, export it as WAV and keep its states in the studio.").format(
                             firmware=firmware_name(key)))


def firmware_name(key: str) -> str:
    return FIRMWARES.get(key, {}).get("name") or (key or "").capitalize()


def song_ends(key: str) -> bool:
    """does this firmware's twin always stop by itself at the end of its song (FIRMWARES "song_end" True: Melodee)?
    Only then "whole song to the end" is a safe default for an export."""
    return FIRMWARES.get(key, {}).get("song_end") is True


def has_song(key: str) -> bool:
    """does this firmware have a song an export could play to its end at all (FIRMWARES "song_end" True or "maybe")?"""
    return bool(FIRMWARES.get(key, {}).get("song_end"))


def firmware_names(conj: str = "and") -> str:
    """the firmwares with a studio twin, for the UI: "Melodee, Skiff, JIANT FM, SLOOP, CoralFlower and KARMA" (conj "or":
    … or …), built from FIRMWARES"""
    names = [f["name"] for f in FIRMWARES.values()]
    if len(names) < 2:
        return "".join(names)
    return (_("{names} or {last}") if conj == "or" else _("{names} and {last}")).format(names=", ".join(names[:-1]),
                                                                                       last=names[-1])


# ======================================================================= versions and builds
_VER = re.compile(r"v?(\d+)\.(\d+)(?:\.(\d+))?(?:[- ]?(rc|beta|alpha)\.?(\d+))?", re.I)


_SUFFIX = re.compile(r"(?!rc|beta|alpha)([a-z]+\d*)(?![\w.])", re.I)


def norm_version(s: str) -> str:
    """'MELODEE v1.6.0-rc.7' / '1.6.0-rc.7' / 'Melodee 1.6.0 rc7' -> 'v1.6.0-rc.7' ('' if no version). A letter suffix
    right after X.Y (JIANT's 'V10.6z2') is kept: 'v10.6z2' (jiant_version / jiant_version_key read it)."""
    m = _VER.search(s or "")
    if not m:
        return ""
    a, b, c, pre, n = m.groups()
    if not c and not pre:
        x = _SUFFIX.match(s, m.end())
        if x:
            return f"v{a}.{b}{x[1].lower()}"
    return f"v{a}.{b}.{c or 0}" + (f"-{pre.lower()}.{n}" if pre else "")


def version_key(s: str) -> tuple:
    """sortable: pre-releases (rc) before the final version."""
    m = _VER.search(s or "")
    if not m:
        return (0, 0, 0, 0, 0)
    a, b, c, pre, n = m.groups()
    rank = {"alpha": 0, "beta": 1, "rc": 2}.get((pre or "").lower(), 3)
    return (int(a), int(b), int(c or 0), rank, int(n or 0))


# JIANT FM's versions (felucca.c FELUCCA_VERSION, its git history and web/EDITIONS.json, web/BETA_VERSIONS): V10, V10.1 …
# V10.9, V10.10 … V10.61 (the number after the dot is a whole number: V10.7 of 2026-10-31 came before V10.10), then
# V10.6c, V10.6d … V10.6z, V10.6z2 … V10.6z10 (a letter, then a count, after V10.61). Its later beta "V10.7" (2026-11-08,
# after V10.6z10) has the same string as the V10.7 of 2026-10-31; a version string cannot tell them apart, it is read
# as the earlier one.
_JIANT_V = re.compile(r"(?<![\w.])[vV]?(\d+)\.(\d+)([a-zA-Z]+\d*)?")


def jiant_version(s: str) -> str:
    """'JIANT V10.6z2' / 'v10.6z2' / 'v10.60.0' -> 'V10.6z2' / 'V10.60' (as JIANT writes it; '' if none)"""
    m = _JIANT_V.search(s or "")
    return f"V{m[1]}.{m[2]}{(m[3] or '').lower()}" if m else ""


def jiant_version_key(s: str) -> tuple:
    """sortable in JIANT's release order: V10.7 < V10.10 < V10.60 < V10.61 < V10.6c < V10.6z < V10.6z2 < V10.6z10.
    A letter suffix after one digit d comes after every two-digit 10d..10d+9 (V10.6c after V10.69)."""
    m = _JIANT_V.search(s or "")
    if not m:
        return (0, 0, 0, "", 0)
    a, b, suf = m[1], m[2], (m[3] or "").lower()
    if not suf:
        return (int(a), int(b), 0, "", 0)
    letters, n = re.match(r"([a-z]+)(\d*)", suf).groups()
    return (int(a), int(b) * 10 + 9 if len(b) == 1 else int(b), 1, letters, int(n or 0))


def _fw_key(firmware: str) -> str:
    """a firmware key or display name -> the key ("JIANT FM", "jiant-fm" -> "jiant"; "FM1 Open" -> "fm1-open")"""
    k = (firmware or "").lower()
    if k.replace(" ", "-") == "fm1-open":
        return "fm1-open"
    return "jiant" if k.startswith("jiant") else k


# FM1 Open's releases are "V13", "V14" (app/version.h FM1_RELEASE_VERSION; the original firmware: V15, V16)
_FM1OPEN_V = re.compile(r"(?<![\w.])V(\d{2,3})(?![\w.])", re.I)


def fm1open_version(s: str) -> str:
    """'FM1 OPEN V14' / 'v14' -> 'V14' ('' if none)"""
    m = _FM1OPEN_V.search(s or "")
    return f"V{int(m[1])}" if m else ""


def fw_version(firmware: str, s: str) -> str:
    """the version as that firmware writes it (JIANT: 'V10.6z2', FM1 Open: 'V14'), else norm_version"""
    k = _fw_key(firmware)
    if k == "fm1-open":
        return fm1open_version(s)
    return jiant_version(s) if k == "jiant" else norm_version(s)


def fw_version_key(firmware: str, s: str) -> tuple:
    """sortable in that firmware's release order (JIANT: jiant_version_key), else version_key"""
    k = _fw_key(firmware)
    if k == "fm1-open":
        v = fm1open_version(s)
        return (int(v[1:]),) if v else (0,)
    return jiant_version_key(s) if k == "jiant" else version_key(s)


@dataclass
class TwinBuild:
    firmware: str                 # "melodee"
    version: str                  # "v1.6.0-rc.8" (as the firmware reports it)
    path: Path                    # folder with manifest.json and the WASM
    manifest: dict = field(default_factory=dict)

    @property
    def wasm(self) -> Path:
        return self.path / self.manifest.get("wasm", "twin.wasm")

    @property
    def identity(self) -> str:
        return self.manifest.get("identity", "")

    @property
    def url_path(self) -> str:    # under the local server (editor_host.LocalServer: /sims/...)
        return f"/sims/{self.path.parent.name}/{self.path.name}/{self.wasm.name}"

    def verify(self) -> list[str]:
        import hashlib
        bad = []
        for name, info in self.manifest.get("files", {}).items():
            p = self.path / name
            if not p.exists():
                bad.append(_("{name} missing").format(name=name))
            elif p.stat().st_size != info.get("size") or hashlib.sha256(p.read_bytes()).hexdigest() != info.get("sha256"):
                bad.append(_("{name} damaged").format(name=name))
        return bad


def builds(firmware: str = "melodee") -> list[TwinBuild]:
    """all bundled twins of a firmware, oldest first."""
    out = []
    d = SIMS_DIR / f"{firmware}-studio"
    for sub in sorted(d.iterdir()) if d.is_dir() else []:
        mf = sub / "manifest.json"
        try:
            m = json.loads(mf.read_text("utf-8"))
        except (OSError, ValueError):
            continue
        if m.get("abi") != STUDIO_ABI or m.get("kind") != "studio":
            continue
        version = m.get("firmware_version") or norm_version(sub.name)
        name = FIRMWARES.get(firmware, {}).get("name", "")
        if name and version.upper().startswith(name.upper() + " "):
            version = version[len(name) + 1:]          # (SLOOP's and KARMA's version strings: "SLOOP 2.8.5" -> 2.8.5)
        out.append(TwinBuild(m.get("firmware", firmware), version, sub, m))
    return sorted(out, key=lambda b: fw_version_key(firmware, b.version))


def pick_build(firmware: str = "melodee", wanted: str = "") -> tuple[TwinBuild, bool, str]:
    """-> (build, exact?, warning). Without a request: the newest. Otherwise the same version, otherwise the nearest
    (preferably the next older one: a newer firmware reads its data safely, not always the other way round)."""
    bs = builds(firmware)
    if not bs:
        raise StudioError(_("No studio twin for {firmware} included – installation incomplete?").format(firmware=firmware))
    want = fw_version(firmware, wanted)
    if not want:
        return bs[-1], True, ""
    for b in bs:
        if fw_version(firmware, b.version) == want:          # (Skiff reports "v2.2": v2.2.0)
            return b, True, ""
    wk = fw_version_key(firmware, want)
    older = [b for b in bs if fw_version_key(firmware, b.version) < wk]
    best = older[-1] if older else bs[0]
    return best, False, _("There is no studio twin for {firmware} {version}; the studio runs with {twin} – sound "
                          "and functions may differ.").format(firmware=firmware_name(firmware), version=want,
                                                              twin=best.version)


@dataclass
class VersionCheck:
    twin: str
    device: str = ""
    backup: str = ""
    ok: bool = True
    message: str = ""


def check_versions(twin: str, device: str = "", backup: str = "", firmware: str = "Melodee",
                   missing: str = "") -> VersionCheck:
    """Compares the twin's firmware with the device's (INFO) and the backup's -> warning.

    Each difference is said once: device and backup of the same version share one sentence, and a version for which
    pick_build already said "there is no studio twin" (missing = Studio.wanted) is not named again – the studio
    banner said the same thing three times after "Fetch from the FM-1" with a Skiff 2.7 (twin 2.2)."""
    t, d, b = fw_version(firmware, twin), fw_version(firmware, device), fw_version(firmware, backup)
    said = fw_version(firmware, missing) if missing else ""
    msgs = []
    if d and d != t and d == b and d != said:
        msgs.append(_("The studio runs with {firmware} {twin}, your FM-1 and the backup have {device} – sound may "
                      "differ.").format(firmware=firmware, twin=t, device=d))
    elif d and d != t and d != said:
        msgs.append(_("The studio runs with {firmware} {twin}, your FM-1 has {device} – sound may differ.").format(
            firmware=firmware, twin=t, device=d))
    if b and b != t and b != d and b != said:
        msgs.append(_("The backup comes from {firmware} {backup}, the studio runs with {twin} – sound may differ.").format(
            firmware=firmware, backup=b, twin=t))
    if firmware.lower() == "melodee" and any(levels_changed(t, x) for x in (d, b) if x and x != t):
        msgs.append(LEVELS_1_6_0)
    differs = bool((d and d != t) or (b and b != t))      # (ok stays "no difference", whatever was left unsaid)
    return VersionCheck(t, d, b, not differs, " ".join(msgs))


# Melodee 1.6.0 (docs/RELEASE_1.6.0.md "Sound and levels"): the mix sounds different than up to 1.6.0-rc.8
LEVELS_1_6_0 = _("From Melodee 1.6.0 on the mix differs from the pre-releases: CZ-1 6 dB quieter, limiter only "
                  "at −2 dBFS, dither – levels differ.")
_V160 = (1, 6, 0, 3, 0)


def levels_changed(a: str, b: str) -> bool:
    """does the level change of Melodee 1.6.0 lie between the two versions?"""
    ka, kb = version_key(a), version_key(b)
    return ka != (0, 0, 0, 0, 0) and kb != (0, 0, 0, 0, 0) and (ka < _V160) != (kb < _V160)


def device_version(link) -> str:
    """Firmware version of the connected device (editor INFO, e.g. 'MELODEE v1.6.0-rc.7' -> 'v1.6.0-rc.7')."""
    return norm_version(parse_info(link.request(Cmd.INFO, [], timeout=1.5, retries=1)).version)


def _info_text(link) -> str:
    """the device's INFO string as it answers it ("MELODEE v2.0.0-beta.1"), "" without an answer"""
    try:
        return parse_info(link.request(Cmd.INFO, [], timeout=1.5, retries=1)).version
    except Exception:  # noqa: BLE001 – the backup layer asks once more before any write
        return ""


def backup_version(archive) -> str:
    """Firmware version a backup was made with (the app's companion block, otherwise the 'firmware' field)."""
    c = archive.companion or {}
    if getattr(archive, "fm1open", False):            # (FM1 Open's "V14")
        return fm1open_version(c.get("firmware_version") or archive.firmware or "")
    return norm_version(c.get("firmware_version") or c.get("version_string") or archive.firmware or "")


SKIFF_BACKUP_IDS = [*range(10), *range(16, 35)]     # web/fm1backup.js BACKUP_IDS: the pattern bank's chunks 16..31
JIANT_BACKUP_IDS = [*range(11), *range(40, 72)]     # JIANT's web/fm1backup.js: the song index, 8 songs' sections
JIANT_BACKUP_IDS_6 = [*range(11), *range(40, 64)]   # (V10.6p on: 6 songs)


def backup_firmware(archive) -> str:
    """Which firmware a backup belongs to: "melodee", "skiff", "jiant", "coralflower", "choralroot", "karma", "sloop",
    "orbit", "felucca", "fm1-open", "x0x", "loom-8" or "" (unknown). The app's companion block names it; otherwise the
    'firmware' field (JIANT's editor writes its INFO, "JIANT V10.60"), and the inventory gives Skiff (the pattern bank),
    JIANT (the songs), ChoralRoot (the loop slots) and Felucca (its 13 objects) away; FM1 Open, X0X and LOOM-8 have
    their own files."""
    if getattr(archive, "fm1open", False):            # (M-VAVE's FM1 Open: its own file, fm1openbk.py)
        return "fm1-open"
    if getattr(archive, "image", ""):                 # (X0X's or LOOM-8's own image: x0xbk.py)
        return archive.image
    if getattr(archive, "sloop", False):              # (SLOOP's file format: SLOOP or its fork KARMA, "FELUCCA KARMA 3.1")
        c = archive.companion or {}
        text = " ".join(str(x) for x in (c.get("firmware", ""), c.get("version_string", ""), archive.firmware or ""))
        if "orbit" in text.lower() or archive.file.get("product") == "ORBIT":
            return "orbit"                          # (ORBIT, a SLOOP fork: no twin; the SLOOP twin cannot read it)
        fam = fwfamily.by_info(archive.firmware or "")
        if fam is not None and fam.layout and fam.layout not in ("sloop", "karma"):
            return fam.key                          # (sloopDX, Clipper …: objects of their own – no twin reads them)
        return "karma" if "karma" in text.lower() else "sloop"
    from . import melodee2
    if melodee2.is_archive_2(archive):              # (Melodee 2, beta: a new storage format – the 1.6 twin cannot read it)
        return "melodee2"
    c = archive.companion or {}
    key = (c.get("firmware") or "").lower()
    text = " ".join(str(x) for x in (key, c.get("version_string", ""), archive.firmware or "")).lower()
    fam = fwfamily.by_info(archive.firmware or c.get("version_string", "") or "")
    if fam is not None and fam.layout:              # (Saadet, DUELL, Tessera …: a layout of their own, no twin)
        return fam.key
    for name in ("melodee", "skiff", "jiant", "coralflower", "choralroot", "sloop"):
        if name in text:
            return name
    ids = [o["id"] for o in archive.objects]
    if ids == SKIFF_BACKUP_IDS:
        return "skiff"
    from . import backup
    if backup.is_coralflower(ids):                  # (CoralFlower's own page writes its INFO; the inventory tells too)
        return "coralflower"
    if backup.is_choralroot(ids):                   # (ChoralRoot's installer writes its INFO; the loop slots tell too)
        return "choralroot"
    if ids in (JIANT_BACKUP_IDS, JIANT_BACKUP_IDS_6):
        return "jiant"
    if backup.is_felucca(ids, text):                # (Felucca's own editor writes "FELUCCA v1.8.1"; 13 objects since 1.0.3)
        return "felucca"
    return "felucca" if "felucca" in text else ""


def felucca_fork_note(device_key: str, identity: str = "", twin_identity: str = "") -> str:
    """the Felucca twin for an FM-1 that may not run Felucca's own release: a fork chosen for it ("felucca-mpe", the
    catalog's keys), or a package identity other than the twin's (FM-1_900: a development build of Felucca – or a fork
    that answers INFO like Felucca; Felucca's releases are FM-1_9XY). -> warning, '' when none"""
    k = (device_key or "").lower()
    ident = (identity or "").removeprefix("ota-")
    fork = k.startswith("felucca") and k != "felucca"
    other = bool(ident and twin_identity and ident != twin_identity)
    if not fork and not other:
        return ""
    return _("This FM-1 may run a fork of Felucca or another build of it ({detail}); the studio runs Felucca's own "
             "code – sound and functions may differ, and the FM-1 checks every part written back.").format(
        detail=k if fork else _("identity {device}, the twin's {twin}").format(device=ident, twin=twin_identity))


# ======================================================================= Backends
class TwinBackend:
    """Where a twin runs. All methods can be called from any thread and block until the result.

    Required for a backend (including a future fm1-emu backend):
      start(flash|None) -> info dict {version, fs, flash_size, ...}   (power on, with this flash)
      call(op, **args) -> dict     commands of twin-host.js: midi(data), press(label), transport_start(how),
                                   project_load(slot), project_used, transport, info, frame, run(ms), reset
      get_flash() -> bytes / set_flash(bytes)    (power on with new flash)
      render_open(params) / render(path, params) -> dict / render_close() / render_cancel()
                                                 (offline, in a separate instance; one snapshot per render_open,
                                                 every render pass starts from it; writes PCM to path)
      set_audio(on)                              (real-time sound)
      on_midi: Callable[[list[int]], None]       (everything the device sends over USB MIDI)
      close()
    """
    build: TwinBuild
    on_midi: Callable[[list[int]], None] | None = None

    def start(self, flash: bytes | None = None) -> dict:
        raise NotImplementedError

    def call(self, op: str, **args) -> dict:
        raise NotImplementedError

    def get_flash(self) -> bytes:
        return self.call("flash_get")["flash"]

    def set_flash(self, flash: bytes) -> dict:
        return self.call("flash_set", flash=flash)

    def render_open(self, params: dict) -> None:
        """take ONE snapshot of the twin (params "source": "live" = its RAM as it is now, "saved" = powered on from
        its flash; "settle_ms"): every following render() pass starts from exactly this state, until render_close()"""
        raise NotImplementedError

    def render(self, path: Path, params: dict) -> dict:
        """one pass from the snapshot of render_open (PCM to path)"""
        raise NotImplementedError

    def render_close(self) -> None:
        """drop the snapshot (and the render instance)"""

    def render_cancel(self) -> None:
        """stop a running render pass at once (from any thread): its render() raises StudioError"""

    def set_audio(self, on: bool) -> None:
        raise NotImplementedError

    def set_clock(self, run: bool) -> None:
        """The twin's clock (worker command 'clock'): False stops device time as long as no sound drives it
        (saves CPU time when the studio is not visible and nothing is playing)."""
        self.call("clock", run=bool(run))

    def post(self, op: str, **args) -> None:
        """Command without waiting for the reply (notes from the MIDI keyboard). Default: like call."""
        self.call(op, **args)

    def close(self) -> None:
        pass

    def _midi_out(self, msgs):
        fn = self.on_midi
        if fn:
            for m in msgs:
                try:
                    fn([int(x) & 0xFF for x in m])
                except Exception:                    # noqa: BLE001 – never kill the reader thread
                    pass


def _request(i: int, op: str, args: dict) -> dict:
    """a command for the twin host: {"id": request number, "op": …, arguments}. An argument that is itself called
    "id" (the host's "encoder" needs one) travels as "arg_id" – it used to overwrite the request number, and the call
    then waited 60 s for an answer that could not be matched."""
    args = dict(args)
    if "id" in args:
        args["arg_id"] = args.pop("id")
    return {**args, "id": i, "op": op}


def _b64(b: bytes) -> dict:
    return {"b64": base64.b64encode(bytes(b)).decode()}


def _unb64(v):
    return base64.b64decode(v["b64"]) if isinstance(v, dict) and "b64" in v else v


class NodeBackend(TwinBackend):
    """Twin in node (tests/studio_node_host.mjs) – for tests and development without QtWebEngine. Not for the
    app's runtime (there is no node there)."""

    def __init__(self, build: TwinBuild, node: str | None = None, script: Path | None = None):
        self.build = build
        self.node = node or shutil.which("node") or "/opt/node22/bin/node"
        self.script = script or Path(__file__).resolve().parents[1] / "tests" / "studio_node_host.mjs"
        self.p = None
        self._id = 0
        self._lock = threading.Lock()
        self._wait: dict[int, queue.Queue] = {}
        self._ready = threading.Event()

    def start(self, flash: bytes | None = None) -> dict:
        self.p = subprocess.Popen([self.node, str(self.script)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, bufsize=1)
        threading.Thread(target=self._reader, daemon=True).start()
        if not self._ready.wait(20):
            raise StudioError(_("node twin does not start"))
        args = {"wasm_path": str(self.build.wasm)}
        if flash:
            args["flash"] = _b64(flash)
        return self.call("boot", **args)

    def _reader(self):
        for line in self.p.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("ev") == "ready":
                self._ready.set()
            elif msg.get("ev") == "midi":
                self._midi_out(msg["data"])
            elif "id" in msg:
                q = self._wait.get(msg["id"])
                if q:
                    q.put(msg)

    def call(self, op: str, timeout: float = 60, **args) -> dict:
        if not self.p or self.p.poll() is not None:
            raise StudioError(_("Twin is not running"))
        for k in ("flash", "memory"):
            if isinstance(args.get(k), (bytes, bytearray)):
                args[k] = _b64(args[k])
        with self._lock:
            self._id += 1
            i = self._id
            q: queue.Queue = queue.Queue()
            self._wait[i] = q
            self.p.stdin.write(json.dumps(_request(i, op, args)) + "\n")
            self.p.stdin.flush()
        try:
            r = q.get(timeout=timeout)
        except queue.Empty:
            raise StudioError(_("Twin does not respond ({operation})").format(operation=op))
        finally:
            self._wait.pop(i, None)
        if not r.get("ok"):
            raise StudioError(r.get("error", _("Error in the twin")))
        return {k: _unb64(v) for k, v in r.items()}

    def render_open(self, params: dict) -> None:
        self.call("render_open", timeout=120, **params)

    def render(self, path: Path, params: dict) -> dict:
        return self.call("render", timeout=3600, path=str(path), **params)

    def render_close(self) -> None:
        with contextlib.suppress(StudioError):
            self.call("render_close")

    def render_cancel(self) -> None:
        with contextlib.suppress(Exception), self._lock:      # (handled at once, not queued behind the render)
            self.p.stdin.write(json.dumps({"id": 0, "op": "render_cancel"}) + "\n")
            self.p.stdin.flush()

    def set_audio(self, on: bool) -> None:
        if on:
            raise StudioError(_("node twin has no audio output"))

    def close(self):
        if self.p:
            with contextlib.suppress(Exception):
                self.p.stdin.close()
                self.p.terminate()
                self.p.wait(3)
            self.p = None


# ======================================================================= transport for Link
class StudioTransport(Transport):
    """``transport.Transport`` over a twin: send() feeds the message(s) in via the firmware's USB MIDI path;
    everything the twin sends goes to ``receiver`` – like a real FM-1 on USB."""

    twin = True                                     # (x0xbk: the twin takes a restore's image on its side of the cable)

    def __init__(self, backend: TwinBackend):
        self.backend = backend
        self._closed = False
        # several lines on one twin (the studio itself and the suite's virtual device): each gets everything
        sinks = getattr(backend, "_sinks", None)
        if sinks is None:
            sinks = backend._sinks = []
            backend.on_midi = lambda d, s=sinks: [fn(d) for fn in list(s)]
        sinks.append(self._from_twin)

    def _from_twin(self, data):
        r = self.receiver
        if r is not None:
            r(data)

    def send(self, data):
        if self._closed:
            raise LinkError(_("Studio closed"))
        try:
            self.backend.call("midi", data=[int(x) & 0xFF for x in data])
        except StudioError as e:
            raise LinkError(str(e))

    def close(self):
        self._closed = True
        sinks = getattr(self.backend, "_sinks", None)
        if sinks and self._from_twin in sinks:
            sinks.remove(self._from_twin)

    @property
    def alive(self):
        return not self._closed


# ======================================================================= WAV
def wav_header(frames: int, fmt: str = "f32", fs: int = FS, channels: int = 2) -> bytes:
    """RIFF header: fmt "f32" = IEEE float 32 bit (without WAVE_FORMAT_EXTENSIBLE, format 3), "s24" = PCM 24 bit."""
    bits, tag = (32, 3) if fmt == "f32" else (24, 1)
    block = channels * bits // 8
    data = frames * block
    fmt_chunk = struct.pack("<HHIIHH", tag, channels, fs, fs * block, block, bits)
    extra = b""
    if tag == 3:                                     # float: fact chunk (mandatory according to the specification)
        fmt_chunk += struct.pack("<H", 0)
        extra = b"fact" + struct.pack("<II", 4, frames)
    return (b"RIFF" + struct.pack("<I", 4 + 8 + len(fmt_chunk) + len(extra) + 8 + data) + b"WAVE" +
            b"fmt " + struct.pack("<I", len(fmt_chunk)) + fmt_chunk + extra + b"data" + struct.pack("<I", data))


def finish_wav(raw: Path, out: Path, frames: int, fmt: str, fs: int = FS):
    """raw PCM data (raw) -> WAV file out (written whole, then renamed)."""
    tmp = out.with_suffix(out.suffix + ".tmp")
    with open(tmp, "wb") as f, open(raw, "rb") as r:
        f.write(wav_header(frames, fmt, fs))
        shutil.copyfileobj(r, f, 1 << 20)
    tmp.replace(out)
    raw.unlink(missing_ok=True)


def stem_path(path: Path, k: int) -> Path:
    """the WAV of track k (0-based) next to the mix: song.wav -> song_track1.wav"""
    path = Path(path)
    return path.with_name(f"{path.stem}_track{k + 1}{path.suffix}")


def free_export_path(path: Path, stems: int = 0) -> Path:
    """a name for an export that overwrites nothing: path itself if neither it nor any of its stems' files exists,
    else song_2.wav, song_3.wav … (the first number that is free for the mix and all stems)"""
    path = Path(path)

    def taken(p):
        return p.exists() or any(stem_path(p, k).exists() for k in range(stems))
    if not taken(path):
        return path
    for i in range(2, 10000):
        q = path.with_name(f"{path.stem}_{i}{path.suffix}")
        if not taken(q):
            return q
    raise StudioError(_("No free file name found for {name}").format(name=path.name))


@dataclass
class RenderResult:
    path: Path
    seconds: float
    frames: int
    ended: bool                      # until_end: the song has played to the end
    peak: float
    stems: dict[int, Path] = field(default_factory=dict)   # track (0..3, Skiff 0..5) -> WAV
    started: bool = True             # until_end: the transport did start (False: nothing to play, ended early)


# ======================================================================= Studio
class Studio:
    def __init__(self, backend: TwinBackend, warning: str = ""):
        self.backend = backend
        self.build = backend.build
        self.warning = warning                       # the chosen build does not match exactly (pick_build)
        self.wanted = ""                             # … and the version that was asked for (the warning names it)
        self.info: dict = {}
        self.rejected: list[int] = []                # backup parts the twin rejected while loading
        self.last_write: dict = {"written": [], "unchanged": []}   # what the last write_to_device did
        self._render_cancelled = False
        self.transport = StudioTransport(backend)
        self.link = Link(self.transport)

    # ------------------------------------------------------------- creating
    @classmethod
    def create(cls, firmware: str = "melodee", version: str = "", backend: str | type = "webengine",
               flash: bytes | None = None, **kw) -> "Studio":
        """Start a twin of the requested (or nearest) version. backend: "webengine" | "node" | class."""
        build, _exact, warning = pick_build(firmware, version)
        if backend == "node":
            be = NodeBackend(build, **kw)
        elif backend == "webengine":
            be = WebEngineBackend(build, **kw)
        else:
            be = backend(build, **kw)
        st = cls(be, warning)
        st.wanted = fw_version(firmware, version) if warning else ""
        st.info = be.start(flash)
        return st

    @classmethod
    def for_backup(cls, archive, **kw) -> "Studio":
        """Twin of the backup's firmware in the version it was made with (otherwise the nearest, with a warning)."""
        archive = _archive(archive)
        fw = backup_firmware(archive)
        if fw == "melodee2":                            # (Melodee 2's storage format: no twin reads it)
            from . import melodee2
            raise StudioError(melodee2.STUDIO_REFUSED)
        st = cls.create(firmware=fw if fw in FIRMWARES else "melodee", version=backup_version(archive), **kw)
        st.open_from_backup(archive)
        return st

    def close(self):
        with contextlib.suppress(Exception):
            self.link.close()
        self.backend.close()

    # ------------------------------------------------------------- state
    def open_from_backup(self, src, progress: Callable[[int, int], None] | None = None, tolerant: bool = False):
        """Load a complete backup (file, JSON text/bytes, dict or backup.Archive) into the twin – via the
        firmware's backup protocol (backup.restore), i.e. exactly as onto a real FM-1. -> Archive
        tolerant=True: parts the firmware rejects (different version, damaged) are skipped instead of
        aborting; their IDs are then in ``self.rejected`` (the twin keeps its own state there)."""
        from . import backup
        if no_backup(self.build.firmware):
            raise _no_backup_error(self.build.firmware)
        archive = _archive(src)
        self.stop()
        self.rejected = []
        if self._fm1open or getattr(archive, "fm1open", False):
            if self._fm1open != bool(getattr(archive, "fm1open", False)):
                raise StudioError(_("This backup does not fit the {firmware} twin.").format(firmware=self.firmware_name))
            self.rejected = self._fm1open_restore(self.link, archive, progress, tolerant)
            self.info = self.backend.call("info")
            return archive
        if tolerant:
            self.rejected = restore_tolerant(self.link, archive, progress, self.build.firmware)
        else:
            backup.restore(self.link, archive, progress, firmware_key=self.build.firmware)
        if FIRMWARES.get(self.build.firmware, {}).get("restart"):
            self.info = self.backend.call("reset")      # (CoralFlower reads a restore at its next start: a power cycle)
        else:
            self.info = self.backend.call("info")
        return archive

    def open_from_device(self, link, progress: Callable[[int, int], None] | None = None, note: str = "",
                         tolerant: bool = False):
        """Read a backup from the real FM-1 and load it into the twin. -> (Archive, VersionCheck)"""
        from . import backup
        if no_backup(self.build.firmware):
            raise _no_backup_error(self.build.firmware)
        dev = self.device_version(link)
        f = backup.capture(link, dev, progress, companion={"firmware": self.build.firmware, "firmware_version": dev,
                                                           "version_string": dev, "note": note, "kind": "studio",
                                                           "app": "FM-1 Companion"})
        archive = backup.read(f)
        self.open_from_backup(archive, tolerant=tolerant)
        return archive, self.check_versions(device=dev)

    def backup(self, progress=None):
        """Backup of the twin (web editor format) -> backup.Archive"""
        from . import backup
        if no_backup(self.build.firmware):
            raise _no_backup_error(self.build.firmware)
        self.stop()
        f = backup.capture(self.link, self.build.version, progress,
                           companion={"firmware": self.build.firmware, "firmware_version": self.build.version,
                                      "version_string": self.info_name + " " + self.build.version, "kind": "studio",
                                      "device": "Studio", "app": "FM-1 Companion"})
        return backup.read(f)

    def write_to_device(self, link, progress=None, force: bool = False, settings: bool = True,
                        exclude=(), unchanged: dict | None = None):
        """Write the twin's state to the real FM-1 (backup.restore). Different firmware version on the device:
        StudioError, unless force=True (JIANT across its 8-song/6-song change: always refused). settings=False: the
        "settings" object (1) stays on the device as it is; exclude: further object IDs that are not written (e.g.
        ``self.rejected``). unchanged: ``object_digests()`` of this twin right after it was loaded from this very FM-1 –
        parts the twin still holds exactly like that were not touched in the studio and are not written again (the
        FM-1 keeps its own). What happened is in ``self.last_write`` ({"written": [ids], "unchanged": [ids]}).
        -> Archive"""
        from . import backup
        if no_backup(self.build.firmware):
            raise _no_backup_error(self.build.firmware)
        self.last_write = {"written": [], "unchanged": []}
        from . import melodee2
        dev = self.device_version(link)
        if self.build.firmware == "melodee" and melodee2.tag_is_2(dev) and melodee2.is_2(_info_text(link)):
            # (Melodee 2, a beta with a new storage format: the 1.6 twin never writes to it – not with force either)
            raise StudioError(melodee2.STUDIO_REFUSED + " " + _("Nothing written."))
        vc = self.check_versions(device=dev)
        if not vc.ok and not force:
            raise StudioError(_("{message} Nothing written.").format(message=vc.message))
        if self.build.firmware == "jiant" and _jiant_songs(link) != _jiant_songs(self.link):
            raise StudioError(JIANT_SONGS_REFUSAL + " " + _("Nothing written."))
        archive = self.backup()
        skip = set(exclude)
        if self.build.firmware == "jiant" and any(64 <= i <= 71 for i in skip):
            skip.add(10)                            # (songs 7/8 stay the device's: so does the index that lists them)
        same = set()
        if unchanged:
            same = {o["id"] for o in archive.objects
                    if unchanged.get(str(o["id"])) == _digest(o["bytes"])} - skip
        todo = [o["id"] for o in archive.objects if o["id"] not in skip | same]
        self.last_write["unchanged"] = sorted(same)
        self.last_write["planned"] = list(todo)     # (for the text after a failure: backup.written_text)
        if self._fm1open:                           # (FM1 Open: its own protocol; no settings object)
            from . import fm1openbk
            if todo:
                try:
                    fm1openbk.restore(link, archive.file, progress, ids=todo)
                except fm1openbk.FM1OpenBackupError as e:
                    err = StudioError(str(e))
                    for k in ("written", "unclear", "unclear_sample"):    # (what is on the FM-1 now, as the backup layer says)
                        if getattr(e, k, None) is not None:
                            setattr(err, k, getattr(e, k))
                    raise err from e
            self.last_write["written"] = todo
            return archive
        sid = FIRMWARES.get(self.build.firmware, {}).get("settings_id", 1)    # (LOOM-8: None, no settings object)
        if not settings and sid is not None:
            skip.add(sid)
            todo = [i for i in todo if i != sid]
            self.last_write["planned"] = list(todo)
        skip |= same
        if not todo:                                # (nothing differs: the FM-1 is not touched – nor asked to confirm)
            return archive
        if skip and archive.image:                  # (X0X, LOOM-8 take an image whole: the device's own parts in it)
            from . import x0xbk
            dev = {o["id"]: o["bytes"] for o in backup.read(backup.capture(
                link, self.device_version(link), firmware_key=archive.image)).objects}
            image = x0xbk.build([(o["id"], dev.get(o["id"], b"") if o["id"] in skip else o["bytes"])
                                 for o in archive.objects], profile=x0xbk.profile_of(archive.file))
            backup.restore(link, backup.read(x0xbk.to_file(image, archive.firmware, archive.companion)), progress,
                           firmware_key=archive.image)
        elif skip:
            backup.restore_selected(link, archive, todo, progress)
        else:                                       # (no hint: the device's INFO picks the protocol, so another
            # firmware's FM-1 refuses at once instead of timing out. An image firmware is named: LOOM-8 has no INFO
            # name the backup layer knows, and without the hint every write back to a LOOM-8 was refused)
            backup.restore(link, archive, progress, firmware_key=archive.image)
        self.last_write["written"] = todo
        return archive

    def object_digests(self) -> dict[str, str]:
        """{object id (as text): SHA-256} of the twin's backup objects as they are now – taken right after a fetch
        from the FM-1, it lets write_to_device(unchanged=…) leave alone what was not touched in the studio"""
        return {str(o["id"]): _digest(o["bytes"]) for o in self.backup().objects}

    @property
    def firmware_name(self) -> str:
        """"Melodee", "Skiff" …"""
        return firmware_name(self.build.firmware)

    @property
    def _fm1open(self) -> bool:
        return FIRMWARES.get(self.build.firmware, {}).get("backup") == "fm1open"

    def device_version(self, link) -> str:
        """the connected device's firmware version: editor INFO; FM1 Open (no INFO): its package identity's release;
        "" for another firmware without an editor (FIRMWARES "editor" False, LOOM-8: nothing to ask)"""
        if self._fm1open:
            from . import fm1openbk
            return fm1openbk.device_version(link)
        return device_version(link) if FIRMWARES.get(self.build.firmware, {}).get("editor", True) else ""

    @staticmethod
    def _fm1open_restore(link, archive, progress, tolerant: bool) -> list[int]:
        from . import fm1openbk
        if not getattr(archive, "fm1open", False):
            raise StudioError(_("The FM1 Open twin can only load FM1 Open backups."))
        try:
            return fm1openbk.restore(link, archive.file, progress, tolerant=tolerant)
        except fm1openbk.FM1OpenBackupError as e:
            raise StudioError(str(e))

    @property
    def info_name(self) -> str:
        """what the firmware's editor INFO says before its version ("MELODEE", Skiff's "FELUCCA")"""
        return FIRMWARES.get(self.build.firmware, {}).get("info") or self.build.firmware.upper()

    @property
    def tracks(self) -> int:
        """the firmware's tracks (Melodee 4, Skiff 6): the stems of a render"""
        return int(self.build.manifest.get("tracks") or FIRMWARES.get(self.build.firmware, {}).get("tracks", 4))

    @property
    def project_slots(self) -> int:
        """the firmware's project slots (Melodee 32, Skiff 4: A..D)"""
        return int(self.build.manifest.get("projects") or FIRMWARES.get(self.build.firmware, {}).get("projects", 32))

    def flash(self) -> bytes:
        return bytes(self.backend.get_flash())

    def flash_sum(self) -> int:
        """short checksum of the flash (detects changes without transferring 1 MB)."""
        return int(self.backend.call("flash_sum")["sum"])

    def set_flash(self, flash: bytes) -> dict:
        """power on again with this flash (undo/restore)."""
        self.info = self.backend.set_flash(bytes(flash))
        return self.info

    def set_clock(self, run: bool):
        self.backend.set_clock(run)

    def save_state(self, path: Path | None = None, profile=None, note: str = "") -> Path:
        """The twin's whole flash (everything an FM-1 keeps) as a file. Without path: in the app's data folder
        with the device profile (``state_path(profile)``). Unsaved changes in RAM (the running project)
        are not included – as on the device; save first if needed (editor PROJECT save)."""
        path = Path(path) if path else state_path(profile)
        path.parent.mkdir(parents=True, exist_ok=True)
        meta = {"format": "fm1-studio-state", "version": 1, "firmware": self.build.firmware,
                "firmware_version": self.build.version, "identity": self.build.identity,
                "created": dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z"), "note": note,
                "abi": STUDIO_ABI}
        tmp = path.with_suffix(path.suffix + ".part")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("studio.json", json.dumps(meta, indent=1, ensure_ascii=False))
            z.writestr("flash.bin", self.flash())
        tmp.replace(path)
        return path

    def load_state(self, path: Path | None = None, profile=None) -> dict:
        """Load a saved state: the twin restarts with this flash. -> metadata (with warning)"""
        meta, flash = read_state(Path(path) if path else state_path(profile))
        if meta.get("firmware", self.build.firmware) != self.build.firmware:
            raise StudioError(_("This studio state belongs to {state}, not to the {twin} twin.").format(
                state=firmware_name(meta.get("firmware", "")), twin=self.firmware_name))
        self.info = self.backend.set_flash(flash)
        vc = check_versions(self.build.version, backup=meta.get("firmware_version", ""), firmware=self.firmware_name)
        meta["warning"] = vc.message
        return meta

    def power_cycle(self) -> dict:
        """Power off and on (RAM gone, flash stays) – like on the device."""
        self.info = self.backend.call("reset")
        return self.info

    # ------------------------------------------------------------- playing
    def play(self, how: str = "play") -> dict:
        """how "play": the PLAY key (from the start); "song": the song chain from row 1."""
        return self.backend.call("transport_start", how=how)["transport"]

    def stop(self) -> dict:
        return self.backend.call("transport_start", how="stop")["transport"]

    def transport_state(self) -> dict:
        return self.backend.call("transport")

    def press(self, label: str):
        return self.backend.call("press", label=B[label.upper()])

    def load_project(self, slot: int) -> int:
        """Load project slot (Melodee 0..31 = project 1..32, Skiff 0..3 = A..D), like the PROJECT page.
        -> 0 ok, 1 empty, 2 stop first"""
        return self.backend.call("project_load", slot=int(slot))["rc"]

    def projects(self) -> list[int]:
        return self.backend.call("project_used")["used"]

    def start_audio(self):
        self.backend.set_audio(True)

    def stop_audio(self):
        self.backend.set_audio(False)

    def note(self, note: int, velocity: int = 100, channel: int = 0):
        self.link.send_midi([(0x90 if velocity else 0x80) | channel, note & 127, velocity & 127])

    def play_midi(self, data):
        """Channel message (MIDI keyboard) into the twin, without waiting for it."""
        self.backend.post("midi", data=[int(x) & 0xFF for x in data])

    # ------------------------------------------------------------- rendering
    def render_wav(self, path, seconds: float | None = None, until_end: bool = False, stems: bool = False,
                   start: str = "play", source: str = "live", fmt: str = "f32", max_seconds: float = 900,
                   tail_seconds: float = 2.0, project: int | None = None,
                   progress: Callable[[int, int], None] | None = None) -> RenderResult:
        """Render offline (separate instance, faster than real time; the running twin stays untouched).
        source "live": from the current RAM state (including unsaved), "saved": freshly powered on from the flash.
        start "play" (PLAY from the start) | "song" (song chain) | "none" (as it is currently running).
        seconds OR until_end (until the transport stops, plus tail_seconds; at most max_seconds; a twin whose
        transport never starts ends after a few seconds: RenderResult.started False).
        stems=True: additionally one WAV per track (Melodee 1..4, Skiff 1..6; <name>_track1.wav …, stem_path): the
        same playback with all other tracks muted (TRACK_MIX), i.e. the track with its share of the shared effects.
        ONE snapshot of the twin is taken for the whole export; the mix and every stem start from exactly this state,
        so they are aligned to the sample (before, each pass took its own snapshot of the running twin).
        fmt "f32" (32-bit float) or "s24" (24-bit PCM). 44.1 kHz stereo like the device.
        progress(finished passes, all passes): one pass for the mix and one per stem.
        The files appear under their names only when every pass is done (before that: <name>.part); a failed or
        cancelled export (cancel_render -> StudioCancelled) leaves nothing behind and no existing file changed."""
        if not seconds and not until_end:
            raise StudioError(_("Duration missing (seconds or until_end)"))
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        params = {"seconds": seconds or 0, "until_end": bool(until_end), "max_seconds": max_seconds,
                  "tail_seconds": tail_seconds, "start": start, "format": fmt}
        if project is not None:
            params["project"] = int(project)
        n = self.tracks
        passes = 1 + n if stems else 1
        self._render_cancelled = False
        made: list[tuple[Path, Path]] = []                 # (finished .part, final name)
        try:
            self.backend.render_open({"source": source, "settle_ms": 0 if source == "live" and project is None else 300})
            if progress:
                progress(0, passes)
            r = self._render_one(path, params, made)
            res = RenderResult(path, r["seconds"], r["frames"], bool(r.get("ended")), r.get("peak", 0.0),
                               started=bool(r.get("started", True)))
            if progress:
                progress(1, passes)
            if stems:
                if until_end:                                  # all stems as long as the mix
                    params.update(until_end=False, seconds=r["frames"] / FS)
                for k in range(n):
                    p = stem_path(path, k)
                    self._render_one(p, {**params, "mutes": [j != k for j in range(n)]}, made)
                    res.stems[k] = p
                    if progress:
                        progress(2 + k, passes)
            if self._render_cancelled:
                raise StudioCancelled(_("Export cancelled."))
            for part, final in made:
                part.replace(final)
            made.clear()
            return res
        except StudioError as e:
            if self._render_cancelled and not isinstance(e, StudioCancelled):
                raise StudioCancelled(_("Export cancelled.")) from e
            raise
        finally:
            with contextlib.suppress(Exception):
                self.backend.render_close()
            for part, final in made:                           # failed or cancelled: nothing of it stays
                part.unlink(missing_ok=True)
            for q in [path] + [stem_path(path, k) for k in range(n)]:
                q.with_suffix(q.suffix + ".raw").unlink(missing_ok=True)
                if made:
                    q.with_suffix(q.suffix + ".part").unlink(missing_ok=True)

    def cancel_render(self) -> None:
        """stop a running render_wav (from any thread): it raises StudioCancelled and removes what it had written"""
        self._render_cancelled = True
        with contextlib.suppress(Exception):
            self.backend.render_cancel()

    def _render_one(self, path: Path, params: dict, made: list) -> dict:
        if self._render_cancelled:
            raise StudioCancelled(_("Export cancelled."))
        raw = path.with_suffix(path.suffix + ".raw")
        part = path.with_suffix(path.suffix + ".part")
        made.append((part, path))
        r = self.backend.render(raw, params)
        finish_wav(raw, part, int(r["frames"]), params["format"], int(r.get("fs", FS)))
        return r

    # ------------------------------------------------------------- versions
    def version_info(self) -> dict:
        return {"firmware": self.build.firmware, "version": self.build.version, "identity": self.build.identity,
                "reported": self.info.get("version", ""), "commit": self.build.manifest.get("commit", ""),
                "built": self.build.manifest.get("build_date", ""), "warning": self.warning}

    def check_versions(self, device: str = "", backup: str = "", link=None, archive=None) -> VersionCheck:
        if link is not None and not device:
            device = self.device_version(link)
        if archive is not None and not backup:
            backup = backup_version(_archive(archive))
        return check_versions(self.build.version, device, backup, self.firmware_name)


def restore_tolerant(link, archive, progress=None, firmware_key: str = "melodee") -> list[int]:
    """Load a backup part by part (projects/banks, then settings, the running music last – like
    backup.restore); skip parts the firmware rejects. -> rejected object IDs"""
    from . import backup
    if FIRMWARES.get(firmware_key, {}).get("backup") == "fm1open" or archive.fm1open:
        return Studio._fm1open_restore(link, archive, progress, True)
    proto, info = backup._match(link, archive, firmware_key)
    if archive.image:                                  # (X0X, LOOM-8 take the image whole: refused, nothing changes)
        from . import x0xbk
        x0xbk.restore(link, archive.file, progress)
        return []
    if archive.sloop:
        if proto == backup.SLOOP and FIRMWARES.get(firmware_key, {}).get("backup") == "sloop":
            from . import sloopbk                      # (SLOOP and KARMA: SLOOP's protocol and file, part by part)
            return sloopbk.restore_tolerant(link, archive.file, progress, info)
        raise StudioError(_("The {firmware} twin cannot load SLOOP backups.").format(
            firmware=firmware_name(firmware_key)))
    sup_order = [o.id for o in backup.parse_manifest(link.request(Cmd.BACKUP_LIST, [], timeout=3.0, retries=0))]
    sup = set(sup_order)
    objs = archive.objects
    order = objs[2:] + objs[1:2] + objs[0:1]
    jiant = backup.is_jiant(sup_order) or backup.is_jiant(o["id"] for o in objs)
    coral = backup.is_coralflower(sup_order) or archive.coralflower
    choral = backup.is_choralroot(sup_order) or archive.choralroot
    samples = FIRMWARES.get(firmware_key, {}).get("samples", False)   # (a twin with the sample slots: Skiff, Felucca)
    todo = [o for o in order if o["id"] in sup and (samples or not backup.is_sample(o["id"], jiant, coral, choral))]
    total = sum(o["size"] for o in todo) or 1
    done = 0
    rejected = [o["id"] for o in objs if o["id"] not in sup and o["size"]]
    for o in todo:
        try:
            if backup.is_sample(o["id"], jiant, coral, choral):   # (SMP_BEGIN / WRITE / END, as backup.restore; an empty one erased)
                backup._restore_sample(link, o["id"] - 32, o["bytes"], lambda n: None)
            else:
                backup.write_object(link, o["id"], o["bytes"], None, backup.FELUCCA)
        except (backup.BackupError, LinkError):
            rejected.append(o["id"])
        done += o["size"]
        if progress:
            progress(done, total)
    return rejected


def _digest(data: bytes) -> str:
    return hashlib.sha256(bytes(data)).hexdigest()


# JIANT FM kept 8 songs up to V10.6o and keeps 6 from V10.6p on (JIANT_BACKUP_IDS / _6): a newer twin converts the song
# index and the running music when it loads an 8-song backup, and writing that back would rewrite an older FM-1's
# music in a form nobody has confirmed it reads (and the other way round) – refused, also for experts
JIANT_SONGS_REFUSAL = N_(
    "The twin and your FM-1 run JIANT FM versions that store their songs differently (8 songs up to V10.6o, 6 songs "
    "from V10.6p on). The twin's music cannot be written to this FM-1 – not with the expert option either. Install the "
    "twin's JIANT FM version on the FM-1, or fetch from the FM-1 with a matching twin.")


def _jiant_songs(link) -> int:
    """how many songs this JIANT FM keeps (its backup inventory: the sections 40..71 = 8 songs, 40..63 = 6)"""
    from . import backup
    ids = {o.id for o in backup.parse_manifest(link.request(Cmd.BACKUP_LIST, [], timeout=3.0, retries=0))}
    return 8 if 64 in ids else 6


def jiant_songs_differ(a: str, b: str) -> bool:
    """do two JIANT FM version strings lie on different sides of the 8-song/6-song change (V10.6p)? For the dialog,
    before anything is asked of the device; write_to_device asks the FM-1 itself (_jiant_songs)."""
    if not jiant_version(a) or not jiant_version(b):
        return False
    edge = jiant_version_key("V10.6p")
    return (jiant_version_key(a) >= edge) != (jiant_version_key(b) >= edge)


def _archive(src):
    from . import backup
    if isinstance(src, backup.Archive):
        return src
    if isinstance(src, (str, Path)) and not str(src).lstrip().startswith("{"):
        return backup.load_file(Path(src))
    return backup.read(src)


def state_path(profile=None) -> Path:
    """app data folder/studio/<device profile>/Studio-Stand.fm1studio"""
    from . import config
    from .devices import safe_folder_name
    name = getattr(profile, "folder_name", None) or (safe_folder_name(profile) if isinstance(profile, str) else "Studio")
    return config.DATA_DIR / "studio" / name / STATE_NAME


FLASH_SIZE = 0x100000
STATE_META_MAX = 1 << 20


def read_state(path: Path) -> tuple[dict, bytes]:
    """a studio state file -> (metadata, flash). The sizes are checked in the zip's directory before anything is
    unpacked (a prepared file of 1.6 MB could otherwise expand to gigabytes in memory): flash.bin must have exactly
    the flash's size, studio.json at most 1 MB; what is read is counted again."""
    try:
        with zipfile.ZipFile(path) as z:
            mi, fi = z.getinfo("studio.json"), z.getinfo("flash.bin")
            if mi.file_size > STATE_META_MAX or fi.file_size != FLASH_SIZE:
                raise StudioError(_("{name} is not a valid studio state").format(name=path.name))
            with z.open(mi) as f:
                raw = f.read(STATE_META_MAX + 1)
            with z.open(fi) as f:
                flash = f.read(FLASH_SIZE + 1)
            if len(raw) > STATE_META_MAX:
                raise StudioError(_("{name} is not a valid studio state").format(name=path.name))
            meta = json.loads(raw)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        raise StudioError(_("Not a studio state: {name} ({error})").format(name=path.name, error=str(e)[:200]))
    if not isinstance(meta, dict) or meta.get("format") != "fm1-studio-state" or len(flash) != FLASH_SIZE:
        raise StudioError(_("{name} is not a valid studio state").format(name=path.name))
    return meta, flash


# ======================================================================= QtWebEngine
class WebEngineBackend(TwinBackend):
    """Twin in QtWebEngine: page sims/_studio/studio.html (the app's local server), twin in a web worker,
    sound via AudioWorklet (Chromium -> PipeWire default output), offline rendering in a second worker; PCM and
    flash go to Python via the local server (POST). Needs a running QApplication; calls from the GUI
    thread wait with a local event loop, from other threads they block."""

    def __init__(self, build: TwinBuild, server=None, page=None, clock: bool = True, on_event=None, on_dead=None):
        self.build = build
        self.on_event = on_event                     # events of the visible control surface (key, undo …)
        self.on_dead = on_dead                       # the page's render process ended (GUI thread)
        self.server = server
        self._own_server = server is None
        self.page = page
        self.clock = clock
        self.bridge = None

    def start(self, flash: bytes | None = None) -> dict:
        from .studio_web import WebTwin
        if self.server is None:
            from .editor_host import LocalServer
            self.server = LocalServer()
        self.web = WebTwin(self.server, self.build, on_midi=self._midi_out, page=self.page)
        self.web.on_event = self.on_event
        self.web.on_dead = self.on_dead
        self.web.load()
        return self.web.call("boot", wasm=self.build.url_path, flash=flash, clock=self.clock, timeout=60)

    def call(self, op: str, timeout: float = 60, **args) -> dict:
        return self.web.call(op, timeout=timeout, **args)

    def render_open(self, params: dict) -> None:
        self.web.call("render_open", timeout=120, **params)

    def render(self, path: Path, params: dict) -> dict:
        return self.web.render(path, params)

    def render_close(self) -> None:
        self.web.post("render_close")

    def render_cancel(self) -> None:
        self.web.post("render_close")

    def set_audio(self, on: bool) -> None:
        self.web.call("audio", on=bool(on), timeout=20)

    def post(self, op: str, **args) -> None:
        self.web.post(op, **args)

    def close(self):
        with contextlib.suppress(Exception):
            self.web.close()
        if self._own_server and self.server is not None:
            with contextlib.suppress(Exception):
                self.server.stop()
