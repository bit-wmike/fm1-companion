# SPDX-License-Identifier: GPL-3.0-only
"""SLOOP 3 in the app's pages: the Firmware+ entry (what it needs, the way onto the FM-1, a backup of the whole
flash in m-bootloader's MIDI MODE), installing SLOOP 3 over MIDI MODE and restoring a SLOOP 3 backup.

The app installs SLOOP 3 itself (install_flow): over m-bootloader's MIDI MODE, offline from the bundled pinned
application area, with the package logic of the author's installer page ported (tools/mbinstall.py) – only on an FM-1
with m-bootloader, after a whole-flash backup read twice in MIDI MODE; without m-bootloader the first step of the
chain is "Install m-bootloader" (download mode, M-Flasher; ui/flash_tools.py). The author's installer page stays
linked as the other way. Restoring a SLOOP 3 backup writes what SLOOP 3's own editor writes (sloop3bk.py).
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QLabel, QPushButton, QVBoxLayout

from .. import sloop3 as S3
from ..i18n import _, ngettext
from .common import DETAIL, confirm, flow_row, fmt_date, fmt_size, icon, show_error

MBOOT_RELEASES = S3.MBOOT_URL + "/releases/latest"


# ------------------------------------------------------------- the hardware ---

def revision(ctx) -> tuple[str, str]:
    """-> ("new" | "old" | "unknown", where the answer comes from: "chip" = read from the flash chip in MIDI MODE,
    "profile" = what is recorded for this device (hardware.py), "" = nothing). The strictest reading wins: "new"
    from either source is "new"; a chip ID that was read and is neither of the two known ones is "unknown" – it
    never loses to a recorded "old"."""
    from .. import hardware
    mb = getattr(ctx, "mboot", None)
    prof = S3.revision_of(getattr(ctx, "profile", None))
    if getattr(ctx, "profile", None) is None:
        # nobody said yet which FM-1 this is: the strictest of the units it may be (a newer one among them: newer)
        revs = [S3.revision_of(c) for c in (getattr(ctx, "unit_candidates", None) or [])]
        prof = hardware.NEW if hardware.NEW in revs else hardware.UNKNOWN
    if mb is not None:
        chip = hardware.revision_of_id(mb.jedec & 0xFFFFFF)
        if chip == hardware.NEW or prof != hardware.NEW:
            return chip, "chip"
    return prof, ("profile" if prof != hardware.UNKNOWN else "")


def midi_mode_state(ctx, port=None) -> str:
    """is this update-mode port m-bootloader's MIDI MODE and not an FM-1 update loader? "yes" (it answered 0x12 with
    MBOOT), "no" (its name, USB ID, device version or handshake answer rule it out – flash/mboot.is_candidate), or
    "unclear": it looks exactly like MIDI MODE but did not answer the question. The active device: what was read
    when it connected, asked once more if that gave nothing; another port: asked now."""
    from ..flash import mboot
    port = port or getattr(ctx, "port", None)
    if port is None or not getattr(port, "update_mode", False):
        return "no"
    active = getattr(ctx, "port", None) is port
    if active and getattr(ctx, "mboot", None) is not None:
        return "yes"
    if not mboot.port_candidate(port, getattr(ctx, "identity", "") if active else ""):
        return "no"
    return "yes" if mboot.identify_port(port) is not None else "unclear"


def _midi_mode_refusal(st: str) -> tuple[str, str]:
    """(title, text) of the refusal for MIDI MODE ("yes") or a port that cannot be told apart from it ("unclear")"""
    if st == "unclear":
        return (_("Cannot tell what is waiting here"),
                _("This FM-1 shows up as “FM-1 Update” – the name of m-bootloader's MIDI MODE –, but it did not "
                  "answer the question who it is. The app cannot tell it apart from MIDI MODE and sends it no "
                  "firmware. Nothing was written.<br><br>If the FM-1 shows m-bootloader's menu or MIDI MODE: "
                  "firmware is installed from there with the installer page of that firmware's author. Otherwise "
                  "unplug the FM-1, switch it off and on, and try again."))
    return (_("m-bootloader's MIDI MODE, not an update mode"),
            _("This FM-1 waits in m-bootloader's MIDI MODE. That is not the update mode of an FM-1 firmware: "
              "m-bootloader answers the same way, but it writes a package differently, and the app has never "
              "been tried with it. The app sends it no firmware. Nothing was written.<br><br>From MIDI MODE, "
              "firmware is installed with the installer page of that firmware's author; the whole flash goes back "
              "with M-Flasher. OCT−, OCT+, PLAY or REC on the FM-1 leave MIDI MODE. “Firmware+” › SLOOP 3 "
              "explains more."))


def install_blocker(ctx) -> tuple[str, str] | None:
    """(title, text) when the app's installer cannot install anything on the active device – it waits in
    m-bootloader's MIDI MODE (or cannot be told apart from it) –, else None. For the state of “Install on active
    FM-1”: sends nothing and asks nothing (what was read when it connected). install_flow refuses the same cases
    again (refuse_in_midi_mode) – the button is the first line, not the only one. A running SLOOP 3 is no blocker
    any more: the plan offers the way through USB download mode for a Felucca-family target (planner.download_route)
    and says why there is none for another one."""
    from ..flash import mboot
    port = getattr(ctx, "port", None)
    if port is None:
        return None
    if not getattr(port, "update_mode", False):
        return None
    if getattr(ctx, "mboot", None) is not None:
        return _midi_mode_refusal("yes")
    if mboot.port_candidate(port, getattr(ctx, "identity", "")):
        return _midi_mode_refusal("unclear")      # (the installer would ask it once more – and refuse either way)
    return None


def refuse_in_midi_mode(parent, ctx, port=None) -> bool:
    """the app's installer must not treat m-bootloader's MIDI MODE as an FM-1 update loader: it answers the same
    handshake and has the same USB ID, but writes a package from 0x4000 to the package's end – not a loader's
    application range – and so over what SLOOP 3 keeps there. True: it is MIDI MODE, or cannot be told apart from
    it; the reason was shown, nothing is sent."""
    st = midi_mode_state(ctx, port)
    if st == "no":
        return False
    show_error(parent, *_midi_mode_refusal(st))
    return True


def bundled_version() -> str:
    """the SLOOP 3 version the app installs (the bundled area's, manifest.json) – the hardware rule is judged for it"""
    try:
        from ..tools.store import Store
        c = Store().bundled(S3.KEY)
        if c is not None and c.version:
            return c.version
    except Exception:  # noqa: BLE001
        pass
    return S3.CHECKED_VERSIONS[-1]


def chip_plan(ctx):
    """the newer-FM-1 part of an installation plan for SLOOP 3 on this device – the app's one rule for it
    (flash/planner.chip_check with hardware.json's rows; blockers for a newer unit, the confirmation "no_logo" when
    the revision is not known)"""
    from .. import firmware
    from ..flash import planner
    rev, _src = revision(ctx)
    t = planner.Target.from_spec(firmware.spec(S3.KEY), tag="v" + bundled_version())
    return planner.chip_check(rev if rev in ("new", "old") else "", t)


def mboot_support(ctx) -> str:
    """hardware.support for the m-bootloader on this FM-1: its version comes from MIDI MODE's answer to 0x12 (outside
    MIDI MODE it is not known: "unknown")"""
    from .. import hardware
    mb = getattr(ctx, "mboot", None)
    return hardware.support("m-bootloader", mb.version if mb is not None else "").status


def flash_copy_refusal(ctx) -> str:
    """why the read-only flash copy is not offered on this device ("" = it is): only in m-bootloader's MIDI MODE
    (0x12 answered). Never by hardware revision or m-bootloader version: reading is harmless, and a whole copy is what
    a user needs before any repair – the newer-unit rule only guards the installer page (which writes)."""
    if getattr(ctx, "mboot", None) is None:
        return _("Only in m-bootloader's MIDI MODE (step 3): the app must see “m-bootloader – MIDI MODE”.")
    return ""


def revision_text(ctx) -> tuple[str, str]:
    """-> (level "bad" | "warn" | "ok", the sentence about this FM-1's hardware revision and SLOOP 3)"""
    from .. import hardware
    rev, src = revision(ctx)
    mb = getattr(ctx, "mboot", None)
    how = (_("Its flash chip says so itself ({chip}).").format(chip=mb.chip) if src == "chip" and mb is not None
           else _("That is what the app knows about this device.") if src else "")
    plan = chip_plan(ctx)
    m_boot = mboot_support(ctx)
    if not plan.blockers and rev == "new" and m_boot == hardware.YES:
        return "ok", _("This FM-1 is a newer unit (flash chip UC25HQ80) with m-bootloader {version}. m-bootloader "
                       "2.4 and SLOOP 3 3.4.0 ran on one such unit, saving included – by its owner's report "
                       "(2026-11-19), outside this app; the app itself has not installed anything on one. Older "
                       "versions of either were not, or not safely, tried on one. {how}").format(
                           version=mb.version, how=how)
    if not plan.blockers and rev == "new" and mb is None:
        return "bad", how + " " + _(
            "<b>This is a newer FM-1.</b> The app offers the installer page for it only in m-bootloader's MIDI "
            "MODE, where it can read m-bootloader's version: 2.4 ran on one such unit (owner's report), older "
            "versions are risky there. The read-only flash copy is offered in MIDI MODE whatever the version.")
    if plan.blockers or (rev == "new" and m_boot != hardware.YES):
        return "bad", " ".join(plan.blockers) + " " + how + " " + _(
            "<b>Do not install m-bootloader or SLOOP 3 on it for now.</b> The app does not offer the installer page "
            "for this device.")
    if "no_logo" in plan.confirmations or (rev != "old" and m_boot != hardware.YES):
        return "warn", " ".join(plan.warnings) + " " + _(
            "Sure sign: M-Flasher shows the FLASH CHIP – <code>0x856014</code> is the earlier one, "
            "<code>0xB36014</code> the newer.")
    return "ok", _("This FM-1 is an earlier unit (flash chip Puya P25Q80H), the one m-bootloader and SLOOP 3 were "
                   "tried on by their authors. {how}").format(how=how)


# --------------------------------------------------------- Firmware+ entry ---

def notes_html(ctx) -> str:
    """what the Firmware+ page shows for the SLOOP 3 entry (instead of release notes)"""
    level, rev = revision_text(ctx)
    color = {"bad": "#da4453", "warn": "#f67400", "ok": "#27ae60"}[level]
    a = lambda url, text: f'<a href="{html.escape(url)}">{html.escape(text)}</a>'   # noqa: E731
    return (
        "<h3>" + _("SLOOP 3 – public beta") + "</h3>"
        "<p>" + _("A rewrite of SLOOP from scratch by isod89: five tracks (four synths and the drums), 13 engines, "
                  "8 patterns per track, a song, samples and slices, its own web editor. Its author calls it a beta: "
                  "expect bugs, keep backups, do not rely on it on stage yet.") + "</p>"
        f"<p style='border-left:4px solid {color};padding-left:8px'>{rev}</p>"
        "<p><b>" + _("What it needs") + "</b></p><ul>"
        "<li>" + _("<b>m-bootloader</b> on the FM-1 (an open-source bootloader by Julius Vitkauskas). SLOOP 3 installs "
                   "only through its MIDI MODE. Installing m-bootloader replaces the FM-1's boot area – the app never "
                   "does that; it is done once with M-Flasher (USB download mode) or, from M-VAVE's firmware, with "
                   "M-VAVE's M-UPGRADE and the file fm1-uboot.fwsc.") + "</li>"
        "<li>" + _("<b>A backup of the whole flash first</b> (1 MB), made with M-Flasher or in MIDI MODE. It is the "
                   "only way back: SLOOP 2.8 or M-VAVE's firmware return by writing that backup back with M-Flasher.")
        + "</li>"
        "<li>" + _("An official M-VAVE update puts M-VAVE's own bootloader back; m-bootloader then has to be "
                   "installed again.") + "</li></ul>"
        "<p><b>" + _("What the app does – and what it does not") + "</b></p><ul>"
        "<li>" + _("It recognises an FM-1 that runs SLOOP 3 and one that waits in m-bootloader's MIDI MODE.") + "</li>"
        "<li>" + _("It shows SLOOP 3's own web editor on the page “Editor” and makes backups of its project, sounds "
                   "and banks on the page “Backups” (not of its samples: SLOOP 3 cannot hand them out).") + "</li>"
        "<li>" + _("In MIDI MODE it can copy the whole flash into your backup folder – reading only.") + "</li>"
        "<li>" + _("<b>It installs SLOOP 3 itself</b> over m-bootloader's MIDI MODE, offline from the SLOOP 3 it "
                   "brings along, after a whole-flash backup read twice – and m-bootloader first where it is missing "
                   "(USB download mode, M-Flasher). Only for an FM-1 the rule above lets through. The author's "
                   "installer page in your browser (Chromium or Chrome) stays the other way.")
        + "</li></ul>"
        "<p>" + _("Checked with SLOOP 3 {versions} on the author's PC twin (the firmware's code on a simulated FM-1). "
                  "<b>On a real FM-1 once, reading only</b> (SLOOP 3 3.4.0, one earlier unit): recognised, its "
                  "editor connected, a backup read, MIDI MODE recognised. <b>Never on a real FM-1 by this app:</b> "
                  "restoring a backup, the flash backup, anything that writes, a newer unit. Outside the app, by its "
                  "owner's report (2026-11-19): m-bootloader 2.4 and SLOOP 3 3.4.0 ran and saved on one newer "
                  "unit.").format(
                      versions=", ".join(S3.CHECKED_VERSIONS))
        + "</p><p>" + " · ".join(
            [a(S3.GUIDE_URL, _("Guide"))] +
            # (the installer page only where the hardware rule has no objection; else the dialog decides)
            ([a(S3.INSTALLER_URL, _("Installer page"))] if level == "ok" else []) +
            [a(S3.EDITOR_URL, _("Editor online")), a(S3.REPO, _("Project")), a(S3.MBOOT_URL, "m-bootloader"),
             a(S3.MFLASHER_URL, "M-Flasher")]) + "</p>")


class Sloop3Dialog(QDialog):
    """“SLOOP 3 – the way onto the FM-1”: the steps, this device's revision, the links, the flash backup"""

    def __init__(self, parent, ctx):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle(_("SLOOP 3 (public beta) – the way onto the FM-1"))
        self.setMinimumWidth(620)
        lay = QVBoxLayout(self)
        self.level = "bad"                       # (until the first reading: nothing is offered)
        self.rev = QLabel("")
        self.rev.setObjectName("sloop3_revision")
        self.rev.setWordWrap(True)
        self.rev.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.rev)
        steps = QLabel(
            "<ol>"
            "<li>" + _("<b>Check for m-bootloader:</b> switch the FM-1 off, hold PLAY and switch it on. A menu with "
                       "BOOT APP, DOWNLOAD MODE and MIDI MODE? Then it is there.") + "</li>"
            "<li>" + _("<b>If not: install m-bootloader.</b> “Install SLOOP 3 with this app” does it as its first "
                       "step (USB download mode, M-Flasher, a whole-flash backup first), or Recovery › Tools › "
                       "“Install m-bootloader”. Keep the power on while the boot area is written.")
            + "</li>"
            "<li>" + _("<b>MIDI MODE:</b> hold PLAY at power-on, choose MIDI MODE with OCT−/OCT+, press PLAY, plug in "
                       "the USB cable. The app then shows “m-bootloader – MIDI MODE”.") + "</li>"
            "<li>" + _("<b>Back up the whole flash:</b> the app's own install does it by itself (read twice); before "
                       "the author's page, with the button below or with M-Flasher.") + "</li>"
            "<li>" + _("<b>Install SLOOP 3:</b> with this app (button below), or with the author's installer page in "
                       "Chromium or Chrome (about a minute; close this app's connection first – only one program can "
                       "talk to the FM-1 in MIDI MODE at a time).") + "</li>"
            "<li>" + _("<b>Back to SLOOP 2.8 or M-VAVE's firmware:</b> “Back to …” on Recovery › Tools – a "
                       "whole-flash backup written back, or a Felucca-family firmware through download mode. Save "
                       "your SLOOP 3 projects as files first.")
            + "</li></ol>")
        steps.setWordWrap(True)
        steps.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(steps)
        honest = QLabel(_("The app's own SLOOP 3 install has not run on a real FM-1 yet – only against a stand-in and "
                          "against m-bootloader's own MIDI MODE code on a PC; nor has its flash backup below."))
        honest.setWordWrap(True)
        honest.setProperty("role", "muted")
        lay.addWidget(honest)
        self.chk = QCheckBox(_("My FM-1 has no M-VAVE logo on the front (an earlier unit)"))
        self.chk.setObjectName("sloop3_confirm_old")
        self.chk.toggled.connect(lambda _on: self._update())
        lay.addWidget(self.chk)
        self.b_installer = QPushButton(icon("internet-web-browser", "applications-internet"),
                                       _("Open the installer page in the browser"))
        self.b_installer.setObjectName("sloop3_open_installer")
        self.b_installer.clicked.connect(lambda: self._open(S3.INSTALLER_URL))
        self.b_install = QPushButton(icon("system-software-install", "document-import"),
                                     _("Install SLOOP 3 with this app (MIDI MODE) …"))
        self.b_install.setObjectName("sloop3_install_app")
        self.b_install.setToolTip(_("Offline from the bundled SLOOP 3: in MIDI MODE the app backs up the whole flash "
                                    "(read twice) and writes SLOOP 3 through m-bootloader, after your confirmation. "
                                    "Without m-bootloader the first step is installing it."))
        self.b_install.clicked.connect(lambda: install_flow(self, self.ctx))
        self.b_backup = QPushButton(icon("document-save"), _("Back up the whole flash now (MIDI MODE) …"))
        self.b_backup.setObjectName("sloop3_flash_backup")
        self.b_backup.clicked.connect(lambda: self._backup())
        b_guide = QPushButton(_("Guide"))
        b_guide.clicked.connect(lambda: self._open(S3.GUIDE_URL))
        b_mboot = QPushButton(_("m-bootloader (download)"))
        b_mboot.clicked.connect(lambda: self._open(MBOOT_RELEASES))
        b_mflasher = QPushButton("M-Flasher")
        b_mflasher.clicked.connect(lambda: self._open(S3.MFLASHER_URL))
        lay.addWidget(flow_row(self.b_install, self.b_installer, self.b_backup, b_guide, b_mboot, b_mflasher))
        self.hint = QLabel("")
        self.hint.setWordWrap(True)
        self.hint.setProperty("role", "muted")
        lay.addWidget(self.hint)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)
        self._verdict()
        # the verdict is live: MIDI MODE appearing, the flash chip being read, another device – all arrive here
        self._on_ctx = lambda: self._verdict()
        ctx.changed.connect(self._on_ctx)
        self.finished.connect(lambda _r: self._unhook())

    def _unhook(self):
        try:
            self.ctx.changed.disconnect(self._on_ctx)
        except (TypeError, RuntimeError):
            pass

    def _verdict(self):
        """read the hardware rule for the device as it is now. A changed verdict takes the confirmation back."""
        try:
            level, text = revision_text(self.ctx)
        except Exception:  # noqa: BLE001 – no verdict is "not offered", never "fine"
            level, text = "bad", _("The app could not work out this FM-1's hardware revision. The installer page is "
                                   "not offered.")
        if level != self.level and self.chk.isChecked():
            self.chk.blockSignals(True)
            self.chk.setChecked(False)
            self.chk.blockSignals(False)
        self.level = level
        self.rev.setText(text)
        color = {"bad": "#da4453", "warn": "#f67400", "ok": "#27ae60"}[level]
        self.rev.setStyleSheet(f"border-left: 4px solid {color}; padding-left: 8px;")
        self.chk.setVisible(level == "warn")
        self._update()

    def installer_allowed(self) -> bool:
        """the app offers the installer page only for an FM-1 that is not the newer revision – and, where it cannot
        tell, only after the user said so"""
        return self.level == "ok" or (self.level == "warn" and self.chk.isChecked())

    def _update(self):
        ok = self.installer_allowed()
        self.b_installer.setEnabled(ok)
        self.b_install.setEnabled(ok)
        self.b_installer.setToolTip(
            _("Opens {url} in your browser. The app itself installs nothing.").format(url=S3.INSTALLER_URL) if ok else
            _("Not offered for the newer FM-1 (logo on the front).") if self.level == "bad" else
            _("First confirm above which FM-1 this is."))
        in_midi = getattr(self.ctx, "mboot", None) is not None
        why = flash_copy_refusal(self.ctx)
        self.b_backup.setEnabled(not why)
        self.b_backup.setToolTip(
            _("Copies the whole flash (1 MB) into your backup folder and compares it with the checksum the FM-1's "
              "flash chip computes. Reading only.") if not why else why)
        self.hint.setText("" if in_midi else
                          _("The flash backup becomes available as soon as an FM-1 in MIDI MODE is the active "
                            "device."))

    def _open(self, url: str):
        from . import web
        if url == S3.INSTALLER_URL:
            self._verdict()                      # (once more, at the click: the device may have changed)
            if not self.installer_allowed():
                return
        web.open_external(url)

    def _backup(self):
        flash_backup(self, self.ctx)


