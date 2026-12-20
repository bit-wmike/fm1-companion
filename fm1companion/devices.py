# SPDX-License-Identifier: GPL-3.0-only
"""Find connected FM-1, tell them apart and remember them as profiles.

Each device gets a profile (name, colour, notes, last known firmware).
A device is recognised by its USB serial number where it has one of its own (identifying_serial): the original
firmware and M-VAVE's FM1 Open report one per unit (the same number), the Felucca-family firmwares report none.
So the same FM-1 shows a serial number under one firmware and none under the next – the profile learns the number
(ui/device.py) instead of a second profile being made, and where the app cannot tell, the user says once which
profile is meant.
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .config import DATA_DIR
from .i18n import N_

PORT_RE = re.compile(r"melodee|felucca|\bfm-1\b|fm1|sloop|skiff|m-vave", re.I)
# Suite 2.0 (installer): further names under which an FM-1 shows up (docs/flash-protocol.md, section 6)
FM1_NAME_RE = re.compile(r"melodee|felucca|\bfm-?1\b|fm1|sloop|skiff|m-vave|ota-fm|transit|orbit|jangada|"
                         r"vector37|fmini|mycelium|ghoulbox|hortator", re.I)
GENERIC_NAME_RE = re.compile(r"usb composite device|composite|usb-?midi|sinco", re.I)
UPDATE_NAME_RE = re.compile(r"\bupdate\b|^ota-", re.I)
NOT_FM1_RE = re.compile(r"midi through|timidity|fluid|pipewire|virtual|rtmidi|mido|\bseq\b", re.I)
# known USB IDs (VID:PID): stock firmware, its update loader, Felucca family and their loaders, M-VAVE's FM1 Open
# (V14 on a real unit, 2026-11-19: 3654:7756, product "FM1 Community", manufacturer "Jieli Technology", bcdDevice 0.01)
FM1_USB_IDS = {"4c4a:c755": "stock", "4c4a:4155": "stock", "4d4a:4155": "stock-update",
               "1209:0001": "felucca", "1209:0002": "felucca-update", "3654:7756": "fm1-open"}
# the product name FM1 Open reports (app USB descriptor) – it names that firmware even before its update ID is known
FM1_OPEN_PRODUCT_RE = re.compile(r"^fm1 community\b", re.I)
# USB product names that name a firmware by themselves – the hook for firmwares the app knows only by name. Only a
# firmware with NO write path in this app may be named this way (NAME_ONLY_FIRMWARES: no editor protocol, no backup,
# no Studio twin – so a wrong name can never start a firmware-specific write). Each row: (pattern, firmware key,
# source). An empty pattern is a placeholder: nothing is matched until it is filled in from a real unit
# (docs/firmware-support.md, "Telling the app a USB name": `lsusb -v` iProduct, or the client name in `aconnect -l`).
USB_PRODUCT_NAMES: tuple[tuple[str, str, str], ...] = (
    (r"^h1 fm-1\b", "h1", "jakehandy/h1 v0.4.0 app/fm1.toml: usb_product = \"h1 FM-1\""),
    ("", "shrub", "SHRUB (closed source): its USB product name is not documented – fill in from the owner's Pi"),
)
NAME_ONLY_FIRMWARES = frozenset({"h1", "shrub"})
UBOOT_USB_ID = "4c4a:8057"     # ROM boot mode (no MIDI)
CLIENT_RE = re.compile(r"(\d+):(\d+)\s*$")
PROFILES_FILE = DATA_DIR / "devices.json"
PROFILE_COLORS = ["#3daee9", "#f67400", "#27ae60", "#da4453", "#9b59b6", "#fdbc4b"]


@dataclass
class PortInfo:
    """A found FM-1 (input and output of the same ALSA client)."""
    in_name: str
    out_name: str
    label: str              # "Melodee" or similar (port name without ALSA suffix)
    client: int | None
    card: int | None = None
    serial: str = ""
    usb_id: str = ""
    usb_path: str = ""
    update_mode: bool = False
    weak: bool = False      # only recognised by the generic name (e.g. "USB Composite Device")
    product: str = ""
    manufacturer: str = ""
    speed: str = ""          # Mbit/s according to sysfs
    bcd_device: str = ""     # bcdDevice according to sysfs ("0200" = 2.00); "" = not told
    virtual: bool = False    # not a real device: the suite's studio twin (never flash, never rescue)

    @property
    def key(self) -> str:
        """unique among the currently connected devices (even with the same serial number)"""
        return f"{self.usb_path or self.client or self.out_name}|{self.serial}"


@dataclass
class Profile:
    id: str
    name: str
    color: str = "#3daee9"
    serial: str = ""            # the unit's own USB serial number, as the original firmware reports it ("" = not seen yet)
    notes: str = ""
    firmware: str = ""          # e.g. "melodee"
    firmware_version: str = ""  # e.g. "v1.6.0-rc.7"
    version_string: str = ""    # what INFO reports
    identity: str = ""          # e.g. "FM-1_91060"
    usb_path: str = ""          # last used USB connection (helps matching without a serial number)
    usb_product: str = ""       # the USB product name the unit showed there while its firmware ran ("FM-1 SLOOP 3")
    unit_id: str = ""           # the flash chip's unique ID (hex), where something told it: m-bootloader's MIDI MODE
    firmware_history: list = field(default_factory=list)   # [{"time", "firmware", "version", "identity", "how"}]
    firmware_choice: dict = field(default_factory=dict)    # identity -> firmware key chosen by the user
    # hardware revision (fm1companion/hardware.py): "new" = logo on the front, flash UC25HQ80 0xB36014 · "old" =
    # Puya 0x856014 · "unsure" = asked, the owner does not know · "" = never asked
    hw_revision: str = ""
    hw_revision_source: str = ""  # "user" (answer) | "rom" (read in ROM boot mode) | "identity" (told by the firmware)
    flash_id: str = ""            # the JEDEC ID when it was read, e.g. "B36014"
    hw_revision_conflict: str = ""   # a contradicting statement that was seen ("856014 identity"): stays "new"
    # what the app knows of the unit's boot area 0x00000-0x03FFF (tools/bootarea.py): {"kind": "original" |
    # "m-bootloader" | "fm1-open" | "other", "how", "bootloader", "sha256", "time"} – {} = not known
    boot_area: dict = field(default_factory=dict)
    last_seen: float = 0.0
    created: float = field(default_factory=time.time)

    @property
    def folder_name(self) -> str:
        return safe_folder_name(self.name, self.id)


MAX_FOLDER_BYTES = 100


def safe_folder_name(name: str, fallback: str = "FM-1") -> str:
    """Folder name from a device name: no path separators, not "."/"..", at most 100 bytes of UTF-8."""
    n = re.sub(r"[^\w\-. ]+", "_", name or "").strip().strip(".").strip()
    raw = n.encode("utf-8")[:MAX_FOLDER_BYTES]
    n = raw.decode("utf-8", "ignore").strip().rstrip(".").strip()
    if not n or set(n) <= {".", " "}:
        n = re.sub(r"[^\w\-]+", "_", fallback or "FM-1")[:MAX_FOLDER_BYTES] or "FM-1"
    return n


def move_profile_folder(base: Path, old_name: str, new_name: str) -> Path:
    """Backups move along when renaming (shared by the overview and the device page).
    If the new folder already exists, the files are moved into it one by one (never overwritten).
    -> new folder. OSError on write errors."""
    import shutil
    old, new = Path(base) / old_name, Path(base) / new_name
    if old == new or not old.exists():
        return new
    if not new.exists():
        old.rename(new)
        return new
    for f in sorted(old.rglob("*")):
        if f.is_dir():
            continue
        target = new / f.relative_to(old)
        if target.exists() or target.is_symlink():
            base_target, n = target, 2
            target = base_target.with_name(f"{base_target.stem}_{old_name}{base_target.suffix}")
            while target.exists() or target.is_symlink():      # (never overwrite, whatever is already there)
                target = base_target.with_name(f"{base_target.stem}_{old_name} ({n}){base_target.suffix}")
                n += 1
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(f), target)
    # only the now empty folders go: a file that could not be moved (or appeared meanwhile) is never deleted
    for d in sorted((p for p in old.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        try:
            d.rmdir()
        except OSError:
            pass
    try:
        old.rmdir()
    except OSError:
        pass
    return new


# ------------------------------------------------------------- profiles ---

class ProfileStore:
    def __init__(self, path: Path = PROFILES_FILE):
        self.path = path
        self._lock = threading.Lock()
        self.profiles: dict[str, Profile] = {}
        self.load()

    def load(self):
        """read the profiles – every profile on its own: an entry the app cannot use is left out, the others stay.
        A file that is damaged as a whole (truncated, no JSON, no profile list) is never silently replaced by an
        empty one: it is put aside as devices.json.kaputt-<date> and the previous state (devices.json.bak) is
        loaded, if there is one. What happened goes into the one-time notice of the settings (config.extra_notices)."""
        self.profiles = {}
        try:
            text = self.path.read_text("utf-8")
        except FileNotFoundError:
            return
        except (OSError, UnicodeDecodeError) as e:
            if isinstance(e, (PermissionError, IsADirectoryError, NotADirectoryError)):
                return                              # (not readable is not "damaged": nothing is renamed)
            text = None
        entries = self._entries(text)
        if entries is None:
            from . import config as _config
            aside = self.path.with_name(f"{self.path.name}.kaputt-{time.strftime('%Y-%m-%d_%H%M%S')}")
            try:
                self.path.replace(aside)
            except OSError:
                aside = self.path
            try:
                entries = self._entries(self.path.with_name(self.path.name + ".bak").read_text("utf-8"))
            except (OSError, UnicodeDecodeError):
                entries = None
            _config.extra_notices.append(_config.Msg(
                N_("The list of your FM-1 devices (names, colours, notes) was damaged and was put aside as “{name}”. "
                   "The previous state was loaded.") if entries is not None else
                N_("The list of your FM-1 devices (names, colours, notes) was damaged and was put aside as “{name}”. "
                   "The devices get new profiles when they are connected; their backups are still in the backup "
                   "folder, under the old names."), name=aside.name))
            entries = entries or []
        skipped = 0
        for raw in entries:
            p = self._profile(raw)
            if p is None or p.id in self.profiles:
                skipped += 1
            else:
                if p.serial and not serial_plausible(p.serial):
                    p.serial = ""           # (a constant some firmware reports, stored by an earlier version)
                self.profiles[p.id] = p
        if skipped:
            from . import config as _config
            _config.extra_notices.append(_config.Msg(
                N_("{n} entries in the list of your FM-1 devices were unusable and were left out."), n=skipped))

    @staticmethod
    def _entries(text) -> list | None:
        """the profile entries of the file's text – None if it is no profile list at all"""
        try:
            raw = json.loads(text)
        except (ValueError, TypeError, RecursionError):
            return None
        if not isinstance(raw, dict) or not isinstance(raw.get("profiles"), list):
            return None
        return raw["profiles"]

    @staticmethod
    def _profile(raw) -> Profile | None:
        """one entry -> Profile; a field of the wrong type gets its default. None: no usable id."""
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"].strip():
            return None
        fields_ = Profile.__dataclass_fields__
        kw = {}
        for k, v in raw.items():
            if k not in fields_:
                continue
            want = {"str": str, "list": list, "dict": dict, "float": (int, float)}.get(str(fields_[k].type))
            if want is not None and isinstance(v, want) and not isinstance(v, bool):
                kw[k] = v
        kw.setdefault("name", kw["id"])
        if not kw["name"].strip():
            kw["name"] = kw["id"]
        try:
            return Profile(**kw)
        except (TypeError, ValueError):
            return None

    def save(self):
        """write completely or not at all (temporary file, fsync, rename) and keep the previous state as .bak"""
        import shutil
        from .backup import write_text_atomic
        with self._lock:
            text = json.dumps({"profiles": [asdict(p) for p in self.profiles.values()]}, indent=2, ensure_ascii=False)
            try:                                    # (only a readable state is worth keeping)
                if self._entries(self.path.read_text("utf-8")) is not None:
                    shutil.copy2(self.path, self.path.with_name(self.path.name + ".bak"))
            except (OSError, UnicodeDecodeError):
                pass
            write_text_atomic(self.path, text)

    def create(self, name: str = "", serial: str = "", folders=()) -> Profile:
        """a new profile. Without a name: the first free "FM-1 A", "FM-1 B" … – free means no profile has it AND
        none of `folders` (the names in the backup folder) has it: the backups of a forgotten device must not
        become the backups of a new one."""
        n = len(self.profiles)
        if not name:                              # first free letter – after "Forget" no second "FM-1 B"
            taken = {p.name.lower() for p in self.profiles.values()} | {str(f).lower() for f in folders or ()}
            name = next((f"FM-1 {chr(65 + i)}" for i in range(26) if f"FM-1 {chr(65 + i)}".lower() not in taken),
                        next(f"FM-1 {k}" for k in range(n + 1, n + 1000) if f"FM-1 {k}".lower() not in taken))
        name = self.unique_name(name)
        p = Profile(id=uuid.uuid4().hex[:10], name=name, color=PROFILE_COLORS[n % len(PROFILE_COLORS)], serial=serial)
        self.profiles[p.id] = p
        self.save()
        return p

    def name_taken(self, name: str, except_id: str = "") -> Profile | None:
        """another profile with this name or that would get the same backup folder (e.g. "FM-1/A" and "FM-1_A")"""
        folder = safe_folder_name(name, "\0")       # name without usable characters: the folder would be the profile ID
        for p in self.profiles.values():
            if p.id != except_id and (p.name.strip().lower() == name.strip().lower() or p.folder_name == folder):
                return p
        return None

    def unique_name(self, name: str, except_id: str = "") -> str:
        base, n = name, 2
        while self.name_taken(name, except_id):
            name = f"{base} ({n})"
            n += 1
        return name

    def delete(self, pid: str):
        self.profiles.pop(pid, None)
        self.save()

    def by_serial(self, serial: str) -> Profile | None:
        if not serial:
            return None
        return next((p for p in self.profiles.values() if p.serial == serial), None)

    def without_serial(self) -> list[Profile]:
        return [p for p in self.profiles.values() if not p.serial]

    def by_unit_id(self, uid: str) -> list[Profile]:
        """the profiles that know this unit ID (as serial number under the original firmware or as m-bootloader's
        unit ID, in either byte order) – normally one; two means two profiles of the same unit"""
        forms = unit_id_forms(uid)
        return [p for p in self.profiles.values() if forms & profile_unit_ids(p)] if forms else []


