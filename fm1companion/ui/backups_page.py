# SPDX-License-Identifier: GPL-3.0-only
"""Backups: create, view, restore, clean up – per device. Plus automatic backups."""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import time
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, QUrl, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices
from PyQt6.QtWidgets import (QCheckBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
                             QLineEdit, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget)

from .. import autobackup as AB, backup, config, projects
from ..i18n import N_, _, ngettext, pgettext
from .common import confirm, fmt_date, fmt_size, fw_label, heading, icon, more_button, run_job, show_error
from .responsive import reflow

SORT = Qt.ItemDataRole.UserRole + 7



def s3b_file_name(f) -> str:
    """the suggested name for a backup saved as .s3b: device and date from the file – whatever a hand-edited file holds
    there (a number, a list, "../x"), only letters, digits and "-" get into the name"""
    comp = f.get("companion") if isinstance(f, dict) else None
    dev = comp.get("device") if isinstance(comp, dict) else None
    dev = dev if isinstance(dev, str) and dev.strip() else "FM-1"
    created = f.get("created") if isinstance(f, dict) else None
    stamp = created[:10] if isinstance(created, str) else ""
    stamp = re.sub(r"[^\w-]+", "_", stamp).strip("_") or time.strftime("%Y-%m-%d")
    dev = re.sub(r"[^\w-]+", "_", dev).strip("_") or "FM-1"      # (outside the f-string: Python 3.11 has no "\" there)
    return f"{dev}-sloop3-backup-{stamp}.s3b"


class _Row(QTreeWidgetItem):
    """Row of the backup list: date and size sort by value, not by text."""

    def __lt__(self, other):
        col = self.treeWidget().sortColumn() if self.treeWidget() else 0
        a, b = self.data(col, SORT), other.data(col, SORT)
        if a is not None and b is not None:
            return a < b
        return super().__lt__(other)

backup_filename = AB.backup_filename          # (firmware_page imports it from here)
# backup kinds (the keys are stored in the backup files) -> display text, translated where used: _(KIND_TEXT[k])
KIND_TEXT = {"manuell": N_("manual"), "auto": N_("automatic"), "vor-Update": N_("before firmware change"),
             "sicherheit": N_("safety")}


# what an FM1 Open backup is – said beside every “Back up now” that offers one, and before it starts
FM1OPEN_BACKUP_NOTE = N_(
    "FM1 Open: the backup holds the working project (also unsaved changes), the 16 project slots, the four DX7 library "
    "banks and the sample bank – no settings. FM1 Open has no backup command: to read a saved project, the FM-1 loads "
    "each one into its working area in turn, and the app puts your working project back at the end (it then shows "
    "as changed). Playback stops. Tested on a real FM-1: only the transfer of the sample bank (from a script with "
    "the app's own code); the backup as a whole only in the simulation.")


def fm1open_target(ctx) -> bool:
    """the active device runs M-VAVE's FM1 Open and is connected over MIDI: backed up over its own file protocol
    (fm1openbk.py, picked by the firmware key in backup.capture) – the same way as Studio › “Fetch from FM-1”"""
    from .. import backup as _bk
    return (not ctx.connected and getattr(ctx, "midi_connected", False) and ctx.port is not None
            and not getattr(ctx, "is_virtual", False) and getattr(ctx, "protocol", "") != "update"
            and ctx.firmware_key == _bk.FM1OPEN_KEY)


def no_backup_reason(ctx) -> str:
    """why a backup isn't possible right now ("" = it is possible)"""
    if ctx.connected:
        return ""
    if getattr(ctx, "sloop3", None) is not None and getattr(ctx, "midi_connected", False):
        return ""                                   # (SLOOP 3: its own protocol and file, sloop3bk.py)
    if fm1open_target(ctx):
        return ""                                   # (M-VAVE's FM1 Open: its own file protocol, fm1openbk.py)
    if ctx.port is None:
        return _("No FM-1 connected. Please connect an FM-1 via USB.")
    if getattr(ctx, "protocol", "") == "update":
        return _("The FM-1 is in update mode – finish the installation first (page “Recovery”), then back up.")
    if getattr(ctx, "midi_connected", False):
        from .device import firmware_name
        fw = firmware_name(ctx.firmware_key) or _("The running firmware")
        return _("{firmware} has no editor protocol – the app cannot make a backup of it. Backups go through the "
                 "editor protocol of the Felucca family (Felucca's, SLOOP's or X0X's backup commands; "
                 "docs/firmware-support.md lists every firmware). Please back up important projects with the "
                 "firmware's own tool.").format(firmware=fw)
    return _("The FM-1 does not respond. Check the cable and reconnect.")


def can_back_up(ctx) -> bool:
    """can the active device be backed up from the app right now? The one rule for every “Back up now” (Overview:
    the backup card and the quick access; the page “Backups”; make_backup): a firmware with the Felucca editor
    protocol, SLOOP 3 with its own (sloop3bk.py) or FM1 Open with its file protocol (fm1openbk.py). no_backup_reason
    says why not."""
    return not no_backup_reason(ctx)


def make_backup(ctx, parent, note: str = "", kind: str = "") -> Path | None:
    from .device import FolderError
    why = no_backup_reason(ctx)
    if why:
        show_error(parent, _("Backup not possible"), why)
        return None
    if fm1open_target(ctx) and kind != "auto" and not confirm(parent, _("Backup"), _(FM1OPEN_BACKUP_NOTE) + "<br><br>" + _(
            "Keep the cable connected until the backup is finished: if it is pulled in between, the working project "
            "cannot be put back – unsaved changes would be lost."), ok=_("Back up")):
        return None
    prof = ctx.profile
    try:
        folder = ctx.device_folder(ctx.settings.backups_dir)
    except OSError as e:
        show_error(parent, _("Backup not possible"), str(e) if isinstance(e, FolderError) else
                   _("The backup folder cannot be created: {error}").format(error=e.strerror or e))
        return None
    version = ctx.info.version if ctx.info else ""
    fw = ctx.firmware_key
    if not ctx.connected and getattr(ctx, "sloop3", None) is not None:
        from .. import sloop3 as _S3                # (SLOOP 3: never another key – it decides which commands are sent)
        version, fw = ctx.sloop3.label, _S3.KEY
    akind = {"auto": "sicherheit", "": "manuell"}.get(kind, kind)

    def work(w, link):
        w.log.emit(_("Reading the inventory …"))
        try:
            path = AB.capture_to_file(link, folder, prof, fw, version, note, akind,
                                      progress=lambda a, b: w.progress.emit(a, b),
                                      abort=lambda: bool(getattr(w, "cancelled", False)))
        except backup.BackupError as e:
            if getattr(e, "cancelled", False):
                raise backup.BackupError(_("Cancelled – no file was saved, nothing was changed on the FM-1.")) from e
            raise
        except OSError as e:
            from .. import firmware as _fw
            w.log.emit(_("Technical details: ") + _fw.explain(e))
            raise RuntimeError(_("The backup was read but not saved: {error}").format(error=_fw.friendly_error(e))) from e
        w.log.emit(_("Saved: {size} – firmware {firmware} {version}").format(
            size=fmt_size(path.stat().st_size), firmware=fw or '?', version=version))
        w.log.emit(_("File: {path}").format(path=path))
        try:
            prune(folder, ctx.settings.keep_backups)
        except OSError as e:
            w.log.emit(_("Old automatic backups could not be deleted: {error}").format(error=e.strerror or e))
        _mirror_quiet(ctx, path, w.log.emit)
        return path

    fm1open = fm1open_target(ctx)

    def said(path) -> str:
        m = AB.read_meta(path)
        size = fmt_size(Path(path).stat().st_size)
        if fm1open:                                 # (its saved projects were loaded in turn: not “nothing changed”)
            return _("Backup saved: {name} ({size}). The FM-1 shows your working project again (marked as changed "
                     "when saved projects were read).").format(name=Path(path).name, size=size)
        if m:
            return _("Backup saved: {name} ({parts} parts, {projects} projects, {size}). Nothing was changed on "
                     "the FM-1.").format(name=Path(path).name, parts=m.objects, projects=m.projects, size=size)
        return _("Backup saved: {name} ({size}). Nothing was changed on the FM-1.").format(name=Path(path).name,
                                                                                          size=size)
    from .feedback import open_folder_action
    d = ctx.job(parent, _("Backup"), work, done=said, actions=[open_folder_action(lambda p: Path(p).parent)],
                cancellable=(kind != "auto"))
    return d.result_value if d.ok else None