def open_dialog(parent, ctx):
    d = Sloop3Dialog(parent, ctx)
    d.exec()
    return d


# ------------------------------------------------- installing SLOOP 3 (MIDI MODE) ---

def midi_mode_guide() -> str:
    return _("Put the FM-1 into m-bootloader's MIDI MODE: switch it off, hold PLAY and switch it on, choose MIDI MODE "
             "with OCT−/OCT+ and press PLAY, then plug in the USB cable. When the app shows “m-bootloader – MIDI "
             "MODE” at the top, click again.")


def data_loss_text(firmware: str) -> str:
    """what happens to the old firmware's data – said before the write and after it (Pi run 2026-11-21: SLOOP 3's
    first start set up its storage anew in the data area behind the firmware, and Melodee's presets were gone)"""
    return _("SLOOP 3 sets up its own storage on its first start, in the data area after the firmware: the data the "
             "current firmware ({fw}) keeps there – its presets, projects and sounds – are gone afterwards. Only the "
             "whole-flash backup made before the write keeps them (written back, the old firmware comes back with "
             "them). Want them in the app as well? Back them up with the app (page “Backups”) while the old firmware "
             "runs – before you go to MIDI MODE.").format(fw=firmware or _("not known"))


def backup_hint(ctx) -> str:
    """before the chain starts: the old firmware's data is lost on SLOOP 3's first start – the app's own backup of it
    (page “Backups”) is possible only while that firmware runs, so it is recommended now"""
    from .device import firmware_name
    fw = firmware_name(getattr(ctx, "firmware_key", "") or "") or _("the current firmware")
    can = bool(getattr(ctx, "connected", False))           # (a firmware with the editor protocol: the app backs it up)
    return (_("SLOOP 3 sets up its own storage on its first start: the presets, projects and sounds of {fw} on the "
              "FM-1 are gone afterwards (the whole-flash backups keep them).").format(fw=html.escape(fw)) + " " +
            (_("Back them up with the app first – page “Backups” › “Back up now” – while {fw} still runs.").format(
                fw=html.escape(fw)) if can else
             _("If they matter, back them up first with that firmware's own tool.")))


