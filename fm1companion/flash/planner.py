# SPDX-License-Identifier: GPL-3.0-only
"""Installation plan: which steps in which order, with risk, warnings and locks.

plan_install(device_state, target) is pure (no MIDI, no network) and fully tested.
Rules and rationale: docs/flash-protocol.md.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import flashmodel as fm, package as pk, texts as rescue_texts
from .. import fwfamily, hardware, melodee16 as m16, melodee2 as m2
from ..i18n import _

TRAP_TEXT = _("When switching to the original firmware, the running Felucca firmware compares the boot area "
              "(CHECK HEAD). If it differs – e.g. after m-bootloader or M-VAVE Open V12/V14 –, the FM-1 shows "
              "“FAILED -5” (Felucca 1.6.1 copies: -15). Nothing is written, the current firmware keeps running. "
              "Ways out: a Felucca firmware with the new check (felucca-bsp afd83ede) or download mode "
              "(recovery stage 2, M-Flasher).")
BOOT_CHANGERS = ("m-bootloader", "mbootloader", "open", "fm1open")   # (tools/bootarea.CHANGERS: what each changes)
# the unit's boot area is known not to be the original one (tools/bootarea.py) and the target goes through a running
# Felucca-family firmware's check (CHECK HEAD) or is itself a Felucca-family firmware: the plan does not go on
BOOT_TRAP = _("This FM-1's boot area is not the original one ({what}). Felucca-family firmwares (Melodee, SLOOP, "
              "Skiff …) with the old check refuse the original V15 on such a unit (“FAILED -5”), so the usual way – "
              "V15 first, then the target – would end in that trap, and later returns would too.")
# the way out, per unit (never an action the app would refuse there: V15's boot area only onto an earlier unit)
BOOT_WAY = {
    "old": _("First put back the original boot area: Recovery › Tools › “Remove m-bootloader (original boot area)” – "
             "it backs up the whole flash first and writes only the boot area 0x00000–0x03FFF (from M-VAVE's V15 "
             "package) – or write back a whole-flash backup of this unit made before (Recovery › Tools › “Write "
             "flash back …”). Then open this plan again."),
    "new": _("On a newer unit (logo on the front) the app does not write V15's boot area: it has never been written "
             "onto such a unit. The way back is a whole-flash restore of a backup of this unit made before "
             "m-bootloader or FM1 Open (Recovery › Tools › “Write flash back …”). Without such a backup the app has "
             "no way back for this unit."),
    "": _("The way out depends on the unit. An earlier FM-1 (no logo on the front): Recovery › Tools › “Remove "
          "m-bootloader (original boot area)” (it reads the flash chip first and refuses a newer unit), or a "
          "whole-flash restore of a backup made before. A newer FM-1 (logo on the front): only that whole-flash "
          "restore (Recovery › Tools › “Write flash back …”). Then open this plan again."),
}


def boot_way(state) -> str:
    rev = getattr(state, "revision", "") or ""
    return BOOT_WAY.get(rev if rev in ("old", "new") else "", BOOT_WAY[""])


def boot_trap_text(state) -> str:
    return BOOT_TRAP.format(what=state.boot_area_text or state.boot_area) + " " + boot_way(state)


RISK_TEXT = {"keins": _("no risk"), "niedrig": _("low risk"), "mittel": _("medium risk"), "hoch": _("high risk")}

# confirmations the user must give explicitly
CONFIRM_TEXT = {
    "unknown_file": _("I know what I am doing: this file is in no catalog. I have checked the identity and "
                      "checksum myself."),
    "power": _("The FM-1 is charged or on power, the cable is plugged directly into the computer, and the "
               "computer does not go to sleep during the installation."),
    # the same, when the FM-1 is behind a USB hub: the sentence must not claim a direct connection
    "power_hub": _("The FM-1 is charged or on power, and the computer does not go to sleep during the installation. "
                   "I know that the FM-1 is connected through a USB hub; a port directly on the computer is safer."),
    "no_backup": _("I am not making a backup and accept that projects and sounds may be lost."),
    "beta": _("I understand that this is a test version (beta)."),
    "felucca09": _("I know that Felucca 0.9 data can prevent the start when switching to 1.x "
                   "(backup is mandatory; for the remedy see Recovery)."),
    "no_checksum": _("Checksum not available: I am installing this package although the app cannot check it "
                     "against any checksum (the release has no SHA256SUMS file)."),
    "melodee16_down": _("I understand: the older firmware cannot read projects, presets and backups from "
                        "Melodee 1.6. My way back is a backup from before the update to 1.6."),
    "melodee2_leave": m2.CONFIRM_LEAVE_2,
    "no_logo": _("My FM-1 has NO M-VAVE logo on the front – it is an earlier unit. (On a newer unit with the logo "
                 "this installation could leave the FM-1 unable to save and unable to be updated.)"),
    "newchip_unverified": _("I understand: nobody has confirmed that this package works on a newer FM-1 (logo on the "
                            "front). If mine is one and the package does not know its flash chip, the FM-1 can "
                            "afterwards only be brought back through the recovery in ROM boot mode."),
    "v16": _("I understand: V16 is experimental and meant only with a backup. The way back from V16 to V15 has not "
             "yet been confirmed with real V16 – in the worst case only ROM boot mode helps (recovery stage 2)."),
}

# where the expected checksum of a release package comes from (said in the plan's "load & check" step)
CHECKSUM_SOURCE = {
    "sums": _("The checksum comes from the SHA256SUMS file of the release."),
    "digest": _("The checksum is GitHub's digest for the release file (GitHub computes it when the author uploads "
                "the file; the release has no SHA256SUMS file)."),
}

V16_WARNING = _("Experimental – only with a backup. V16 uses a different flash layout than V15 and all community "
                "firmwares. Established: the update loader is the same in V15 and V16, and an FM-1 that reported as "
                "version 16 (a V15 derivative) could be reset to V15 with a normal update. With real V16, however, the "
                "way back has not yet been confirmed, and it is open whether the loader also rewrites the boot header. "
                "If the way back does not work, ROM boot mode helps (recovery stage 2). "
                "Recommendation: not on your main FM-1.")
MULTI_DEVICE_TEXT = _("Please leave only the FM-1 connected that you want to update.")
# why the V15 step is in the plan – what is known, nothing more (sources: docs/flash-protocol.md §12)
V15_WHY = _("Why: firmware authors expect a start from the original V15, and a direct switch from another custom "
            "firmware has bricked a device at least once.")
V15_STEP_FACTS = _("About the V15 step: the original firmware has no start protection – keep power and USB connected "
                   "while it is written. Saved data of the old firmware can remain in the flash (the V15 step only "
                   "writes the firmware area), and the original firmware may read it as its own: presets can look "
                   "garbled until the target firmware is installed. This two-step path has not been run on a real "
                   "FM-1 by this app yet.")


@dataclass
class DeviceState:
    """what the app knows about the connected FM-1"""
    identity: str = ""            # handshake identity, e.g. "FM-1_91060", "ota-FM-1_900"
    felucca: bool = False         # Felucca protocol usable (backup possible)
    firmware_key: str = ""        # e.g. "melodee"
    firmware_name: str = ""       # display name of the running firmware, e.g. "Melodee" ("" = unknown)
    version: str = ""             # e.g. "Melodee 1.6.0-rc.7"
    port: str = ""
    connected: bool = True
    ports: int = 1                # how many FM-1 (including in update mode) are connected
    busy: bool = False            # another installation is running
    pinned: bool = False          # target device unambiguously pinned by USB connection/serial number
    usb_notes: list = field(default_factory=list)   # USB hub / careful mode / autosuspend (flash/robust.plan_notes)
    revision: str = ""            # hardware revision: "new" (logo on the front, flash 0xB36014) | "old" | "" unknown
    hubs: int = 0                 # external USB hubs between the computer and the FM-1 (devices.usb_link)
    candidates: list = field(default_factory=list)   # firmware keys known for this identity (catalog, experience)
    usb_id: str = ""              # USB ID of the running device, "4c4a:c755" – "" = not known
    boot_area: str = ""           # what the app knows of the boot area (tools/bootarea.py): "original" |
    #                               "m-bootloader" | "fm1-open" | "other" | "" not known
    boot_area_text: str = ""      # … said for the user ("m-bootloader 2.4-395e6cc (reported by M-Flasher)")
    boot_area_unsure: bool = False  # FM1 Open in the history without a usable date and nothing measured since

    @property
    def update_mode(self) -> bool:
        return self.identity.lower().startswith("ota-")

    @property
    def open_firmware(self) -> bool:
        """M-VAVE's FM1 Open: its own update protocol (armed with command 50 and a build tag – a bare UPGRADE is
        not what its updater sends). FM1_OFFICIAL_OPEN / FM1_COMMUNITY_n, the V14 build's FM-1_8000014
        (app/version.h FM1_UPDATE_PRODUCT) and a device recorded as FM1 Open – not the whole FM-1_8xxxxxx range,
        other firmwares live there (FoMni)."""
        return bool(pk.OPEN_ID_RE.match(self.identity)) or self.identity == pk.OPEN_V14_ID or \
            fw_identity(self.firmware_key) == "fm1-open"


@dataclass
class Target:
    """what is to be installed"""
    name: str
    product: str = ""             # expected identity (from package or catalog)
    sha256: str = ""              # expected checksum ("" = unknown)
    family: str = ""              # loader family "stock"|"felucca"|"" (unknown)
    requires_stock_v15: bool = False
    notes: list[str] = field(default_factory=list)
    resources: bool = False       # Melodee 1.6+: write resources after the firmware
    key: str = ""                 # FirmwareSpec.key
    tag: str = ""
    file: Path | None = None
    package: pk.PackageInfo | None = None    # if the file is already present and inspected
    known: bool = True            # from catalog/builtin; False = own file
    prerelease: bool = False
    checksum: bool = True         # False: package cannot be checked against any checksum (confirmation needed)
    checksum_source: str = ""     # where the expected checksum comes from: "sums" (SHA256SUMS of the release) |
    #                               "digest" (GitHub's digest for the release file) | "" (catalog / pinned / not said)
    flash: list = field(default_factory=list)   # JEDEC IDs the firmware's firmware.json names (hardware.support)
    flash_tag: str = ""           # … and the version that was read at
    repo: str | None = None       # "owner/name" the firmware comes from (None: not from a spec) – a table row of
    #                               hardware.json only applies to its own repository

    @classmethod
    def from_spec(cls, spec, tag: str = "", file: Path | None = None, package=None, prerelease=False):
        return cls(name=spec.name, product=spec.product, sha256=(spec.sha256 or "").lower(),
                   family=_family(spec), requires_stock_v15=bool(spec.requires_stock_v15),
                   notes=list(spec.notes or []), resources=bool(spec.resources), key=spec.key, tag=tag,
                   file=file, package=package, known=True, prerelease=prerelease,
                   flash=list(getattr(spec, "flash", None) or []), flash_tag=getattr(spec, "flash_tag", "") or "",
                   repo=getattr(spec, "repo", "") or "")

    @classmethod
    def from_file(cls, info: pk.PackageInfo, catalog_entry=None):
        if catalog_entry is not None:
            t = cls.from_spec(catalog_entry, file=info.path, package=info)
            return t
        return cls(name=info.path.name, product=info.product, sha256="", family=info.family,
                   file=info.path, package=info, known=bool(info.official), key="stock" if info.official else "",
                   requires_stock_v15=False)

    @property
    def is_stock(self) -> bool:
        return self.family == "stock" or self.key.startswith("stock")

    @property
    def is_v16(self) -> bool:
        return self.product == "FM-1_016" or self.key == "stock-v16" or bool(
            self.package is not None and self.package.official == "FM-1_016")


def _family(spec) -> str:
    if spec.family == "stock" or spec.key.startswith("stock"):
        return "stock"
    lf = getattr(spec, "loader_family", "")
    if lf:
        return pk.FAMILY_OF_CATALOG.get(lf, lf)
    if getattr(spec, "builtin", False) and spec.protocol == "felucca":
        return "felucca"                 # Melodee, Skiff, SLOOP: their packages carry the Felucca loader
    return ""                            # a firmware the user added: only its package tells (analyze)


@dataclass
class Step:
    kind: str                     # backup | fetch | stock | install | resume | resources | verify
    title: str
    risk: str                     # keins | niedrig | mittel | hoch  (none | low | medium | high)
    text: str
    writes: bool = False


@dataclass
class InstallPlan:
    target: Target
    state: DeviceState
    steps: list[Step] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    confirmations: list[str] = field(default_factory=list)
    lost: list[str] = field(default_factory=list)    # what is gone afterwards
    via_stock: bool = False
    resume: bool = False
    v15_option: str = "none"      # none | default_on | locked (intermediate step V15; see v15_option())
    v15_reason: str = ""          # why the V15 step is in the plan (shown next to the expert option)
    direct: bool = False          # expert opt-out: a firmware switch without the V15 step
    boot_restore: bool = False    # the original boot area must be put back first (BOOT_TRAP; Recovery › Tools)
    chain_resume: bool = False    # continues a switch whose V15 step is already done (journal "chain")
    route: str = ""               # "" the usual way (the running firmware hands the package to an update loader) |
    #                               "download-mode": M-Flasher in USB download mode, the boot area kept (download_route)

    @property
    def ok(self) -> bool:
        return not self.blockers

    def missing(self, confirmed) -> list[str]:
        return [c for c in self.confirmations if c not in set(confirmed or ())]

    def kinds(self) -> list[str]:
        return [s.kind for s in self.steps]

    def summary(self) -> str:
        return " → ".join(s.title for s in self.steps)


def check_package(t: Target, info: pk.PackageInfo) -> list[str]:
    """Locks for an available package (checksum, model, integrity, loader)"""
    out = []
    if t.sha256 and info.sha256 != t.sha256:
        out.append(_("The checksum of {name} does not match the catalog (expected {expected}…, file {actual}…). "
                     "The file is damaged or was replaced – it is not installed.").format(
                         name=info.path.name, expected=t.sha256[:12], actual=info.sha256[:12]))
    if info.model != "FM-1":
        out.append(_("The package is for “{model}”, not for the FM-1 ({product}).").format(
            model=info.model, product=info.product))
    if t.product and info.product != t.product and t.known:
        out.append(_("The package reports {product}, {expected} was expected.").format(
            product=info.product, expected=t.product))
    if info.damage:
        out.append(_("The package is damaged ({damage}). Please download it again.").format(damage=info.damage))
    if info.family not in ("stock", "felucca") and t.family not in ("stock", "felucca"):
        out.append(_("The app does not know the update loader of this package and therefore sends it to no "
                     "loader. Please use the author's installer."))
    if info.flash_bytes > 0xFF000:
        out.append(_("The package would write up to {end} – into the protected area from 0xFF000 (device ID, "
                     "Bluetooth address). No known FM-1 package does that; it is not installed.").format(
                         end=fm.hx(info.flash_bytes - 1)))
    if info.family == "stock" and not info.official:
        out.append(_("The package contains the original loader, but is not an unmodified original firmware "
                     "(V15/V16). Modified original packages are not installed."))
    return out


NO_FIRMWARE_KEYS = ("", "eigene", "unknown", "?")   # own files and "don't know" name no firmware


def fw_identity(key: str) -> str:
    """the catalog key a firmware key stands for ("jiant" -> "jiant-fm"; own files and "unknown" -> "")"""
    k = (key or "").strip().lower()
    if k in NO_FIRMWARE_KEYS or k.startswith("__"):
        return ""
    f = fwfamily.by_key(k)
    return f.key if f is not None else k


# custom firmwares known to answer the update handshake as "FM-1_015" (TransitFM1 docs/SAFETY.md, table "what it
# answers": the running app and its USB rescue)
V15_LOOKALIKES = {"transitfm1"}


def _is_stock_key(key: str) -> bool:
    return (key or "").strip().lower().startswith("stock")


def v15_lookalike(state: DeviceState) -> tuple[str, str]:
    """Does something say that the FM-1 answering "FM-1_015" is NOT M-VAVE's original V15? A custom firmware may
    answer with that identity on purpose (TransitFM1 does, docs/SAFETY.md: "the official V15's: every installer
    that guards against other firmwares lets an install over V15 through").
    -> ("", "") nothing does – or what does:
       ("key", firmware key)   the device is recorded as another firmware (profile, the owner's answer)
       ("usb", USB ID)         it shows the Felucca family's USB ID 1209:… – the original firmware shows 4c4a:…
       ("maybe", "a, b")       the firmware is not recorded, and the identity is also known for these firmwares
    The owner's answer "original V15" settles "maybe", never "usb"."""
    if state.identity != "FM-1_015":
        return "", ""
    key = fw_identity(state.firmware_key)
    cands = [fw_identity(c) for c in state.candidates or []]
    # a recorded firmware only counts if it is one that answers "FM-1_015" at all: after the app's own V15 step the
    # profile still names the firmware that ran before (Melodee never answers FM-1_015 – that is no evidence)
    if key and not _is_stock_key(key) and (key in V15_LOOKALIKES or key in cands):
        return "key", key
    if (state.usb_id or "").lower().startswith("1209:"):
        return "usb", state.usb_id.lower()
    others = [k for k in dict.fromkeys(cands) if k and not _is_stock_key(k)]
    if others and not _is_stock_key(key):
        return "maybe", ", ".join(others)
    return "", ""


def running_firmware(state: DeviceState) -> str:
    """the firmware that runs on the device as a catalog key – "" when it is not known for sure. The recorded key
    (profile, INFO, the user's choice) counts only if the INFO answer does not name another firmware: a fork that
    names itself ("FELUCCA KARMA 3.1") is never its parent, and a stale profile is no proof."""
    kind, what = v15_lookalike(state)
    if kind:                                 # answers FM-1_015, but is (or may be) another firmware
        return what if kind == "key" else ""
    if pk.is_stock_identity(state.identity):
        return "stock-v" + state.identity[-2:] if state.identity[-3:].isdigit() else ""
    cur = fw_identity(state.firmware_key)
    named = fwfamily.by_info(state.version) if state.version else None
    if named is not None:
        if cur and cur != named.key:
            return ""
        return named.key
    return cur


def same_firmware(state: DeviceState, t: Target) -> bool:
    """an update (or downgrade) within the firmware that runs now – the only case without the V15 step"""
    if t.is_stock:
        return False
    cur, tk = running_firmware(state), fw_identity(t.key)
    return bool(cur and tk and cur == tk)


def v15_option(state: DeviceState, t: Target) -> str:
    """Intermediate step via stock V15 (policy: "always via V15 first – except updates within the same firmware"):
    none (update/downgrade of the same firmware – even when the catalog requires V15 –, the device already runs V15,
    the target is stock itself, update mode), locked (V16 switch, or a switch to a firmware the catalog requires V15
    for) or default_on (every other switch: from another custom
    firmware, from stock V13/V14/V16 or from an unknown firmware – the expert can opt out)."""
    # the V15 step exists to start from a known base: an FM-1 that already runs the original V15 never gets another
    # write of it. Only if nothing says that "FM-1_015" is another firmware here (v15_lookalike) – a safety step is
    # never dropped on ambiguous evidence.
    if (state.identity == "FM-1_015" and not v15_lookalike(state)[0]) or state.update_mode:
        return "none"
    if v16_switch(state, t):
        return "locked"
    if t.is_stock:
        return "none"
    if same_firmware(state, t):              # (also with the catalog's requiresStockV15: the device already runs this
        return "none"                        # firmware and its own update loader)
    if t.requires_stock_v15:
        return "locked"
    return "default_on"


# what the original firmware reports and what M-VAVE calls it: V13 answers FM-1_009 (docs/flash-protocol.md §17.1)
STOCK_VERSION_NAME = {9: "V13"}


def current_name(state: DeviceState) -> str:
    """what the plan calls the running firmware ("" = not recognised)"""
    if not running_firmware(state):
        return ""
    stock = ""
    if pk.is_stock_identity(state.identity) and not v15_lookalike(state)[0]:
        n = int(state.identity[-3:])
        stock = _("the original firmware {version}").format(version=STOCK_VERSION_NAME.get(n, f"V{n}"))
    return stock or state.firmware_name or state.firmware_key or state.version


def runs_v16(state: DeviceState) -> bool:
    return state.identity == "FM-1_016"


def v16_switch(state: DeviceState, t: Target) -> bool:
    """Switch between V16 and V15 layout that only works via stock V15:
    - Target V16 from a firmware that is not the stock firmware: Melodee & co. compare the package's boot header
      with the device's before handing over to the stock loader (melodee firmware/src/ota.c, "CHECK HEAD"). V16 has a
      different boot header than the factory header (V13–V15) – that would give "FAILED -5". [Pkg]
    - From V16 to anything other than V15: whether V16 accepts the loader of a community firmware is unknown; the path
      via V15 uses the same stock loader in both directions. [Assumption, cautious]"""
    if t.is_v16:
        return not runs_v16(state) and not (pk.is_stock_identity(state.identity) and not v15_lookalike(state)[0])
    return runs_v16(state) and t.product != "FM-1_015" and t.key != "stock-v15"


def v16_layout(t: Target) -> bool:
    """Target uses the V16 layout: identity/catalog say V16 – or the available package writes beyond 0x92FFF
    (content counts, not name or identity: so a renamed or relabelled package is caught too)"""
    return t.is_v16 or bool(t.package is not None and t.package.flash_bytes > fm.V15_END)


def layout_change(state: DeviceState, t: Target) -> bool:
    return v16_layout(t) != runs_v16(state)


def plan_install(state: DeviceState, target: Target, journal_active: dict | None = None,
                 stock_package: pk.PackageInfo | None = None, via_v15: bool | None = None,
                 backup: bool | None = None, chain: dict | None = None,
                 stock_cached: bool | None = None) -> InstallPlan:
    """backup: None/True = back up first (if the firmware supports it), False = explicitly without backup.
    via_v15: None = the policy; False = the expert opt-out (only for a switch with v15_option "default_on").
    chain: the journal's interrupted two-step switch ({"key": …}), if any.
    stock_cached: is the original V15 already on this computer (True) or must it be downloaded (False)? None =
    not known (the plan then does not say)."""
    p = InstallPlan(target=target, state=state)
    t = target
    info = t.package
    if info is not None:
        if not t.family:
            t.family = info.family
        if not t.product:
            t.product = info.product
    fam = t.family if t.family in ("stock", "felucca") else (info.family if info else "")

    # ---- locks
    who = author_only(t)
    if who:                                # (SHRUB, h1: their author's installer, never this app)
        p.blockers.append(AUTHOR_ONLY.format(name=who))
    if state.busy:                         # (another program window: the lock file, checked when writing starts)
        p.blockers.append(_("An installation is already running. Please wait until it is finished."))
    if not state.connected:
        p.blockers.append(_("No FM-1 connected. Please connect it with a USB data cable and switch it on."))
    if state.open_firmware:
        p.blockers.append(_("This FM-1 runs the M-VAVE Open firmware. First return to the original firmware with "
                            "M-VAVE's own tool (FM1 Workbench), then install here.") + " " +
                          _("FM1 Open changes the boot area (measured on V14), and the original firmware does not "
                            "necessarily put it back: before a Felucca-family firmware, the original boot area must "
                            "come back too.") + " " + boot_way(state))
    if state.identity and not state.update_mode and not state.open_firmware and \
            not state.identity.startswith("FM-1_"):
        p.blockers.append(_("The connected device reports “{identity}” – that is not an FM-1.").format(
            identity=state.identity))
    if info is not None:
        p.blockers += check_package(t, info)
    if fam not in ("stock", "felucca") and info is None and not t.key:
        p.blockers.append(_("Unknown loader family."))
    if state.ports > 1 and not state.pinned:
        p.blockers.append(_("{please} Several FM-1 (or devices in update mode) are connected, and the app cannot "
                            "identify the target device unambiguously by USB port or serial number. After the "
                            "restart into update mode it could otherwise write to the wrong device.").format(
                                please=MULTI_DEVICE_TEXT))
    elif state.ports > 1:
        p.warnings.append(_("Several FM-1 are connected. The app pins the target device by its USB port – "
                            "please do not move any cable during the installation."))
    p.warnings += [n for n in state.usb_notes or [] if n]     # USB hub, careful mode, autosuspend
    if download_route(state, t, fam):
        return _download_plan(p, state, t, fam, backup)
    if fw_identity(state.firmware_key) == "sloop3" and not state.update_mode:
        p.blockers.append(SLOOP3_NO_ROUTE)

    # ---- update mode: only continue if the waiting loader matches the package
    if state.update_mode:
        rule = pk.LoaderRule(fam, t.product or (info.product if info else "")) if fam else None
        if rule is None or not rule(state.identity):
            hint = {"ota-FM-1_900": _("It is waiting for a package of the Felucca family (e.g. Melodee) – ideally "
                                      "exactly the one whose installation was interrupted."),
                    "ota-FM-1_015": _("It is waiting for the unmodified original firmware V15.")}
            h = hint.get(state.identity) or (_("It is waiting for the package whose installation was interrupted.")
                                            if pk.FELUCCA_LOADER_RE.match(state.identity) or
                                            pk.STOCK_LOADER_RE.match(state.identity) else
                                            _("The app does not know this loader."))
            p.blockers.append(_("The FM-1 is waiting in update mode ({identity}). This package does not belong to "
                                "this loader – nothing is sent. {hint}").format(identity=state.identity, hint=h))
        p.resume = True
        p.steps.append(Step("fetch", _("Load package & check checksum"), "keins",
                            _("Fetch the package and check it against the known checksum.")))
        if journal_active and journal_active.get("sha256") and info is not None \
                and journal_active["sha256"] != info.sha256:
            p.warnings.append(_("“{target}” was interrupted. The safest thing is to write exactly this package "
                                "again.").format(target=journal_active.get('target', '?')))
        p.steps.append(Step("resume", _("Finish the interrupted installation"), "mittel",
                            _("The waiting update loader reads the whole package once more and writes it. "
                              "Areas that are already correct are skipped."), writes=True))
        _tail(p, t)
        _new_chip(p, state, t)
        _confirm_power(p, t, fam)
        return p

    # ---- pre-check (flashmodel.preflight): identity from the package, never from the file name
    if info is not None and t.file is not None:
        v = fm.name_version(Path(t.file).name)
        if v is not None and pk.is_stock_identity(info.product) and v != int(info.product[-3:]):
            p.blockers.append(_("The file name “{name}” says V{name_version}, but the package itself is {product} "
                                "(V{version}). The app goes only by the content – this file is not installed. Please "
                                "name the file correctly or download it again.").format(
                                    name=Path(t.file).name, name_version=v, product=info.product,
                                    version=int(info.product[-3:])))
    lchange = layout_change(state, t)
    if lchange and not state.identity and not state.felucca:
        # e.g. Melodee whose detection is still running: otherwise the plan would show "no backup possible" instead of the mandatory backup
        p.blockers.append(_("The running firmware is not recognized (yet). For the switch between V16 and the V15 "
                            "layout the app must know what is running – please wait until the FM-1 is recognized at "
                            "the top, and open the plan again. Without recognition: install the original V15 first."))
    if lchange and state.felucca and backup is False:
        p.blockers.append(_("A backup is mandatory for the switch between V16 and the V15 layout: it overwrites "
                            "areas where your projects and sounds are stored. Please tick “Make a backup first”."))

    mel = melodee_change(state, t)
    if mel == "up16" and state.felucca and backup is False:
        p.blockers.append(m16.BACKUP_REQUIRED_16)

    # ---- normal flow
    if state.felucca and backup is not False:
        p.steps.append(Step("backup", _("Backup of the device"), "keins",
                            _("All projects, sounds and settings are backed up first (read only). "
                              "If the backup fails, the installation is aborted.")))
    elif state.felucca:
        p.warnings.append(_("Without backup: projects, sounds and settings on the device are NOT backed up "
                            "first."))
        p.confirmations.append("no_backup")
    else:
        p.warnings.append(_("No backup possible: the running firmware has no editor protocol, the app cannot back "
                            "up anything from it. Back up important projects first with the firmware's own tool."))
        p.confirmations.append("no_backup")
    p.steps.append(Step("fetch", _("Load package & check checksum"), "keins",
                        _("Download the package (or take the existing file) and check it against the checksum.")
                        + (" " + CHECKSUM_SOURCE[t.checksum_source] if t.checksum_source in CHECKSUM_SOURCE and t.checksum
                           else "")))
    p.v15_option = v15_option(state, t)
    if p.v15_option == "locked" and v16_switch(state, t):
        p.v15_reason = (_("Mandatory: V16 only works from the original firmware – your current firmware would refuse "
                          "V16 with “FAILED -5”.") if t.is_v16 else
                        _("Mandatory: the way back from V16 leads via the original V15 (the same update loader as "
                          "V16)."))
    if p.v15_option == "default_on":
        was = current_name(state)
        p.v15_reason = (_("Switching from {current} to {target}: the app installs the original firmware V15 first, "
                          "then {target}.").format(current=was, target=t.name) if was else
                        _("The running firmware is not recognised, so this counts as a switch: the app installs the "
                          "original firmware V15 first, then {target}.").format(target=t.name)) + " " + V15_WHY
    look = v15_lookalike(state)
    if look[0] in ("usb", "maybe") and p.v15_option != "none":
        why = (_("it shows the USB ID {usb}, which the Felucca-family firmwares use – the original firmware shows "
                 "4c4a:c755").format(usb=look[1]) if look[0] == "usb" else
               _("the same identity is known for: {names}, and nobody has said which firmware runs on this "
                 "FM-1").format(names=look[1]))
        p.warnings.append(_("This FM-1 answers “FM-1_015” like the original V15, but it may be another firmware: "
                            "{why}. (TransitFM1 answers “FM-1_015” on purpose.) So the plan does not assume the "
                            "original V15 and keeps the V15 step. If it is the original V15: connect it so that it "
                            "shows the USB ID 4c4a:c755 (page “Overview”) and answer “Which firmware is running "
                            "here?” with the original firmware – then the plan has no V15 step. TransitFM1 shows "
                            "the USB ID 1209:0001 and its name as serial number (“TransitFM1-…”).").format(why=why))
    p.via_stock = p.v15_option == "locked" or (p.v15_option == "default_on" and via_v15 is not False)
    p.direct = p.v15_option == "default_on" and not p.via_stock
    if p.direct:
        was = current_name(state) or _("the previous firmware")
        p.warnings.insert(0, _("<b>Expert option: installed directly, without the V15 step.</b> The authors of most "
                               "firmwares expect a start from the original V15; a direct switch from another custom "
                               "firmware has bricked a device at least once. Saved data of {current} (settings, "
                               "projects, sample areas) stays in the flash either way and can confuse "
                               "{target}.").format(current=was, target=t.name))
    if chain and state.identity == "FM-1_015" and fw_identity(chain.get("key", "")) == fw_identity(t.key) and t.key:
        p.chain_resume = True
        p.warnings.insert(0, _("Continues the interrupted switch to {target}: the original firmware V15 is already "
                               "installed (step 1 of 2 is done) – now {target} is installed directly.").format(
                                   target=t.name))
    if p.via_stock:
        why = ((_("V16 can only be installed from the original firmware: your current firmware compares the boot "
                  "header before the original loader and would refuse V16 with “FAILED -5”.") if t.is_v16 else
                _("The way back from V16 goes via the original V15 – it uses the same update loader as V16."))
               if p.v15_option == "locked" and v16_switch(state, t) else
               _("According to the catalog, this firmware is installed from the original firmware V15.") + " "
               + V15_WHY if p.v15_option == "locked" else p.v15_reason)
        have = "" if stock_cached is None else " " + (
            _("Original V15: already on this computer ✓ (no download needed).") if stock_cached else
            _("Original V15: will be downloaded first (≈ 0.9 MB, internet needed)."))
        p.steps.append(Step("stock", _("Intermediate step: install original V15"), "hoch",
                            _("{why} The app installs the unmodified V15 (checksum db1642b2…) via M-VAVE's own "
                              "loader and then checks whether the FM-1 reports “FM-1_015”.").format(why=why) + have,
                            writes=True))
        p.warnings.append(V15_STEP_FACTS)
        if stock_package is not None and not stock_package.official == "FM-1_015":
            p.blockers.append(_("The prepared V15 file is not the unmodified original firmware."))
        p.warnings.append(_("Your projects on the device can be lost in the intermediate step – the app backs them "
                            "up first.") if state.felucca else
                          _("Your projects on the device can be lost in the intermediate step – the app cannot back "
                            "them up from this firmware."))
        if state.felucca:
            p.warnings.append(TRAP_TEXT)
    if t.is_stock and state.felucca and not p.via_stock:
        p.warnings.append(TRAP_TEXT)
    if boot_trap(state, t, fam, p.via_stock):
        p.boot_restore = True
        p.blockers.append(boot_trap_text(state))
        p.warnings = [w for w in p.warnings if w != TRAP_TEXT]   # (the specific way out above; not a second one)
    elif state.boot_area == "m-bootloader" and fam == "felucca":
        p.warnings.append(_("This FM-1 has m-bootloader. Installing over it keeps it, but a later return to the "
                            "original V15 from this firmware ends in “FAILED -5” – the original boot area must come "
                            "back before that.") + " " + boot_way(state))
    if state.boot_area_unsure and fam == "felucca":
        p.warnings.append(_("FM1 Open is in this FM-1's firmware history without a usable date, so the app does not "
                            "know whether its boot area is still FM1 Open's. A whole-flash backup (Recovery › Tools › "
                            "“Back up the whole flash”) reads it – then open this plan again."))
    if t.is_v16:
        p.warnings.insert(0, _("<b>V16 (experimental):</b> {warning}").format(warning=V16_WARNING))
        p.confirmations.append("v16")
    if lchange:
        p.lost += [rescue_texts.tr(x) for x in fm.describe_loss(state.identity, state.firmware_key, t.product or "")]
        if not t.is_v16 and info is not None and info.flash_bytes > fm.V15_END:
            p.lost.append(_("This package writes up to {end} – beyond 0x92FFF, where the firmwares with the V15 "
                            "layout (Melodee too) store songs, presets and sounds.").format(end=fm.hx(info.flash_bytes - 1)))
    p.steps.append(Step("install", _("Install {name}").format(name=t.name), "hoch" if _not_resumable(t, fam) else "mittel",
                        _("The running firmware starts the update loader from the package, the loader writes the "
                          "firmware. Do not unplug, do not switch off."), writes=True))
    _tail(p, t)

    # ---- warnings and confirmations
    cur = fw_identity(state.firmware_key)
    if cur and t.key and cur != fw_identity(t.key) or (state.identity and t.product and state.identity != t.product
                                          and not t.key):
        p.lost.append(_("Projects, sounds and settings of the current firmware can no longer be used afterwards "
                        "(the backup stays on the computer).") if state.felucca else
                      _("Projects, sounds and settings of the current firmware can no longer be used afterwards."))
    elif not cur and state.identity and not state.update_mode and not lchange:
        p.lost.append(_("Which firmware is running right now is unknown – if it is a different one than the new one, "
                        "its projects, sounds and settings can no longer be used afterwards."))
    if t.is_stock:
        p.lost.append(_("The original firmware can overwrite data of the previous firmware."))
        if state.felucca or (state.identity and not pk.is_stock_identity(state.identity)):
            p.warnings.append(_("After a Felucca firmware, the original firmware reads its leftovers as its own "
                                "settings: presets can be garbled. First try System > Reset Patches on the FM-1; "
                                "if that does not help: Recovery > “Repair settings after return”."))
    if "beta" in t.notes or t.prerelease:
        p.warnings.append(_("Test version (beta / release candidate): projects may not load in older "
                            "versions."))
        p.confirmations.append("beta")
    if "projectsNotBackwardCompatible" in t.notes:
        p.warnings.append(_("Projects of this version cannot be loaded back into older versions."))
    _melodee16(p, state, t, mel)
    _melodee2(p, state, t)
    if any(b in (t.key or "").lower() or b in (t.family or "").lower() for b in BOOT_CHANGERS):
        p.warnings.append(_("This installation changes the boot area of the FM-1. Afterwards many Felucca firmwares "
                            "(Melodee and SLOOP too) refuse the return to the original V15 (“FAILED -5”). The way "
                            "back then only goes via download mode (recovery stage 2 / M-Flasher)."))
    if "needsMiniLab3" in t.notes:
        p.warnings.append(_("This firmware is meant to be operated with an Arturia MiniLab 3."))
    if _felucca09_risk(state, t):
        p.warnings.append(_("Switch from Felucca 0.9 to 1.x: old 0.9 data is known to prevent 1.0.x from starting "
                            "(black screen, ROM-UBOOT). Backup is mandatory. Remedy in recovery (stage 2): erase the "
                            "data areas 0x97000 and 0xFC000 – this erases songs and settings."))
        p.confirmations.append("felucca09")
        if "no_backup" in p.confirmations:
            p.blockers.append(_("For Felucca 0.9 → 1.x a backup is mandatory – without a backup it is not possible here."))
    if not t.checksum and t.known:
        p.warnings.append(_("Checksum not available: this release has no SHA256SUMS file, GitHub gives no digest "
                            "for the release file, and the catalog does not know the checksum. The app cannot "
                            "check whether the file is unmodified."))
        p.confirmations.append("no_checksum")
    if not t.known:
        p.warnings.append(_("Own file: identity {identity}, SHA-256 {sha256} – in no catalog.").format(
            identity=info.product if info else '?', sha256=info.sha256 if info else '?'))
        p.confirmations.append("unknown_file")
    _new_chip(p, state, t)
    _confirm_power(p, t, fam)
    return p


# ---- the way through USB download mode (M-Flasher `firmware`, tools/flashjob.install_firmware): on a unit with
# m-bootloader a Felucca-family firmware is written from 0x4000 to its package's end, the boot area kept – so the
# CHECK HEAD trap does not arise and no V15 step is needed; it is also the only way from a running SLOOP 3
SLOOP3_NO_ROUTE = _("This FM-1 runs SLOOP 3, which cannot be switched to an update mode over USB, so the usual way "
                    "does not work from it. A Felucca-family firmware (Melodee, SLOOP 2, Skiff …) can be installed "
                    "from it through USB download mode – this plan offers that for such a target. Back to the "
                    "original firmware: first the original boot area (Recovery › Tools › “Remove m-bootloader”, an "
                    "earlier unit only) or a whole-flash backup of this unit written back (“Back to …” on Recovery › "
                    "Tools).")
# ({what}: what the app knows of the boot area – bootarea.describe, which names m-bootloader itself: "m-bootloader
# 2.4-395e6cc (reported by M-Flasher)", "m-bootloader (SLOOP 3 runs only from m-bootloader)")
DOWNLOAD_ROUTE_TEXT = _("This FM-1 has {what}. The app installs this firmware through USB download "
                        "mode with M-Flasher: it writes only from 0x04000 to the end of the package; the boot area – "
                        "m-bootloader – stays as it is. So the running firmware's check of the boot area (“FAILED "
                        "-5”) does not come into it, and there is no V15 step. Before anything is written the app "
                        "backs up the whole flash (read twice) – the way back to the state of now.")
DOWNLOAD_ROUTE_DATA = _("Whatever lies between 0x04000 and the end of the package is replaced. If the current "
                        "firmware keeps data in other places than the new one, M-Flasher warns, and the app asks you "
                        "once more and names what may be lost.")


def download_route(state: DeviceState, t: Target, fam: str) -> bool:
    """is this plan the way through USB download mode? The unit has m-bootloader (tools/bootarea.py), the target is
    a Felucca-family firmware (not the original V15/V16) and the usual way would not do: a switch (it would need the
    V15 step – the CHECK HEAD trap) or the running SLOOP 3 (no update mode). An update of the same Felucca firmware
    stays on the usual way. Never in update mode, under FM1 Open or on another boot area."""
    from ..tools import bootarea
    if state.update_mode or state.open_firmware or state.boot_area != bootarea.MBOOT:
        return False
    if fam != "felucca" or t.is_stock or t.is_v16:
        return False
    return fw_identity(state.firmware_key) == "sloop3" or v15_option(state, t) != "none"


def _download_plan(p: InstallPlan, state: DeviceState, t: Target, fam: str, backup) -> InstallPlan:
    p.route = "download-mode"
    if state.felucca and backup is not False:
        p.steps.append(Step("backup", _("Backup of the device"), "keins",
                            _("All projects, sounds and settings are backed up first (read only). "
                              "If the backup fails, the installation is aborted.")))
    elif state.felucca:
        p.warnings.append(_("Without backup: projects, sounds and settings on the device are NOT backed up "
                            "first."))
        p.confirmations.append("no_backup")
    p.steps.append(Step("flashbackup", _("Back up the whole flash (read twice)"), "keins",
                        _("In USB download mode M-Flasher reads the whole flash twice; both reads must be identical "
                          "and match the chip's CRC-32. Without this backup nothing is written. It is the way back to "
                          "the state of now – boot area, firmware and data.")))
    p.steps.append(Step("fetch", _("Load package & check checksum"), "keins",
                        _("Download the package (or take the existing file) and check it against the checksum.")
                        + (" " + CHECKSUM_SOURCE[t.checksum_source] if t.checksum_source in CHECKSUM_SOURCE and
                           t.checksum else "")))
    p.steps.append(Step("install", _("Install {name} through download mode (M-Flasher)").format(name=t.name), "mittel",
                        _("The app sends the FM-1 into USB download mode (or guides you there), and M-Flasher writes "
                          "the package's firmware from 0x04000 to the package's end – never the boot area. The app "
                          "answers M-Flasher's question only when the unit, its flash chip and the planned sectors "
                          "are the ones it computed; afterwards a fresh read must hold exactly the package. Do not "
                          "unplug, do not switch off."), writes=True))
    p.warnings.append(DOWNLOAD_ROUTE_TEXT.format(what=state.boot_area_text or "m-bootloader"))
    p.warnings.append(DOWNLOAD_ROUTE_DATA)
    if t.resources:
        p.blockers.append(_("{name} also needs its resources written after the firmware, which only the usual way "
                            "can do. It is not installed through download mode.").format(name=t.name))
    if fw_identity(state.firmware_key) != fw_identity(t.key) or not t.key:
        p.lost.append(_("Projects, sounds and settings of the current firmware can no longer be used afterwards "
                        "(the whole-flash backup keeps them).") if state.firmware_key or state.identity else
                      _("Which firmware is running right now is unknown – if it is a different one than the new one, "
                        "its projects, sounds and settings can no longer be used afterwards."))
    if "beta" in t.notes or t.prerelease:
        p.warnings.append(_("Test version (beta / release candidate): projects may not load in older "
                            "versions."))
        p.confirmations.append("beta")
    if not t.checksum and t.known:
        p.warnings.append(_("Checksum not available: this release has no SHA256SUMS file, GitHub gives no digest "
                            "for the release file, and the catalog does not know the checksum. The app cannot "
                            "check whether the file is unmodified."))
        p.confirmations.append("no_checksum")
    if not t.known:
        info = t.package
        p.warnings.append(_("Own file: identity {identity}, SHA-256 {sha256} – in no catalog.").format(
            identity=info.product if info else '?', sha256=info.sha256 if info else '?'))
        p.confirmations.append("unknown_file")
    _new_chip(p, state, t)
    _confirm_power(p, t, fam)
    return p


def boot_trap(state: DeviceState, t: Target, fam: str, via_stock: bool) -> bool:
    """CHECK HEAD (docs/flash-protocol.md §16): the boot area is known to differ from the V15 package's, and
    * the original firmware (the target itself, or the V15 step before it) would be handed on by a running
      Felucca-family firmware – the trap itself; or
    * the boot area is FM1 Open's or another unknown one and the target is a Felucca-family firmware (owner's rule:
      away from FM1 Open, the original boot area comes back first – the target's own later returns would be trapped).
    m-bootloader with an update of the same Felucca-family firmware (no V15 step) is not the trap: a warning only."""
    from ..tools import bootarea
    if state.boot_area not in bootarea.NOT_ORIGINAL or state.update_mode:
        return False
    if fam == "felucca" and state.boot_area != bootarea.MBOOT:
        return True
    felucca_runs = state.felucca or (bool(fwfamily.by_key(state.firmware_key or "")) and not state.open_firmware)
    return bool((t.is_stock or via_stock) and felucca_runs)


# ---- the newer FM-1 (logo on the front, flash UC25HQ80 0xB36014): fm1companion/hardware.py, docs/flash-protocol.md §18
NEW_UNIT = _("This FM-1 is a newer unit (logo on the front, flash chip UC25HQ80).")
STRANDS = _("A firmware that does not know this chip saves nothing on such a unit and cannot be updated or replaced "
            "any more – the only way back is then the recovery in ROM boot mode (stage 2).")
NEWCHIP_V15 = _("Newer FM-1 (logo on the front): the original V15 is the way back that the authors of Felucca, "
                "ChoralRoot, TransitFM1 and the MvaveFM1Unbricker name for these units. This app has not run it on "
                "such a unit, and no source says which original version these units are delivered with.")


def official_stock(t: Target) -> str:
    """"FM-1_015" / "FM-1_016" when the target is exactly M-VAVE's original package: the app's own two entries
    (their checksum is compared before anything is written) or a file whose content is the official one. Anything
    else of the stock loader family (a key that merely starts with "stock", a community build with that loader) is
    not: ""."""
    if t.package is not None:
        return t.package.official if t.package.official in ("FM-1_015", "FM-1_016") else ""
    if t.repo not in (None, "m-vave/fm1_open"):
        return ""
    return {"stock-v15": "FM-1_015", "stock-v16": "FM-1_016"}.get(t.key, "")


def chip_support(t: Target) -> hardware.Support:
    """does the target accept the newer FM-1's flash chip (hardware.support)? An own file that is in no catalog and
    no checked release is "unknown" whatever it is called; the version is the target's tag only – never read from a
    name."""
    off = official_stock(t)
    if off:
        return hardware.support("stock-v16" if off == "FM-1_016" else "stock-v15")
    if not t.known or t.is_stock:
        return hardware.Support(hardware.UNKNOWN, "", "")
    return hardware.support(t.key, t.tag, t.flash, t.flash_tag, repo=t.repo)


def chip_matters(state: DeviceState, t: Target) -> bool:
    """does the plan depend on the unit's hardware revision (so that the owner is asked when it is not known)?"""
    return state.revision != hardware.OLD and chip_support(t).status != hardware.YES


def chip_check(revision: str, t: Target) -> InstallPlan:
    """only the newer-FM-1 part of a plan (blockers, warnings, confirmations) – for a writing path that has no plan
    dialog (Recovery › finish installation: the FM-1 waits in update mode)"""
    st = DeviceState(identity="ota-", revision=revision)
    p = InstallPlan(target=t, state=st)
    _new_chip(p, st, t)
    return p


def _new_chip(p: InstallPlan, state: DeviceState, t: Target):
    """The newer unit's flash chip: never install a version that does not know it on a unit that has it (blocker, no
    override); with the revision unknown the owner must say that the unit is an earlier one; an own file or the
    original V16 (nothing known) needs an explicit confirmation on a newer or unknown unit."""
    rev = state.revision if state.revision in (hardware.NEW, hardware.OLD) else ""
    if rev == hardware.OLD:
        return
    problem = hardware.table_problem()
    if problem:                                   # no table, no judgement: nothing is installed on a unit that may be new
        p.blockers.append(_("The app's table of firmware versions for the newer FM-1 (flash chip UC25HQ80) cannot be "
                            "read ({error}). Without it the app cannot tell whether this installation is safe on "
                            "your FM-1 – nothing is installed. Please install the app again; if your FM-1 is an "
                            "earlier unit (no logo on the front), you can say so on the page “Devices”.").format(
                                error=problem))
        return
    new = rev == hardware.NEW
    if new and not state.update_mode:
        run = running_firmware(state)
        if run and not run.startswith("stock"):
            rs = hardware.running_support(run, state.version)
            if rs is not None and rs.status == hardware.NO:
                p.warnings.insert(0, hardware.running_warning(current_name(state) or run, rs, run))
    off = official_stock(t)
    if new and (p.via_stock or off == "FM-1_015"):
        p.warnings.append(NEWCHIP_V15)
    sup = chip_support(t)
    if sup.status == hardware.YES:
        if new and not off and (sup.first_version or t.flash):   # why the plan lets this through, and what that is worth
            first = hardware.first_version_text(t.key, sup.first_version) if sup.first_version else ""
            p.warnings.append(
                (_("{unit} {name} knows this chip from version {first} on – read in the firmware's own source "
                   "(docs/firmware-support.md), not measured by this app.").format(unit=NEW_UNIT, name=t.name, first=first)
                 if first else
                 _("{unit} {name} says in its own package information that it knows this chip – not measured by "
                   "this app.").format(unit=NEW_UNIT, name=t.name))
                + " " + (_("Run with this app once: Skiff 2.7 on one newer FM-1 (2026-11-18); saving worked there.")
                         if fw_identity(t.key) == "skiff" else
                         _("This app has not installed this firmware on a newer FM-1 yet.")))
            if hardware.owner_report(t.key):            # (the "yes" is one owner's report, not the firmware's source)
                p.warnings[-1] = _("{unit} {name} from version {first} on ran on one newer FM-1 by its owner's report "
                                   "(outside this app) – not read in its source and not measured by this app.").format(
                                       unit=NEW_UNIT, name=t.name, first=first or sup.first_version)
        return
    tv = t.tag
    shown = hardware.first_version_text(t.key, tv)
    name = t.name if not shown or shown.lower() in t.name.lower() else f"{t.name} {shown}"
    first = hardware.first_version_text(t.key, sup.first_version) if sup.first_version else ""
    if not t.known or off == "FM-1_016":
        what = (_("Nothing is known about the original V16 on the newer FM-1s (logo on the front, flash chip "
                  "UC25HQ80): no source says whether it was run on one, nor which version these units are "
                  "delivered with.") if off == "FM-1_016" else
                _("Own file: the app cannot tell whether it knows the flash chip of the newer FM-1s (logo on the "
                  "front, UC25HQ80)."))
        p.warnings.append(what + " " + STRANDS)
        p.confirmations.append("newchip_unverified")
        return
    if sup.status == hardware.NO:
        why = (_("{name} does not know this chip; the first version that does is {first}.").format(
                   name=name, first=first) if first else
               _("No released version of {name} is known to support this chip (checked {date}).").format(
                   name=name, date=hardware.table()["checked"]))
    elif sup.status == hardware.RISKY:
        why = _("{name}: its authors write that it is untested or little tested on this chip, and that one such unit "
                "did not start after m-bootloader was installed.").format(name=name)
    else:
        why = (_("The app does not know whether {name} supports this chip (the first version that does is {first}, "
                 "and the version of this package is not known).").format(name=name, first=first) if first else
               _("The app does not know whether {name} supports this chip: it is not in the app's table, and the "
                 "firmware does not say.").format(name=name))
    if new:
        p.blockers.append(_("{unit} {why} {strands} It is not installed on this FM-1. If the unit is an earlier one "
                            "after all, change this on the page “Devices”.").format(
                                unit=NEW_UNIT, why=why, strands=STRANDS))
    else:
        p.warnings.append(_("<b>Only for an FM-1 without the logo on the front.</b> The newer FM-1s (M-VAVE logo "
                               "on the front, sold from late 2026) have another flash chip (UC25HQ80). {why} "
                               "{strands} The app does not know which unit this is – please confirm below, or say "
                               "it on the page “Devices”.").format(why=why, strands=STRANDS))
        p.confirmations.append("no_logo")


def target_version(t: Target) -> str:
    """Version of the target: release tag, otherwise from the name (e.g. "melodee-1.6.0.fwsc")"""
    return t.tag or (t.name if m16.version_key(t.name) else "")


def melodee_change(state: DeviceState, t: Target) -> str:
    """Switch across the Melodee 1.6 boundary (RELEASE_1.6.0.md "Upgrading")?
    up16: Melodee < 1.6 -> Melodee ≥ 1.6 · down16: Melodee ≥ 1.6 -> older Melodee or other firmware ·
    within: Melodee -> Melodee without crossing the boundary · '' otherwise / unknown"""
    cur = (state.firmware_key or "").lower() == "melodee" or m16.is_melodee(state.version)
    if not cur or state.update_mode:
        return ""
    tv = target_version(t)
    to_mel = (t.key or "").lower() == "melodee"
    if m16.is_16(state.version):
        if not to_mel or (tv and m16.before_16(tv)):
            return "down16"
        return "within"
    if to_mel and m16.before_16(state.version) and m16.is_16(tv):
        return "up16"
    return "within" if to_mel else ""


def _melodee16(p: InstallPlan, state: DeviceState, t: Target, mel: str):
    tv = target_version(t)
    if mel == "up16":
        p.warnings.insert(0, m16.UPGRADE_16)
        if t.resources:
            p.warnings.append(m16.RESOURCES_FROM_15)
    if mel in ("up16", "within") and m16.new_levels(state.version, tv):
        p.warnings.append(m16.LEVELS_160)
    if mel == "down16":
        name = f"{t.name} {tv}".strip() if tv and tv.lower() not in t.name.lower() else t.name
        p.warnings.insert(0, m16.downgrade_text(name))
        if m16.DOWNGRADE_LOST not in p.lost:
            p.lost.append(m16.DOWNGRADE_LOST)
        p.confirmations.append("melodee16_down")


# firmwares the app never installs itself (catalog.EXTRA_ENTRIES, flag "author-installer"): by key, by the package
# identity only where it is their own (h1's FM-1_481XXYYZZ; SHRUB's FM-1_901 is shared with Felucca forks), and by a
# documented package checksum (SHRUB 1.07, ekim-pl/awesome-fm1 catalogs/shrub.json)
AUTHOR_ONLY_SHA256 = {"0097468bde8c0e863aca8648745d7213893d188319dad7e1e918bbfd71133e1e": "SHRUB"}
AUTHOR_ONLY_NAMES = {"h1": "h1 (handy-1)", "shrub": "SHRUB"}
AUTHOR_ONLY = _("The app does not install {name}: it goes onto the FM-1 only with its author's own installer (its "
                "installer page or The Firmware Hub, in Chrome or Edge). The catalog (Firmware+ › Catalog) has the "
                "link. Nothing was written.")


def author_only(t: Target) -> str:
    """the name of a firmware the app does not install, if the target is one ("" otherwise)"""
    from .. import firmware as _fw
    key = (t.key or "").lower()
    if key in AUTHOR_ONLY_NAMES:
        return AUTHOR_ONLY_NAMES[key]
    product = t.product or (t.package.product if t.package is not None else "")
    if _fw.H1_IDENTITY.fullmatch(product or ""):
        return AUTHOR_ONLY_NAMES["h1"]
    sha = (t.sha256 or (getattr(t.package, "sha256", "") if t.package is not None else "") or "").lower()
    return AUTHOR_ONLY_SHA256.get(sha, "")


def to_melodee2(t: Target) -> bool:
    """is the target Melodee 2 (beta)? By its key and version, or by an own file's name"""
    named = (t.key or "").lower() == "melodee" or "melodee" in (t.name or "").lower() or \
        (t.file is not None and "melodee" in Path(t.file).name.lower())
    tv = target_version(t) or (m2.version_key(Path(t.file).name) and Path(t.file).name if t.file is not None else "")
    return named and m2.tag_is_2(tv)


def _melodee2(p: InstallPlan, state: DeviceState, t: Target):
    """Melodee 2 (beta, a new storage format: melodee2.py): the app never installs it – its web installer converts the
    1.x data during the update, the app's installer would not; leaving it is untried and warned about"""
    if to_melodee2(t):
        p.blockers.append(m2.INSTALL_REFUSED)
        return
    if not state.update_mode and m2.is_2(state.version):
        p.warnings.insert(0, m2.LEAVE_2)
        if m2.LEAVE_2_LOST not in p.lost:
            p.lost.append(m2.LEAVE_2_LOST)
        p.confirmations.append("melodee2_leave")


def _tail(p: InstallPlan, t: Target):
    if t.resources:
        p.steps.append(Step("resources", _("Write resources"), "niedrig",
                            _("Fonts, factory sounds and Bluetooth program (Melodee 1.6 and later). If this fails, "
                              "the firmware still runs – it can be done later."), writes=True))
    p.steps.append(Step("verify", _("Wait for restart & check identity"), "keins",
                        _("The FM-1 restarts and must then report “{product}”.").format(product=t.product) if t.product
                        else _("The FM-1 restarts and must then report with the new firmware.")))


def _not_resumable(t: Target, fam: str) -> bool:
    return "powerLossNotResumable" in t.notes or fam not in ("stock", "felucca")


def _confirm_power(p: InstallPlan, t: Target, fam: str):
    if _not_resumable(t, fam) or p.via_stock or t.is_stock:
        unknown = fam not in ("stock", "felucca") and "powerLossNotResumable" not in t.notes
        p.warnings.append(_("The app does not know the update loader of this package yet – it looks at the package "
                            "after the download and sends nothing to a loader it does not know. Whether a power "
                            "loss while writing could be resumed is therefore open: keep power and USB connected.")
                          if unknown else
                          _("A power loss while writing can NOT be resumed here – the FM-1 would then stay black "
                            "(only recovery stage 2 helps).") if _not_resumable(t, fam) else
                          _("The original firmware has no start protection: the power must not fail while "
                            "writing."))
    # every plan that writes asks for power and an awake computer – also the resumable ones (the hardware run of
    # 2026-11-18 had the question in one plan and not in the next)
    if any(s.writes for s in p.steps):
        key = "power_hub" if getattr(p.state, "hubs", 0) else "power"
        if key not in p.confirmations:
            p.confirmations.append(key)


def _felucca09_risk(state: DeviceState, t: Target) -> bool:
    v = (state.version or "").lower()
    if not ("felucca" in v and re.search(r"(?<![\d.])0\.9", v)):
        return False
    tv = (t.tag or t.name or "").lower()
    return (t.key == "felucca" or "felucca" in tv) and bool(re.search(r"(?<![\d.])1\.\d", tv))
