"""Slot section layouts per edition, derived from each game's save handler table (docs/re/)."""

from dataclasses import dataclass
import bisect
import functools
import json
from pathlib import Path
from typing import Optional, Tuple

LAYOUTS = Path(__file__).resolve().parent / "layouts"


@dataclass(frozen=True)
class Section:
    name: str
    offset: int
    size: int
    writer: Optional[str]
    handler: Optional[int]
    version: Optional[int]
    status: str
    notes: str


@dataclass(frozen=True)
class Layout:
    edition: str
    file_size: int
    sections: Tuple[Section, ...]

    def section_at(self, offset: int) -> Section:
        if not 0 <= offset < self.file_size:
            raise ValueError(f"offset {offset:#x} outside a {self.file_size}-byte slot")
        index = bisect.bisect_right([s.offset for s in self.sections], offset) - 1
        return self.sections[index]

    def section(self, name: str) -> Section:
        for s in self.sections:
            if s.name == name:
                return s
        raise KeyError(name)


@functools.lru_cache(maxsize=None)
def load(edition: str) -> Layout:
    path = LAYOUTS / f"{edition}.json"
    if not path.is_file():
        raise ValueError(f"no layout for edition {edition!r}")
    raw = json.loads(path.read_text())
    sections = tuple(sorted((Section(**s) for s in raw["sections"]), key=lambda s: s.offset))
    return Layout(raw["edition"], raw["file_size"], sections)


@dataclass(frozen=True)
class CrosswalkEntry:
    section: str
    srtt: Optional[str]
    srttr: Optional[str]
    relation: str


@functools.lru_cache(maxsize=None)
def crosswalk() -> Tuple[CrosswalkEntry, ...]:
    """How each slot section relates between the original (srtt) and Remastered (srttr) layouts."""
    raw = json.loads((LAYOUTS / "crosswalk.json").read_text())
    return tuple(CrosswalkEntry(**entry) for entry in raw)
