import zlib

from .faults import Rejected
from .layout import RAW, ZLIB


def unpack_block(codec, stored, expected):
    if codec == RAW:
        if len(stored) != expected:
            raise Rejected('expanded_length')
        return stored
    try:
        reader = zlib.decompressobj()
        expanded = reader.decompress(stored, expected + 1)
    except zlib.error:
        raise Rejected('compressed_stream') from None
    if len(expanded) != expected or reader.unconsumed_tail:
        raise Rejected('expanded_length')
    if not reader.eof or reader.unused_data:
        raise Rejected('compressed_boundary')
    return expanded


def pack_block(raw, mode):
    if mode == 'raw':
        return RAW, raw
    compressed = zlib.compress(raw)
    if mode == 'zlib' or len(compressed) < len(raw):
        return ZLIB, compressed
    return RAW, raw
