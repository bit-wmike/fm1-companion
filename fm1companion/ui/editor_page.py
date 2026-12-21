# SPDX-License-Identifier: GPL-3.0-only
"""The original web editor of the installed firmware, embedded in the app."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import json
import os

from .. import config, editor_host, firmware, sims
from ..bridge import MidiBridge
from . import web
from .common import icon, run_job
from ..i18n import _

HAVE_WEBENGINE = web.HAVE_WEBENGINE


class EditorPage(QWidget):
    navigate = pyqtSignal(str)          # open a page of the app (e.g. "firmware")

    def __init__(self, ctx, server: editor_host.LocalServer, parent=None):
        super().__init__(parent)
        self.current = None             # (spec, tag, demo) of the loaded editor
        self.ctx = ctx
        self.server = server
        self.loaded_for = ""
        self.visible_now = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        bar.setContentsMargins(8, 6, 8, 0)
        self.state = QLabel(_("Editor"))
        self.state.setWordWrap(True)              # wrap long notices instead of forcing the window wide
        self.state.setMinimumWidth(160)
        bar.addWidget(self.state, 1)
        self.b_reload = QPushButton(icon("view-refresh"), _("Reload"))
        self.b_reload.clicked.connect(lambda: self.load(force=True))
        self.b_reload.setToolTip(_("Reload the editor page (it reconnects by itself afterwards)"))
        self.b_zoom_out = QPushButton(icon("zoom-out"), "−")
        self.b_zoom_in = QPushButton(icon("zoom-in"), "+")
        self.zoom_label = QPushButton("100 %")
        self.zoom_label.setFlat(True)
        self.zoom_label.setToolTip(_("Zoom of the editor – a click resets to 100 %. Remembered."))
        self.zoom_label.clicked.connect(lambda: self._zoom(None))
        self.b_zoom_out.setToolTip(_("Zoom out the editor (Ctrl+−)"))
        self.b_zoom_in.setToolTip(_("Zoom in the editor (Ctrl++)"))
        self.b_zoom_out.setShortcut("Ctrl+-")
        self.b_zoom_in.setShortcut("Ctrl++")
        self.b_zoom_out.clicked.connect(lambda: self._zoom(-0.1))
        self.b_zoom_in.clicked.connect(lambda: self._zoom(0.1))
        for b in (self.b_zoom_out, self.zoom_label, self.b_zoom_in, self.b_reload):
            bar.addWidget(b)
        lay.addLayout(bar)
        if not HAVE_WEBENGINE:
            msg = QLabel(_("Qt WebEngine is missing for the built-in editor.\n\nsudo apt install "
                           "python3-pyqt6.qtwebengine"))
            msg.setWordWrap(True)
            lay.addWidget(msg, 1)
            self.view = None
            return
        self.bridge = MidiBridge(self)
        # the editor may send everything except the update-mode / boot-mode keys (the app installs firmware itself)
        self.bridge.out_filter = sims.builtin_editor_out_allowed
        self.bridge.blockedChanged.connect(self._blocked)
        # redirect the editor's links the way they make sense in the app: installer -> firmware page,
        # manual -> local copy, editor -> editor, internet -> normal browser (web.RoutingPage)
        self.view, self.page, self.channel = web.make_view(self, bridge=self.bridge, router=self.route_local)
        self.profile = web.profile()
        web.add_download_handler(self._download, first=False)
        self.view.setZoomFactor(ctx.settings.editor_zoom or 1.0)
        self.zoom_label.setText(f"{round(self.view.zoomFactor() * 100)} %")
        self.view.loadFinished.connect(self._loaded)
        lay.addWidget(self.view, 1)
        self.view.setHtml(self._placeholder(_("No editor loaded yet.")))
        ctx.changed.connect(self._dev_changed)
        ctx.editor_pause.connect(self.bridge.set_paused)

    # --------------------------------------------------------------
    def _placeholder(self, text: str) -> str:
        return web.placeholder_html(_("Editor"), text)

    def _blocked(self, n: int):
        if self.bridge.out_filter is sims.sloop3_editor_out_allowed:
            if n in (1, 10, 100) or n % 1000 == 0:
                self.state.setText(_("The editor page sent something that is not SLOOP 3's editor protocol and not a "
                                     "note or controller – held back, the FM-1 did not get it."))
            return
        if n in (1, 10, 100) or n % 1000 == 0:
            self.state.setText(_("The editor page tried to switch the FM-1 to update or boot mode – held back. "
                                 "Install firmware via “Firmware+”."))

    def _zoom(self, d):
        """d = step, None = back to 100 %."""
        if self.view:
            z = 1.0 if d is None else max(0.5, min(2.0, round(self.view.zoomFactor() + d, 2)))
            self.view.setZoomFactor(z)
            self.zoom_label.setText(f"{round(z * 100)} %")
            self.ctx.settings.editor_zoom = z
            try:
                config.save(self.ctx.settings)
            except OSError:
                pass

    def _dev_changed(self):
        if not self.view:
            return
        if self._s3() is not None and self.ctx.link:
            # SLOOP 3: its own editor looks for a port named "SLOOP 3"; it may send its own protocol only
            from .. import sloop3 as S3
            label = self.ctx.port.label if self.ctx.port else ""
            self.bridge.out_filter = sims.sloop3_editor_out_allowed
            self.bridge.attach(self.ctx.link, label if S3.PORT_RE.search(label) else "FM-1 SLOOP 3")
            if self.visible_now:
                self.load()
        elif self.ctx.connected and self.ctx.link:
            self.bridge.out_filter = sims.builtin_editor_out_allowed
            self.bridge.attach(self.ctx.link, self.ctx.port.label if self.ctx.port else "FM-1")
            if self.visible_now:
                self.load()
        elif getattr(self.ctx, "protocol", "") == "generic":
            self.bridge.detach()
            if self.visible_now:
                self.load()                    # shows the empty state “no editor for this firmware”
        else:
            self.bridge.detach()
            self.state.setText(_("No FM-1 connected – the editor waits and connects by itself as soon as "
                                 "an FM-1 is plugged in."))

    def activate(self):
        self.visible_now = True
        self.load()

    def deactivate(self):
        self.visible_now = False

    def _s3(self):
        """SLOOP 3's INFO if the active FM-1 runs SLOOP 3 (ui/device.py ctx.sloop3), else None"""
        return getattr(self.ctx, "sloop3", None) if getattr(self.ctx, "midi_connected", False) else None

    def _load_sloop3(self, force=False):
        """SLOOP 3: its own web editor, bundled with the app (sims/_editors/sloop3: the upstream file, unchanged) –
        no download, works offline. MIDI goes through the app's bridge, which lets only SLOOP 3's own protocol out."""
        from .. import sloop3 as S3
        info = self._s3()
        bad = S3.editor_problems(info.version)
        if bad:
            self.loaded_for = ""
            self.state.setText(_("The bundled SLOOP 3 editor is not complete: {problems}").format(
                problems=", ".join(bad)))
            self.view.setHtml(self._placeholder(
                _("The SLOOP 3 editor that comes with the app is missing or was changed ({problems}). Please install "
                  "the app again.<br><br>The author's editor online: {link}").format(
                      problems=web.esc(", ".join(bad)), link=web.link_html(S3.EDITOR_URL))))
            return
        fits = S3.editor_fits(info.version)
        text = _("Editor: {name} (public beta) · the author's editor, bundled · MIDI via the app").format(
            name=info.label)
        if not fits:
            text += " · " + _("this is the editor of SLOOP 3 {versions} – it may not fit your version").format(
                versions=", ".join(str(v) for v in S3.editor_manifest(info.version).get("firmware_versions", [])))
        self.state.setText(text)
        want = f"{S3.KEY}/{info.version}"
        if not force and self.loaded_for == want:
            return
        self.loaded_for = want
        self.current = None                     # (no repository copy: the links in the page open in the browser)
        self.view.load(QUrl(self.server.sim_url(S3.editor_served(info.version),
                                                S3.editor_manifest(info.version).get("entry", "editor.html"))))

    def load(self, force=False):
        if not self.view:
            return
        if self._s3() is not None:
            self._load_sloop3(force)
            return
        key, tag = self.ctx.firmware_key, self.ctx.firmware_tag
        spec = firmware.spec(key)
        proto = getattr(self.ctx, "protocol", "")
        if proto == "generic" or (spec and (spec.protocol != "felucca" or not spec.editor)):
            # firmware without editor protocol (e.g. ORBIT, original firmware): clear empty state instead of waiting
            name = spec.name if spec else _("This firmware")
            self.loaded_for = ""
            self.state.setText(_("{name}: no built-in editor – presets via SysEx on the page “Presets”.").format(
                                   name=name))
            # name and address can come from the catalog / a user-added firmware: text, never HTML
            extra = ("<br><br>" + _("Online editor of the author: {link}").format(link=web.link_html(spec.editor_url))
                     if spec and spec.editor_url else "")
            self.view.setHtml(self._placeholder(
                _("{name} does not come with an editor the app can embed.<br>Presets can be sent via SysEx on the page "
                  "<b>Presets</b> (FM voices); MIDI works via the page <b>MIDI</b>.").format(name=web.esc(name)) + extra))
            return
        if not spec:
            self.state.setText(_("There is no known editor for this firmware."))
            self.view.setHtml(self._placeholder(_("Connect an FM-1 with Melodee, Skiff or SLOOP. If the "
                                                  "version is unknown: install it once via the app or "
                                                  "enter the version in Settings › Devices.")))
            return
        from .. import melodee2
        info = getattr(self.ctx, "info", None) if getattr(self.ctx, "connected", False) else None
        dev_version = info.version if info is not None else ""
        dev2 = key == "melodee" and melodee2.is_2(dev_version)
        dev1 = key == "melodee" and melodee2.is_1(dev_version)
        if dev2 and not melodee2.tag_is_2(tag):
            # (Melodee 2, beta: the editor of the device's own tag – a profile that still names a 1.x version is not it)
            from ..studio import norm_version
            tag = norm_version(dev_version)
        want_tag = tag
        self.state.setText(_("Preparing the editor of {name} {version} …").format(
            name=spec.name, version=tag or _("(determining the version)")))
        if not force and self.loaded_for and (f"{key}/{tag}" == self.loaded_for if tag else self.loaded_for.startswith(key + "/")):
            self.state.setText(_("Editor: {name} {version} · MIDI via the app").format(name=spec.name, version=tag))
            return

        def work(w):
            t = want_tag
            if not t:                      # version unknown: existing copy, otherwise the newest
                avail = editor_host.available(key)
                t = avail[-1] if avail else ""
                if not t:
                    rels = firmware.fetch_releases(spec)
                    t = rels[0].tag if rels else ""
            if not t:
                raise RuntimeError(_("no version found (offline?)"))
            if key == "melodee" and ((dev2 and not melodee2.tag_is_2(t)) or (dev1 and melodee2.tag_is_2(t))):
                # (Melodee 1.x and 2 store their data differently: an editor of the other generation is never opened)
                raise RuntimeError(melodee2.EDITOR_WRONG_GENERATION.format(editor=t, device=dev_version))
            editor_host.prepare(spec, t, log=w.log.emit)
            return t

        def done(t):
            if not self.view:                  # finished in the meantime (shutdown)
                return
            self.loaded_for = f"{key}/{t}"
            # demo mode: the editors bring their own simulated FM-1 (?mock=1) –
            # it can do everything the editor needs; the app's demo device only the app functions
            demo = os.environ.get("FM1C_DEMO") == "1" and not os.environ.get("FM1C_DEMO_CMD")
            self.current = (spec, t, demo)
            self.view.load(self._editor_url())
            if demo:
                self.state.setText(_("Editor: {name} {version} · demo – simulation of the editor (own "
                                     "memory)").format(name=spec.name, version=t))
                return
            self.state.setText((_("Editor: {name} {version} · MIDI via the app").format(name=spec.name, version=t)
                                if want_tag else
                                _("Editor: {name} {version} · MIDI via the app (device version unknown – set it in "
                                  "Settings › Devices)").format(name=spec.name, version=t))
                               + (" · " + melodee2.EDITOR_BETA if key == "melodee" and melodee2.tag_is_2(t) else ""))

        def fail(msg, tb):
            if not self.view:
                return
            self.state.setText(_("Editor not available: {error}").format(error=msg))
            self.view.setHtml(self._placeholder(_("The editor for {name} {version} could not be "
                                                  "provided:<br><code>{error}</code><br><br>The first "
                                                  "time the app needs internet once, after that no more.").format(
                                                    name=web.esc(spec.name), version=web.esc(want_tag),
                                                    error=web.esc(msg))))
        run_job(self, work, on_done=done, on_fail=fail)

    # ------------------------------------------------------------ Links in the editor
    def _editor_url(self) -> QUrl:
        spec, tag, demo = self.current
        return QUrl(self.server.url(spec, tag) + ("?mock=1" if demo else ""))

    def route_local(self, url: QUrl) -> bool:
        """Navigation within the local server. True = load the page normally."""
        if not self.current:
            return True
        path = url.path().rstrip("/")
        last = path.rsplit("/", 1)[-1]
        if last == "installer":
            self.navigate.emit("firmware")
            return False
        if last == "editor":
            QTimer.singleShot(0, lambda: self.view.load(self._editor_url()))
            return False
        if last == "manual" and "/web/manual" not in url.path():
            QTimer.singleShot(0, self.open_manual)
            return False
        return True

    def open_manual(self):
        spec, tag, _demo = self.current
        idx = editor_host.manual_index(spec, tag)
        if not idx:
            if spec.manual_online:
                web.open_new_window_url(spec.manual_online)        # http/https/mailto only
            else:
                self.state.setText(_("{name} {version} comes without a manual.").format(name=spec.name, version=tag))
            return
        rel = idx.relative_to(editor_host.SITES).as_posix()
        target = QUrl(f"http://127.0.0.1:{self.server.port}/{rel}")
        if editor_host.missing_manual_images(idx) and spec.manual_online:
            self.state.setText(_("Manual: fetching the images once from the online manual …"))

            def done(n):
                left = len(editor_host.missing_manual_images(idx))
                self.state.setText(_("Manual {name} {version} · {n} images missing (offline?) – the text is "
                                     "complete").format(name=spec.name, version=tag, n=left) if left else
                                   _("Manual {name} {version}").format(name=spec.name, version=tag))
                self.view.load(target)
            run_job(self, lambda w: editor_host.fetch_manual_images(spec, idx), on_done=done,
                    on_fail=lambda *_a: done(0))
        else:
            self.state.setText(_("Manual {name} {version}").format(name=spec.name, version=tag))
            self.view.load(target)

    def shutdown(self):
        """on exit: tear down the page before the profile (otherwise Qt WebEngine warns)."""
        if not self.view:
            return
        from PyQt6 import sip
        self.bridge.detach()
        for obj in (self.view, self.page):
            if not sip.isdeleted(obj):
                sip.delete(obj)
        self.view = None

    def _loaded(self, ok):
        if ok and self._s3() is not None and self.loaded_for.startswith("sloop3/"):
            # the app's own small addition for the Chromium of Qt 6.4 (see the file), then "Connect"
            from .. import sloop3 as S3
            try:
                ver = self.loaded_for.split("/", 1)[1]
                self.page.runJavaScript((S3.editor_dir_for(ver) / S3.editor_manifest(ver).get("compat", "")
                                         ).read_text("utf-8"))
            except OSError:
                pass
            self.page.runJavaScript("setTimeout(()=>{const b=document.getElementById('con');"
                                    "if(b && !b.disabled && /connect/i.test(b.textContent)) b.click();},400)")
            return
        if ok and self.current:
            self.page.runJavaScript(self._polish_js())
        if not ok or not self.ctx.connected:
            return
        # connect automatically if the editor has a connect button
        self.page.runJavaScript("setTimeout(()=>{const b=document.getElementById('connect');"
                                "if(b && !b.disabled && /connect|verbind/i.test(b.textContent)) b.click();},400)")

    def _polish_js(self) -> str:
        """small fixes to the editor page (refinement review), all only in the view – the editor's files stay as
        they are: dark like the app in a dark design; its language link (“日本語”), floating over the menu,
        joins the menu row; in the demo its built-in simulated device is called that instead of “… (MOCK)”."""
        from . import theme
        js = ["(()=>{"]
        if theme.current().dark:
            js.append("if(!document.getElementById('fm1c-dark')){const s=document.createElement('style');"
                      "s.id='fm1c-dark';s.textContent='html{filter:invert(.9) hue-rotate(180deg);background:#fff}"
                      "img,video,canvas,svg image{filter:invert(1) hue-rotate(180deg)}';"
                      "document.head.appendChild(s);}")
        # (Melodee's editor: <button class="lang" id="lang"> floats right above the menu "… Manual")
        js.append("const lb=document.getElementById('lang'),ln=document.querySelector('nav.site .links');"
                  "if(lb&&ln&&lb.parentElement!==ln){lb.style.float='none';lb.style.marginLeft='16px';"
                  "ln.appendChild(lb);}")
        if self.current and self.current[2]:
            demo = json.dumps(_("simulated device (demo)"))
            # (the editor writes these texts when it connects – after loading: watch the page)
            js.append("const fix=()=>{const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let n;"
                      "while((n=w.nextNode())){if(/\\(MOCK\\)/.test(n.nodeValue))"
                      f"n.nodeValue={demo};else if(/^\\s*Mock device/.test(n.nodeValue))n.nodeValue='';}}}};fix();"
                      "new MutationObserver(fix).observe(document.body,{subtree:true,childList:true,"
                      "characterData:true});")
        js.append("})();")
        return "".join(js)

    def _download(self, item) -> bool:
        """Downloads from the editor: backups (.json) into the device folder, everything else to editor exports.
        Only for our own page – files from the simulator go through its handler or to ~/FM-1/Downloads."""
        try:
            if item.page() is not self.page:
                return False
        except Exception:                                   # noqa: BLE001 – without page(): handle as before
            pass
        name = item.downloadFileName() or "download"
        if name.endswith(".json"):
            folder = self.ctx.device_folder(self.ctx.settings.backups_dir)
        else:
            folder = self.ctx.settings.root / "Editor-Exporte"  # i18n: ignore – folder name on disk
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            folder = Path.home()
        title = _("Save backup from the editor") if name.endswith(".json") else _("Save file from the "
                                                                                   "editor")
        path, _filter = QFileDialog.getSaveFileName(self, title, str(folder / name))
        if not path:
            item.cancel()
            self.state.setText(_("Saving cancelled – nothing written."))
            return True
        item.setDownloadDirectory(str(Path(path).parent))
        item.setDownloadFileName(Path(path).name)
        try:
            item.isFinishedChanged.connect(lambda p=path: self.state.setText(_("Saved: {path}").format(path=p)))
        except Exception:                                   # noqa: BLE001 – older Qt without the signal
            pass
        item.accept()
        self.state.setText(_("Saving {name} …").format(name=Path(path).name))
        return True