def install_plan_text(plan) -> str:
    """the danger question before SLOOP 3 is written over MIDI MODE"""
    from .. import hardware
    from ..flash import tested
    from ..tools import flashjob as FJ
    rev = _(hardware.LABEL.get(plan.revision, hardware.LABEL[hardware.UNKNOWN]))
    return "<br><br>".join([
        _("Install SLOOP 3 {version} (public beta) on “{unit}” (unit ID {uid}, {revision})?").format(
            version=html.escape(plan.version), unit=html.escape(plan.unit_name), uid=FJ.mask(plan.unit_id),
            revision=html.escape(rev)),
        DETAIL + _("m-bootloader {mb} answers in MIDI MODE. Firmware now (as the app knows it): {fw}.").format(
            mb=html.escape(plan.mboot_version), fw=html.escape(plan.firmware or _("not known"))),
        DETAIL + "<b>" + _("m-bootloader writes only from 0x04000 to 0x{end:05X}; the boot area 0x00000–0x03FFF – m-bootloader "
                  "itself – and everything after it are not written.").format(end=plan.size - 1) + "</b> " +
        ngettext("{n} sector of 4 KiB differs from what the FM-1 holds now.",
                 "{n} sectors of 4 KiB differ from what the FM-1 holds now.", plan.sectors).format(n=plan.sectors) +
        " " + _("The current firmware and what it keeps in that range are replaced."),
        "<b>" + data_loss_text(plan.firmware) + "</b>",
        DETAIL + _("m-bootloader reads the whole package and checks it (checksums, this FM-1's chip key) before it erases "
          "anything, writes the first sector last and reads every sector back. The app's package is byte for byte "
          "the one the author's installer page builds (bundled SLOOP 3 {version}, SHA-256 {sha}…).").format(
              version=html.escape(plan.version), sha=plan.area_sha256[:12]),
        _("The whole flash was backed up just now (read twice in MIDI MODE, both checked against the chip's CRC-32): "
          "{name}. That is the way back.").format(name=html.escape(plan.backup.name)),
        _("Do not unplug the FM-1 or switch it off while it writes (about a minute). Close no other program in "
          "between that talks to the FM-1."),
        *[html.escape(n) for n in plan.notes],
        html.escape(tested.tool_note("mboot_sloop3_install"))])


