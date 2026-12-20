# SPDX-License-Identifier: GPL-3.0-only
"""Recovery › Tools and Settings › tool update check (offscreen, demo mode, German UI, no network):

* the Tools card lists M-Flasher, m-bootloader and SLOOP 3 with bundled version, version in use, checksum state and
  last check; "Show licence" opens the licence texts;
* "Check now" with FM1C_NO_NET=1 does not go online and says so;
* an offer found earlier shows an "Update" button; nothing is installed by itself;
* Settings: the tool check choice (daily / weekly / only at start / never), saved in config.json, disabled while
  the firmware check switch is off;
* "Into download mode", "Restart the FM-1", "Install m-bootloader", "Remove m-bootloader (original boot area)"
  (Recovery › Tools, the first two also in the Device menu) with the fake M-Flasher;
* "Back up the whole flash" (Recovery › Tools) and "Write back …" (Backups › Flash backups) with the fake
  M-Flasher (tests/fake_mflasher.py, synthetic ids): the copy is listed, the write-back asks the danger question,
  answers M-Flasher's "yes" only on a match, and an image of another unit is refused with nothing written.

  QT_QPA_PLATFORM=offscreen python3 tests/ui_tools_test.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("FM1C_LANG", "de")
home = Path(tempfile.mkdtemp(prefix="fm1c-tools-"))
for k, sub in (("XDG_CONFIG_HOME", ".config"), ("XDG_DATA_HOME", ".local/share"), ("XDG_CACHE_HOME", ".cache")):
    os.environ[k] = str(home / sub)
os.environ["HOME"] = str(home)
os.environ["FM1C_DEMO"] = "1"
os.environ["FM1C_NO_NET"] = "1"
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")

errors: list[str] = []
sys.excepthook = lambda t, v, tb: errors.append("".join(traceback.format_exception(t, v, tb)))

import PyQt6.QtWebEngineWidgets  # noqa: E402,F401
from PyQt6.QtCore import QCoreApplication, QEventLoop, Qt, QTimer  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QLabel, QMessageBox, QPushButton  # noqa: E402

QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
app = QApplication(sys.argv)

from fm1companion import config  # noqa: E402

s = config.load()
s.user_root = str(home / "FM-1")
config.save(s)
QMessageBox.exec = lambda self: 0

from fm1companion.ui.main_window import MainWindow  # noqa: E402

w = MainWindow()
w.show()
results = []


def check(cond, what):
    results.append((bool(cond), what))
    print(("ok   " if cond else "FAIL ") + what, flush=True)


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def until(cond, ms=10000):
    t0 = time.time()
    while time.time() - t0 < ms / 1000:
        if cond():
            return True
        wait(100)
    return False


def flow():
    from fm1companion.tools import updates
    from fm1companion.ui import tools_card
    w.go("recovery")
    rec = w.page("recovery")
    card = getattr(rec, "tools", None)
    check(isinstance(card, tools_card.ToolsCard), "Recovery has the Tools card")
    check(set(card.rows) == {"m-flasher", "m-bootloader", "sloop3"}, f"three tools listed ({sorted(card.rows)})")
    texts = " ".join(lab.text() for lab in card.findChildren(QLabel))
    check("2.4" in texts and "3.4.0" in texts and "0.12.1" in texts, "bundled versions shown")
    check(card.rows["m-bootloader"]["verified"].text() == "geprüft" and
          card.rows["sloop3"]["verified"].text() == "geprüft", "m-bootloader and SLOOP 3: checksum verified")
    mf = card.rows["m-flasher"]["status"]
    if not mf.bundled_present:                 # (a source checkout without tools-bin/)
        check(card.rows["m-flasher"]["verified"].text() == "nicht geprüft" and not card.b_find.isEnabled() and
              "fetch_tools.py" in card.note.text(), "M-Flasher not bundled here: said so, find disabled")
    # licence dialog
    seen = []
    orig = QDialog.exec

    def grab(self):
        if isinstance(self, tools_card.LicenceDialog):
            seen.append(self.text.toPlainText())
            return 0
        return orig(self)
    QDialog.exec = grab
    try:
        card.rows["m-flasher"]["licence"].click()
        card.rows["sloop3"]["licence"].click()
    finally:
        QDialog.exec = orig
    check(len(seen) == 2 and "Permission is hereby granted" in seen[0] and "GNU GENERAL PUBLIC LICENSE" in seen[1],
          "Show licence: MIT text for M-Flasher, GPL for SLOOP 3")
    # Check now without network
    card.check_now()
    check(until(lambda: "FM1C_NO_NET" in card.note.text(), 8000), f"Check now with FM1C_NO_NET: says so "
                                                                   f"({card.note.text()[:80]})")
    # an offer from an earlier check: Update button, nothing installed by itself
    cache = {"last": time.time(), "tools": {"sloop3": {"checked": time.time(), "error": "", "notified": "",
                                                        "offer": {"key": "sloop3", "tag": "v3.9.0-beta",
                                                                  "version": "3.9.0", "date": "2027-01-01",
                                                                  "asset": "sloop3-3.9.0.area",
                                                                  "url": "https://example.invalid/x.area",
                                                                  "digest": "a" * 64}}}}
    updates.cache_file().parent.mkdir(parents=True, exist_ok=True)
    updates.cache_file().write_text(json.dumps(cache))
    card.refresh()
    up = card.rows["sloop3"].get("update")
    check(isinstance(up, QPushButton) and "3.9.0" in card.note.text(), "offer: Update button and notice")
    check(not (Path(os.environ["XDG_DATA_HOME"]) / "fm1-companion/tools/sloop3/3.9.0").exists(),
          "nothing fetched by itself")
    # a second click on Update while the first download runs starts nothing (review L8)
    asked, jobs = [], []
    orig_confirm, orig_job = tools_card.confirm, tools_card.run_job
    tools_card.confirm = lambda *a, **k: asked.append(a[1]) or True
    tools_card.run_job = lambda *a, **k: jobs.append(a)
    try:
        up.click()
        up.click()
        card.update_tool(card.rows["sloop3"]["status"].offer)
    finally:
        tools_card.confirm, tools_card.run_job = orig_confirm, orig_job
    check(len(asked) == 1 and len(jobs) == 1 and not up.isEnabled(), f"Update: double click starts one download "
                                                                      f"({len(asked)} asked, {len(jobs)} jobs)")
    card._updating = False
    # Settings
    from fm1companion.ui.settings_dialog import SettingsDialog
    dlg = SettingsDialog(w.ctx, w)
    combo = dlg.tools_check
    check([combo.itemData(i) for i in range(combo.count())] == ["daily", "weekly", "start", "off"] and
          combo.currentData() == "daily", "Settings: daily (default) / weekly / start / off")
    dlg.check.setChecked(False)
    check(not combo.isEnabled(), "disabled while the firmware check is off")
    dlg.check.setChecked(True)
    combo.setCurrentIndex(combo.findData("weekly"))
    dlg._ok()
    check(config.load().tools_check == "weekly", "saved in the settings")
    dlg.deleteLater()
    check(updates.auto_check_allowed(config.load())[0] is False, "FM1C_NO_NET: no automatic check")
    flash_flow(card)
    app.quit()


def _job_exec(self):
    """a job dialog: wait for the job, then close"""
    loop = QEventLoop()
    t = QTimer()
    t.timeout.connect(lambda: loop.quit() if self.ok or self.error else None)
    t.start(100)
    QTimer.singleShot(60000, loop.quit)
    loop.exec()
    t.stop()
    wait(200)
    return 0


def fake_store():
    """a tool store whose bundled, write-verified M-Flasher is tests/fake_mflasher.py"""
    import copy
    import hashlib
    from fm1companion.tools import manifest as mfm, store as st
    arch = mfm.arch() or "x86_64"
    data = copy.deepcopy(mfm.load())
    ver = data["tools"]["m-flasher"]["version"]
    binp = home / "tools-bin" / mfm.mflasher_relpath(ver, arch)
    binp.parent.mkdir(parents=True, exist_ok=True)
    body = f"#!{sys.executable}\n" + (ROOT / "tests" / "fake_mflasher.py").read_text("utf-8").split("\n", 1)[1]
    binp.write_text(body, "utf-8")
    binp.chmod(0o755)
    h = hashlib.sha256(body.encode()).hexdigest()
    data["tools"]["m-flasher"]["arch"][arch].update(binary_sha256=h, binary_size=len(body.encode()))
    data["tools"]["m-flasher"]["write_verified"][ver][arch] = h
    return st.Store(bin_dir=home / "tools-bin", updates_dir=home / "upd", data=data, machine=arch)


def flash_flow(card):
    from fm1companion.ui import common as _common, flash_tools
    from fm1companion import flashdump
    uid, other = "13579bdf02468ace", "2468ace013579bdf"           # synthetic
    state = home / "fake-mflasher.json"
    os.environ["FAKE_MFLASHER_STATE"] = str(state)
    state.write_text(json.dumps({"mode": "midi", "unit_id": uid}))
    card._store = w.ctx.tools_store = fake_store()
    card.refresh()
    check(card.b_backup.isEnabled() and card.b_restore.isEnabled(), "flash buttons enabled with an M-Flasher")
    _common.JobDialog.exec = lambda self: _job_exec(self)
    asked, errors_shown = [], []
    flash_tools.confirm = lambda parent, title, text, ok=None, danger=False: asked.append((title, text, danger)) or True
    flash_tools.show_error = lambda parent, title, msg, details="": errors_shown.append(msg)
    check(flash_tools.softkey_port(w.ctx) == "" and not getattr(w.ctx.port, "usb_id", ""),
          "the demo Melodee has no USB ID: no soft key (review N6)")
    flash_tools.softkey_port = lambda ctx: "FM-1 MIDI 1"      # (the fake stands for a recognised FM-1 at this port)
    c = w.ctx
    prof = c.profile
    check(prof is not None, f"demo device has a profile ({getattr(prof, 'name', '-')})")
    card.b_backup.click()
    folder = c.device_folder(c.settings.backups_dir) / "Flash"
    bins = sorted(folder.glob("*.bin"))
    st_ = json.loads(state.read_text())
    check(len(bins) == 1 and [x[0] for x in st_["calls"]].count("backup") == 2,
          f"whole flash backed up: read twice, one copy kept ({[b.name for b in bins]})")
    check(bins and json.loads(bins[0].with_suffix(".json").read_text())["unit id"] == uid and
          "Flash" in card.note.text(), "its description names the unit; the card says where it is")
    check(st_["mode"] == "midi" and prof.unit_id == uid, "restarted afterwards; the profile learned the unit id")
    # Backups › Flash backups lists it
    w.go("backups")
    wait(300)
    bp = w.backups
    bp.refresh()
    until(lambda: bp.flash_tree.topLevelItemCount() == 1, 5000)
    check(bp.flash_tree.topLevelItemCount() == 1 and bp.flash_restore_btn.isEnabled(), "listed on the Backups page")
    # the flash changes; "Write back …" puts the copy back after the danger question
    img = bytearray((Path(str(state) + ".flash")).read_bytes())
    img[0:16] = b"\x5a" * 16
    Path(str(state) + ".flash").write_bytes(bytes(img))
    bp.flash_tree.setCurrentItem(bp.flash_tree.topLevelItem(0))
    asked.clear()
    bp.flash_restore_btn.click()
    st_ = json.loads(state.read_text())
    danger = [a for a in asked if a[2]]
    check(len(danger) == 1 and prof.name in danger[0][1] and "0x00000" in danger[0][1],
          "the danger question names the unit and says the boot area is included")
    check([a.strip() for a in st_.get("answers", [])] == ["yes"] and
          Path(str(state) + ".flash").read_bytes() == bins[0].read_bytes(), "written back: the flash equals the copy")
    check(len(flashdump.list_backups(folder)) == 2, "the automatic backup before the write is listed too")
    # an image of another unit: refused, nothing written
    state.write_text(json.dumps({"mode": "midi", "unit_id": other}))
    prof.unit_id = ""
    img[0:16] = b"\x33" * 16
    Path(str(state) + ".flash").write_bytes(bytes(img))
    before = bytes(img)
    asked.clear()
    flash_tools.restore_flow(bp, c, bins[0], store=card._store)
    st_ = json.loads(state.read_text())
    check(not st_.get("answers") and not st_.get("written") and Path(str(state) + ".flash").read_bytes() == before and
          not [a for a in asked if a[2]], "another unit's image: no danger question, no yes, nothing written")
    # an interrupted write-back (the app died after "yes"): the next start asks, nothing happens by itself
    from fm1companion.tools import flashjob as FJ
    rec = {"state": "writing", "started": time.time(), "pid": 0, "device": prof.name, "unit": "…8ace",
           "image": str(bins[0]), "pre_backup": str(bins[0]), "out": "", "staging": ""}
    FJ._save_record(FJ.record_file(), rec)
    shown = []
    flash_tools._choice = lambda parent, title, text, buttons: shown.append((title, text, buttons)) or 2
    n_calls = len(json.loads(state.read_text()).get("calls", []))
    check(w.check_interrupted_write() == "later" and shown and prof.name in shown[0][1] and len(shown[0][2]) == 4,
          "next start: the interrupted write-back is shown with its choices")
    check(len(json.loads(state.read_text()).get("calls", [])) == n_calls and FJ.unfinished_write() is not None,
          "… and “Later” runs nothing and keeps the record")
    FJ.forget_write()
    check(w.check_interrupted_write() == "", "nothing open: no question")
    FJ.WRITING.set()
    from PyQt6.QtGui import QCloseEvent
    ev = QCloseEvent()
    orig_warn = QMessageBox.warning
    QMessageBox.warning = staticmethod(lambda *a, **k: 0)
    try:
        w.closeEvent(ev)
    finally:
        QMessageBox.warning = orig_warn
        FJ.WRITING.clear()
    check(not ev.isAccepted(), "while M-Flasher writes the window does not close")
    # far past M-Flasher's worst case: an honest way out – the window may close after a warning (no kill)
    asked_leave = []
    flash_tools.leave_while_writing = lambda parent: asked_leave.append(1) or False
    FJ.WRITING.set()
    FJ.OVERDUE.set()
    ev = QCloseEvent()
    try:
        w.closeEvent(ev)
    finally:
        FJ.WRITING.clear()
        FJ.OVERDUE.clear()
    check(asked_leave == [1] and not ev.isAccepted(), "overdue: the close asks (declined: stays open)")
    boot_flow(card, state, uid, asked)


def boot_flow(card, state, uid, asked):
    """Step 3: "Into download mode", "Restart the FM-1", "Install m-bootloader", "Remove m-bootloader (original boot
    area)" with the fake M-Flasher; a synthetic stand-in for M-VAVE's V15 package with its checksums patched in"""
    import hashlib
    import random
    from fm1companion import firmware
    from fm1companion.flash import package as pk
    from fm1companion.tools import bootarea
    from fm1companion.ui import flash_tools
    c = w.ctx
    prof = c.profile
    state.write_text(json.dumps({"mode": "midi", "unit_id": uid}))
    sys.path.insert(0, str(ROOT / "tests"))
    import fake_mflasher                                   # (a unit with an intact stock-layout boot area again)
    Path(str(state) + ".flash").write_bytes(fake_mflasher.synthetic_image())
    prof.unit_id = uid
    w.go("recovery")
    card.refresh()
    check(all(b.isEnabled() for b in (card.b_dl, card.b_leave, card.b_mboot, card.b_unboot)),
          "the download-mode and m-bootloader buttons are there")
    names = [a.text().replace("&", "") for m in w.menuBar().findChildren(type(w.menuBar().actions()[0].menu()))
             for a in m.actions()]
    cmds = [c["title"] for c in w.commands]
    check("m-bootloader installieren …" not in names and "m-bootloader installieren" in cmds
          and "m-bootloader entfernen" in cmds,
          "install and remove m-bootloader: in the command search, no longer in the Device menu (refinement review)")
    check(hasattr(card, "b_import") and hasattr(w.backups, "flash_import_btn"),
          "Import a flash backup: on the Tools card and on Backups › Flash backups")
    check("In den Download-Modus" in cmds and any(n.startswith("FM-1 neu starten") for n in cmds),
          f"command search: into download mode and restart ({[n for n in cmds if 'Download' in n or 'neu' in n]})")
    card.b_dl.click()
    st_ = json.loads(state.read_text())
    check(st_["mode"] == "download" and "/dev/sg1" in card.note.text(), "Into download mode: the unit is there")
    card.b_leave.click()
    check(json.loads(state.read_text())["mode"] == "midi", "Restart the FM-1: it runs again")
    asked.clear()
    card.b_mboot.click()
    st_ = json.loads(state.read_text())
    danger = [a for a in asked if a[2]]
    boot = (ROOT / "fm1companion/tools/bundled/m-bootloader/fm1-uboot.boot").read_bytes()
    flash = Path(str(state) + ".flash").read_bytes()
    check(len(danger) == 1 and prof.name in danger[0][1] and "2.4-395e6cc" in danger[0][1] and
          "0x00000–0x03FFF" in danger[0][1], "Install m-bootloader: the danger question names unit, version, area")
    check(bootarea.holds(flash[:0x4000], boot) and st_["mode"] == "midi" and
          prof.boot_area.get("kind") == bootarea.MBOOT, "m-bootloader written, checked, restarted, in the profile")
    card.refresh()
    check("m-bootloader 2.4-395e6cc" in card.boot_label.text(), f"the card says so ({card.boot_label.text()[:60]})")
    img = bytearray(random.Random("ui-v15").randbytes(0x93000))
    img[:0x4000] = fake_mflasher.synthetic_image("ui-v15")[:0x4000]
    raw = pk.build_package("FM-1_015", family="stock", app=bytes(img))
    pkg = home / "FM-1_015.fwsc"
    pkg.write_bytes(raw)
    pk.STOCK_V15_SHA256 = hashlib.sha256(raw).hexdigest()
    bootarea.V15_BOOT_AREA_SHA256 = hashlib.sha256(bytes(img[:0x4000])).hexdigest()
    firmware.fetch_stock = lambda key="stock-v15", log=print, progress=None: pkg
    asked.clear()
    card.b_unboot.click()
    flash = Path(str(state) + ".flash").read_bytes()
    danger = [a for a in asked if a[2]]
    check(len(danger) == 1 and "V15" in danger[0][1] and flash[:0x4000] == bytes(img[:0x4000]) and
          prof.boot_area.get("kind") == bootarea.ORIGINAL, "Remove m-bootloader: V15's boot area back, in the profile")
    step4_flow(card, state, uid, asked)
    del flash_tools


