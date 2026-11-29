"""Content tables from a game install, reduced to the numeric IDs that slots store.

How each game derives a stored ID (docs/re/layout-crosswalk.md, "Content IDs"):

- Items, outfits and cheats: the CRC primitive (``integrity.crc``, seed 0) over the name with each
  byte passed through ``tolower``. SRTT 0xda2a90 is that loop. The item loader (0x8285f0) stores
  the hash of ``<Name>`` at item definition +0x0c, and the owned-item writer (0x822810) writes
  that word. Outfit IDs hash the outfit ``<Name>``, cheat IDs the cheat ``<UnlockString>``.
- Vehicles: a u16 info-slot index. The base table takes 0, 1, 2, … in file order for vehicles
  whose ``<Framework>`` is absent or ``main``. Each DLC pack's ``dlcN_vehicles.xtbl`` gives its
  vehicles with ``<Framework>dlcN</Framework>`` consecutive indices from the ``<Info_Slot_Index>``
  of the first of them (SRTT 0xacd980 → 0xacd530, SRTTR 0x14071db10 → 0x140727490).
- Vehicle paint: indices into ``vehicle_cust_color_pool.xtbl`` in file order.
- Vehicle customisation: per-vehicle slot tables from the compiled ``<vehicle>.cvtf_pc`` files and
  the global slots of ``externalized_vehicle_components.xtbl`` (docs/re/vehicle-customisation.md).
"""

from dataclasses import dataclass, field
from pathlib import Path
import re
import struct
from typing import Dict, List, Optional, Tuple

from sr3save import integrity, vpp

PACKFILE_DIRS = {"srtt": Path("packfiles/pc/cache"), "srttr": Path("cache")}
DLC_PACKS = ("dlc1", "dlc2", "dlc3", "dlc4")
# Packfiles that hold cvtf files, highest priority first: SRTT's patch overrides one vehicle.
VEHICLE_PACKS = ("patch_compressed",) + DLC_PACKS + ("vehicles_preload",)


def name_hash(name: str) -> int:
    """The games' name hash: CRC-32, seed 0, no final inversion, over the C-locale lowercase."""
    return integrity.crc(name.encode("latin-1").lower())


@dataclass
class Install:
    edition: str
    root: Path
    _cache: Dict[Tuple[str, str], Optional[bytes]] = field(default_factory=dict, repr=False)
    _entries: Dict[str, Dict[str, vpp.VppEntry]] = field(default_factory=dict, repr=False)

    def packfile(self, pack: str) -> Path:
        return self.root / PACKFILE_DIRS[self.edition] / f"{pack}.vpp_pc"

    def packs(self) -> List[str]:
        """``misc_tables`` and the DLC packfiles present in this install."""
        if not self.packfile("misc_tables").is_file():
            raise FileNotFoundError(f"no misc_tables.vpp_pc under {self.root} for {self.edition}")
        return ["misc_tables"] + [p for p in DLC_PACKS if self.packfile(p).is_file()]

    def names(self, pack: str) -> Dict[str, vpp.VppEntry]:
        """{lowercase file name: entry} of one packfile, empty when the install lacks it."""
        if pack not in self._entries:
            path = self.packfile(pack)
            self._entries[pack] = {e.name.lower(): e for e in vpp.entries(path)} if path.is_file() else {}
        return self._entries[pack]

    def read(self, pack: str, name: str) -> Optional[bytes]:
        key = (pack, name.lower())
        if key not in self._cache:
            entry = self.names(pack).get(name.lower())
            self._cache[key] = None if entry is None else vpp.read(self.packfile(pack), entry)
        return self._cache[key]

    def table(self, pack: str, name: str) -> Optional[str]:
        raw = self.read(pack, name)
        return None if raw is None else raw.decode("latin-1")


def _records(xml: str, tag: str, in_table: bool = True) -> List[str]:
    """Records of the ``<Table>`` blocks only. An xtbl also carries ``<TableTemplates>`` and
    ``<TableDescription>``, whose sample records the games never load: SRTT's unlockables writer
    (0x71c980) saves exactly the ``<Table>`` records, and none of the template ones. Pass
    ``in_table=False`` for a fragment already cut from a record."""
    blocks = re.findall(r"<Table>(.*?)</Table>", xml, re.S) if in_table else [xml]
    return [r for b in blocks for r in re.findall(rf"<{tag}>(.*?)</{tag}>", b, re.S)]


def _field(record: str, name: str) -> Optional[str]:
    # The first occurrence is the record's own field: nested records (wear options, content
    # elements) come after it in every table read here.
    m = re.search(rf"<{name}>([^<]*)</{name}>", record)
    return m.group(1).strip() if m else None


def _names(xml: Optional[str], tag: str, name_field: str = "Name", in_table: bool = True) -> List[str]:
    if xml is None:
        return []
    return [n for n in (_field(r, name_field) for r in _records(xml, tag, in_table)) if n]


def _named_ids(install: Install, table: str, tag: str, name_field="Name") -> Dict[int, bool]:
    """{hash: defined_in_base_table} over the base table and every DLC copy of it. Names are
    taken from every copy because the same DLC table also ships inside misc_tables in SRTTR,
    and the two copies differ (SRTTR dlc4_customization_items.xtbl)."""
    ids: Dict[int, bool] = {}
    for name in _names(install.table("misc_tables", table), tag, name_field):
        ids[name_hash(name)] = True
    for pack in install.packs():
        for n in DLC_PACKS:
            for name in _names(install.table(pack, f"{n}_{table}"), tag, name_field):
                ids.setdefault(name_hash(name), False)
    return ids