def install_flow(parent, ctx, store=None) -> bool:
    """"Install SLOOP 3 (MIDI MODE) …": in MIDI MODE the install (tools/mbinstall.py); not in MIDI MODE the guided
    chain – m-bootloader first where the app does not know it on this FM-1 (its own backup and confirmation), then
    MIDI MODE. -> True when SLOOP 3 was written (m-bootloader finished)"""
    from .. import hardware
    from ..flash import mboot
    from ..tools import bootarea, flashjob as FJ, mbinstall as M
    from . import feedback, flash_tools as ft
    from .common import call_in_gui, init_gui_caller, show_done
    title = _("Install SLOOP 3 (MIDI MODE)")
    if getattr(ctx, "is_virtual", False):
        show_error(parent, _("Not a real FM-1"), _("The Studio twin is not a real FM-1. Choose a real FM-1 at the top."))
        return False
    prof = getattr(ctx, "profile", None)
    if getattr(ctx, "mboot", None) is None or getattr(ctx, "port", None) is None:
        cur = bootarea.current(prof) if prof is not None else {}
        if cur.get("kind") != bootarea.MBOOT:
            if confirm(parent, title,
                       _("SLOOP 3 installs only through m-bootloader's MIDI MODE, and the app does not know "
                         "m-bootloader on this FM-1. Step 1 of 2: install m-bootloader – the app puts the FM-1 into "
                         "download mode, backs up the whole flash and asks once more before it writes the boot area. "
                         "Step 2: MIDI MODE, then this button again (the app backs up the whole flash once more there "
                         "and asks before SLOOP 3 is written). Start step 1?") + "<br><br>" +
                       backup_hint(ctx),
                       _("Install m-bootloader first")):
                if ft.install_boot_flow(parent, ctx, store=store):
                    show_done(parent, title, _("Step 1 done: m-bootloader is on the FM-1.") + " " + midi_mode_guide())
            return False
        show_error(parent, title, _("Step 2: the FM-1 must be in MIDI MODE.") + " " + midi_mode_guide())
        return False
    level, text = revision_text(ctx)
    if level == "bad":
        show_error(parent, title, re.sub("<[^>]+>", "", text))
        return False
    if level == "warn" and not confirm(parent, title, CONFIRM_OLD(), _("It is an earlier unit")):
        return False
    plan = chip_plan(ctx)
    new_chip_ok = not plan.blockers and mboot_support(ctx) == hardware.YES
    if not confirm(parent, title,
                   _("The app reads the whole flash twice in MIDI MODE (the backup, checked against the chip's "
                     "CRC-32), builds SLOOP 3 for this FM-1 and checks it as m-bootloader will. Then it asks you once "
                     "more before anything is written. Nothing is written without that backup."), _("Continue")):
        return False
    init_gui_caller()
    result: dict = {}

    def ask(p) -> bool:
        return bool(call_in_gui(lambda: confirm(parent, title + "?", install_plan_text(p), _("Install SLOOP 3"),
                                                danger=True)))

    def work(w):
        t = mboot.open_port(ctx.port)
        try:
            job = ft._job(ctx, store, w, writing=True)
            job.progress = lambda a, b, checking: w.progress.emit(a, b)
            try:
                res = M.install(job, t, ask, new_chip_ok=new_chip_ok)
            except FJ.WriteFailed as e:
                result["failed"] = e
                raise
            finally:
                # what comes back at this USB port is this unit only when it shows what the job left (job.expect:
                # SLOOP 3 once m-bootloader started writing); another FM-1 plugged in there is asked about
                ft.remember_unit(ctx, job)
        finally:
            try:
                t.close()
            except Exception:  # noqa: BLE001
                pass
        result["res"] = res
        return res

    def said(res) -> str:
        if not res.written:
            return _("SLOOP 3 {version} is on this FM-1 already – nothing was written. Switch it off and on (or "
                     "choose BOOT APP in m-bootloader's menu).").format(version=res.version)
        return _("SLOOP 3 {version} installed: m-bootloader read the whole package, checked it, wrote it and read "
                 "every sector back. The FM-1 starts SLOOP 3 now. On that first start SLOOP 3 sets up its own "
                 "storage: the old firmware's presets, projects and sounds in the data area are gone then. The state "
                 "before – the old firmware with its data – is kept as {name}.").format(
                     version=res.version, name=res.backup.name if res.backup else "?")
    was_hold = getattr(ctx, "hold", False)
    ctx.hold = True                                  # (no device search while the port is in use)
    try:
        with ft.write_guard():
            d = feedback.run(parent, title, work, done=said, cancellable=True,
                             cancel_tip=_("Cancels until m-bootloader starts reading SLOOP 3; from then on it runs to "
                                          "its end."))
    finally:
        ctx.hold = was_hold
    res = result.get("res")
    ok = bool(getattr(d, "ok", False) and res is not None and res.written)
    if ok and prof is not None:
        import time as _t
        prof.firmware = S3.KEY
        prof.firmware_version = "v" + res.version
        hist = getattr(prof, "firmware_history", None)
        if isinstance(hist, list):
            hist.append({"time": _t.time(), "firmware": S3.KEY, "name": "SLOOP 3", "version": "v" + res.version,
                         "identity": "", "via_v15": False, "route": "midi-mode"})
        try:
            ctx.store.save()
        except Exception:  # noqa: BLE001
            pass
        result["verify"] = verify_flow(parent, ctx, res, store=store)
    if hasattr(ctx, "changed"):
        try:
            ctx.changed.emit()
        except Exception:  # noqa: BLE001
            pass
    return ok