BOGUS_SERIAL = re.compile(r"^(.)\1*$|^0?123456789(0|abcdef)?$|^0+1?$", re.I)
# Constants that a firmware reports as "serial number" on every unit (read in the sources, 2026-11-18):
#   0000FM1DISK1     disk mode of the Felucca family (felucca-bsp chip/usb.c STR3_MSC)
#   TransitFM1 …     TransitFM1 reports its name and version (firmware/src/usb.c USB_ISERIAL / STR3)
CONSTANT_SERIAL_RE = re.compile(r"^(0000FM1DISK1$|TransitFM1\b)", re.I)
# Which firmwares report a serial number of the unit's own:
#   original firmware (USB 4c4a:c755 / 4c4a:4155): yes, per unit – measured on two FM-1 on 2026-11-18
#       (two different numbers); its source is not public
#   M-VAVE's update loader (4d4a:4155): not known – a number seen there may confirm a profile that already has it,
#       but is never learned into a profile
#   M-VAVE's FM1 Open (3654:7756, "FM1 Community"): yes, per unit – on one FM-1 (2026-11-19, V14) the very number
#       that unit's original firmware reported as its serial number (= the unit ID), so a profile made under the
#       original firmware recognises the unit under FM1 Open too
#   Felucca family (1209:0001 and its loader 1209:0002: Felucca, Melodee, Skiff, SLOOP, KARMA, JIANT, ORBIT, X0X,
#       gr!mm, Hortator, ChoralRoot, CoralFlower, fm1-base …): none at all (iSerialNumber 0), or a constant (above) –
#       a number seen there never identifies a unit
OWN_SERIAL_KINDS = ("stock", "stock-update", "fm1-open")


