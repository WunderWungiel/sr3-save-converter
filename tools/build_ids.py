#!/usr/bin/env python3
"""Write sr3save/layouts/ids.json and vehcust.json from an SRTT and an SRTTR install.

    python3 tools/build_ids.py --srtt <SRTT install> --srttr <SRTTR install>

Each kind maps to a sorted list of [srtt_id, srttr_id] pairs, matched by the table key the IDs
derive from (sr3save/tables.py). ``srtt_id`` is null for content the SRTT install lacks. Items and
outfits come in two kinds: ``item``/``outfit`` for SRTT base-table entries and ``item_dlc``/
``outfit_dlc`` for entries SRTT defines only in a DLC table, because the SRTT writer files them in
different lists.

vehcust.json holds each edition's vehicle customisation tables (docs/re/vehicle-customisation.md):
the global slots, and per vehicle info-slot index the cvtf variants and slots, with names as name
hashes. Identical tables are stored once in ``tables`` and referenced by position.

Only numbers are written: no names or other game text.
"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sr3save import tables  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "sr3save" / "layouts" / "ids.json"
VEHCUST_OUT = OUT.with_name("vehcust.json")


def hashed_pairs(srtt, srttr):
    """Name-hash IDs are the same number in both games when the name exists in both."""
    base, dlc = [], []
    for h in sorted(srttr):
        if h in srtt:
            (base if srtt[h] else dlc).append([h, h])
        else:
            base.append([None, h])
    for h in sorted(set(srtt) - set(srttr)):
        (base if srtt[h] else dlc).append([h, None])
    return base, dlc


def build(srtt_root: Path, srttr_root: Path) -> dict:
    a, b = tables.Install("srtt", srtt_root), tables.Install("srttr", srttr_root)
    out = {}
    out["item"], out["item_dlc"] = hashed_pairs(tables.items(a), tables.items(b))
    out["outfit"], out["outfit_dlc"] = hashed_pairs(tables.outfits(a), tables.outfits(b))
    cheat_base, cheat_dlc = hashed_pairs(tables.cheats(a), tables.cheats(b))
    out["cheat"] = sorted(cheat_base + cheat_dlc, key=lambda p: (p[1] is None, p[1] or 0, p[0] or 0))
    unl_base, unl_dlc = hashed_pairs(tables.unlockables(a), tables.unlockables(b))
    out["unlockable"] = sorted(unl_base + unl_dlc, key=lambda p: (p[1] is None, p[1] or 0, p[0] or 0))
    va, vb = tables.vehicles(a), tables.vehicles(b)
    out["vehicle"] = sorted([[va.get(n), i] for n, i in vb.items()], key=lambda p: p[1])
    out["vehicle"] += [[i, None] for n, i in sorted(va.items(), key=lambda kv: kv[1]) if n not in vb]
    ca, cb = tables.colours(a), tables.colours(b)
    index_a = {n.lower(): i for i, n in enumerate(ca)}
    out["colour"] = [[index_a.get(n.lower()), i] for i, n in enumerate(cb)]
    out["colour"] += [[i, None] for i, n in enumerate(ca) if n.lower() not in {x.lower() for x in cb}]
    return out


def build_vehcust(srtt_root: Path, srttr_root: Path) -> dict:
    out = {"paints": {}, "global": {}, "tables": [], "vehicles": {}}
    pool = {}
    for edition, root in (("srtt", srtt_root), ("srttr", srttr_root)):
        install = tables.Install(edition, root)
        out["paints"][edition] = len(tables.colours(install))
        out["global"][edition] = [list(s) for s in tables.global_cust_slots(install)]
        index = tables.vehicles(install)
        mine = {}
        for name, table in sorted(tables.cust_tables(install).items()):
            if name not in index:
                continue
            row = [table.variants, [list(s) for s in table.slots]]
            key = json.dumps(row)
            if key not in pool:
                pool[key] = len(out["tables"])
                out["tables"].append(row)
            mine[str(index[name])] = pool[key]
        out["vehicles"][edition] = dict(sorted(mine.items(), key=lambda kv: int(kv[0])))
    return out


def _dump(data: dict) -> str:
    return "{\n" + ",\n".join(f' "{k}": {json.dumps(v, separators=(",", ":"))}' for k, v in data.items()) + "\n}\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--srtt", type=Path, required=True, help="SRTT install folder")
    parser.add_argument("--srttr", type=Path, required=True, help="SRTTR install folder")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    ids = build(args.srtt, args.srttr)
    args.out.write_text(_dump(ids))
    vehcust = build_vehcust(args.srtt, args.srttr)
    args.out.with_name(VEHCUST_OUT.name).write_text(_dump(vehcust))
    print(f"vehcust: {len(vehcust['tables'])} distinct tables for "
          + ", ".join(f"{len(v)} {e} vehicles" for e, v in vehcust["vehicles"].items()))
    for kind, pairs in ids.items():
        unmatched = sum(1 for s, r in pairs if s is None or r is None)
        print(f"{kind}: {len(pairs)} pairs, {unmatched} without a counterpart")


if __name__ == "__main__":
    main()
