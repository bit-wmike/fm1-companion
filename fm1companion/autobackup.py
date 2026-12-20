# SPDX-License-Identifier: GPL-3.0-only
"""Automatic backups, retention, tags/pinning and mirror folders (e.g. NAS).

Metadata (note, tags, pinned, kind) live in the "companion" block of the backup file
itself – so they travel with it (zip export, NAS mirror). Editing keeps the file's
modification time. For fast listings an index (DATA_DIR/daten/index.json) remembers
the header data of every file (path, size, mtime).

Retention only applies to automatic backups (kind auto / sicherheit / vor-Update):
the last N are kept, plus the newest of each month, the newest per firmware
(so that going back to an old firmware always finds a backup) and all pinned ones.
The app never deletes manual backups.

Important: BACKUP_LIST stops playback on the FM-1. Automatic backups therefore only run
when no other device access is in progress, not while the editor/recorder is open, never
during an installation, and they abort as soon as another access starts.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import backup, config
from .i18n import _, ngettext

DEFAULTS = {"on_connect": True, "days": 1, "periodic": False, "hours": 6, "keep_monthly": True,
            "mirror": "", "delay_s": 20, "mirror_prune": True,
            # SLOOP 3 too (sloop3bk.py: read-only commands). OFF until it has been tried on a real FM-1 while it plays –
            # the owner's decision is pending; "Back up now" works either way
            "sloop3": False}
AUTO_KINDS = ("auto", "vor-Update", "sicherheit")
_lock = threading.Lock()


def settings() -> dict:
    return config.module("daten", DEFAULTS)


def backup_filename(device: str, fw: str, kind: str = "") -> str:
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    safe = re.sub(r"[^\w\-]+", "_", device).strip("_") or "FM-1"
    return f"{safe}_{fw or 'fw'}_{stamp}{('_' + kind) if kind else ''}.json"


def companion_block(profile, fw_key: str, version: str, note: str = "", kind: str = "") -> dict:
    """Label of every backup: device and *the firmware it was made with* (for going back)."""
    return {"device": profile.name if profile else "", "device_id": profile.id if profile else "",
            "serial": profile.serial if profile else "",
            "firmware": fw_key, "firmware_version": profile.firmware_version if profile else "",
            "version_string": version, "note": note, "kind": kind or "manuell", "labels": [], "pinned": False,
            "app": "FM-1 Companion"}


def capture_to_file(link, folder: Path, profile, fw_key: str, version: str, note: str = "", kind: str = "",
                    progress=None, abort=None) -> Path:
    """Read and save a backup. abort() -> True aborts at the next chunk."""
    def prog(a, b):
        if abort and abort():
            err = backup.BackupError(_("cancelled (the device is needed for something else)"))
            err.cancelled = True
            raise err
        if progress:
            progress(a, b)
    comp = companion_block(profile, fw_key, version, note, kind)
    from . import melodee2
    m2 = melodee2.is_2(version)
    if m2:                                  # (Melodee 2, beta: the file says so – melodee2.archive_is_2 reads it too)
        comp["generation"] = melodee2.GATE
    f = backup.capture(link, version, progress=prog, companion=comp)
    suffix = {"sicherheit": "auto"}.get(kind, kind if kind != "manuell" else "")
    path = Path(folder) / backup_filename(profile.name if profile else "FM-1", melodee2.GATE if m2 else fw_key, suffix)
    backup.write_file(path, f)
    # every backup that is made leaves a line in the app's log, whichever page asked for it (the one from Studio ›
    # "Fetch from FM-1" did not: only "Back up now" was logged, through its notice)
    objs = f.get("objects") if isinstance(f, dict) else None
    logging.getLogger("fm1companion.backup").info(
        "Backup saved: %s (%s, firmware %s %s, %s)", path.name, kind or "manuell", fw_key or "?", version or "?",   # i18n: ignore
        f"{len(objs)} parts" if isinstance(objs, list) else f.get("format", "?") if isinstance(f, dict) else "?")
    return path


# -------------------------------------------------------------- index ---

@dataclass
class Meta:
    path: Path
    created: str
    firmware: str           # version string from the backup
    fw_key: str
    device: str
    device_id: str
    note: str
    labels: list[str]
    pinned: bool
    kind: str
    size: int
    mtime: float
    objects: int
    projects: int
    fmt: str = "felucca-backup"
    presets: int = -1        # used preset slots (-1: unknown, older index)
    damaged: str = ""        # not empty: file cannot be read (reason) – shown as "damaged"

    @property
    def automatic(self) -> bool:
        """may the retention delete it? By the kind stored in the file; a file without one gets its kind from its name
        when it is indexed (_kind_from_name) – the name never overrides what the file itself says"""
        return self.kind in AUTO_KINDS

    @property
    def when(self) -> dt.datetime:
        try:
            t = dt.datetime.fromisoformat(str(self.created).replace("Z", "+00:00"))
            return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
        except (ValueError, TypeError, OverflowError):
            return dt.datetime.fromtimestamp(self.mtime, dt.timezone.utc)


def content_text(projects: int, presets: int, objects: int) -> str:
    """"2 projects, 5 presets · 57 parts" – the same formula everywhere (list, browser, overview)."""
    parts = [ngettext("{n} project", "{n} projects", projects).format(n=projects)]
    if presets >= 0:
        parts.append(ngettext("{n} preset", "{n} presets", presets).format(n=presets))
    return ", ".join(parts) + " · " + ngettext("{n} part", "{n} parts", objects).format(n=objects)


def _index_file() -> Path:
    return config.DATA_DIR / "daten" / "index.json"


_cache: dict | None = None


def _load_index() -> dict:
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(_index_file().read_text("utf-8"))
        except (OSError, ValueError):
            _cache = {}
        if not isinstance(_cache, dict):
            _cache = {}
        gone = [k for k in _cache if not os.path.exists(k)]   # entries of deleted backups (else: unbounded)
        for k in gone:
            _cache.pop(k, None)
        if gone:
            _save_index()
    return _cache


def _save_index():
    if _cache is None:
        return
    p = _index_file()
    try:
        backup.write_text_atomic(p, json.dumps(_cache))
    except OSError:
        pass


def _kind_from_name(stem: str) -> str:
    if stem.endswith("_vor-Update"):
        return "vor-Update"
    if stem.endswith("_auto"):
        return "auto"
    return "manuell"


# every backup file format the app writes or takes: Felucca's, SLOOP's, FM1 Open's, X0X's and LOOM-8's image
BACKUP_FORMATS = (backup.FORMAT, backup.SLOOP_FORMAT, backup.FM1OPEN_FORMAT, backup.SLOOP3_FORMAT,
                  *backup.IMAGE_FORMATS)


def _str(v) -> str:
    return v if isinstance(v, str) else ""


def _entry(path: Path, st) -> dict | None:
    """index entry (header data) of a backup file, read from the file – None if it is no backup. A file that says it
    is a backup but holds something else than a backup's fields (hand-edited, foreign) gets an entry with "damaged":
    one odd file must never stop the list, the retention or the automatic backup."""
    try:
        f = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(f, dict) or not isinstance(f.get("format"), str) or f["format"] not in BACKUP_FORMATS:
        return None
    try:
        return _entry_of(path, st, f)
    except (AttributeError, TypeError, ValueError, KeyError, IndexError, OverflowError, backup.BackupError) as e:
        return {"presets": -1, "mtime": st.st_mtime, "size": st.st_size, "created": "", "firmware": "", "fw_key": "",
                "device": path.parent.name, "device_id": "", "note": "", "labels": [], "pinned": False,
                "kind": "beschädigt", "objects": 0, "projects": 0, "fmt": f["format"],        # i18n: ignore
                "damaged": f"{type(e).__name__}"}


def _entry_of(path: Path, st, f: dict) -> dict:
    fmt = f["format"]
    c = f.get("companion") or {}
    if not isinstance(c, dict):
        raise TypeError("companion")
    fw = f.get("firmware", "")
    if not isinstance(fw, str):
        raise TypeError("firmware")
    if fmt in backup.IMAGE_FORMATS:                 # (X0X, LOOM-8: one image; its parts are the objects)
        from . import x0xbk
        objs = [{"id": o["id"], "size": o["size"]} for o in x0xbk.objects(f)[1]]
    else:
        objs = f.get("objects") or []
        if not isinstance(objs, list):
            raise TypeError("objects")
    key = _str(c.get("firmware")) or next((k for k in ("melodee", "karma", "sloop", "skiff", "jiant", "coralflower",
                                                         "choralroot")
                                           if k in fw.lower()), "")
    if fmt == backup.FM1OPEN_FORMAT:               # (M-VAVE's FM1 Open: its slots 1..16)
        key = key or backup.FM1OPEN_KEY
    if fmt == backup.SLOOP3_FORMAT:                # (SLOOP 3: its own objects, sloop3bk.py – no Felucca inventory)
        key = backup.SLOOP3_KEY
    if fmt in backup.IMAGE_FORMATS:
        key = key or backup.IMAGE_FORMATS[fmt]
    ids = [o.get("id", -1) for o in objs if isinstance(o, dict)]
    jiant, coral, choral = backup.is_jiant(ids), backup.is_coralflower(ids), backup.is_choralroot(ids)
    try:                                   # count used presets once (stored in the index afterwards)
        from . import backup_inspect as _BI
        presets = len(_BI.inspect(f).used_presets)
    except Exception:                      # noqa: BLE001 – then without a number
        presets = -1

    def is_proj(o) -> bool:
        i = o.get("id", -1)
        if not isinstance(i, int) or isinstance(i, bool) or not (o.get("size") or o.get("len")) or i == 0:
            return False
        if fmt in backup.IMAGE_FORMATS:
            return False
        if fmt == backup.SLOOP3_FORMAT:            # (one project: the state at that moment, always there)
            return i == 2
        return 1 <= i <= 16 if fmt == backup.FM1OPEN_FORMAT else backup.is_project(i, jiant, coral, choral)
    labels = c.get("labels") or []
    created = f.get("created") or f.get("date", "")
    return {"presets": presets, "mtime": st.st_mtime, "size": st.st_size, "created": _str(created),
            "firmware": fw, "fw_key": key, "device": _str(c.get("device")), "device_id": _str(c.get("device_id")),
            "note": _str(c.get("note")), "labels": [x for x in labels if isinstance(x, str)] if isinstance(labels, list) else [],
            "pinned": c.get("pinned") is True,
            "kind": _str(c.get("kind")) or _kind_from_name(path.stem), "objects": len(objs),
            "projects": sum(1 for o in objs if isinstance(o, dict) and is_proj(o)),
            "fmt": fmt}


def _meta(path: Path, e: dict) -> Meta:
    return Meta(path, e["created"], e["firmware"], e["fw_key"], e["device"], e["device_id"], e["note"], e["labels"],
                e["pinned"], e["kind"], e["size"], e["mtime"], e["objects"], e["projects"], e.get("fmt", backup.FORMAT),
                int(e.get("presets", -1)), damaged=e.get("damaged", ""))


def read_meta(path: Path, cached: bool = True, damaged: bool = False) -> Meta | None:
    """header data of a backup file. cached=False: read without the index (e.g. files in the mirror folder,
    which must not end up in the local index). damaged=True: a backup file with unusable content is returned as a
    Meta with .damaged (otherwise None, like a file that is no backup)."""
    path = Path(path)
    try:
        st = path.stat()
    except OSError:
        return None
    if not cached:
        e = _entry(path, st)
        return _meta(path, e) if e and (damaged or not e.get("damaged")) else None
    with _lock:
        idx = _load_index()
        e = idx.get(str(path))
        if not e or e.get("mtime") != st.st_mtime or e.get("size") != st.st_size or "presets" not in e:
            e = _entry(path, st)
            if e is None:
                if idx.pop(str(path), None) is not None:     # (no longer a backup: forget the old entry)
                    _save_index()
                return None
            idx[str(path)] = e
            _save_index()
    try:
        return _meta(path, e) if damaged or not e.get("damaged") else None
    except (KeyError, TypeError, ValueError, AttributeError):   # (an index entry of another version: read it again)
        e = _entry(path, st)
        return _meta(path, e) if e and (damaged or not e.get("damaged")) else None


def prune_index(folder: Path | None = None, present=None, recursive: bool = True) -> int:
    """Drop index entries of files that no longer exist (deleted backups) -> number of dropped entries.
    folder + present (the files just found there): only entries in that folder, without touching the disk;
    otherwise every entry is checked with os.path.exists (once when the index is loaded)."""
    with _lock:
        idx = _load_index()
        if folder is not None and present is not None:
            base = str(Path(folder))
            keep = {str(p) for p in present}

            def inside(k: str) -> bool:
                par = os.path.dirname(k)
                return par == base or (recursive and par.startswith(base + os.sep))
            gone = [k for k in idx if inside(k) and k not in keep]
        else:
            gone = [k for k in idx if not os.path.exists(k)]
        for k in gone:
            idx.pop(k, None)
        if gone:
            _save_index()
    return len(gone)


def damaged_meta(path: Path) -> Meta | None:
    """Meta for a *.json in the backup folder that cannot be read as JSON (truncated, broken).
    None if the file is readable (then it is a backup or something else)."""
    path = Path(path)
    try:
        st = path.stat()
        raw = path.read_bytes()
    except OSError as e:
        return Meta(path, "", "", "", "", "", "", [], False, "beschädigt", 0, 0.0, 0, 0, "",  # i18n: ignore
                    damaged=str(e.strerror))
    try:
        json.loads(raw.decode("utf-8"))
        return None
    except (ValueError, UnicodeDecodeError) as e:
        why = _("no valid JSON (truncated or damaged)") if raw else _("empty file")
        return Meta(path, "", "", "", path.parent.name, "", "", [], False, "beschädigt",  # i18n: ignore
                    st.st_size, st.st_mtime, 0, 0,
                    "", damaged=f"{why}: {type(e).__name__}")


def list_backups(folder: Path, recursive: bool = True, include_damaged: bool = False) -> list[Meta]:
    """Backups in the folder (newest first). include_damaged: also return unreadable files as Meta with .damaged."""
    folder = Path(folder)
    if not folder.exists():
        return []
    files = list(folder.rglob("*.json") if recursive else folder.glob("*.json"))
    prune_index(folder, files, recursive)              # forget entries of files deleted since
    out = []
    for f in files:
        m = read_meta(f, damaged=include_damaged)
        if m is not None and m.damaged:
            m.damaged = _("the file says it is a backup but holds something else ({error})").format(error=m.damaged)
        if m is None and include_damaged:
            m = damaged_meta(f)
        if m:
            out.append(m)
    out.sort(key=lambda m: m.when, reverse=True)
    return out


def set_meta(path: Path, **changes):
    """Change note / labels / pinned / kind in the companion block; the modification time stays."""
    path = Path(path)
    st = path.stat()
    try:
        f = json.loads(path.read_text("utf-8"))
    except ValueError:
        raise backup.BackupError(_("The file is not a readable backup (damaged) – note/labels cannot "
                                 "be saved."))
    if not isinstance(f, dict) or not isinstance(f.get("format"), str) or f["format"] not in BACKUP_FORMATS:
        raise backup.BackupError(_("The file is not a backup of the app or the web editor."))
    if not isinstance(f.get("companion"), dict):
        f["companion"] = {}
    c = f["companion"]
    c.update(changes)
    # (SLOOP backups stay in the SLOOP editor's format); modification time stays
    backup.write_text_atomic(path, backup.dumps(f), keep_times=(st.st_atime_ns, st.st_mtime_ns))
    with _lock:                                      # index: the entry is now stale (same mtime possible!)
        _load_index().pop(str(path), None)
        _save_index()


# --------------------------------------------------------- retention ---

def retention(metas: list[Meta], keep_last: int, keep_monthly: bool = True) -> list[Meta]:
    """-> the automatic backups that may be removed."""
    autos = sorted([m for m in metas if m.automatic], key=lambda m: m.when, reverse=True)
    if keep_last <= 0:
        return []
    keep = set(id(m) for m in autos[:keep_last])
    keep |= {id(m) for m in autos if m.pinned}
    newest_fw: dict[str, Meta] = {}
    months: dict[str, Meta] = {}
    for m in autos:                              # newest first
        newest_fw.setdefault(m.fw_key, m)
        months.setdefault(m.when.strftime("%Y-%m"), m)
    keep |= {id(m) for m in newest_fw.values()}
    if keep_monthly:
        keep |= {id(m) for m in months.values()}
    # manual ones are never in autos – never deleted
    return [m for m in autos if id(m) not in keep]


def prune(folder: Path, keep_last: int) -> list[Path]:
    gone = []
    for m in retention(list_backups(folder, recursive=False), keep_last, settings()["keep_monthly"]):
        m.path.unlink(missing_ok=True)
        gone.append(m.path)
    return gone


def needs_backup(folder: Path, days: float, now: float | None = None) -> bool:
    ms = list_backups(folder, recursive=False)
    if not ms:
        return True
    age = (now or time.time()) - ms[0].when.timestamp()
    return age > days * 86400


# -------------------------------------------------------------- mirror ---

def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def os_error_text(e: BaseException) -> str:
    """OSError in plain language (without Qt, for log and status lines)."""
    import errno as _e
    code = getattr(e, "errno", None)
    path = getattr(e, "filename", None)
    where = f" ({path})" if path else ""
    if code in (_e.EACCES, _e.EPERM, _e.EROFS):
        return _("no write permission") + where
    if code == _e.ENOSPC:
        return _("the drive is full") + where
    if code == _e.ENOENT:
        return _("folder or file not found") + where
    if code in (_e.EIO, _e.ESTALE, _e.ENOTCONN, _e.EHOSTDOWN, _e.EHOSTUNREACH, _e.ENETUNREACH):
        return _("drive or network drive does not respond") + where
    if code is None:
        return str(e)
    return f"{getattr(e, 'strerror', '') or e}{where}"


def mirror_file(path: Path, root: Path, target: Path) -> Path:
    """Copy a file into the mirror (relative path as under root) and verify it.
    OSError with a German message if the target is missing (NAS not mounted) or the copy does not match."""
    path, target = Path(path), Path(target)
    if not target.is_dir():
        raise OSError(_("Mirror folder {folder} is not reachable – is the drive (NAS) mounted?").format(folder=target))
    try:
        rel = path.relative_to(root)
    except ValueError:
        rel = Path(path.name)
    dest = target / rel
    try:
        if dest.exists() and dest.stat().st_size == path.stat().st_size and _sha(dest) == _sha(path):
            _mirror_record(target, rel, _sha(dest))
            return dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        try:
            shutil.copyfile(path, tmp)
        except OSError:
            tmp.unlink(missing_ok=True)            # (a half copy, e.g. drive full, must not stay behind)
            raise
        sha = _sha(path)
        if _sha(tmp) != sha:
            tmp.unlink(missing_ok=True)
            raise OSError(_("Verifying the copy {name} failed – the copy in the mirror is not identical").format(
                name=dest.name))
        tmp.replace(dest)
        try:
            shutil.copystat(path, dest)
        except OSError:
            pass                                   # (some network drives do not allow setting the times)
    except OSError as e:
        if getattr(e, "errno", None) is None:
            raise
        raise OSError(f"{dest.name}: {os_error_text(e)}") from e
    _mirror_record(target, rel, sha)
    return dest


# The mirror's own retention: the app only ever deletes files in the mirror folder that it copied there itself
# (remembered locally, per mirror folder, with their checksum – not in the mirror, so a second computer that
# mirrors into the same folder never deletes this computer's files), that are still unchanged, that are
# automatic backups and that the local retention already deleted here. Manual backups, pinned ones, files of
# others and files changed since are never touched.

def _mirror_file() -> Path:
    return config.DATA_DIR / "daten" / "mirror.json"


_mlock = threading.Lock()


def _mirror_key(target: Path) -> str:
    try:
        return str(Path(target).resolve())
    except OSError:
        return str(target)


def _mirror_load() -> dict:
    try:
        d = json.loads(_mirror_file().read_text("utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _mirror_save(d: dict):
    try:
        backup.write_text_atomic(_mirror_file(), json.dumps(d))
    except OSError:
        pass


def _mirror_record(target: Path, rel: Path, sha: str):
    with _mlock:
        d = _mirror_load()
        d.setdefault(_mirror_key(target), {})[Path(rel).as_posix()] = sha
        _mirror_save(d)


def mirror_written(target: Path) -> dict[str, str]:
    """relative path -> SHA-256 of the files this app copied into the mirror folder"""
    with _mlock:
        return dict(_mirror_load().get(_mirror_key(target)) or {})


def prune_mirror(root: Path, target: Path, keep_last: int, keep_monthly: bool | None = None) -> list[Path]:
    """Apply the retention (keep_backups) to the mirror folder -> deleted files. See above for what is never
    deleted. Off with the setting "mirror_prune" or keep_last 0 ("keep all")."""
    cfg = settings()
    if keep_last <= 0 or not cfg.get("mirror_prune", True):
        return []
    target, root = Path(target), Path(root)
    if not target.is_dir():
        return []
    mine = mirror_written(target)
    monthly = cfg["keep_monthly"] if keep_monthly is None else keep_monthly
    gone, stale = [], [r for r in mine if not (target / r).exists()]
    for d in sorted({Path(r).parent for r in mine}):
        folder = target / d
        metas = [m for m in (read_meta(f, cached=False) for f in sorted(folder.glob("*.json"))) if m]
        for m in retention(metas, keep_last, monthly):
            rel = (d / m.path.name).as_posix()
            if rel not in mine or (root / rel).exists():
                continue                            # not ours, or still here (then the mirror keeps it too)
            if not (root / d).is_dir():
                continue                            # the whole folder is gone here (device renamed or merged, drive
                                                    # not mounted): the retention deleted nothing – keep the copies
            try:
                if _sha(m.path) != mine[rel]:
                    stale.append(rel)               # changed since we copied it: no longer ours to delete
                    continue
                m.path.unlink()
            except OSError:
                continue
            gone.append(m.path)
            stale.append(rel)
    if stale:
        with _mlock:
            d = _mirror_load()
            ours = d.get(_mirror_key(target)) or {}
            for r in stale:
                ours.pop(r, None)
            _mirror_save(d)
    return gone


def mirror_missing(folder: Path, root: Path, target: Path) -> int:
    """copy every backup of one device folder that the mirror does not hold yet (after renaming or merging a device,
    after a time without the drive, files added by hand) -> number of copied files. Cheap: files this app already
    copied there and that are still there are not read again. OSError as mirror_file."""
    folder, root, target = Path(folder), Path(root), Path(target)
    mine = mirror_written(target)
    n = 0
    for f in sorted(folder.glob("*.json")):
        try:
            rel = f.relative_to(root).as_posix()
        except ValueError:
            rel = f.name
        if rel in mine and (target / rel).exists():
            continue
        mirror_file(f, root, target)
        n += 1
    return n


def flash_image_of(sidecar: Path):
    """for the description of a flash backup (flash/mboot.py: "fm1-flash-backup", beside its .bin): the image's path,
    or False if the image is missing; None for every other .json"""
    try:
        if sidecar.stat().st_size > 16384:
            return None
        d = json.loads(sidecar.read_text("utf-8"))
    except (OSError, ValueError, RecursionError, UnicodeDecodeError):
        return None
    if not isinstance(d, dict) or d.get("format") != "fm1-flash-backup":
        return None
    image = sidecar.with_suffix(".bin")
    return image if image.is_file() else False


def mirror_all(root: Path, target: Path) -> tuple[int, int, list[str]]:
    """mirror all backups under root -> (copied/verified, errors, messages)."""
    ok, bad, msgs = 0, 0, []
    for f in sorted(Path(root).rglob("*.json")):
        try:
            image = flash_image_of(f)
            if image is False:                      # (a flash backup's description without its image: neither)
                continue
            if image:                               # (a flash backup, flash/mboot.py: the image first, then its
                mirror_file(image, root, target)    # description – never the description alone)
            mirror_file(f, root, target)
            ok += 1
        except OSError as e:
            bad += 1
            msgs.append(f"{f.name}: {e}")
            if not Path(target).exists():
                break
    return ok, bad, msgs


# ----------------------------------------------------- status for the UI ---

@dataclass
class Status:
    text: str = field(default_factory=lambda: _("Automatic backups: nothing has happened yet."))
    last_path: Path | None = None
    last_time: float = 0.0
    mirror: str = ""
    history: list[str] = field(default_factory=list)

    def add(self, line: str):
        self.text = line
        self.history.insert(0, time.strftime("%H:%M ") + line)
        del self.history[30:]


STATUS = Status()


# ------------------------------------------------------------ zip sets ---

def export_zip(paths, dest: Path, root: Path) -> int:
    """Backups together with a table of contents (manifest.json with SHA-256) into a zip file."""
    import zipfile
    entries = []
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for p in paths:
            p = Path(p)
            try:
                rel = p.relative_to(root)
            except ValueError:
                rel = Path(p.name)
            m = read_meta(p)
            z.write(p, f"backups/{rel.as_posix()}")
            entries.append({"file": f"backups/{rel.as_posix()}", "sha256": _sha(p), "size": p.stat().st_size,
                            "device": m.device if m else "", "firmware": m.firmware if m else "",
                            "created": m.created if m else "", "pinned": m.pinned if m else False})
        z.writestr("manifest.json", json.dumps({"format": "fm1companion-backupset", "version": 1,
                                                "created": dt.datetime.now(dt.timezone.utc).isoformat(),
                                                "backups": entries}, indent=1, ensure_ascii=False))
    return len(entries)


MAX_ZIP_ENTRY = 64 << 20            # a backup file is a few MB at most (every object as Base64)
MAX_ZIP_MANIFEST = 4 << 20


def import_zip(src: Path, root: Path) -> tuple[list[Path], list[str]]:
    """Check a zip (manifest, SHA-256, backup content) and file it under root. Existing files stay."""
    import zipfile
    from . import backup_inspect
    got, skipped = [], []
    src = Path(src)
    try:
        z = zipfile.ZipFile(src)
    except zipfile.BadZipFile:
        raise backup.BackupError(_("{name} is not a readable zip file (damaged or truncated). "
                                   "Please copy the file again.").format(name=src.name))
    with z:
        try:
            if z.getinfo("manifest.json").file_size > MAX_ZIP_MANIFEST:
                raise backup.BackupError(_("The table of contents in {name} is damaged ({error}). "
                                           "Nothing was taken over.").format(name=src.name, error="size"))
            man = json.loads(z.read("manifest.json"))
        except KeyError:
            raise backup.BackupError(_("{name} has no table of contents (manifest.json) – this is not a "
                                       "backup collection of this app. Single backup files (.json) are added with "
                                       "“Add file” in the tab “List”.").format(name=src.name))
        except (ValueError, zipfile.BadZipFile, RecursionError) as e:
            raise backup.BackupError(_("The table of contents in {name} is damaged ({error}). "
                                       "Nothing was taken over.").format(name=src.name, error=type(e).__name__))
        if not isinstance(man, dict) or man.get("format") != "fm1companion-backupset":
            raise backup.BackupError(_("{name} is a zip file but not a backup collection of this app.").format(
                name=src.name))
        entries = man.get("backups")
        for e in entries if isinstance(entries, list) else []:
            name = e.get("file", "") if isinstance(e, dict) else ""
            if not isinstance(name, str) or not name:
                skipped.append(_("{name}: invalid entry in the table of contents").format(name=name or '?'))
                continue
            rel = Path(name).relative_to("backups") if name.startswith("backups/") else Path(Path(name).name)
            if ".." in rel.parts or rel.is_absolute():
                skipped.append(_("{name}: invalid path").format(name=name))
                continue
            try:
                if z.getinfo(name).file_size > MAX_ZIP_ENTRY:      # (before reading: a zip bomb is never unpacked)
                    skipped.append(_("{name}: too large to be a backup").format(name=name))
                    continue
                data = z.read(name)
            except KeyError:
                skipped.append(_("{name}: missing in the zip").format(name=name))
                continue
            except zipfile.BadZipFile:
                skipped.append(_("{name}: damaged in the zip").format(name=name))
                continue
            if hashlib.sha256(data).hexdigest() != e.get("sha256"):
                skipped.append(_("{name}: checksum does not match").format(name=name))
                continue
            try:                                   # (the content itself, parsed here: a text that is no JSON object
                text = data.decode("utf-8")        # must never be taken for a path to read)
                parsed = json.loads(text)
                if not isinstance(parsed, dict):
                    raise ValueError
            except (ValueError, RecursionError):
                skipped.append(_("{name}: not a backup file").format(name=name))
                continue
            try:
                backup_inspect.inspect(parsed)
            except Exception as ex:  # noqa: BLE001
                skipped.append(f"{name}: {str(ex)[:200] or type(ex).__name__}")
                continue
            dest = Path(root) / rel
            if dest.exists():
                skipped.append(_("{name}: already there").format(name=rel.name))
                continue
            backup.write_text_atomic(dest, text)
            got.append(dest)
    return got, skipped