def CONFIRM_OLD() -> str:
    return _("My FM-1 has no M-VAVE logo on the front (an earlier unit).")


CHECK_DIR = "sloop3-check"          # in the unit's Flash folder: what the app's last SLOOP 3 install meant to write


def _check_dir(ctx, prof) -> Path | None:
    if prof is None or getattr(ctx, "settings", None) is None:
        return None
    return Path(ctx.settings.backups_dir) / prof.folder_name / "Flash" / CHECK_DIR


def save_check(ctx, prof, res) -> Path | None:
    """after SLOOP 3 was written: what the flash should hold from 0x00000 to the package's end (boot area and
    SLOOP 3) is kept with the unit, so "Check SLOOP 3 in the flash" can run later too – not only right after the
    install (Pi run 2026-11-21: offered before the app had recognised SLOOP 3, failed, and could not be started
    again). Private files (0600), replaced by the next install. -> the folder, None when it could not be saved"""
    import hashlib
    import os
    import time as _t
    d = _check_dir(ctx, prof)
    end = len(getattr(res, "package_flash", b"") or b"")
    expected = bytes(getattr(res, "expected", b"") or b"")[:end]
    if d is None or not end or len(expected) != end:
        return None
    try:
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o700)
        for name, data in (("expected.bin", expected),
                           ("check.json", json.dumps({
                               "version": getattr(res, "version", ""), "end": end,
                               "sha256": hashlib.sha256(expected).hexdigest(), "profile": prof.id,
                               "written": _t.time(), "backup": getattr(getattr(res, "backup", None), "name", "") or "",
                               "checked": None}, indent=1).encode("utf-8"))):
            tmp = d / (name + ".part")
            tmp.unlink(missing_ok=True)
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, d / name)
    except OSError:
        return None
    return d