def _mirror_quiet(ctx, path: Path, log=None):
    target = AB.settings().get("mirror")
    if not target:
        return
    try:
        AB.mirror_file(path, ctx.settings.backups_dir, Path(target))
        AB.mirror_missing(Path(path).parent, ctx.settings.backups_dir, Path(target))   # (e.g. after a rename)
        AB.STATUS.mirror = _("Mirror up to date ({time})").format(time=time.strftime('%H:%M'))
        if log:
            log(_("Mirrored and verified: {target}").format(target=target))
        _prune_mirror(ctx.settings.backups_dir, Path(target), ctx.settings.keep_backups, log)
    except OSError as e:
        AB.STATUS.mirror = _("Mirror not possible: {error}").format(error=e)
        if log:
            log(AB.STATUS.mirror)


def _prune_mirror(root: Path, target: Path, keep: int, log=None) -> int:
    """the mirror's retention (only automatic backups the app copied there and already deleted here)"""
    try:
        gone = AB.prune_mirror(root, target, keep)
    except OSError as e:
        if log:
            log(_("Old automatic backups in the mirror could not be deleted: {error}").format(error=e.strerror or e))
        return 0
    if gone and log:
        log(ngettext("{n} old automatic backup deleted in the mirror as well (like here).",
                     "{n} old automatic backups deleted in the mirror as well (like here).", len(gone)).format(
            n=len(gone)))
    return len(gone)


def prune(folder: Path, keep: int):
    """Delete old automatic backups: the last `keep`, one per month, the newest per firmware and
    all pinned ones stay; the app never deletes manual backups."""
    if keep <= 0:
        return
    AB.prune(folder, keep)


# ------------------------------------------------------- Automatic ---

class AutoBackupService(QObject):
    """Automatic backups on connect and (optionally) periodically – never during other access."""
    updated = pyqtSignal()

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.running = False
        self._seen = ""
        self._retries = 0
        self._waiting = False                  # a "look again" of announce() is on its way
        self._pending = None                   # the announced backup: {"reason", "force", "left", "note", "device"}
        self.connect_timer = QTimer(self)
        self.connect_timer.setSingleShot(True)
        self.connect_timer.timeout.connect(lambda: self.run(_("on connect")))
        self.count_timer = QTimer(self)        # the announcement's countdown, one tick per second
        self.count_timer.setInterval(1000)
        self.count_timer.timeout.connect(self._count)
        self.tick = QTimer(self)
        self.tick.timeout.connect(self._periodic)
        self.tick.start(60_000)
        ctx.changed.connect(self._changed)

    def _sloop3_target(self):
        """SLOOP 3 is connected and its automatic backups are switched on (off by default) -> its Info, else None"""
        c = self.ctx
        s3 = getattr(c, "sloop3", None)
        if s3 is None or c.connected or not getattr(c, "midi_connected", False) or not AB.settings().get("sloop3"):
            return None
        return s3

    def _target_ok(self) -> bool:
        """a device the automatic backup may read: a Felucca-family firmware, or SLOOP 3 when switched on"""
        return self.ctx.connected or self._sloop3_target() is not None

    def _changed(self):
        c = self.ctx
        key = f"{c.port.key if c.port else ''}|{c.profile.id if c.profile else ''}" if self._target_ok() else ""
        if getattr(c, "is_virtual", False):
            key = ""                           # the studio twin: no automatic backups (its state lives in the studio)
        prev, self._seen = self._seen, key
        if key and key != prev:
            self._retries = 0
            self._waiting = False
            self._cancel_announcement()            # (one for another device, if any)
            if AB.settings()["on_connect"]:
                self.announce(_("on connect"))
        if not key:
            self.connect_timer.stop()
            self._cancel_announcement()

    # ---- announcement: a backup stops playback on the FM-1, so it never starts without a word (CD-12)
    def _skipped_today(self) -> bool:
        p = self.ctx.profile
        skip = AB.settings().get("skip_day")
        return bool(p and isinstance(skip, dict) and skip.get(p.id) == dt.date.today().isoformat())

    def announce(self, reason: str, force: bool = False) -> bool:
        """say that an automatic backup is about to start (with the seconds left and the choices “Skip today” /
        “Back up now”), then start it. Nothing is announced when no backup is due. -> True if one was announced."""
        c = self.ctx
        if self._pending is not None or self.running:
            return False
        if not self._target_ok() or not c.profile or getattr(c, "is_virtual", False) or self._skipped_today():
            return False
        why = self.busy_reason()
        if why:
            # (the device is in use – often only for a moment right after connecting: look again soon; one notice,
            # once it can really start, instead of one per attempt)
            if not self._waiting and self._retries < 30:
                self._retries += 1
                self._waiting = True
                key = self._seen

                def again():
                    self._waiting = False
                    if key == self._seen:          # (still the same device)
                        self.announce(reason, force)
                QTimer.singleShot(2000 if self._retries <= 5 else 60_000, again)
            AB.STATUS.add(_("Automatic backup is waiting ({reason}).").format(reason=why))
            self.updated.emit()
            return False
        s = AB.settings()
        try:
            due = force or AB.needs_backup(c.device_folder(c.settings.backups_dir), s["days"])
        except OSError:
            due = True                             # (run() reports the folder problem)
        try:
            delay = max(0, int(float(s["delay_s"])))
        except (TypeError, ValueError):
            delay = AB.DEFAULTS["delay_s"]
        if not due:                                # nothing will be read: no notice, only the status line (run)
            self.connect_timer.start(delay * 1000)
            return False
        self._pending = {"reason": reason, "force": force, "left": delay, "note": None, "device": c.profile.name}
        try:
            from .notify import center
            nc = center()
            if nc is not None:
                self._pending["note"] = nc.post(self._announce_text(), "info", action=(_("Skip today"), self.skip_today),
                                                more=[(_("Back up now"), self.backup_now)],
                                                lifetime=delay * 1000 + 1500, quiet=True)   # (gone once it
                # starts: nothing to read up on later, so it does not count on the bell)
        except Exception:                          # noqa: BLE001 – the notice must never stop the backup
            pass
        AB.STATUS.add(self._announce_text())
        self.updated.emit()
        if delay <= 0:
            self._start_pending()
        else:
            self.count_timer.start()
        return True

    def _announce_text(self) -> str:
        p = self._pending
        return _("Automatic backup of {device} starts in {n} s – playback on the FM-1 stops briefly").format(
            device=p["device"], n=p["left"])

    def _count(self):
        p = self._pending
        if p is None:
            self.count_timer.stop()
            return
        p["left"] -= 1
        if p["left"] <= 0:
            self._start_pending()
            return
        toast = getattr(p["note"], "toast", None)
        if toast is not None:
            try:
                toast.set_text(self._announce_text())
            except RuntimeError:                   # (the toast was closed: the backup still runs as announced)
                pass

    def _cancel_announcement(self):
        p, self._pending = self._pending, None
        self.count_timer.stop()
        toast = getattr(p["note"], "toast", None) if p else None
        if toast is not None:
            try:
                toast.dismiss()
            except RuntimeError:
                pass
        return p

    def _start_pending(self):
        p = self._cancel_announcement()
        if p is not None:
            self.run(p["reason"], p["force"])

    def backup_now(self):
        """the announcement's “Back up now”"""
        self._start_pending()

    def skip_today(self):
        """the announcement's “Skip today”: no automatic backup of this device until tomorrow (a manual one, Ctrl+B,
        is always possible)"""
        p = self._cancel_announcement()
        self.connect_timer.stop()
        prof = self.ctx.profile
        if prof is not None:
            s = AB.settings()
            today = dt.date.today().isoformat()
            old = s.get("skip_day") if isinstance(s.get("skip_day"), dict) else {}
            s["skip_day"] = {**{k: v for k, v in old.items() if v == today}, prof.id: today}
            config.save(self.ctx.settings)
        AB.STATUS.add(_("Automatic backup of {device} skipped for today.").format(
            device=(p or {}).get("device") or (prof.name if prof else "FM-1")))
        self.updated.emit()

    def _periodic(self):
        s = AB.settings()
        if s["periodic"] and self._target_ok() and self.ctx.profile:
            try:
                folder = self.ctx.device_folder(self.ctx.settings.backups_dir)
            except OSError as e:
                AB.STATUS.add(_("Automatic backup not possible: {error}").format(error=e))
                return
            if AB.needs_backup(folder, s["hours"] / 24):
                self.announce(_("periodic"), force=True)

    def busy_reason(self) -> str:
        c = self.ctx
        if not self._target_ok() or not c.profile:
            return _("no device")
        if getattr(c, "is_virtual", False):
            return _("Studio twin (not a real FM-1)")
        if c.hold:
            return _("firmware installation in progress")
        if self.running:
            return _("already running")
        if c.link._exclusive_depth:
            return _("device in use right now")
        win = getattr(c, "window", None)
        if win is not None:
            try:
                cur = win.stack.currentWidget()
                key = next((k for k, p in win.pages.items() if p is cur), "")
                if key in ("editor", "recorder"):
                    return _("editor/recording open")
                rec = getattr(getattr(win, "recorder", None), "rec", None)
                if rec is not None and rec.running:
                    return _("recording in progress")
            except Exception:                      # noqa: BLE001
                pass
        return ""

    def run(self, reason: str = "", force: bool = False) -> bool:
        reason = reason or _("on connect")
        c = self.ctx
        if not self._target_ok() or not c.profile or getattr(c, "is_virtual", False):
            return False
        try:
            folder = c.device_folder(c.settings.backups_dir)
        except OSError as e:
            AB.STATUS.add(_("Automatic backup not possible: {error}").format(error=e))
            c.message.emit(_("Automatic backup not possible: {error}").format(error=e))
            self.updated.emit()
            return False
        s = AB.settings()
        if not force and not AB.needs_backup(folder, s["days"]):
            AB.STATUS.add(ngettext("{device}: the last backup is up to date (younger than {n} day).",
                                   "{device}: the last backup is up to date (younger than {n} days).",
                                   int(s['days'])).format(device=c.profile.name, n=s['days']))
            self.updated.emit()
            return False
        why = self.busy_reason()
        if why:
            if self._retries < 30:
                self._retries += 1
                QTimer.singleShot(60_000, lambda: self.announce(reason, force))   # (announced once it can start)
            AB.STATUS.add(_("Automatic backup is waiting ({reason}).").format(reason=why))
            self.updated.emit()
            return False
        self.running = True
        prof, fw, version = c.profile, c.firmware_key, c.info.version if c.info else ""
        s3 = self._sloop3_target()
        if s3 is not None:                         # (SLOOP 3: its own key – it decides which commands are sent)
            from .. import sloop3 as _S3
            fw, version = _S3.KEY, s3.label
        link = c.link
        keep = c.settings.keep_backups
        root = c.settings.backups_dir

        def abort():
            return link._exclusive_depth > 1 or c.hold or link.closed

        def work(w, link):
            p = AB.capture_to_file(link, folder, prof, fw, version, _("automatic, {reason}").format(reason=reason), "auto",
                                   abort=abort)
            prune(folder, keep)
            target = s.get("mirror")
            if target:
                try:
                    AB.mirror_file(p, root, Path(target))
                    AB.mirror_missing(folder, root, Path(target))      # (e.g. after renaming the device)
                    AB.STATUS.mirror = _("Mirror up to date ({time})").format(time=time.strftime('%H:%M'))
                    _prune_mirror(root, Path(target), keep)
                except OSError as e:
                    AB.STATUS.mirror = _("Mirror not possible: {error}").format(error=e)
            return p

        def done(p):
            self.running = False
            AB.STATUS.last_path, AB.STATUS.last_time = p, time.time()
            AB.STATUS.add(_("Automatic backup of {device} ({reason}) saved.").format(device=prof.name, reason=reason))
            c.message.emit(_("Automatic backup of {device} saved.").format(device=prof.name))
            self.updated.emit()

        def fail(msg, tb):
            self.running = False
            AB.STATUS.add(_("Automatic backup not made: {error}").format(error=msg))
            c.message.emit(_("Automatic backup not made: {error}").format(error=msg))
            self.updated.emit()

        AB.STATUS.add(_("Automatic backup of {device} running …").format(device=prof.name))
        self.updated.emit()
        c.job(c.window, _("Automatic backup"), work, dialog=False, on_done=done, on_fail=fail)
        return True


