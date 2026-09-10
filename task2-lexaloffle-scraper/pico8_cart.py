"""Reader for PICO-8 ``.p8.png`` cartridge files.

A ``.p8.png`` image is a cart label whose pixels secretly carry the 32 KB
cartridge ROM (steganography).  This module extracts that ROM and recovers
the Lua source from the code region.

Binary layout (see https://pico8wiki.com/index.php?title=P8PNGFileFormat):

* Each ROM byte is stored in the two low bits of the four colour channels,
  ordered ARGB with A holding the most significant bits.
* ``0x0000-0x42ff``  graphics / map / music / sfx (copied verbatim)
* ``0x4300-0x7fff``  Lua code, in one of three encodings:

  ``\\x00pxa``   modern (v0.2.0+) compressed stream
  ``:c:\\x00``   legacy (pre-v0.2.0) compressed stream
  anything else  plain ASCII up to the first NUL

Usage::

    python pico8_cart.py path/to/cart.p8.png
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

ROM_SIZE = 0x8000
CODE_OFFSET = 0x4300

# Translation table for the legacy byte-oriented format, opcodes 0x01-0x3b.
_LEGACY_CHARS = "\n 0123456789abcdefghijklmnopqrstuvwxyz!#%(){}[]<>+=/*:;.,~_"

# Unicode equivalents for PICO-8's proprietary glyphs (P8SCII codes 16-31 and
# 127-153, per https://pico8wiki.com/index.php?title=P8SCII).  Codes 32-126 are
# plain ASCII; any other byte is escaped as ``\xNN`` so nothing is lost.
_P8SCII_GLYPHS = {
    16: "\u25ae", 17: "\u25a0", 18: "\u25a1", 19: "\u2059", 20: "\u2058",
    21: "\u2016", 22: "\u25c0", 23: "\u25b6", 24: "\u300c", 25: "\u300d",
    26: "\u00a5", 27: "\u2022", 28: "\u3001", 29: "\u3002", 30: "\u309b",
    31: "\u309c",
    127: "\u25cb", 128: "\u2588", 129: "\u2592", 130: "\U0001f431",
    131: "\u2b07\ufe0f", 132: "\u2591", 133: "\u273d", 134: "\u25cf",
    135: "\u2665", 136: "\u2609", 137: "\uc6c3", 138: "\u2302",
    139: "\u2b05\ufe0f", 140: "\U0001f610", 141: "\u266a",
    142: "\U0001f17e\ufe0f", 143: "\u25c6", 144: "\u2026", 145: "\u27a1\ufe0f",
    146: "\u2605", 147: "\u29d7", 148: "\u2b06\ufe0f", 149: "\u02c7",
    150: "\u2227", 151: "\u274e", 152: "\u25a4", 153: "\u25a5",
}


def _decode_p8scii(data: bytes) -> str:
    """Render PICO-8 character codes as readable Unicode text."""
    out: list[str] = []
    for byte in data:
        if byte in _P8SCII_GLYPHS:
            out.append(_P8SCII_GLYPHS[byte])
        elif 32 <= byte < 127 or byte in (9, 10, 13):
            out.append(chr(byte))
        else:
            out.append(f"\\x{byte:02x}")
    return "".join(out)


class CartDecodeError(ValueError):
    """Raised when a cartridge cannot be decoded."""


def extract_rom(source: bytes | bytearray | str | Path) -> bytes:
    """Return the 32 KB ROM embedded in a ``.p8.png`` image."""
    from PIL import Image  # imported lazily so the module imports without Pillow

    if isinstance(source, (bytes, bytearray)):
        handle = io.BytesIO(source)
    else:
        handle = Path(source)

    with Image.open(handle) as image:
        image = image.convert("RGBA")
        width, height = image.size
        if width * height < ROM_SIZE:
            raise CartDecodeError(
                f"image holds {width * height} pixels, need at least {ROM_SIZE}"
            )
        pixels = image.tobytes()  # flat RGBA bytes, row-major

    rom = bytearray(ROM_SIZE)
    for i in range(ROM_SIZE):
        r, g, b, a = pixels[4 * i : 4 * i + 4]
        rom[i] = (b & 3) | ((g & 3) << 2) | ((r & 3) << 4) | ((a & 3) << 6)
    return bytes(rom)


def extract_code(rom: bytes | bytearray) -> str:
    """Recover the Lua source from a decoded ROM."""
    code = bytes(rom[CODE_OFFSET:ROM_SIZE])
    if code[:4] == b"\x00pxa":
        return _decompress_pxa(code)
    if code[:4] == b":c:\x00":
        return _decompress_legacy(code)
    terminator = code.find(b"\x00")
    if terminator != -1:
        code = code[:terminator]
    return _decode_p8scii(code)


class _BitReader:
    """LSB-first bit reader over a byte string."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._bit = 0

    def read_bit(self) -> int:
        if self._bit >= len(self._data) * 8:
            raise CartDecodeError("ran past end of compressed stream")
        value = (self._data[self._bit >> 3] >> (self._bit & 7)) & 1
        self._bit += 1
        return value

    def read_bits(self, count: int) -> int:
        value = 0
        for i in range(count):
            value |= self.read_bit() << i
        return value