def load_check(ctx, prof) -> dict | None:
    """the kept check of this unit's last SLOOP 3 install by the app: {"version", "end", "expected", …}, None when
    there is none (or it does not read back as saved)"""
    import hashlib
    d = _check_dir(ctx, prof)
    if d is None:
        return None
    try:
        meta = json.loads((d / "check.json").read_text("utf-8"))
        expected = (d / "expected.bin").read_bytes()
    except (OSError, ValueError):
        return None
    if not isinstance(meta, dict) or meta.get("profile") != prof.id or len(expected) != meta.get("end") or \
            hashlib.sha256(expected).hexdigest() != meta.get("sha256"):
        return None
    meta["expected"] = expected
    return meta


def _note_checked(ctx, prof, v):
    import time as _t
    d = _check_dir(ctx, prof)
    try:
        meta = json.loads((d / "check.json").read_text("utf-8"))
        meta["checked"] = {"time": _t.time(), "same": bool(v.same), "first_difference": v.first_difference}
        (d / "check.json").write_text(json.dumps(meta, indent=1), "utf-8")
    except (OSError, ValueError, TypeError):
        pass


def sloop3_recognised(ctx, prof) -> bool:
    """the app shows SLOOP 3 running on this very unit (its profile) – what the check's soft key needs"""
    port = getattr(ctx, "port", None)
    return bool(getattr(ctx, "sloop3", None) is not None and port is not None and not port.update_mode and
                prof is not None and getattr(getattr(ctx, "profile", None), "id", None) == prof.id)


def wait_for_sloop3(parent, ctx, prof, title: str) -> bool:
    """wait – with a clear message and Cancel – until the app has recognised SLOOP 3 on this unit (after its restart,
    or after it was switched on by hand). -> True when recognised, False when cancelled"""
    if sloop3_recognised(ctx, prof):
        return True
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QProgressDialog
    dlg = QProgressDialog(_("Waiting until SLOOP 3 runs on “{unit}” and the app shows it at the top … (After the "
                            "install the FM-1 starts SLOOP 3 by itself; if it does not, switch it off and on.) "
                            "Nothing is sent to the FM-1 before that.").format(unit=prof.name),
                          _("Cancel"), 0, 0, parent)
    dlg.setWindowTitle(title)
    dlg.setMinimumDuration(0)
    dlg.setAutoClose(False)
    dlg.setAutoReset(False)
    lab = dlg.findChild(QLabel)
    if lab is not None:
        lab.setWordWrap(True)

    def look():
        if sloop3_recognised(ctx, prof):
            dlg.done(1)
    poll = QTimer(dlg, interval=400)
    poll.timeout.connect(look)
    poll.start()
    changed = getattr(ctx, "changed", None)
    if changed is not None:
        changed.connect(look)
    try:
        dlg.exec()
    finally:
        poll.stop()
        if changed is not None:
            try:
                changed.disconnect(look)
            except TypeError:
                pass
    return sloop3_recognised(ctx, prof) and not dlg.wasCanceled()


