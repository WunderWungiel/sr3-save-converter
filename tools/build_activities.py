#!/usr/bin/env python3
"""Write sr3save/layouts/activities.json: each edition's base activity registration order.

    python3 tools/build_activities.py <native srtt slot>... <native srttr slot>...

``mission_flags`` is a bitset over base activities in the order the game registers them
(SRTT 0x613900, list 0x48ba208), and that order differs between editions
(docs/re/activities.md). The activity progress records in ``mission_state`` keep the same
order in every native save of an edition, so this tool reads the order from them. Every given
slot of an edition must agree, or the tool refuses. Only name hashes are written.
"""

import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sr3save import parse_slot  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "sr3save" / "layouts" / "activities.json"
COUNT_AT, RECORD = 0x304, 12


def record_order(slot) -> list:
    raw = slot.sections["mission_state"]
    count = struct.unpack_from("<I", raw, COUNT_AT)[0]
    return [struct.unpack_from("<I", raw, 4 + RECORD * i)[0] for i in range(count)]


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    orders = {}
    for path in map(Path, sys.argv[1:]):
        slot = parse_slot(path.read_bytes())
        order = record_order(slot)
        if orders.setdefault(slot.edition, order) != order:
            sys.exit(f"{path}: activity order differs from the other {slot.edition} slots")
    if set(orders) != {"srtt", "srttr"}:
        sys.exit("need at least one native slot of each edition")
    if sorted(orders["srtt"]) != sorted(orders["srttr"]):
        sys.exit("the editions register different base activities")
    OUT.write_text("{\n" + ",\n".join(f' "{e}": {json.dumps(orders[e])}' for e in ("srtt", "srttr")) + "\n}\n")
    print(f"{len(orders['srtt'])} activities from {len(sys.argv) - 1} slots")


if __name__ == "__main__":
    main()
