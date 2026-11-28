"""Split a slot into its layout sections and put it back together (see sr3save/layouts/)."""

from dataclasses import dataclass
from typing import Dict

from sr3save import integrity, layout
from sr3save.edition import detect_edition


@dataclass
class Slot:
    edition: str
    sections: Dict[str, bytes]


def parse_slot(data: bytes) -> Slot:
    edition = detect_edition(data)
    lay = layout.load(edition)
    if len(data) != lay.file_size:
        raise ValueError(f"slot length {len(data)} is not {lay.file_size}")
    sections = {s.name: bytes(data[s.offset:s.offset + s.size]) for s in lay.sections}
    return Slot(edition, sections)


def serialize_slot(slot: Slot) -> bytes:
    lay = layout.load(slot.edition)
    expected = [s.name for s in lay.sections]
    missing = [n for n in expected if n not in slot.sections]
    extra = [n for n in slot.sections if n not in expected]
    if missing or extra:
        raise ValueError(f"slot sections do not match the {slot.edition} layout:"
                         f" missing {missing}, unknown {extra}")
    parts = []
    for s in lay.sections:
        raw = slot.sections[s.name]
        if len(raw) != s.size:
            raise ValueError(f"section {s.name} is {len(raw)} bytes, layout says {s.size}")
        parts.append(raw)
    return integrity.apply(b"".join(parts), "slot", slot.edition)