def firmware_from_port(port) -> str:
    """the firmware key a port's own USB data names without asking the device: "fm1-open" for FM1 Open's USB ID or
    its product name "FM1 Community", a firmware of USB_PRODUCT_NAMES by its product name ("h1 FM-1"); "" otherwise
    (every other USB ID is shared by several firmwares)"""
    if port is None:
        return ""
    if FM1_USB_IDS.get((getattr(port, "usb_id", "") or "").lower(), "") == "fm1-open":
        return "fm1-open"
    for name in (getattr(port, "product", "") or "", getattr(port, "label", "") or ""):
        if FM1_OPEN_PRODUCT_RE.match(name.strip()):
            return "fm1-open"
    for name in (getattr(port, "product", "") or "", getattr(port, "label", "") or ""):
        key = firmware_by_usb_name(name)
        if key:
            return key
    return ""


def firmware_by_usb_name(name: str) -> str:
    """the firmware a USB product (or ALSA client) name names by itself (USB_PRODUCT_NAMES), "" if none. Only the
    firmwares without a write path in the app (NAME_ONLY_FIRMWARES) are ever answered."""
    n = (name or "").strip()
    if not n:
        return ""
    for pattern, key, _source in USB_PRODUCT_NAMES:
        if pattern and key in NAME_ONLY_FIRMWARES and re.search(pattern, n, re.I):
            return key
    return ""