def step4_flow(card, state, uid, asked):
    """Step 4: a Felucca-family firmware through download mode on the unit with m-bootloader (the fake M-Flasher),
    the SLOOP 3 and "Back to …" buttons and what "Back to …" offers"""
    import random
    from fm1companion import firmware
    from fm1companion.flash import package as pk, planner
    from fm1companion.tools import bootarea, flashjob as FJ
    from fm1companion.ui import flash_tools
    c = w.ctx
    prof = c.profile
    names = [a.text().replace("&", "") for m in w.menuBar().findChildren(type(w.menuBar().actions()[0].menu()))
             for a in m.actions()]
    check(card.b_sloop3.isEnabled() and card.b_back.isEnabled() and "Zurück zu …" in names and
          "SLOOP 3 installieren (MIDI MODE)" in [c["title"] for c in w.commands],
          "Tools card: Install SLOOP 3; Device menu: Back to …; command search: Install SLOOP 3")
    asked.clear()
    card.b_mboot.click()                                       # (m-bootloader again)
    check(prof.boot_area.get("kind") == bootarea.MBOOT, "m-bootloader is on the unit again")
    before = Path(str(state) + ".flash").read_bytes()
    raw = pk.build_package("FM-1_727", family="felucca", app=random.Random("ui-skiff").randbytes(0x60000))
    path = home / "skiff-ui.fwsc"
    path.write_bytes(raw)
    spec = firmware.spec("skiff")
    st = planner.DeviceState(identity="FM-1_91061", felucca=False, firmware_key="melodee", boot_area=bootarea.MBOOT,
                             revision="old")
    plan = planner.plan_install(st, planner.Target.from_spec(spec, tag="v2.7"))
    check(plan.route == "download-mode", f"the plan's route is download mode ({plan.kinds()})")
    asked.clear()
    ok = flash_tools.firmware_flow(w, c, spec, None, path, "v2.7", plan, known=False)
    after = Path(str(state) + ".flash").read_bytes()
    danger = [a for a in asked if a[2]]
    target = FJ.firmware_target(before, bootarea.package_flash(raw)[1])
    check(ok and after == target and after[:0x4000] == before[:0x4000] and len(danger) == 1 and
          "0x04000" in danger[0][1] and prof.name in danger[0][1],
          "Install through download mode: the danger question names the range; written, m-bootloader kept")
    opts = {o["key"]: o for o in flash_tools.way_back_options(c)}
    check(set(opts) == {"backup", "sloop3", "felucca", "v15"} and opts["backup"]["ok"] and opts["v15"]["ok"] and
          "MIDI MODE" in opts["sloop3"]["route"] and "Download-Modus" in opts["felucca"]["route"],
          f"Back to …: four targets with their routes ({[(k, o['ok']) for k, o in opts.items()]})")


def run():
    try:
        flow()
    except Exception:  # noqa: BLE001
        errors.append(traceback.format_exc())
        app.quit()


QTimer.singleShot(800, run)
QTimer.singleShot(120000, app.quit)
app.exec()
fails = [r for r in results if not r[0]]
for e in errors:
    print("EXCEPTION:\n" + e)
print(f"{len(results) - len(fails)}/{len(results)} passed, {len(errors)} exceptions")
sys.exit(1 if fails or errors else 0)
