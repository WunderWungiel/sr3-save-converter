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
"""

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Dict, List, Optional, Tuple

from sr3save import integrity, vpp

PACKFILE_DIRS = {"srtt": Path("packfiles/pc/cache"), "srttr": Path("cache")}
DLC_PACKS = ("dlc1", "dlc2", "dlc3", "dlc4")


def name_hash(name: str) -> int:
    """The games' name hash: CRC-32, seed 0, no final inversion, over the C-locale lowercase."""
    return integrity.crc(name.encode("latin-1").lower())


@dataclass
class Install:
    edition: str
    root: Path
    _cache: Dict[Tuple[str, str], Optional[bytes]] = field(default_factory=dict, repr=False)

    def packfile(self, pack: str) -> Path:
        return self.root / PACKFILE_DIRS[self.edition] / f"{pack}.vpp_pc"

    def packs(self) -> List[str]:
        """``misc_tables`` and the DLC packfiles present in this install."""
        if not self.packfile("misc_tables").is_file():
            raise FileNotFoundError(f"no misc_tables.vpp_pc under {self.root} for {self.edition}")
        return ["misc_tables"] + [p for p in DLC_PACKS if self.packfile(p).is_file()]

    def table(self, pack: str, name: str) -> Optional[str]:
        key = (pack, name)
        if key not in self._cache:
            path = self.packfile(pack)
            found = None
            if path.is_file():
                for entry in vpp.entries(path):
                    if entry.name.lower() == name.lower():
                        found = vpp.read(path, entry)
                        break
            self._cache[key] = found
        raw = self._cache[key]
        return None if raw is None else raw.decode("latin-1")


def _records(xml: str, tag: str) -> List[str]:
    return re.findall(rf"<{tag}>(.*?)</{tag}>", xml, re.S)


def _field(record: str, name: str) -> Optional[str]:
    # The first occurrence is the record's own field: nested records (wear options, content
    # elements) come after it in every table read here.
    m = re.search(rf"<{name}>([^<]*)</{name}>", record)
    return m.group(1).strip() if m else None


def _names(xml: Optional[str], tag: str, name_field: str = "Name") -> List[str]:
    if xml is None:
        return []
    return [n for n in (_field(r, name_field) for r in _records(xml, tag)) if n]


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