def unit_id_forms(value: str) -> set[str]:
    """the forms under which one unit ID can show up: as told and – for 16 hex digits – in the other byte order.
    The original firmware reports the unit ID as its USB serial number (the very number M-Flasher reads as “unit id”
    in download mode; measured on two FM-1, 2026-11-18); m-bootloader's 0x12 answer carries the same 8 bytes, whose
    byte order relative to the serial number was not checked. Empty or constant-looking: no form at all."""
    s = (value or "").strip().lower()
    if not serial_plausible(s):
        return set()
    out = {s}
    if re.fullmatch(r"[0-9a-f]{16}", s):
        out.add(bytes.fromhex(s)[::-1].hex())
    return out


def profile_unit_ids(p) -> set[str]:
    """every form of the unit ID a profile knows (its serial number under the original firmware, m-bootloader's
    unit ID) – empty: the profile has never seen one"""
    if p is None:
        return set()
    return unit_id_forms(getattr(p, "serial", "")) | unit_id_forms(getattr(p, "unit_id", ""))


def own_serial_at(usb_path: str, sysroot: str = "/sys") -> str:
    """the unit's own serial number of the FM-1 at this USB port, read from sysfs – only while it runs the original
    firmware (OWN_SERIAL_KINDS without the update loader); "" otherwise. Used during the V15 step of a switch, when the
    app's device detection is paused."""
    if not usb_path or "/" in usb_path or usb_path.startswith("."):
        return ""
    d = Path(sysroot) / "bus" / "usb" / "devices" / usb_path
    uid = f"{_read(d / 'idVendor')}:{_read(d / 'idProduct')}".lower()
    if FM1_USB_IDS.get(uid, "") != "stock":
        return ""
    s = _read(d / "serial")
    return s if serial_plausible(s) else ""


