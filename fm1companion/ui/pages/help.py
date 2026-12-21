# SPDX-License-Identifier: GPL-3.0-only
"""Help center: guides (Markdown from data/help), search, links into the app and diagnostics."""
from __future__ import annotations

import html
import re
from pathlib import Path

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices, QFont, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument
from PyQt6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                             QPushButton, QSplitter, QTextBrowser, QVBoxLayout, QWidget)

from . import PageSpec, load_errors
from ... import applog, diag
from .. import theme
from ..common import heading, icon, run_job
from ..responsive import reflow
from ...i18n import _, ngettext

HELP_ROOT = Path(__file__).resolve().parents[2] / "data" / "help"   # one folder per language: help/<lang>/
HELP_FALLBACK = "en"                     # the source language: the complete set; translations may have fewer
HELP_DIR = HELP_ROOT / HELP_FALLBACK     # (kept for code that expects the old name)
# notes on single firmwares (versions, quirks): their own group at the end of the list
FIRMWARE_NOTES = ("11-v16-hinweis", "14-melodee-1-6-0", "15-sloop3", "17-melodee-2")
ACTIONS = {"syscheck": "open_syscheck", "shortcuts": "show_shortcuts", "wizard": "open_wizard",
           "report": "save_report", "palette": "open_palette", "about": "_about"}


def help_files(lang: str | None = None) -> list[Path]:
    """help pages for a language: help/<lang>/*.md, missing pages taken from help/en/ (same file name)."""
    from ... import i18n
    lang = lang or i18n.current_language()
    pages: dict[str, Path] = {f.name: f for f in (HELP_ROOT / HELP_FALLBACK).glob("*.md")}
    if lang != HELP_FALLBACK and (HELP_ROOT / lang).is_dir():
        pages.update({f.name: f for f in (HELP_ROOT / lang).glob("*.md")})
    return [pages[k] for k in sorted(pages)]


def topics(lang: str | None = None) -> list[tuple[str, str, str]]:
    """(key, title, Markdown) of all help pages in the UI language (fallback: English)"""
    out = []
    for f in help_files(lang):
        text = f.read_text("utf-8")
        m = re.match(r"#\s+(.+)", text)
        out.append((f.stem, m.group(1).strip() if m else f.stem, text))
    return out


def style_document(doc: QTextDocument):
    """Color headings, code and tables in the app's theme."""
    t = theme.current()
    cur = QTextCursor(doc)
    block = doc.begin()
    while block.isValid():
        lvl = block.blockFormat().headingLevel()
        if lvl:
            cur.setPosition(block.position())
            cur.setPosition(block.position() + block.length() - 1, QTextCursor.MoveMode.KeepAnchor)
            cf = QTextCharFormat()
            cf.setForeground(theme.color("text") if lvl > 1 else theme.color("accent_fg"))
            cur.mergeCharFormat(cf)
            bf = QTextBlockFormat()
            bf.setTopMargin(14 if lvl > 1 else 4)
            bf.setBottomMargin(6)
            cur.mergeBlockFormat(bf)
        block = block.next()
    del t


