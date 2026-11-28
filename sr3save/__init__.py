"""Codecs and conversion for Saints Row: The Third PC saves (original and Remastered)."""

from sr3save.edition import UnknownVersion, detect_edition
from sr3save.slot import Slot, parse_slot, serialize_slot
from sr3save.convert import ConversionResult, Diagnostic, convert_slot

__all__ = ["ConversionResult", "Diagnostic", "Slot", "UnknownVersion", "convert_slot", "detect_edition",
           "parse_slot", "serialize_slot"]