def serial_plausible(serial: str) -> bool:
    """can this text be a unit's own serial number at all? (not empty, not a constant-looking or known constant one)"""
    s = (serial or "").strip()
    return len(s) >= 4 and not BOGUS_SERIAL.match(s) and not CONSTANT_SERIAL_RE.match(s)


def identifying_serial(port: PortInfo, all_ports: list[PortInfo], identity: str = "") -> str:
    """The serial number of `port` if it tells this one FM-1 from every other, else "".

    Never: an empty, constant-looking or known constant number; a number seen twice among the connected devices; a
    number reported by a firmware that is not known to report the unit's own (see OWN_SERIAL_KINDS – by USB ID; a
    device with an unknown USB ID is not trusted either). A port without a kernel client and without USB ID is one
    of the app's own simulated devices (sysfs gives a serial number only for a kernel client): its number counts."""
    s = (port.serial or "").strip()
    if not serial_plausible(s):
        return ""
    if sum(1 for p in all_ports if (p.serial or "").strip() == s) > 1:
        return ""
    uid = (port.usb_id or "").lower()
    if port.client is None and not uid:
        return s
    return s if FM1_USB_IDS.get(uid, "") in OWN_SERIAL_KINDS else ""


def serial_learnable(port: PortInfo, all_ports: list[PortInfo], identity: str = "") -> str:
    """the serial number a profile may LEARN from this sighting: an identifying one, seen while the firmware itself
    runs – not in update mode and not from an update loader, whose number is not known to be the unit's own"""
    ident = (identity or "").strip().lower()
    if port.update_mode or ident.startswith("ota-") or FM1_USB_IDS.get((port.usb_id or "").lower(), "").endswith("update"):
        return ""
    return identifying_serial(port, all_ports, identity)


