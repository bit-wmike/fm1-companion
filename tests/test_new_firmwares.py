# SPDX-License-Identifier: GPL-3.0-only
"""Melodee 2 (beta), SHRUB and h1: what the app does for them (melodee2.py, catalog.EXTRA_ENTRIES, devices'
USB name table, the MIDI page's “Melodee plays the other FM-1s”). Synthetic devices and files only."""
from __future__ import annotations

import base64
import json
import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from fm1companion import alsaseq, backup, backup_inspect as BI, catalog, devices, firmware, melodee2 as M2  # noqa: E402
from fm1companion import protocol, studio  # noqa: E402
from fm1companion.demo_device import FakeFM1, rnd  # noqa: E402
from fm1companion.flash import planner as P  # noqa: E402
from fm1companion.protocol import Cmd, parse_info  # noqa: E402
from fm1companion.transport import UnsupportedCommand  # noqa: E402
from test_firmware_support import cmds, link_for  # noqa: E402

V2 = "MELODEE v2.0.0-beta.1"
V16 = "MELODEE v1.6.1"


def melodee2_device():
    """a synthetic Melodee 2 FM-1: 2.0's 65 objects, one recorded kit larger than any 1.x object, a UPB3 bank"""
    d = FakeFM1(version=V2, ids=list(M2.IDS))
    d.objs[92] = b"KIT2" + rnd(150_000, 7)[4:]
    d.objs[6] = b"UPB3" + bytes([206, 0, 18, 0]) + bytes(3716 - 8)
    return d


def file_of(objects, firmware_text, companion=None):
    f = {"format": "felucca-backup", "version": 1, "firmware": firmware_text, "created": "2026-11-29T00:00:00Z",
         "objects": [{"id": i, "size": len(b), "crc": zlib.crc32(b), "data": base64.b64encode(b).decode()}
                     for i, b in objects]}
    if companion is not None:
        f["companion"] = companion
    return f


def melodee16_archive():
    dev = FakeFM1(version=V16)
    return backup.read(file_of([(i, dev.objs[i]) for i in dev.ids], V16))


def melodee2_archive():
    dev = melodee2_device()
    return backup.read(file_of([(i, dev.objs[i]) for i in dev.ids], V2))


# ------------------------------------------------------------------ recognition
def test_melodee2_is_recognised_by_its_info_and_gated():
    assert M2.is_2(V2) and M2.is_2("MELODEE v2.1.0") and not M2.is_2(V16) and not M2.is_2("")
    assert not M2.is_2("SKIFF v2.7") and M2.is_1(V16) and not M2.is_1(V2)
    dev = melodee2_device()
    link, _t = link_for(dev)
    info = parse_info(link.request(Cmd.INFO, []))
    assert info.firmware_name == "melodee"                   # (the catalog's key stays)
    assert protocol.gate_name(info) == M2.GATE
    assert link.firmware == M2.GATE                           # (learnt from the INFO answer that came by)
    assert not protocol.supports(M2.GATE, "pattern_banks") and not protocol.supports(M2.GATE, "pattern_write")


def test_melodee2_link_sends_only_reads():
    dev = melodee2_device()
    link, t = link_for(dev)
    link.firmware = M2.GATE
    link.request(Cmd.INFO, [])
    link.request(Cmd.BACKUP_LIST, [], timeout=3.0)
    for cmd, args in ((Cmd.BACKUP_PUT, [0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]), (Cmd.SET, [0, 1, 0, 64]),
                      (Cmd.TRACK_PARAM, [0, 1, 0, 64]), (Cmd.SMP_ERASE, [0]), (Cmd.PATTERN, [0, 1]),
                      (Cmd.BANK_SONG, [0]), (Cmd.TRACK, [1]), (Cmd.AUDIO_STATS, [1]), (Cmd.RESOURCES, [1]),
                      (80, [2, 0]), (38, [0, 1])):
        with pytest.raises(UnsupportedCommand):
            link.request(cmd, args)
    assert set(cmds(t)) <= {Cmd.INFO, Cmd.BACKUP_LIST}       # nothing that writes left the app
    assert M2.read_only(Cmd.TRACK, []) and M2.read_only(Cmd.AUDIO_STATS, [2]) and M2.read_only(Cmd.RESOURCES, [0])


def test_melodee1_link_is_not_affected():
    link, _t = link_for(FakeFM1(version=V16))
    link.request(Cmd.INFO, [])
    assert link.firmware == "melodee"
    assert link.request(Cmd.PING, []) is not None