def verify_flow(parent, ctx, res=None, store=None):
    """the app's own check of SLOOP 3 in the flash – right after an install (`res`, kept with the unit) or later
    (Recovery › Tools or the command search: the kept check of this unit's last SLOOP 3 install by the app). A fresh
    whole-flash read in download mode (M-Flasher; the soft key to the running SLOOP 3), compared with what was meant to
    be written; nothing is written. It waits until the app has recognised SLOOP 3 on this unit. -> VerifyResult or
    None"""
    from ..tools import flashjob as FJ
    from . import feedback, flash_tools as ft
    title = _("Check SLOOP 3 in the flash")
    prof = None if getattr(ctx, "is_virtual", False) else getattr(ctx, "profile", None)
    if res is not None and prof is not None:
        save_check(ctx, prof, res)
    check = load_check(ctx, prof) if prof is not None else None
    if check is None:
        show_error(parent, title, _("The app knows no SLOOP 3 install of its own on this FM-1 to check (it keeps what "
                                    "its last install wrote, per unit). Choose the FM-1 SLOOP 3 was installed on at "
                                    "the top.") if prof is not None else
                   _("Choose the FM-1 at the top first (the app checks the SLOOP 3 it installed on that unit)."))
        return None
    end = int(check["end"])
    intro = (_("m-bootloader wrote SLOOP 3 and read every sector back.") + " " if res is not None else
             _("The app's last SLOOP 3 install on “{unit}”: SLOOP 3 {version}.").format(
                 unit=html.escape(prof.name), version=html.escape(str(check.get("version") or "?"))) + " ")
    if not confirm(parent, title,
                   intro + _("The app can check it once more itself: once SLOOP 3 runs and the app shows it at the "
                             "top – it waits for that – it sends the FM-1 into download mode and reads the whole flash "
                             "with M-Flasher – writing nothing – and compares 0x00000–0x{end:05X} (the boot area and "
                             "SLOOP 3) with what was meant to be written; then it restarts the FM-1. Check now? "
                             "(Later: Recovery › Tools › “Check SLOOP 3 in the flash …”.)").format(end=end - 1),
                   _("Check")):
        return None
    if not wait_for_sloop3(parent, ctx, prof, title):
        show_error(parent, title, _("Not checked – nothing was sent to the FM-1. The check can be started later on "
                                    "Recovery › Tools › “Check SLOOP 3 in the flash …”, once SLOOP 3 runs."))
        return None
    if ft._not_here(parent, ctx, store or getattr(ctx, "tools_store", None)):
        return None
    out: dict = {}

    def work(w):
        job = ft._job(ctx, store, w)
        try:
            out["v"] = FJ.verify_install(job, check["expected"], end, "SLOOP 3")
        finally:
            ft.remember_unit(ctx, job)
        return out["v"]

    def said(v) -> str:
        return (_("Checked: a fresh read of the whole flash holds exactly the boot area and SLOOP 3 as written. "
                  "Nothing was written.") if v.same else
                _("The fresh read differs from what was written (first at 0x{at:05X}). Nothing was written now. Keep "
                  "the backup made before the install, and write it back if SLOOP 3 does not work.").format(
                      at=v.first_difference)) + " " + (_("The FM-1 was restarted.") if v.restarted else
                                                       _("Switch the FM-1 off and on to start it."))
    was_hold = getattr(ctx, "hold", False)
    ctx.hold = True
    try:
        feedback.run(parent, title, work, done=said, cancellable=True)
    finally:
        ctx.hold = was_hold
    if out.get("v") is not None:
        _note_checked(ctx, prof, out["v"])
    return out.get("v")


# ------------------------------------------------- flash backup (MIDI MODE) ---

def flash_backup(parent, ctx, opener=None) -> Path | None:
    """copy the whole flash of the FM-1 in m-bootloader's MIDI MODE into the device's backup folder (flash/mboot.py:
    reading only, checked against the chip's own CRC-32). -> the file, None if it did not happen."""
    from ..flash import mboot
    from . import feedback
    port, prof = ctx.port, ctx.profile
    if port is None or getattr(ctx, "mboot", None) is None:
        show_error(parent, _("Flash backup not possible"),
                   _("This works only while the FM-1 is in m-bootloader's MIDI MODE: hold PLAY at power-on, choose "
                     "MIDI MODE, plug in the USB cable."))
        return None
    try:
        folder = ctx.device_folder(ctx.settings.backups_dir) / "Flash"
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        show_error(parent, _("Flash backup not possible"),
                   _("The backup folder cannot be created: {error}").format(error=getattr(e, "strerror", None) or e))
        return None
    device = prof.name if prof else "FM-1"
    result: dict = {}

    def work(w):
        w.log.emit(_("Asking who answers …"))
        t = (opener or mboot.open_port)(port)
        try:
            host = mboot.Host(t)
            info = host.identify()
            if info is None:
                raise mboot.MbootError(_("This is not m-bootloader's MIDI MODE – nothing was read."))
            w.log.emit(_("m-bootloader {version}, flash chip {chip}, {size}").format(
                version=info.version, chip=info.chip, size=fmt_size(info.capacity)))
            w.log.emit(_("Reading the whole flash (nothing is written) …"))
            image = host.read_flash(progress=lambda a, b: w.progress.emit(a, b),
                                    abort=lambda: bool(getattr(w, "cancelled", False)))
            w.log.emit(_("The copy matches the checksum the flash chip computed."))
            path = mboot.save_backup(folder, device, info, image)
            mboot.check_backup(path)
            w.log.emit(_("File: {path}").format(path=path))
            result["path"] = path
            return path
        finally:
            try:
                t.close()
            except Exception:  # noqa: BLE001
                pass

    def said(path) -> str:
        return _("Flash backup saved and checked: {name} ({size}). Nothing was changed on the FM-1. It is the flash of "
                 "this one FM-1 – M-Flasher writes it back; keep a copy somewhere else too.").format(
                     name=Path(path).name, size=fmt_size(Path(path).stat().st_size))
    was_hold = ctx.hold
    ctx.hold = True                                  # (no device search while the port is in use)
    try:
        feedback.run(parent, _("Flash backup (MIDI MODE)"), work, done=said,
                     actions=[feedback.open_folder_action(lambda p: Path(p).parent)], cancellable=True)
    finally:
        ctx.hold = was_hold
    return result.get("path")


# ------------------------------------------------------- restoring a backup ---