def usable_serial(port: PortInfo, all_ports: list[PortInfo]) -> str:
    """(older name) the serial number only if it identifies the unit – see identifying_serial"""
    return identifying_serial(port, all_ports)


def possible_duplicate(store: "ProfileStore", prof: Profile) -> Profile | None:
    """another profile that may be the very same FM-1 as `prof`: one of the two has a serial number, the other has
    none, and both were last seen at the same USB port. That is how an earlier version of the app split one FM-1
    into two profiles when the original firmware was installed (it reports a serial number, the firmware before
    did not). Two real FM-1 used at one port look the same in these data – so this is only ever a hint for the
    owner, never a reason to merge anything by itself."""
    if prof is None or not prof.usb_path:
        return None
    for other in store.profiles.values():
        if other.id != prof.id and other.usb_path == prof.usb_path and bool(other.serial) != bool(prof.serial):
            return other
    return None


# ------------------------------------------------------------ detection ---

def _read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def usb_details(client: int | None) -> dict:
    """ALSA sequencer client -> sound card -> USB device (serial number, ID, path).
    Kernel clients of a card have the numbers 16 + 4 × card."""
    if client is None or client < 16:
        return {}
    card = (client - 16) // 4
    base = Path(f"/sys/class/sound/card{card}/device")
    out = {"card": card}
    try:
        dev = base.resolve()
    except OSError:
        return out
    # the USB device is the first ancestor with an idVendor file
    for d in [dev, *dev.parents]:
        if (d / "idVendor").exists():
            out["serial"] = _read(d / "serial")
            out["usb_id"] = f"{_read(d / 'idVendor')}:{_read(d / 'idProduct')}"
            out["usb_path"] = d.name
            out["product"] = _read(d / "product")
            out["manufacturer"] = _read(d / "manufacturer")
            out["speed"] = _read(d / "speed")
            out["devnum"] = _read(d / "devnum")       # changes on every re-enumeration (careful mode)
            out["bcd_device"] = _read(d / "bcdDevice")    # the device's own version number, e.g. "0200"
            break
    return out


def _label(name: str) -> str:
    base = CLIENT_RE.sub("", name).strip()
    return base.split(":")[0].strip() or base


def scan_ports() -> list[PortInfo]:
    """all connected FM-1 (by port names of the Felucca family)."""
    try:
        import mido
        ins = mido.get_input_names()
        outs = mido.get_output_names()
    except Exception:
        return []
    found: dict[str, PortInfo] = {}
    for o in outs:
        m = CLIENT_RE.search(o)
        client = int(m.group(1)) if m else None
        kind = classify_port(o, usb_details(client).get("usb_id", ""))
        if not kind:
            continue
        prefix = o.rsplit(" ", 1)[0] if m else o
        inp = next((i for i in ins if (m and CLIENT_RE.search(i) and CLIENT_RE.search(i).group(1) == m.group(1))
                    or (not m and i == o)), None)
        if inp is None:
            inp = next((i for i in ins if i.startswith(prefix)), None)
        if inp is None:
            continue
        d = usb_details(client)
        uid = d.get("usb_id", "")
        info = PortInfo(in_name=inp, out_name=o, label=_label(o), client=client,
                        update_mode=bool(UPDATE_NAME_RE.search(_label(o))) or FM1_USB_IDS.get(uid, "").endswith("update"),
                        weak=kind == "weak")
        info.card = d.get("card")
        info.serial = d.get("serial", "")
        info.usb_id = d.get("usb_id", "")
        info.usb_path = d.get("usb_path", "")
        info.product = d.get("product", "")
        info.manufacturer = d.get("manufacturer", "")
        info.speed = d.get("speed", "")
        info.bcd_device = d.get("bcd_device", "")
        found[info.key] = info
    return list(found.values())


def classify_port(name: str, usb_id: str = "") -> str:
    """"strong" (definitely an FM-1), "weak" (generic name without USB info) or "" (not an FM-1).
    Foreign devices with a generic name and a known, foreign USB ID are never touched."""
    if NOT_FM1_RE.search(name):
        return ""
    uid = (usb_id or "").lower()
    if uid in FM1_USB_IDS:
        return "strong"
    if FM1_NAME_RE.search(name):
        return "strong"
    if GENERIC_NAME_RE.search(name):
        return "" if uid else "weak"
    return ""