# ------------------------------------------------------------------ backups
def test_melodee2_backup_reads_and_is_labelled(tmp_path):
    dev = melodee2_device()
    link, t = link_for(dev)
    f = backup.capture(link, V2, firmware_key="melodee", companion={"firmware": "melodee", "version_string": V2})
    assert [o["id"] for o in f["objects"]] == M2.IDS          # all 65, the 150 KB kit included
    assert set(cmds(t)) <= {Cmd.INFO, Cmd.BACKUP_LIST, Cmd.BACKUP_GET}
    arch = backup.read(f)
    assert arch.known and M2.is_archive_2(arch)
    rep = BI.inspect(arch)
    assert any("Melodee 2" in w for w in rep.warnings)
    assert "SAMPLER" in rep.obj(92).title
    assert studio.backup_firmware(arch) == "melodee2"


def test_melodee2_archive_detection():
    assert M2.archive_is_2("", {"generation": M2.GATE})
    assert M2.archive_is_2("", {}, [{"id": i} for i in M2.IDS])
    assert M2.archive_is_2("", {}, [{"id": 6, "bytes": b"UPB3" + bytes(10)}])
    assert not M2.archive_is_2(V16, {}, [{"id": i} for i in [*range(29), *range(64, 92)]])
    assert not M2.is_archive_2(melodee16_archive())


def test_no_restore_onto_melodee2_and_nothing_written():
    dev = melodee2_device()
    before = dict(dev.objs)
    for arch in (melodee16_archive(), melodee2_archive()):
        link, t = link_for(dev)
        with pytest.raises(backup.BackupError) as e:
            backup.restore(link, arch, firmware_key="melodee")
        assert "Melodee 2" in str(e.value) or "2.0.0-beta.1" in str(e.value)
        assert Cmd.BACKUP_PUT not in cmds(t)
    assert dev.objs == before and dev.log == []


def test_no_melodee2_backup_onto_melodee1():
    dev = FakeFM1(version=V16)
    link, t = link_for(dev)
    with pytest.raises(backup.BackupError):
        backup.restore(link, melodee2_archive(), firmware_key="melodee")
    assert Cmd.BACKUP_PUT not in cmds(t) and dev.log == []
    with pytest.raises(backup.BackupError):
        backup.restore_selected(link, melodee2_archive(), [2])
    assert Cmd.BACKUP_PUT not in cmds(t)


def test_melodee1_restore_still_works():
    dev = FakeFM1(version=V16)
    link, _t = link_for(dev)
    backup.restore(link, melodee16_archive(), firmware_key="melodee")
    assert dev.log                                           # (the existing path is unchanged)


def test_copy_and_plan_refuse_melodee2():
    src = BI.inspect(melodee2_archive())
    c = BI.compatibility(src, "melodee", V16, None)
    assert not c.ok and "Melodee 2" in c.reason
    c = BI.compatibility(BI.inspect(melodee16_archive()), "melodee", V2, None)
    assert not c.ok and "2.0.0-beta.1" in c.reason
    plan = BI.plan_restore(BI.inspect(melodee16_archive()), [2],
                           [backup.ObjInfo(i, 0, 0) for i in M2.IDS])
    assert not plan.ok


def test_studio_twin_never_writes_to_melodee2():
    with pytest.raises(studio.StudioError):
        studio.Studio.for_backup(melodee2_archive(), backend="node")
    st = studio.Studio.__new__(studio.Studio)
    st.build = studio.TwinBuild("melodee", "v1.6.1", ROOT)
    st.last_write = {}
    link, t = link_for(melodee2_device())
    with pytest.raises(studio.StudioError):
        st.write_to_device(link, force=True)
    assert Cmd.BACKUP_PUT not in cmds(t)


# ------------------------------------------------------------------ installing
def _state(version):
    return P.DeviceState(identity="FM-1_91061", felucca=True, firmware_key="melodee", version=version,
                         connected=True)


def test_app_does_not_install_melodee2():
    spec = firmware.spec("melodee")
    p = P.plan_install(_state(V16), P.Target.from_spec(spec, tag="v2.0.0-beta.1", prerelease=True))
    assert any(M2.INSTALL_REFUSED == b for b in p.blockers)
    p = P.plan_install(_state(V16), P.Target.from_spec(spec, tag="v1.6.1"))
    assert M2.INSTALL_REFUSED not in p.blockers


def test_leaving_melodee2_needs_a_confirmation():
    spec = firmware.spec("melodee")
    p = P.plan_install(_state(V2), P.Target.from_spec(spec, tag="v1.6.1"))
    assert "melodee2_leave" in p.confirmations and M2.LEAVE_2 in p.warnings


def test_version_tag_keeps_the_beta():
    assert firmware.guess_firmware("FM-1_91200", V2, "melodee") == ("melodee", "v2.0.0-beta.1")