def _format_of(path: Path) -> str:
    try:
        f = json.loads(Path(path).read_text("utf-8"))
        return f.get("format", "") if isinstance(f, dict) and isinstance(f.get("format"), str) else ""
    except (OSError, ValueError, RecursionError, UnicodeDecodeError):
        return ""


def handles_restore(parent, ctx, path: Path) -> bool:
    """the Backups page's “Restore”: True = this was a SLOOP 3 matter and is dealt with here (restored, refused or
    cancelled) – the Felucca family's restore, which would ask the FM-1 its commands, must not run."""
    from .. import backup
    is_s3_file = _format_of(path) == backup.SLOOP3_FORMAT
    s3 = getattr(ctx, "sloop3", None) if getattr(ctx, "midi_connected", False) else None
    if not is_s3_file and s3 is None:
        return False
    if s3 is not None and getattr(ctx, "profile", None) is None:
        show_error(parent, _("Restore not possible"),
                   _("The app does not know yet which of your FM-1 this is. Choose the device at the top first; "
                     "nothing is written to an FM-1 the app cannot name. Nothing was written."))
        return True
    if is_s3_file and s3 is None:
        show_error(parent, _("Restore not possible"),
                   _("This is a SLOOP 3 backup. It goes back only onto an FM-1 that runs SLOOP 3 and is connected. "
                     "Nothing was written."))
        return True
    if not is_s3_file:
        show_error(parent, _("Restore not possible"), backup.sloop3_only_text())
        return True
    restore_flow(parent, ctx, path)
    return True


def restore_flow(parent, ctx, path: Path):
    from .. import backup, sloop3bk as B
    from .backups_page import make_backup
    if hasattr(ctx, "confirm_unit") and not ctx.confirm_unit(parent):     # (which FM-1 is it?)
        return
    try:
        a = backup.load_file(path)
        plan = B.restore_plan(a.file)
    except (backup.BackupError, B.Sloop3BackupError) as e:
        show_error(parent, _("Backup damaged"), str(e))
        return
    if not plan:
        show_error(parent, _("Restore not possible"), _("This backup holds nothing the app can write back."))
        return
    parts = "".join(f"<li>{html.escape(B.title(i))}</li>" for i in plan)
    name = html.escape(ctx.profile.name) if ctx.profile else "FM-1"
    skipped = [B.title(i) for i in (B.FM6, B.SYN) if i not in plan]
    if not confirm(parent, _("Restore SLOOP 3 backup"),
                   _("These parts on <b>{device}</b> are replaced by the state of {date}:").format(
                       device=name, date=fmt_date(a.created)) + f"<ul>{parts}</ul>" +
                   (_("Not written (the FM-1 had none of its own then): {parts}.").format(
                       parts=html.escape(", ".join(skipped))) + "<br>" if skipped else "") +
                   _("Your samples are not in the backup and stay as they are on the FM-1.") + "<br><br>" +
                   _("<b>Stop playback on the FM-1 first.</b> A safety backup of the current state is made "
                     "automatically. SLOOP 3 is a beta, and this restore was checked on its PC twin, never on a real "
                     "FM-1 by this app."), _("Restore"), danger=True):
        return
    safety = make_backup(ctx, parent, _("automatic, before restoring {name}").format(name=Path(path).name), "auto")
    if safety is None and not confirm(parent, _("No safety backup"),
                                      _("The safety backup failed. Restore anyway?"), _("Restore anyway"),
                                      danger=True):
        return
    state: dict = {"error": None}
    after = " " + (_("The previous state is in the safety backup {name}.").format(name=safety.name) if safety
                   else _("There is NO safety backup of the previous state."))

    def work(w, link):
        try:
            done = B.restore(link, a.file, progress=lambda x, y: w.progress.emit(x, y))
        except B.Sloop3BackupError as e:
            state["error"] = e
            for line in state_lines(e):
                w.log.emit(line)
            raise
        for i in done:
            w.log.emit(_("✓ {part}: written, but not compared (SLOOP 3 keeps it in its own layout)").format(
                part=B.title(i)) if i in done.unverified else
                _("✓ {part}: written, read back and identical").format(part=B.title(i)))
        return done

    def said(done) -> str:
        checked = [B.title(i) for i in done if i not in done.unverified]
        loose = [B.title(i) for i in done.unverified]
        text = ngettext("Restore complete: {n} part written.", "Restore complete: {n} parts written.",
                        len(done)).format(n=len(done))
        if checked:
            text += " " + _("Read back and identical: {parts}.").format(parts=html.escape(", ".join(checked)))
        if loose:
            text += " " + _("Written and accepted by the FM-1, but not compared: {parts}.").format(
                parts=html.escape(", ".join(loose)))
        return text + " " + _("Check the project on the FM-1.") + after

    def failed(m):
        e = state["error"]
        lines = state_lines(e) if e is not None else [_("Nothing was written.")]
        return _("Restore failed: {error}").format(error=m) + "<br>" + "<br>".join(html.escape(x) for x in lines) + after
    ctx.job(parent, _("Restore SLOOP 3 backup"), work, done=said, fail_text=failed)


def state_lines(e) -> list[str]:
    """after a restore that failed: what state each part is in, as far as the app knows (sloop3bk.restore)"""
    from .. import sloop3bk as B
    written, unclear = list(getattr(e, "written", None) or []), list(getattr(e, "unclear", None) or [])
    untouched = list(getattr(e, "untouched", None) or [])
    loose = set(getattr(e, "unverified", None) or [])
    out = []
    for i in written:
        out.append(_("✓ {part}: written, but not compared (SLOOP 3 keeps it in its own layout)").format(
            part=B.title(i)) if i in loose else _("✓ {part}: written, read back and identical").format(part=B.title(i)))
    for i in unclear:
        out.append(_("? {part}: this is where it stopped. It may be as before, as in the backup, or incomplete – "
                     "check it on the FM-1.").format(part=B.title(i)))
    for i in untouched:
        out.append(_("– {part}: not reached, nothing was sent for it.").format(part=B.title(i)))
    if not written and not unclear:
        out.insert(0, _("Nothing was written."))
    return out