def items(install: Install) -> Dict[int, bool]:
    return _named_ids(install, "customization_items.xtbl", "Customization_Item")


def outfits(install: Install) -> Dict[int, bool]:
    return _named_ids(install, "customization_outfits.xtbl", "Outfit")


def cheats(install: Install) -> Dict[int, bool]:
    return _named_ids(install, "cheats.xtbl", "Cheats", "UnlockString")


def unlockables(install: Install) -> Dict[int, bool]:
    """{name hash: defined in the base table} of every unlockable the game loads: the base and
    patch tables (SRTT ships its patch table in ``patch_compressed``) and each DLC table. SRTT
    0x71e870 → 0x71dba0 loads the base table, and 0x71dcf0 each DLC pack's copy."""
    ids = _named_ids(install, "unlockables.xtbl", "Unlockable")
    for pack in ("misc_tables", "patch_compressed"):
        for name in _names(install.table(pack, "patch_unlockables.xtbl"), "Unlockable"):
            ids.setdefault(name_hash(name), False)
    return ids


def vehicles(install: Install) -> Dict[str, int]:
    """{vehicle name (lowercase): info-slot index}."""
    base = install.table("misc_tables", "vehicles.xtbl")
    if base is None:
        raise FileNotFoundError("vehicles.xtbl missing from misc_tables")
    slots: Dict[str, int] = {}
    index = 0
    for record in _records(base, "Vehicle"):
        if (_field(record, "Framework") or "main").lower() == "main":
            slots[_field(record, "Name").lower()] = index
            index += 1
    for pack in DLC_PACKS:
        xml = None
        for source in [pack, "misc_tables"]:
            if source in install.packs():
                xml = install.table(source, f"{pack}_vehicles.xtbl")
                if xml is not None:
                    break
        if xml is None:
            continue
        members = [r for r in _records(xml, "Vehicle") if (_field(r, "Framework") or "").lower() == pack]
        if not members:
            continue
        start = int(_field(members[0], "Info_Slot_Index") or 0)
        for offset, record in enumerate(members):
            slots.setdefault(_field(record, "Name").lower(), start + offset)
    return slots


def colours(install: Install) -> List[str]:
    """Paint names of ``vehicle_cust_color_pool.xtbl`` in index order."""
    return _names(install.table("misc_tables", "vehicle_cust_color_pool.xtbl"), "Color")


# (slot name hash, [component name hash, ...]) in table order.
CustSlot = Tuple[int, List[int]]


@dataclass(frozen=True)
class CustTable:
    """One vehicle's customisation table: variant name hashes and slots, in the game's order."""
    variants: List[int]
    slots: List[CustSlot]


# cvtf layout per edition: base, word format, slot entry, component and variant strides.
_CVTF = {"srtt": (8, "I", 0x10, 0x3C, 0x30), "srttr": (0x10, "Q", 0x20, 0x60, 0x50)}


def parse_cvtf(raw: bytes, edition: str) -> CustTable:
    """Read a compiled ``<vehicle>.cvtf_pc`` (magic ``ftvc``, version 2)."""
    if raw[:4] != b"ftvc" or struct.unpack_from("<I", raw, 4)[0] != 2:
        raise ValueError("not a version-2 cvtf file")
    base, word, slot_size, comp_size, var_size = _CVTF[edition]
    width = struct.calcsize(word)
    count, slot_table, _, _, var_table, var_count = struct.unpack_from(f"<6{word}", raw, base)

    def text(at):
        at += base
        return raw[at:raw.index(b"\0", at)].decode("latin-1")

    slots = []
    for i in range(count):
        at = base + slot_table + i * slot_size
        name, _camera, comps = struct.unpack_from(f"<3{word}", raw, at)
        n = raw[at + 3 * width]
        slots.append((name_hash(text(name)),
                      [struct.unpack_from("<I", raw, base + comps + j * comp_size)[0] for j in range(n)]))
    variants = [name_hash(text(struct.unpack_from(f"<{word}", raw, base + var_table + j * var_size)[0]))
                for j in range(var_count)]
    return CustTable(variants, slots)


def cust_tables(install: Install) -> Dict[str, CustTable]:
    """{vehicle name (lowercase): its cvtf table}, taking each file from the highest-priority pack."""
    found: Dict[str, CustTable] = {}
    for pack in VEHICLE_PACKS:
        for name in install.names(pack):
            vehicle = name[:-len(".cvtf_pc")]
            if name.endswith(".cvtf_pc") and vehicle not in found:
                found[vehicle] = parse_cvtf(install.read(pack, name), install.edition)
    return found


def global_cust_slots(install: Install) -> List[CustSlot]:
    """The externalized slots every vehicle's blob ends with (rims, wheels, grime), in file order."""
    xml = install.table("misc_tables", "externalized_vehicle_components.xtbl")
    if xml is None:
        raise FileNotFoundError("externalized_vehicle_components.xtbl missing from misc_tables")
    slots_xml = re.search(r"<Component_Slots>(.*?)</Component_Slots>", xml, re.S).group(1)
    return [(name_hash(_field(slot, "Name")),
             [name_hash(n) for n in _names(slot, "Component", in_table=False)])
            for slot in _records(slots_xml, "Slot", in_table=False)]