# ------------------------------------------------------------------ SHRUB and h1
def test_h1_is_recognised_by_its_identity_and_usb_name():
    assert firmware.guess_firmware("FM-1_481000400") == ("h1", "v0.4.0")
    assert firmware.guess_firmware("FM-1_481010203") == ("h1", "v1.2.3")
    assert firmware.guess_firmware("FM-1_481026")[0] != "h1"          # (B1 Drawbar Organ's identity)
    port = devices.PortInfo.__new__(devices.PortInfo)
    port.usb_id, port.product, port.label = "1209:0001", "h1 FM-1", "h1 FM-1"
    assert devices.firmware_from_port(port) == "h1"
    assert devices.firmware_by_usb_name("Melodee FM-1") == "" and devices.firmware_by_usb_name("FM-1") == ""


def test_usb_name_table_only_names_firmwares_without_writes():
    keys = {k for _p, k, _s in devices.USB_PRODUCT_NAMES}
    assert keys <= devices.NAME_ONLY_FIRMWARES
    for k in devices.NAME_ONLY_FIRMWARES:
        assert not studio.FIRMWARES.get(k) and backup.guess_protocol(k) == ""
    shrub = [p for p, k, _s in devices.USB_PRODUCT_NAMES if k == "shrub"]
    assert shrub == [""]                                     # (a hook: not known yet, so nothing is matched)


def test_catalog_extras():
    cat = catalog.load(prefer_cache=False)
    for key in ("shrub", "h1"):
        e = cat.by_key(key)
        assert e is not None and not e.installable and catalog.author_installer(e) and e.beta
        assert e.links.get("installer") and e.license and e.author and e.description
    assert cat.by_key("shrub").section == "closed" and cat.by_key("h1").license == "MIT"
    assert [e.key for e in catalog.by_product("FM-1_481000400", cat)] == ["h1"]
    snap = json.loads(catalog.SNAPSHOT_FILE.read_text("utf-8"))
    assert {"shrub", "h1"} <= {e["key"] for e in snap["entries"]}


def test_catalog_extras_give_way_to_the_list():
    cat = catalog.Catalog(entries=[catalog.Entry(key="handy", name="handy-1", repo="jakehandy/h1")])
    catalog.with_extras(cat)
    assert [e.key for e in cat.entries].count("handy") == 1 and cat.by_key("h1") is None
    assert cat.by_key("shrub") is not None


def test_app_never_installs_shrub_or_h1():
    for key in ("shrub", "h1"):
        t = P.Target(name=key, key=key)
        assert P.author_only(t)
        p = P.plan_install(_state(V16), t)
        assert any(P.AUTHOR_ONLY.format(name=P.AUTHOR_ONLY_NAMES[key]) == b for b in p.blockers)
    assert P.author_only(P.Target(name="own file", product="FM-1_481000400", known=False))
    assert P.author_only(P.Target(name="own file", known=False,
                                  sha256="0097468bde8c0e863aca8648745d7213893d188319dad7e1e918bbfd71133e1e"))
    assert not P.author_only(P.Target(name="Melodee", key="melodee"))


# ------------------------------------------------------------------ MIDI: Melodee plays the others
PROC = """Client 0 : "System" [Kernel]
  Port 0 : "Timer" (Rwe-)
Client 14 : "Midi Through" [Kernel]
  Port 0 : "Midi Through Port-0" (RWe-)
Client 20 : "Melodee FM-1" [Kernel]
  Port 0 : "Melodee FM-1 MIDI 1" (RWeX)
    Connecting To: 24:0
Client 24 : "h1 FM-1" [Kernel]
  Port 0 : "h1 FM-1 MIDI 1" (RWeX)
    Connected From: 20:0
Client 28 : "FM-1" [Kernel]
  Port 0 : "FM-1 MIDI 1" (RWeX)
Client 32 : "FM-1 Update" [Kernel]
  Port 0 : "FM-1 Update MIDI 1" (RWeX)
Client 36 : "Arturia MiniLab mkII" [Kernel]
  Port 0 : "Arturia MiniLab mkII MIDI 1" (RWeX)
Client 128 : "RtMidiOut Client" [User]
  Port 0 : "FM-1 Companion" (R-e-)
"""


def test_melodee_fanout():
    ports = alsaseq.parse_proc(PROC)
    src, dsts = alsaseq.fanout(ports)
    assert src.addr == "20:0" and [d.addr for d in dsts] == ["24:0", "28:0"]   # (no update loader, no controller)
    assert alsaseq.fanout_pairs(ports) == [("20:0", "28:0")]                    # (20 -> 24 is there already)
    assert alsaseq.fanout(alsaseq.parse_proc(PROC.replace("Melodee", "Skiff")))[0] is None