# ------------------------------------------------------------ Page ---

class BackupsPage(QWidget):
    navigate = pyqtSignal(str)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.auto = AutoBackupService(ctx, self)
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)   # rows wrap
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)
        lay.addWidget(heading(_("Backups"), _("Complete backups (running music, all projects, user presets, "
                                         "settings). Same format as the web editor – files are interchangeable. "
                                         "Look inside, compare and restore parts: in the tab <b>Browse & Compare</b>.")))
        top = QHBoxLayout()
        self.chk_all = QCheckBox(_("Show backups of all devices"))
        self.chk_all.toggled.connect(self.refresh)
        top.addWidget(self.chk_all)
        self.chk_pinned = QCheckBox(_("pinned only"))
        self.chk_pinned.toggled.connect(self.refresh)
        top.addWidget(self.chk_pinned)
        top.addStretch(1)
        lay.addLayout(top)
        reflow(top)                                      # narrow: checkboxes stacked instead of cut off
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([_("Date"), _("Device"), _("Firmware"), _("Kind"), _("Content"), _("Size"),
                                     _("Note / Labels")])
        self.tree.setRootIsDecorated(False)
        self.tree.setSortingEnabled(True)
        self.tree.setMinimumHeight(260)
        self.tree.itemDoubleClicked.connect(lambda *_a: self._browse())
        lay.addWidget(self.tree, 1)
        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)

        def btn(ic, txt, fn, tip=""):
            b = QPushButton(icon(*ic), txt)
            b.clicked.connect(fn)
            if tip:
                b.setToolTip(tip)
            return b
        row = QHBoxLayout()
        for b in (btn(("document-save", "backup"), _("Back up now"), self._new, _("Ctrl+B")),
                  btn(("document-preview", "system-search"), _("View content …"), self._browse,
                      _("Opens the backup in the tab “Browse & Compare”: view projects, presets, settings, "
                      "compare with another state, restore single parts (also double-click)")),
                  btn(("document-revert", "edit-undo"), _("Restore everything …"), self._restore)):
            row.addWidget(b)
        # the rarely used ones in “More” (refinement review: 11 buttons were in two rows)
        more = []
        for b in (btn(("folder-music",), _("Extract projects"), self._extract),
                  btn(("document-edit",), pgettext("backup", "Note"), self._note),
                  btn(("tag", "bookmark-new"), _("Labels"), self._labels, _("e.g. “before firmware change”, “live set October”")),
                  btn(("pin", "window-pin", "emblem-favorite"), _("Pin"), self._pin,
                      _("Pinned backups are never deleted automatically")),
                  btn(("document-import", "document-open"), _("Add file …"), self._import,
                      _("A backup file (.json) – or the SLOOP 3 editor's own backup (.s3b), taken over as a SLOOP 3 "
                        "backup")),
                  btn(("document-export", "document-save-as"), _("As .s3b …"), self._export_s3b,
                      _("Save a SLOOP 3 backup as the SLOOP 3 editor's own file (.s3b: the project and your sounds)")),
                  btn(("folder-open",), _("Open folder"), self._open_folder)):
            more.append(b)
        self.b_delete = btn(("edit-delete",), _("Delete"), self._delete)
        self.b_more = more_button(*more, None, self.b_delete)
        row.addWidget(self.b_more)
        row.addStretch(1)
        lay.addLayout(row)
        reflow(row)                                      # button rows wrap at half the screen width
        lay.addWidget(self._flash_box())
        lay.addWidget(self._auto_box())
        ctx.changed.connect(self.refresh)
        self.auto.updated.connect(self._auto_status)
        self.auto.updated.connect(self.refresh)
        self.refresh()

    # ------------------------------------------------------- Automatic
    def _auto_box(self) -> QWidget:
        s = AB.settings()
        g = QGroupBox(_("Automatic backups"))
        f = QFormLayout(g)
        f.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)   # narrow: field below the long checkbox
        self.a_connect = QCheckBox(_("on connect, if the last backup is older than"))
        self.a_connect.setChecked(s["on_connect"])
        self.a_connect.setToolTip(_("Note: a backup briefly stops playback on the FM-1. The app announces it a few "
                                    "seconds before it starts – with “Skip today” you keep playing."))
        self.a_days = QSpinBox()
        self.a_days.setRange(1, 60)
        self.a_days.setSuffix(_(" day(s)"))
        self.a_days.setValue(int(s["days"]))
        self.a_days.setMaximumWidth(130)
        f.addRow(self.a_connect, self.a_days)
        self.a_periodic = QCheckBox(_("periodically while connected, every"))
        self.a_periodic.setChecked(s["periodic"])
        self.a_periodic.setToolTip(_("Note: a backup briefly stops playback on the FM-1. "
                                   "Never runs while the editor or a recording is open."))
        self.a_hours = QSpinBox()
        self.a_hours.setRange(1, 72)
        self.a_hours.setSuffix(_(" hours"))
        self.a_hours.setValue(int(s["hours"]))
        self.a_hours.setMaximumWidth(130)
        f.addRow(self.a_periodic, self.a_hours)
        self.a_sloop3 = QCheckBox(_("also for SLOOP 3 (not tested while the FM-1 plays)"))
        self.a_sloop3.setChecked(bool(s.get("sloop3")))
        self.a_sloop3.setToolTip(_("Off by default. A SLOOP 3 backup only reads, but reading while SLOOP 3 plays has "
                                   "not been tried on a real FM-1 yet. Switched on, it works like the others: "
                                   "announced first, from the next connection. “Back up now” works either way."))
        f.addRow("", self.a_sloop3)
        self.a_keep = QSpinBox()
        self.a_keep.setRange(1, 500)
        self.a_keep.setValue(int(self.ctx.settings.keep_backups or 20))
        self.a_monthly = QCheckBox(_("also keep the newest of each month"))
        self.a_monthly.setChecked(s["keep_monthly"])
        f.addRow(_("Keep automatic ones:"), self._h(self.a_keep, self.a_monthly))
        self.a_mirror = QLineEdit(s["mirror"])
        self.a_mirror.setPlaceholderText(_("optional: e.g. /mnt/nas/FM-1-Backups – every backup is copied and verified"))
        b_pick = QPushButton(icon("folder-open"), "…")
        b_pick.clicked.connect(self._pick_mirror)
        b_now = QPushButton(icon("folder-sync", "view-refresh"), _("Mirror now"))
        b_now.clicked.connect(self._mirror_now)
        f.addRow(_("Mirror folder:"), self._h(self.a_mirror, b_pick, b_now))
        self.a_mprune = QCheckBox(_("delete old automatic backups in the mirror too (like here)"))
        self.a_mprune.setChecked(bool(s.get("mirror_prune", True)))
        self.a_mprune.setToolTip(_("Keeps the mirror folder from growing without limit. Only automatic backups the "
                                   "app copied there itself, unchanged since, and that were already deleted here by "
                                   "“Keep automatic ones” are deleted there. Manual and pinned backups and all other "
                                   "files in the mirror folder are never touched."))
        f.addRow("", self.a_mprune)
        mnote = QLabel(_("In the mirror the app only deletes automatic backups it copied there itself and already "
                         "deleted here – never manual or pinned ones, never other files. Off: the mirror keeps "
                         "everything (and grows)."))
        mnote.setWordWrap(True)
        mnote.setMinimumWidth(0)
        mnote.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        mnote.setStyleSheet("color: palette(mid);")
        f.addRow("", mnote)
        for wdg in (self.a_connect, self.a_periodic, self.a_monthly, self.a_mprune, self.a_sloop3):
            wdg.toggled.connect(self._save_auto)
        for wdg in (self.a_days, self.a_hours, self.a_keep):
            wdg.valueChanged.connect(self._save_auto)
        self.a_mirror.editingFinished.connect(self._save_auto)
        self.a_status = QLabel()
        self.a_status.setWordWrap(True)
        self.a_status.setMinimumWidth(0)
        self.a_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        f.addRow(_("Status:"), self.a_status)
        hint = QLabel(_("A backup briefly stops playback on the FM-1. Automatic backups are therefore announced a few "
                      "seconds before they start (“Skip today” / “Back up now”) and only run when "
                      "nothing else is happening with the device – never during an installation, in the editor or "
                      "during a recording. The app cannot see whether the FM-1 is playing. Before every firmware "
                      "installation the app backs up by default, labelled "
                      "with the old firmware (no backup only after explicit confirmation in the installation plan)."))
        hint.setWordWrap(True)
        hint.setMinimumWidth(0)
        hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        hint.setStyleSheet("color: palette(mid);")
        f.addRow(hint)
        self._auto_status()
        return g

    @staticmethod
    def _h(*ws):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        for x in ws:
            h.addWidget(x)
        h.addStretch(0)
        return w

    def _save_auto(self, *_args):
        s = AB.settings()
        s.update(on_connect=self.a_connect.isChecked(), days=self.a_days.value(), periodic=self.a_periodic.isChecked(),
                 hours=self.a_hours.value(), keep_monthly=self.a_monthly.isChecked(),
                 mirror=self.a_mirror.text().strip(), mirror_prune=self.a_mprune.isChecked(),
                 sloop3=self.a_sloop3.isChecked())
        self.ctx.settings.keep_backups = self.a_keep.value()
        config.save(self.ctx.settings)

    def _pick_mirror(self):
        d = QFileDialog.getExistingDirectory(self, _("Choose mirror folder"), self.a_mirror.text() or str(Path.home()))
        if d:
            self.a_mirror.setText(d)
            self._save_auto()

    def _mirror_now(self):
        self._save_auto()
        target = AB.settings()["mirror"]
        if not target:
            show_error(self, _("No mirror folder"), _("Please enter a mirror folder first (e.g. a NAS drive)."))
            return
        from .common import JobDialog

        def work(w):
            ok, bad, msgs = AB.mirror_all(self.ctx.settings.backups_dir, Path(target))
            for m in msgs:
                w.log.emit(m)
            if not bad:
                _prune_mirror(self.ctx.settings.backups_dir, Path(target), self.ctx.settings.keep_backups, w.log.emit)
            w.log.emit(_("{ok} backups verified in the mirror, {bad} errors.").format(ok=ok, bad=bad))
            AB.STATUS.mirror = _("Mirror: {ok} verified, {bad} errors ({time})").format(ok=ok, bad=bad,
                                                                                    time=time.strftime('%H:%M'))
            return ok, bad
        from . import feedback
        feedback.run(self, _("Mirror backups"), work,
                     done=lambda r: (_("Mirror updated: {ok} backups copied and verified, {bad} ERRORS (see log). "
                                       "Target: {target}") if r[1] else
                                     _("Mirror updated: {ok} backups copied and verified, no errors. Target: {target}")
                                     ).format(ok=r[0], bad=r[1], target=target))
        self._auto_status()

    def _auto_status(self):
        st = AB.STATUS
        lines = [st.text]
        if st.mirror:
            lines.append(st.mirror)
        self.a_status.setText("<br>".join(lines))
        self.a_status.setToolTip("\n".join(st.history) or _("nothing yet"))

    # ------------------------------------------------------------ List
    def _folder(self) -> Path:
        if self.chk_all.isChecked() or not self.ctx.profile:
            return self.ctx.settings.backups_dir
        return self.ctx.device_folder(self.ctx.settings.backups_dir)

    def refresh(self):
        self.tree.setSortingEnabled(False)
        self.tree.clear()
        try:
            folder = self._folder()
        except OSError as e:
            self.info.setText(_("<b>Backup folder not reachable.</b> {error}").format(error=e))
            return
        total = 0
        self._flash_refresh(folder)
        metas = AB.list_backups(folder, include_damaged=True)
        for m in metas:
            if self.chk_pinned.isChecked() and not m.pinned:
                continue
            if m.damaged:
                it = _Row([dt.datetime.fromtimestamp(m.mtime).strftime("%d.%m.%Y %H:%M") if m.mtime
                           else "?", m.device or m.path.parent.name, "–", _("damaged"),
                           _("file not readable"), fmt_size(m.size), m.path.name])
                it.setData(0, Qt.ItemDataRole.UserRole, str(m.path))
                it.setData(0, SORT, float(m.mtime or 0))
                it.setData(5, SORT, float(m.size))
                it.setData(1, Qt.ItemDataRole.UserRole, "damaged")
                it.setIcon(0, icon("dialog-warning", "emblem-important"))
                for c in range(7):
                    it.setToolTip(c, _("{path}\nDamaged: {problem}. Restoring is not possible – delete it or "
                                       "recover it from the mirror folder.").format(path=m.path, problem=m.damaged))
                    it.setForeground(c, QColor("#da4453"))
                self.tree.addTopLevelItem(it)
                total += m.size
                continue
            note = " · ".join(([m.note] if m.note else []) + [f"#{x}" for x in m.labels])
            it = _Row([m.when.astimezone().strftime("%d.%m.%Y %H:%M"), m.device or m.path.parent.name,
                       fw_label(m.firmware), _(KIND_TEXT[m.kind]) if m.kind in KIND_TEXT else m.kind,
                       AB.content_text(m.projects, m.presets, m.objects), fmt_size(m.size), note])
            it.setData(0, Qt.ItemDataRole.UserRole, str(m.path))
            it.setData(0, SORT, m.when.timestamp())
            it.setData(5, SORT, float(m.size))
            it.setToolTip(0, str(m.path))
            it.setToolTip(4, _("Parts = separately storable building blocks of the backup (running music, settings, "
                             "every project slot, every preset bank, every sample slot)"))
            if note:
                it.setToolTip(6, note)
            if m.pinned:
                it.setIcon(0, icon("pin", "window-pin", "emblem-favorite"))
                it.setToolTip(6, _("pinned – never deleted automatically"))
            if m.fmt == backup.SLOOP3_FORMAT:
                it.setToolTip(4, _("SLOOP 3 backup (the app's own file: project, sounds, banks – not the samples). "
                                   "It goes back only onto an FM-1 that runs SLOOP 3."))
            elif m.fmt != backup.FORMAT:
                it.setToolTip(4, _("SLOOP backup (format of the SLOOP web editor) – interchangeable in both directions"))
            self.tree.addTopLevelItem(it)
            total += m.size
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(0, Qt.SortOrder.DescendingOrder)
        for c in range(6):
            self.tree.resizeColumnToContents(c)
        n = self.tree.topLevelItemCount()
        bad = sum(1 for m in metas if m.damaged)
        why = no_backup_reason(self.ctx) if self.ctx.port is not None else ""
        if not why and fm1open_target(self.ctx):
            why = _(FM1OPEN_BACKUP_NOTE)                # (what it holds, how it is read, what was tested)
        if n:
            self.info.setText(ngettext("{n} backup, {size} in {folder}", "{n} backups, {size} in {folder}", n).format(
                n=n, size=fmt_size(total), folder=folder) +
                (" – <b style='color:#da4453'>" + _("{n} damaged").format(n=bad) + "</b>" if bad else "") +
                (f"<br><small>{why}</small>" if why else ""))
        elif why:
            self.info.setText(_("<b>No backups of this device yet.</b> {reason}").format(reason=why))
        else:
            self.info.setText(_("No backups yet – here's how: connect the FM-1 and click “Back up now” (Ctrl+B). "
                              "Automatic backups are set up below."))

    def _open_folder(self):
        try:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._folder())))
        except OSError as e:
            show_error(self, _("Folder not reachable"), str(e))

    def _sel(self) -> Path | None:
        it = self.tree.currentItem()
        return Path(it.data(0, Qt.ItemDataRole.UserRole)) if it else None

    def _sel_ok(self) -> Path | None:
        """selected backup if it is readable (otherwise a notice)"""
        it = self.tree.currentItem()
        if it is not None and it.data(1, Qt.ItemDataRole.UserRole) == "damaged":
            show_error(self, _("Backup damaged"), _("{name} cannot be read. Restoring and opening are not possible – deleting is.").format(
                name=Path(it.data(0, Qt.ItemDataRole.UserRole)).name))
            return None
        return self._sel()

    def _new(self):
        note, ok = QInputDialog.getText(self, _("Backup"), _("Note (optional):"))
        if ok:
            make_backup(self.ctx, self, note.strip())
            self.refresh()

    def _browse(self):
        p = self._sel_ok()
        win = getattr(self.ctx, "window", None)
        if p and win is not None and win.page("backup_browser") is not None:
            win.go("backup_browser", path=str(p))
        elif p:
            self._details()

    def _details(self):
        p = self._sel()
        if not p:
            return
        from .. import backup_inspect as BI
        try:
            r = BI.inspect(p)
        except Exception as e:  # noqa: BLE001
            show_error(self, _("Backup damaged"), str(e))
            return
        lines = [f"<b>{p.name}</b>", _("Firmware: {firmware}").format(firmware=r.firmware),
                 _("Created: {date}").format(date=fmt_date(r.created)), r.summary(), ""]
        lines += [f"{o.title}: {fmt_size(o.size)}" for o in r.objects if o.used]
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox(QMessageBox.Icon.Information, _("Backup"), "<br>".join(lines), parent=self).exec()

    def _restore(self):
        p = self._sel_ok()
        if not p:
            return
        from . import sloop3_ui                     # (SLOOP 3 and its backups: their own way, none of the commands
        if sloop3_ui.handles_restore(self, self.ctx, p):     # below is sent to it)
            self.refresh()
            return
        why = no_backup_reason(self.ctx)
        if not why and fm1open_target(self.ctx):        # (backed up from here; restored from here: not offered)
            why = _("This page does not restore onto an FM-1 with FM1 Open. Open the backup in the Studio and use "
                    "“Write back to the FM-1 …” there (it makes a safety backup first) – that was never run on a real "
                    "FM-1.")
        if why:
            show_error(self, _("Restore not possible"), why)
            return
        if hasattr(self.ctx, "confirm_unit") and not self.ctx.confirm_unit(self):    # (which FM-1 is it?)
            return
        try:
            a = backup.load_file(p)
        except Exception as e:  # noqa: BLE001
            show_error(self, _("Backup damaged"), str(e))
            return
        comp = a.companion
        # same check as on the devices page and as the restore itself: by backup protocol and by where the objects
        # live on this firmware (the device's inventory is read for it – that stops playback, as the restore will)
        from .. import backup_inspect as BI
        try:
            rep = BI.inspect(p)
        except Exception as e:  # noqa: BLE001
            show_error(self, _("Backup damaged"), str(e))
            return
        key = self.ctx.firmware_key or ""
        version = self.ctx.info.version if self.ctx.info else ""
        proto, ids_dev = "", None
        if key != backup.FM1OPEN_KEY and not a.fm1open:
            d = self.ctx.job(self, _("Check target"), lambda w, link: backup.device_inventory(link, key),
                             close_on_success=True)
            if not d.ok:
                return
            proto, v, ids_dev = d.result_value
            version = v or version
        compat = BI.compatibility(rep, key, version, ids_dev, proto=proto)
        if not compat.ok:
            show_error(self, _("Restore not possible"),
                       f"<b>{p.name}</b><br><br>{compat.reason}" +
                       ("<br><br>" + _("What is possible:") + "<ul>" + "".join(f"<li>{x}</li>" for x in compat.possible) + "</ul>"
                        if compat.possible else ""))
            return
        warn = ""
        if comp.get("device_id") and self.ctx.profile and comp["device_id"] != self.ctx.profile.id:
            warn += "<br><br>" + _("The backup comes from another device ({device}). That is allowed.").format(
                device=comp.get('device'))
        if self.ctx.profile:
            everything = _("Everything on <b>{device}</b> will be replaced by the state of {date}: running music, all "
                           "projects, presets and settings.").format(device=self.ctx.profile.name,
                                                                     date=fmt_date(a.created))
        else:
            everything = _("Everything on <b>the FM-1</b> will be replaced by the state of {date}: running music, all "
                           "projects, presets and settings.").format(date=fmt_date(a.created))
        if not confirm(self, _("Restore backup"),
                       everything + "<br><br>" +
                       _("A safety backup of the current state is made automatically first.") + "<br>" +
                       _("Restore only parts? Use the tab “Browse & Compare”.") + warn +
                       ("<br><br>" + _("<b>SLOOP:</b> Please stop the song on the FM-1 first (STOP) – otherwise SLOOP "
                                       "refuses the restore.") if a.sloop else ""),
                       _("Restore"), danger=True):
            return
        safety = make_backup(self.ctx, self, _("automatic, before restoring {name}").format(name=p.name), "auto")
        if safety is None and not confirm(self, _("No safety backup"),
                                          _("The safety backup failed. Restore anyway?"),
                                          _("Restore anyway"), danger=True):
            return

        fw_key = self.ctx.firmware_key or ""
        state = {"error": None}
        planned = [o["id"] for o in a.objects]

        def work(w, link):
            w.log.emit(_("Asking the device whether it takes every part before anything is replaced …") if not a.sloop else
                       _("Checking the backup and writing it in SLOOP's order: banks, projects, settings, "
                         "samples …"))
            try:
                backup.restore(link, a, progress=lambda x, y: w.progress.emit(x, y), firmware_key=fw_key)
            except Exception as e:
                state["error"] = e
                for i in getattr(e, "written", None) or []:
                    w.log.emit(_("✓ {part} written").format(part=backup.object_title(i, a.sloop)))
                w.log.emit(backup.written_text(e, planned, a.sloop, full=True))
                raise
            w.log.emit(_("Done. The FM-1 now plays the state from the backup."))
            return len([o for o in a.objects if o.get("size")]) if not a.sloop else len(a.objects)
        when = fmt_date(a.created)
        after = " " + (_("The previous state is in the safety backup {name}.").format(name=safety.name) if safety
                       else _("There is NO safety backup of the previous state."))

        def failed(m):
            e = state["error"]
            where = backup.written_text(e, planned, a.sloop) if e is not None else ""
            return _("Restore failed: {error}").format(error=m) + f"<br>{where}{after}"
        self.ctx.job(self, _("Restore backup"), work,
                     cancel_tip=_("A complete restore cannot be cancelled safely – please wait. "
                                  "Single parts are restored in the tab “Browse & Compare”."),
                     done=lambda n: _("Restore complete: {n} parts of the state of {date} written – running "
                                      "music, projects, presets and settings.").format(n=n, date=when) + after,
                     fail_text=failed)
        self.refresh()

    def _extract(self):
        p = self._sel_ok()
        if not p:
            return
        try:
            a = backup.load_file(p)
        except Exception as e:  # noqa: BLE001
            show_error(self, _("Backup damaged"), str(e))
            return
        objs = projects.projects_from_backup(a)
        if not objs:
            show_error(self, _("No projects"), _("This backup contains no saved projects."))
            return
        dest = self.ctx.settings.projects_dir
        dev = (a.companion or {}).get("device", "")
        what = _("Section") if a.sloop else _("Slot")
        try:
            for slot, data in objs:
                name = _("{device} {what} {slot}").format(
                    device=dev or 'FM-1', what=what, slot='ABCD'[slot - 1] if a.sloop and 1 <= slot <= 4 else slot)
                projects.save_project(dest, name, data, a.firmware, dev,
                                      source=_("Backup {name}, {what} {slot}").format(name=p.name, what=what, slot=slot))
        except OSError as e:
            from .common import fs_error_text
            show_error(self, _("Not saved"), fs_error_text(e, _("projects not written to the library")))
            return
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox(QMessageBox.Icon.Information, _("Projects extracted"),
                    ngettext("{n} project is now in the project library ({folder}). There you can rename and "
                             "load it. Nothing was changed on the FM-1.",
                             "{n} projects are now in the project library ({folder}). There you can rename and "
                             "load them. Nothing was changed on the FM-1.", len(objs)).format(n=len(objs), folder=dest),
                    parent=self).exec()
        win = getattr(self.ctx, "window", None)
        if win is not None and hasattr(win, "projects"):
            try:
                win.projects.refresh_library()
            except Exception:  # noqa: BLE001
                pass

    def _note(self):
        p = self._sel_ok()
        if not p:
            return
        m = AB.read_meta(p)
        txt, ok = QInputDialog.getText(self, pgettext("backup", "Note"), _("Note for the backup:"), text=m.note if m else "")
        if ok:
            self._set_meta(p, note=txt)

    def _labels(self):
        p = self._sel_ok()
        if not p:
            return
        m = AB.read_meta(p)
        txt, ok = QInputDialog.getText(self, _("Labels"), _("Labels, separated by commas\n"
                                                            "(e.g. before firmware change, live set October):"),
                                       text=", ".join(m.labels) if m else "")
        if ok:
            self._set_meta(p, labels=[x.strip() for x in txt.split(",") if x.strip()])

    def _pin(self):
        p = self._sel_ok()
        if not p:
            return
        m = AB.read_meta(p)
        self._set_meta(p, pinned=not (m and m.pinned))

    def _set_meta(self, p: Path, **kw):
        try:
            AB.set_meta(p, **kw)
            what = {"note": _("note saved"), "labels": _("labels saved"),
                    "pinned": _("pinned – never deleted automatically") if kw.get("pinned") else _("no longer pinned")}
            self.ctx.message.emit(f"{p.name}: " + ", ".join(what[k] for k in kw if k in what))
        except (OSError, ValueError, backup.BackupError) as e:
            from .common import fs_error_text
            show_error(self, _("Not saved"), fs_error_text(e, _("{name} cannot be changed").format(name=p.name))
                       if isinstance(e, OSError) else f"{p.name}: {e}")
        self.refresh()

    def _import(self):
        files, _filter = QFileDialog.getOpenFileNames(self, _("Add backup files"), str(Path.home() / "Downloads"),
                                                      _("Backups (*.json *.s3b)"))
        from .common import fs_error_text
        for f in files:
            if Path(f).suffix.lower() == ".s3b":
                if not self._import_s3b(Path(f)):
                    break
                continue
            try:
                from .. import backup_inspect as BI
                BI.inspect(Path(f))
            except Exception as e:  # noqa: BLE001
                show_error(self, _("Not a valid file"), f"{Path(f).name}: {e}")
                continue
            try:
                folder = self._folder()
                dest = folder / Path(f).name
                if dest.exists():
                    if dest.read_bytes() == Path(f).read_bytes():
                        self.ctx.message.emit(_("{name} is already in the backup folder (identical) – nothing copied.").format(
                            name=Path(f).name))
                        continue
                    n = 2
                    while dest.exists():
                        dest = folder / f"{Path(f).stem} ({n}){Path(f).suffix}"
                        n += 1
                shutil.copy2(f, dest)
                self.ctx.message.emit(_("Backup added: {name} (copy, the original stays)").format(name=dest.name))
            except OSError as e:
                show_error(self, _("Not copied"), fs_error_text(e, _("{name} not copied").format(name=Path(f).name)))
                break
        self.refresh()

    # ------------------------------------------------- SLOOP 3's .s3b
    def _import_s3b(self, src: Path) -> bool:
        """the SLOOP 3 editor's backup file -> a SLOOP 3 backup in the device's folder. -> False: stop the import"""
        from .. import sloop3bk as B
        from .common import fs_error_text
        try:
            raw = src.read_bytes()
            places = B.s3b_projects(raw)
        except OSError as e:
            show_error(self, _("Not copied"), fs_error_text(e, _("{name} not copied").format(name=src.name)))
            return False
        except B.Sloop3BackupError as e:
            show_error(self, _("Not a valid file"), f"{src.name}: {e}")
            return True
        place = None
        if len(places) > 1:                         # (a backup of SLOOP 3 before 3.3.5: 8 places, one goes in)
            items = [_("project {n}").format(n=k + 1) for k in places]
            pick, ok = QInputDialog.getItem(
                self, _("Which project?"),
                _("{name} holds {n} projects (SLOOP 3 before 3.3.5 had 8 places; now it keeps one). Which one should "
                  "the backup hold?").format(name=src.name, n=len(places)), items, len(items) - 1, False)
            if not ok:
                return True
            place = places[items.index(pick)]
        prof = self.ctx.profile
        try:
            f = B.from_s3b(raw, place, AB.companion_block(prof, B.S3.KEY, B.NAME_S3B,
                                                          _("from {name}").format(name=src.name), "manuell"),
                           name=src.name)
            folder = self._folder()
            dest = folder / AB.backup_filename(prof.name if prof else "FM-1", B.S3.KEY)
            n = 2
            while dest.exists():
                dest = dest.with_name(f"{dest.stem} ({n}).json")
                n += 1
            backup.write_file(dest, f)
        except B.Sloop3BackupError as e:
            show_error(self, _("Not a valid file"), f"{src.name}: {e}")
            return True
        except OSError as e:
            show_error(self, _("Not copied"), fs_error_text(e, _("{name} not copied").format(name=src.name)))
            return False
        self.ctx.message.emit(_("SLOOP 3 editor backup taken over: {name} → {dest} (the project and your sounds; an "
                                ".s3b has no banks or settings)").format(name=src.name, dest=dest.name))
        return True

    def _export_s3b(self):
        p = self._sel_ok()
        if not p:
            return
        from .. import sloop3bk as B
        from .common import fs_error_text
        try:
            f = json.loads(p.read_text("utf-8"))
            m = B.objects(f)
        except (OSError, ValueError, RecursionError, UnicodeDecodeError, B.Sloop3BackupError) as e:
            show_error(self, _("Not possible"), _("Only a SLOOP 3 backup can be saved as .s3b ({name}: {error}).").format(
                name=p.name, error=e))
            return
        project = "saved"
        if m.get(B.PROJECT) and m.get(B.NOW) and m[B.PROJECT] != m[B.NOW]:
            items = [_("the project saved on the FM-1"), _("the project as it was at that moment (unsaved changes "
                                                            "too)")]
            pick, ok = QInputDialog.getItem(self, _("Which project?"),
                                            _("An .s3b holds one project. This backup has two different ones:"),
                                            items, 0, False)
            if not ok:
                return
            project = "saved" if pick == items[0] else "now"
        dest, _filter = QFileDialog.getSaveFileName(
            self, _("Save as .s3b"), str(Path.home() / s3b_file_name(f)),
            _("SLOOP 3 editor backup (*.s3b)"))
        if not dest:
            return
        try:
            data = B.to_s3b(f, project)
            Path(dest).write_bytes(data)
        except B.Sloop3BackupError as e:
            show_error(self, _("Not possible"), str(e))
            return
        except OSError as e:
            show_error(self, _("Not saved"), fs_error_text(e, _("{name} cannot be written").format(name=Path(dest).name)))
            return
        self.ctx.message.emit(_("Saved for the SLOOP 3 editor: {name} – its “Restore” on the page “Projects” takes it "
                                "(the project and your sounds).").format(name=Path(dest).name))

    # ------------------------------------------------- flash backups
    def _flash_box(self) -> QWidget:
        g = self.flash_box = QGroupBox(_("Flash backups (the whole flash)"))
        v = QVBoxLayout(g)
        self.flash_tree = QTreeWidget()
        self.flash_tree.setHeaderLabels([_("Date"), _("Device"), _("Size"), _("Flash chip"), _("Check"), _("File")])
        self.flash_tree.setRootIsDecorated(False)
        self.flash_tree.setSortingEnabled(True)
        self.flash_tree.setMinimumHeight(90)
        self.flash_tree.setMaximumHeight(170)            # (a few rows; the data backups above keep the room)
        v.addWidget(self.flash_tree)
        row = QHBoxLayout()
        b = self.flash_backup_btn = QPushButton(icon("document-save", "drive-harddisk"), _("Back up the whole flash"))
        b.setObjectName("flashBackupBtn")
        b.setToolTip(_("With M-Flasher in USB download mode: reads the whole flash twice, compares both reads and "
                       "keeps one copy here. Reads only."))
        b.clicked.connect(self._flash_backup)
        row.addWidget(b)
        b = self.flash_restore_btn = QPushButton(icon("document-revert", "edit-undo"), _("Write back …"))
        b.setObjectName("flashRestoreBtn")
        b.setToolTip(_("Writes the selected flash backup back with M-Flasher – only onto the FM-1 it came from (same "
                       "unit ID and flash chip), after a fresh backup of its current state and your confirmation."))
        b.clicked.connect(self._flash_restore)
        row.addWidget(b)
        b = self.flash_import_btn = QPushButton(icon("document-import", "document-open"), _("Import a flash backup …"))
        b.setObjectName("flashImportBtn")
        from .flash_tools import import_tip
        b.setToolTip(import_tip())
        b.clicked.connect(self._flash_import)
        more = [b]
        b = QPushButton(icon("folder-open"), _("Show in folder"))
        b.clicked.connect(self._flash_show)
        more.append(b)
        b = QPushButton(icon("audio-x-wav", "audio-x-generic"), _("Samples to the library"))
        b.setToolTip(_("Take SLOOP 3's samples USR1–USR4 out of the selected flash backup, as WAV files into the "
                       "sample library. Nothing is sent to an FM-1."))
        b.clicked.connect(self._flash_samples)
        more.append(b)
        b = QPushButton(icon("document-open"), _("Samples from a file …"))
        b.setToolTip(_("The same from a flash copy M-Flasher saved (a .bin of the whole flash)"))
        b.clicked.connect(self._flash_samples_file)
        more.append(b)
        self.flash_more = more_button(*more)
        row.addWidget(self.flash_more)
        row.addStretch(1)
        v.addLayout(row)
        reflow(row)
        self.flash_info = QLabel()
        self.flash_info.setWordWrap(True)
        self.flash_info.setMinimumWidth(0)
        self.flash_info.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        v.addWidget(self.flash_info)
        note = QLabel(_("A flash backup is a copy of the FM-1's whole flash (1 MiB): made here or on Recovery › Tools with "
                        "M-Flasher in USB download mode, or in m-bootloader's MIDI MODE (Firmware+ › SLOOP 3). It "
                        "holds this unit's boot area and factory data, so “Write back …” writes it only onto the FM-1 "
                        "it came from – same unit ID and flash chip, checked by M-Flasher right before it writes – and "
                        "only after a fresh backup of the current state."))
        note.setWordWrap(True)
        note.setMinimumWidth(0)
        note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        note.setStyleSheet("color: palette(mid);")
        v.addWidget(note)
        return g

    def _flash_refresh(self, folder: Path):
        """the list at once (descriptions only; files checked before and unchanged: their result), the check of the
        others (SHA-256 + CRC-32 of 1 MiB each) in the background"""
        from .. import flashdump as FD
        try:
            found = FD.list_backups(folder, verify=False)
        except OSError:
            found = []
        self._flash_fill(found)
        if any(fb.ok is None and not fb.problem for fb in found):
            self._flash_gen = getattr(self, "_flash_gen", 0) + 1
            gen = self._flash_gen

            def done(res):
                if gen == self._flash_gen:
                    self._flash_fill(res)
            run_job(self, lambda w: FD.list_backups(folder, verify=True), on_done=done)

    def _flash_fill(self, found):
        self.flash_tree.setSortingEnabled(False)
        self.flash_tree.clear()
        for fb in found:
            if fb.ok:
                check = _("✓ matches – CRC-32 {crc}, the chip's own when copied").format(crc=fb.crc32 or "?")
            elif fb.ok is False:
                check = _("✗ {problem}").format(problem=fb.problem)
            else:
                check = fb.problem or _("not checked")
            chip = " ".join(x for x in (fb.chip, fb.jedec and f"({fb.jedec})") if x) or "–"
            it = _Row([fb.when.strftime("%d.%m.%Y %H:%M"), fb.device or fb.path.parent.parent.name, fmt_size(fb.size),
                       chip, check, fb.path.name])
            it.setData(0, Qt.ItemDataRole.UserRole, str(fb.path))
            it.setData(0, SORT, fb.when.timestamp())
            it.setData(2, SORT, float(fb.size))
            it.setToolTip(0, str(fb.path))
            it.setToolTip(4, check + ("\n" + fb.read_through if fb.read_through else ""))
            if fb.ok is False:
                for c in range(6):
                    it.setForeground(c, QColor("#da4453"))
            self.flash_tree.addTopLevelItem(it)
        self.flash_tree.setSortingEnabled(True)
        self.flash_tree.sortByColumn(0, Qt.SortOrder.DescendingOrder)
        for c in range(5):
            self.flash_tree.resizeColumnToContents(c)
        self.flash_info.setText(ngettext("{n} flash backup", "{n} flash backups", len(found)).format(n=len(found))
                                if found else _("No flash backups here yet."))

    def _flash_sel(self) -> Path | None:
        it = self.flash_tree.currentItem()
        if it is None:
            show_error(self, _("Nothing selected"), _("Please select a flash backup in the list first."))
            return None
        return Path(it.data(0, Qt.ItemDataRole.UserRole))

    def _flash_backup(self):
        from .flash_tools import backup_flow
        if backup_flow(self, self.ctx) is not None:
            self.refresh()

    def _flash_restore(self):
        p = self._flash_sel()
        if p is None:
            return
        from .flash_tools import restore_flow
        restore_flow(self, self.ctx, p)
        self.refresh()

    def _flash_import(self):
        from .flash_tools import import_flow
        if import_flow(self, self.ctx) is not None:
            self.refresh()

    def _flash_show(self):
        p = self._flash_sel()
        if p:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.parent)))

    def _flash_samples(self):
        p = self._flash_sel()
        if p:
            self.samples_from_flash(p)

    def _flash_samples_file(self):
        try:
            start = str(self._folder())
        except OSError:
            start = str(Path.home())
        f, _filter = QFileDialog.getOpenFileName(self, _("Flash copy (whole flash)"), start,
                                                 _("Flash copies (*.bin);;All files (*)"))
        if f:
            self.samples_from_flash(Path(f))

    def samples_from_flash(self, path: Path) -> list[Path] | None:
        """SLOOP 3's USR1–USR4 from a flash copy as WAV files into Samples › SLOOP 3 (flash) › <file>; offline.
        -> the files written (None: not possible)"""
        from .. import flashdump as FD, samples as SM
        from .common import fs_error_text
        dest = self.ctx.settings.samples_dir / "SLOOP 3 (flash)" / path.stem     # i18n: ignore (folder name)

        def work(w):                                 # (up to 4 × 16 zones decoded and written: in the background)
            try:
                return FD.extract(FD.read_image(path), dest)
            except FD.FlashDumpError as e:
                return f"{path.name}: {e}"
            except OSError as e:
                return fs_error_text(e, _("the WAV files cannot be written"))
        from .common import JobDialog
        d = JobDialog(self, _("Samples from the flash copy"), work, close_on_success=True)
        d.exec()
        res = d.result_value
        if not d.ok or isinstance(res, str):
            if d.ok:
                show_error(self, _("No samples taken out"), res)
            return None
        try:
            lib = SM.Library()
            for f in res.files:
                lib.add_file(f, root=self.ctx.settings.samples_dir, tags="sloop3")
        except Exception:  # noqa: BLE001 – the files are there; the library finds them on its next scan
            pass
        lines = []
        for sl in res.slots:
            if sl.used:
                lines.append(ngettext("{slot} “{name}”: {n} sound", "{slot} “{name}”: {n} sounds", len(sl.zones)).format(
                    slot=sl.label, name=sl.name or "?", n=len(sl.zones)))
            else:
                lines.append(f"{sl.label}: {sl.problem}")
        from PyQt6.QtWidgets import QMessageBox
        head = (ngettext("{n} WAV file is in {folder}:", "{n} WAV files are in {folder}:", len(res.files)).format(
            n=len(res.files), folder=dest) if res.files else _("No sample found in {name}.").format(name=path.name))
        QMessageBox(QMessageBox.Icon.Information, _("Samples from the flash copy"),
                    head + "<br>" + "<br>".join(lines) + "<br><br>" +
                    _("These four places are shared: SLOOP 2.8 keeps its samples at the same addresses and in the same "
                      "format, so a copy made under SLOOP 2.8 gives SLOOP 2.8's samples. Nothing was sent to an FM-1."),
                    parent=self).exec()
        win = getattr(self.ctx, "window", None)
        sp = getattr(win, "samples", None) if win is not None else None
        if sp is not None and hasattr(sp, "scan"):
            try:
                sp.scan()
            except Exception:  # noqa: BLE001
                pass
        return res.files

    def _delete(self):
        p = self._sel()
        if not p:
            return
        m = AB.read_meta(p)
        extra = "<br><br>" + _("<b>This backup is pinned.</b>") if m and m.pinned else ""
        if confirm(self, _("Delete"), _("Delete {name} permanently?").format(name=p.name) + extra, _("Delete"), danger=True):
            try:
                p.unlink(missing_ok=True)
                self.ctx.message.emit(_("Deleted: {name}").format(name=p.name))
            except OSError as e:
                show_error(self, _("Not deleted"), f"{p.name}: {e.strerror or e}")
            self.refresh()