def install_candidate(name: str) -> bool:
    """may the installer send the handshake on this MIDI port? (mido port name)"""
    m = CLIENT_RE.search(name)
    uid = usb_details(int(m.group(1))).get("usb_id", "") if m else ""
    if classify_port(name, uid):
        return True
    # a fork's update loader is called "<Name> Update" – recognisable by the Felucca loader ID 1209:0002
    return bool(UPDATE_NAME_RE.search(name) and uid in FM1_USB_IDS)


def uboot_present(sysroot: str = "/sys") -> list[str]:
    """USB paths of FM-1 in ROM boot mode (4c4a:8057) – they do not appear as MIDI devices"""
    base = Path(sysroot) / "bus" / "usb" / "devices"
    out = []
    if base.is_dir():
        for d in sorted(base.iterdir()):
            if f"{_read(d / 'idVendor')}:{_read(d / 'idProduct')}".lower() == UBOOT_USB_ID:
                out.append(d.name)
    return out


def alsa_card_for(port: PortInfo) -> str | None:
    """ALSA card name for audio recording (e.g. 'Melodee')."""
    if port.card is not None:
        cid = _read(Path(f"/proc/asound/card{port.card}/id"))
        if cid:
            return cid
    cards = _read(Path("/proc/asound/cards"))
    for line in cards.splitlines():
        m = re.match(r"\s*(\d+)\s+\[(\S+)\s*\]", line)
        if m and (PORT_RE.search(line) or FM1_NAME_RE.search(line)):
            return m.group(2)
    return None


# ------------------------------------------------------- USB topology ---
# Is the FM-1 behind one or more USB hubs? Hubs are the most common reason for an installation that starts but does
# not finish (flash/robust.py "careful mode"). Everything from sysfs, without root.

@dataclass
class UsbNode:
    """one USB device on the way from the computer to the FM-1 (the FM-1 itself, a hub or the root hub)"""
    name: str                       # sysfs name: "1-1.2", root hub "usb1"
    usb_id: str = ""
    product: str = ""
    manufacturer: str = ""
    speed: str = ""                 # Mbit/s: 1.5, 12, 480, 5000 …
    version: str = ""               # bcdUSB, e.g. "2.00", "2.10", "3.20"
    hub: bool = False               # bDeviceClass 09
    root: bool = False              # the computer's root hub
    self_powered: bool | None = None   # configuration attribute bit 6 (the hub says so; not a measurement)
    usb3: bool = False              # a hub with a SuperSpeed twin (USB 3 hub), USB 2 part seen here
    max_power: str = ""             # bMaxPower, e.g. "100mA"
    power_control: str = ""         # power/control: "on" or "auto" (autosuspend allowed)
    autosuspend_ms: str = ""        # power/autosuspend_delay_ms
    runtime_status: str = ""        # power/runtime_status: active | suspended …

    @property
    def autosuspend(self) -> bool:
        return self.power_control == "auto"

    def describe(self) -> str:
        bits = [self.product or self.usb_id or self.name]
        if self.usb_id and self.product:
            bits.append(self.usb_id)
        if self.speed:
            bits.append(f"{self.speed} Mbit/s")
        if self.hub and not self.root:
            bits.append("USB 3" if self.usb3 else "USB 2")
            if self.self_powered is not None:
                bits.append("self-powered" if self.self_powered else "bus-powered")   # i18n: ignore (log/report)
        if self.power_control:
            bits.append(f"power/control={self.power_control}")
        return f"{self.name}: " + ", ".join(bits)