class HelpPage(QWidget):
    def __init__(self, ctx, window):
        super().__init__()
        self.ctx, self.window = ctx, window
        lay = QVBoxLayout(self)
        lay.addWidget(heading(_("Help"), _("Guides and answers – also offline.")))
        gl = QHBoxLayout()
        lay.addLayout(gl, 1)
        left = QVBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(_("Search the help …"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        left.addWidget(self.search)
        self.list = QListWidget()
        self.list.setMaximumWidth(260)
        self.notes_header = None
        self.list.currentItemChanged.connect(lambda it, _p: self._show(it))
        left.addWidget(self.list, 1)
        self.hits = QLabel("")
        self.hits.setProperty("role", "small")
        left.addWidget(self.hits)
        gl.addLayout(left)
        self.browser = QTextBrowser()
        self.browser.setOpenLinks(False)
        self.browser.anchorClicked.connect(self.link)
        gl.addWidget(self.browser, 1)
        # the general guides first, then the notes on single firmwares under their own heading (refinement review)
        allt = topics()
        self.topics = [t for t in allt if t[0] not in FIRMWARE_NOTES] + [t for t in allt if t[0] in FIRMWARE_NOTES]
        for key, title, _md in self.topics:
            if key in FIRMWARE_NOTES and self.notes_header is None:
                self.notes_header = QListWidgetItem(_("Firmware notes"))
                self.notes_header.setFlags(Qt.ItemFlag.NoItemFlags)
                f = self.notes_header.font()
                f.setBold(True)
                self.notes_header.setFont(f)
                self.list.addItem(self.notes_header)
            it = QListWidgetItem(("    " if key in FIRMWARE_NOTES else "") + title)
            it.setData(Qt.ItemDataRole.UserRole, key)
            self.list.addItem(it)
        # (diagnostics: their own window together with the system check and the bug report – Help › Diagnostics)
        self.list.setCurrentRow(0)

    # ------------------------------------------------------------
    def open_with(self, topic: str = "", **kw):
        if topic == "diagnose":
            self.window.open_syscheck("app")
        elif topic:
            self.show_topic(topic)

    def show_topic(self, key: str) -> bool:
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.ItemDataRole.UserRole) == key:
                self.list.item(i).setHidden(False)
                self.list.setCurrentRow(i)
                return True
        return False

    def _show(self, it):
        if it is None:
            return
        key = it.data(Qt.ItemDataRole.UserRole)
        if key is None:                                  # the group heading
            return
        text = next((md for k, _t, md in self.topics if k == key), "")
        self.browser.document().setMarkdown(text)
        style_document(self.browser.document())
        # always start at the top: otherwise the cursor sits at the end of the document and the view jumps
        # down on first display (heading and first paragraph were cut off)
        self.browser.moveCursor(QTextCursor.MoveOperation.Start)
        self.browser.verticalScrollBar().setValue(0)
        q = self.search.text().strip()
        if q:
            self.browser.moveCursor(QTextCursor.MoveOperation.Start)
            self.browser.find(q)

    def _filter(self, q: str):
        q = q.strip().lower()
        n = 0
        by_key = {k: (title, md.lower()) for k, title, md in self.topics}
        for i in range(self.list.count()):
            it = self.list.item(i)
            key = it.data(Qt.ItemDataRole.UserRole)
            if key is None:                              # the “Firmware notes” heading: only without a search
                it.setHidden(bool(q))
                continue
            title, md = by_key[key]
            hit = not q or q in md
            it.setHidden(not hit)
            cnt = md.count(q) if q else 0
            it.setText(("    " if key in FIRMWARE_NOTES else "") + title + (f"  ({cnt})" if q and cnt else ""))
            n += hit
        self.hits.setText(ngettext("{n} match", "{n} matches", n).format(n=n) if q else "")
        cur = self.list.currentItem()
        if q and (cur is None or cur.isHidden()):
            first = next((self.list.item(i) for i in range(self.list.count()) if not self.list.item(i).isHidden()), None)
            if first:
                self.list.setCurrentItem(first)
        elif cur:
            self._show(cur)

    def link(self, url: QUrl):
        s = url.toString()
        if s.startswith("app://page/"):
            key = s[len("app://page/"):].strip("/")
            if self.window.page(key) is not None:
                self.window.go(key)
            else:
                self.window.notify(_("The page “{key}” does not exist in this version.").format(key=key), "info")
        elif s.startswith("app://action/"):
            fn = getattr(self.window, ACTIONS.get(s[len("app://action/"):].strip("/"), ""), None)
            if fn:
                fn()
        elif s.startswith("help:"):
            self.show_topic(s[5:])
        elif url.scheme() in ("http", "https", "mailto"):
            QDesktopServices.openUrl(url)
        elif s.endswith(".md"):
            self.show_topic(Path(s).stem)


class DiagnoseView(QWidget):
    """the “App & log” tab of the Diagnostics window (main_window.open_syscheck)"""
    def __init__(self, window):
        super().__init__()
        self.window = window
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        b = QPushButton(icon("view-refresh"), _("Refresh"))
        b.clicked.connect(self.refresh)
        b4 = QPushButton(icon("folder-open"), _("Log folder"))
        b4.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(applog.log_dir()))))
        for x in (b, b4):
            row.addWidget(x)
        row.addStretch(1)
        lay.addLayout(row)
        reflow(row)                                      # buttons wrap when the window is narrow
        split = QSplitter(Qt.Orientation.Vertical)
        self.info = QTextBrowser()
        self.info.setOpenExternalLinks(True)
        split.addWidget(self.info)
        self.logv = QPlainTextEdit()
        self.logv.setReadOnly(True)
        self.logv.setFont(QFont("monospace"))
        self.logv.setPlaceholderText(_("No entries in the log yet."))
        split.addWidget(self.logv)
        split.setSizes([400, 220])
        lay.addWidget(split, 1)
        self._ports = None

    def refresh(self):
        self.info.setHtml(self.html())
        self.logv.setPlainText(applog.tail(300))
        self.logv.moveCursor(QTextCursor.MoveOperation.End)
        run_job(self, lambda w: diag.midi_ports(), on_done=self._got_ports, on_fail=lambda m, tb: None)

    def _got_ports(self, res):
        self._ports = res
        self.info.setHtml(self.html())

    def html(self) -> str:
        e = html.escape
        parts = ["<h3>" + _("Pages that could not be loaded") + "</h3>"]
        if load_errors:
            for mod, tb in load_errors:
                last = tb.strip().splitlines()[-1] if tb.strip() else ""
                parts.append(f"<p><b>{e(mod)}</b>: {e(last)}</p><pre>{e(tb[-1500:])}</pre>")
        else:
            parts.append("<p>" + _("None – all pages were loaded.") + "</p>")
        parts.append("<h3>" + _("Versions") + "</h3><table cellpadding='2'>")
        parts += [f"<tr><td>{e(k)}:&nbsp;</td><td>{e(v)}</td></tr>" for k, v in diag.versions().items()]
        parts.append("</table><h3>" + _("Dependencies") + "</h3><table cellpadding='2'>")
        states = diag.check_deps()
        for s in states:
            mark = "✔" if s.ok else ("✖" if s.required else "–")
            why = e(s.why) if s.ok else (_("{why} – <b>missing</b>") if s.required else
                                         _("{why} – optional, missing")).format(why=e(s.why))
            parts.append(f"<tr><td>{mark}</td><td>{e(s.package)}</td><td>{why}</td></tr>")
        parts.append("</table>")
        cmd = diag.apt_command(states)
        if cmd:
            parts.append("<p>" + _("Install:") + f"<br><code>{e(cmd)}</code></p>")
        parts.append("<h3>" + _("MIDI ports") + "</h3>")
        if self._ports is None:
            parts.append("<p>" + _("searching …") + "</p>")
        else:
            ins, outs, err = self._ports
            parts.append("<p>" + _("MIDI not usable: {error}").format(error=e(err)) + "</p>" if err else
                         "<p>" + _("Inputs: {inputs}<br>Outputs: {outputs}").format(
                             inputs=e(", ".join(ins) or _("none")), outputs=e(", ".join(outs) or _("none"))) + "</p>")
        parts.append("<h3>" + _("Log") + f"</h3><p>{e(str(applog.log_file()))}</p>")
        return "".join(parts)


def _make(ctx, window):
    return HelpPage(ctx, window)


PAGE = PageSpec(key="help", title=_("Help"), group="hilfe", factory=_make, icons=("help-contents", "help-browser"),
                order=10, description=_("Guides, questions & answers, diagnostics"),
                keywords=("hilfe", "anleitung", "faq", "diagnose", "handbuch", "update-modus", "rettung",
                          "help", "guide", "manual", "diagnostics", "update mode", "recovery"))