def _decompress_pxa(code: bytes) -> str:
    """Decompress the modern ``\\x00pxa`` format (v0.2.0+)."""
    decompressed_len = int.from_bytes(code[4:6], "big")
    stream_end = int.from_bytes(code[6:8], "big")
    reader = _BitReader(code[8:stream_end])

    # Move-to-front mapping: index -> byte value, initially the identity.
    mtf = list(range(256))
    out = bytearray()

    while len(out) < decompressed_len:
        if reader.read_bit():  # literal from the move-to-front table
            unary = 0
            while reader.read_bit() == 1:
                unary += 1
            index = reader.read_bits(4 + unary) + (((1 << unary) - 1) << 4)
            if index >= len(mtf):
                raise CartDecodeError(f"move-to-front index {index} out of range")
            byte = mtf.pop(index)
            mtf.insert(0, byte)
            out.append(byte)
            continue

        # Back-reference (or raw block).
        if reader.read_bit():
            offset_bits = 5 if reader.read_bit() else 10
        else:
            offset_bits = 15
        offset = reader.read_bits(offset_bits) + 1

        if offset_bits == 10 and offset == 1:  # escaped uncompressed block
            while True:
                byte = reader.read_bits(8)
                if byte == 0:
                    break
                out.append(byte)
            continue

        length = 3
        while True:
            part = reader.read_bits(3)
            length += part
            if part != 7:
                break
        if offset > len(out):
            raise CartDecodeError(f"back-reference offset {offset} exceeds output")
        for _ in range(length):
            out.append(out[-offset])

    return _decode_p8scii(bytes(out[:decompressed_len]))


def _decompress_legacy(code: bytes) -> str:
    """Decompress the legacy ``:c:\\x00`` byte-oriented format."""
    decompressed_len = int.from_bytes(code[4:6], "big")
    data = code[8:]
    out = bytearray()
    cursor = 0

    while len(out) < decompressed_len:
        byte = data[cursor]
        cursor += 1
        if byte == 0x00:
            out.append(data[cursor])
            cursor += 1
        elif byte <= 0x3B:
            out.append(ord(_LEGACY_CHARS[byte - 1]))
        else:
            following = data[cursor]
            cursor += 1
            offset = (byte - 0x3C) * 16 + (following & 0x0F)
            length = (following >> 4) + 2
            if offset > len(out):
                raise CartDecodeError(f"back-reference offset {offset} exceeds output")
            for _ in range(length):
                out.append(out[-offset])

    return _decode_p8scii(bytes(out))


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(f"usage: {argv[0]} <cart.p8.png>", file=sys.stderr)
        return 2
    rom = extract_rom(argv[1])
    print(extract_code(rom))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