@dataclass
class UsbLink:
    """the USB path of one FM-1: the device and every hub in front of it (nearest first)"""
    path: str
    device: UsbNode | None = None
    hubs: list[UsbNode] = field(default_factory=list)     # external hubs, nearest to the FM-1 first
    root: UsbNode | None = None

    @property
    def found(self) -> bool:
        return self.device is not None

    @property
    def behind_hub(self) -> bool:
        return bool(self.hubs)

    @property
    def depth(self) -> int:
        """number of external hubs between the computer and the FM-1"""
        return len(self.hubs)

    @property
    def autosuspend_nodes(self) -> list[UsbNode]:
        """the FM-1 and the external hubs that the kernel may put to sleep (power/control = auto)"""
        return [n for n in ([self.device] if self.device else []) + self.hubs if n.autosuspend]

    @property
    def bus_powered_hubs(self) -> list[UsbNode]:
        return [h for h in self.hubs if h.self_powered is False]

    def lines(self) -> list[str]:
        """for logs and reports (English, not shown as UI text)"""
        out = [f"USB path {self.path}: " + (f"{self.depth} hub(s) in between" if self.hubs else "directly at the computer")]
        for n in ([self.device] if self.device else []) + self.hubs + ([self.root] if self.root else []):
            out.append("  " + n.describe())
        return out


def _usb_node(d: Path) -> UsbNode:
    cls = _read(d / "bDeviceClass").lower()
    attrs = _read(d / "bmAttributes")
    try:
        selfp = bool(int(attrs, 16) & 0x40) if attrs else None
    except ValueError:
        selfp = None
    n = UsbNode(name=d.name, usb_id=f"{_read(d / 'idVendor')}:{_read(d / 'idProduct')}".strip(":"),
                product=_read(d / "product"), manufacturer=_read(d / "manufacturer"), speed=_read(d / "speed"),
                version=_read(d / "version"), hub=cls == "09", root=d.name.startswith("usb"),
                self_powered=selfp, max_power=_read(d / "bMaxPower"),
                power_control=_read(d / "power" / "control"),
                autosuspend_ms=_read(d / "power" / "autosuspend_delay_ms"),
                runtime_status=_read(d / "power" / "runtime_status"))
    if n.hub and not n.root:
        try:
            v = float(n.version or 0)
        except ValueError:
            v = 0.0
        # a USB 3 hub: SuperSpeed itself, or its USB 2 part has ports with a SuperSpeed peer
        n.usb3 = v >= 3 or any(d.glob(f"{d.name}:*/{d.name}-port*/peer"))
    return n


def usb_parents(path: str) -> list[str]:
    """"1-1.2.4" -> ["1-1.2", "1-1"] (external hubs, nearest first); the root hub is "usb1"."""
    m = re.fullmatch(r"(\d+)-([\d.]+)", path or "")
    if not m:
        return []
    ports = m.group(2).split(".")
    return [f"{m.group(1)}-{'.'.join(ports[:k])}" for k in range(len(ports) - 1, 0, -1)]


def usb_link(path: str, sysroot: str = "/sys") -> UsbLink:
    """the USB topology of the device at `path` ("1-1.2"); an unknown path gives an empty UsbLink"""
    base = Path(sysroot) / "bus" / "usb" / "devices"
    link = UsbLink(path or "")
    if not path or not (base / path).is_dir():
        return link
    link.device = _usb_node(base / path)
    for p in usb_parents(path):
        if (base / p).is_dir():
            node = _usb_node(base / p)
            node.hub = True                     # a parent in the path is always a hub
            link.hubs.append(node)
    m = re.match(r"(\d+)-", path)
    if m and (base / f"usb{m.group(1)}").is_dir():
        link.root = _usb_node(base / f"usb{m.group(1)}")
    return link


def usb_path_for_serial(serial: str, sysroot: str = "/sys") -> str:
    """the sysfs path of the FM-1 with this serial number ("" if none or several)"""
    base = Path(sysroot) / "bus" / "usb" / "devices"
    hits = []
    if serial and base.is_dir():
        for d in base.iterdir():
            if ":" not in d.name and _read(d / "serial") == serial and \
                    f"{_read(d / 'idVendor')}:{_read(d / 'idProduct')}".lower() in FM1_USB_IDS:
                hits.append(d.name)
    return hits[0] if len(hits) == 1 else ""


def fm1_usb_paths(sysroot: str = "/sys") -> list[str]:
    """sysfs paths of all connected FM-1 by USB ID (running, update mode) – for the system check"""
    base = Path(sysroot) / "bus" / "usb" / "devices"
    out = []
    if base.is_dir():
        for d in sorted(base.iterdir()):
            if ":" not in d.name and f"{_read(d / 'idVendor')}:{_read(d / 'idProduct')}".lower() in FM1_USB_IDS:
                out.append(d.name)
    return out
